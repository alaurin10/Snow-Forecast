"""The daily alert briefing: at most one push notification a day for each device.

Alerts used to follow the forecast runs. With data-driven refresh those come at all
hours, a few locations at a time, so each location's news came on its own. Now each
device picks a time (`send_at`, in its own time zone). The worker looks every few
minutes (`run`); when a device's time comes, it builds one message from the latest
forecast of every location the device follows and sends it, or sends nothing when
there's nothing new. It looks once a day: news that turns up later waits for the next
day's briefing.

The briefing looks at one day: tomorrow for an afternoon or evening time, today for a
morning one. What each device was told is kept (`push_told`) as events that span days,
so an event is told once:

- A storm: back-to-back snowy days within LEAD_DAYS that add up to STORM_FACTOR times
  the device's powder amount. A heads-up when it first shows up.
- Powder: the day the briefing looks at gets the device's powder amount. Once per
  storm, so a long storm doesn't send "powder tomorrow" every evening.
- Either one again only if it grows a lot (ESCALATE_RATIO and ESCALATE_MIN_CM), once.
- Lift holds, freezing rain, and avalanche danger High or Extreme: once per run of
  days. Avalanche danger again if it rises from High to Extreme.

Two spans are the same event when they overlap or touch, so a storm whose start moves
by a day, or one under way (its first days drop out of the forecast), stays one storm.
A storm after two dry days is a new one.
"""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from snowwatch import avalanche, push
from snowwatch.analysis.flags import FlagConfig, day_new_cm, is_powder
from snowwatch.doc import DayOut, Snapshot
from snowwatch.locations.service import list_locations
from snowwatch.models import Location
from snowwatch.settings import Settings
from snowwatch.store import repo

log = logging.getLogger("snowwatch.briefing")

LEAD_DAYS = 5  # storms get a heads-up once they're this close (days ahead)
SNOWY_DAY_CM = 2.5  # a day with this much new snow (1 in) keeps a storm going
STORM_FACTOR = 2.0  # a storm adds up to twice the device's powder amount
ESCALATE_RATIO = 1.5  # something already told is told again at 1.5× the amount…
ESCALATE_MIN_CM = 10  # …and at least this much more
SEND_WINDOW_H = 2  # a briefing missed by this much (the worker was down) is skipped
STALE_H = 24  # a forecast older than this is left out
LINES = 4  # about what a collapsed notification shows
NAMES = 2  # locations named in one line before "+N more"
TAG = "snowwatch-briefing"  # each briefing replaces the last one on the device
DANGER = {1: "Low", 2: "Moderate", 3: "Considerable", 4: "High", 5: "Extreme"}
_WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
ONE_DAY = timedelta(days=1)

Kind = Literal["storm", "powder", "wind", "freezing_rain", "avalanche"]
ItemKind = Literal["powder", "more_powder", "avalanche", "storm", "grew", "wind", "freezing_rain"]
ORDER: tuple[ItemKind, ...] = (
    "powder",
    "more_powder",
    "avalanche",
    "storm",
    "grew",
    "wind",
    "freezing_rain",
)


# --- storms ----------------------------------------------------------------------


@dataclass
class SnowEvent:
    """Back-to-back snowy days at one location (mid), from today to LEAD_DAYS ahead."""

    start: date
    end: date
    total: float
    best_day: date
    best_cm: float
    new: dict[date, float]  # each day's new snow
    powder: set[date]  # the days with the device's powder amount


def snow_events(days: Sequence[DayOut], today: date, min_cm: float) -> list[SnowEvent]:
    last = today + timedelta(days=LEAD_DAYS)
    out: list[SnowEvent] = []
    run: list[tuple[date, DayOut]] = []

    def close() -> None:
        if run:
            new = {day: day_new_cm(d) for day, d in run}
            best = max(new, key=lambda k: new[k])
            out.append(
                SnowEvent(
                    start=run[0][0],
                    end=run[-1][0],
                    total=round(sum(new.values()), 1),
                    best_day=best,
                    best_cm=new[best],
                    new=new,
                    powder={day for day, d in run if is_powder(d, min_cm)},
                )
            )
            run.clear()

    for d in days:
        day = date.fromisoformat(d.date)
        if not today <= day <= last:
            continue
        if run and day != run[-1][0] + ONE_DAY:
            close()
        if day_new_cm(d) >= SNOWY_DAY_CM:
            run.append((day, d))
        else:
            close()
    close()
    return out


# --- what a pass reads -------------------------------------------------------------


@dataclass
class World:
    """What one pass of briefings reads, loaded once: the locations, each one's latest
    forecast (left out when older than STALE_H) and its avalanche rating."""

    now: datetime
    flags: FlagConfig
    locations: list[Location]
    snaps: dict[str, Snapshot]
    avalanche: dict[str, avalanche.AvalancheView]


def load_world(
    conn: sqlite3.Connection,
    flags: FlagConfig,
    now: datetime,
    locations: list[Location] | None = None,
    only: Iterable[str] | None = None,
) -> World:
    locs = list_locations(conn) if locations is None else locations
    wanted = None if only is None else set(only)
    if wanted:
        locs = [loc for loc in locs if loc.id in wanted]
    snaps: dict[str, Snapshot] = {}
    for loc in locs:
        snap = repo.latest_snapshot(conn, loc.id)
        if snap is None:
            continue
        made = datetime.fromisoformat(snap.generated_at)
        if now - made > timedelta(hours=STALE_H):
            continue
        snaps[loc.id] = snap
    views = avalanche.views(conn, {loc.id: loc.tz or "UTC" for loc in locs}, now)
    return World(now=now, flags=flags, locations=locs, snaps=snaps, avalanche=views)


def _zone(name: str | None) -> ZoneInfo | None:
    if not name:
        return None
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError):
        return None


def device_tz(sub: push.Sub, locations: Sequence[Location]) -> ZoneInfo:
    """The device's own time zone, else that of the first location it follows."""
    if zone := _zone(sub.tz):
        return zone
    followed = [loc for loc in locations if not sub.locations or loc.id in sub.locations]
    for loc in [*followed, *locations]:
        if zone := _zone(loc.tz):
            return zone
    return ZoneInfo("UTC")


def due(sub: push.Sub, tz: ZoneInfo, now: datetime) -> date | None:
    """The device's local date when its briefing is due now, else None."""
    local = now.astimezone(tz)
    h, m = (int(x) for x in sub.send_at.split(":"))
    start = local.replace(hour=h, minute=m, second=0, microsecond=0)
    if not start <= local < start + timedelta(hours=SEND_WINDOW_H):
        return None
    if sub.last_briefing_on == local.date().isoformat():
        return None
    return local.date()


def evening(sub: push.Sub) -> bool:
    """An afternoon or evening briefing looks at tomorrow; a morning one at today."""
    return int(sub.send_at[:2]) >= 12


def powder_cm(sub: push.Sub, flags: FlagConfig) -> float:
    """The device's powder amount: its own choice, never below the server's."""
    return max(sub.min_cm or 0.0, flags.powder_cm)


# --- what each device was told ---------------------------------------------------------


@dataclass
class Told:
    location_id: str
    kind: Kind
    first: date
    last: date
    value: float | None
    grew: bool = False
    id: int | None = None
    told_now: bool = False  # this briefing tells it (new, or grown)
    seen: tuple[date, date] | None = None  # its span in this briefing's forecast

    def span(self) -> tuple[date, date]:
        return self.seen or (self.first, self.last)


class Ledger:
    """One location's told events for one device, and what this briefing changes."""

    def __init__(self, location_id: str, rows: list[Told]) -> None:
        self.location_id = location_id
        self.rows = rows
        self.new: list[Told] = []

    def find(self, kind: Kind, first: date, last: date) -> Told | None:
        """The told event this one continues: the same kind, overlapping or touching
        (by the span it was told with, before this briefing changed anything)."""
        near = [
            r
            for r in self.rows
            if r.kind == kind and first <= r.last + ONE_DAY and last >= r.first - ONE_DAY
        ]
        return min(near, key=lambda r: abs((r.first - first).days), default=None)

    def seen(self, row: Told, first: date, last: date) -> None:
        """Still in the forecast: keep its span as now seen (several pieces of a storm
        that split keep one span covering them all)."""
        lo, hi = row.seen or (first, last)
        row.seen = (min(lo, first), max(hi, last))

    def tell(self, kind: Kind, first: date, last: date, value: float | None) -> Told:
        row = Told(self.location_id, kind, first, last, value, told_now=True, seen=(first, last))
        self.new.append(row)
        return row

    def retell(self, row: Told, value: float) -> None:
        row.value, row.grew, row.told_now = value, True, True

    def writes(self) -> list[Told]:
        return [*(r for r in self.rows if r.seen or r.told_now), *self.new]


def _ledgers(conn: sqlite3.Connection, endpoint: str) -> dict[str, list[Told]]:
    out: dict[str, list[Told]] = {}
    for r in conn.execute(
        "SELECT id, location_id, kind, first_day, last_day, value, grew FROM push_told "
        "WHERE endpoint = ? ORDER BY id",
        (endpoint,),
    ):
        out.setdefault(r["location_id"], []).append(
            Told(
                location_id=r["location_id"],
                kind=r["kind"],
                first=date.fromisoformat(r["first_day"]),
                last=date.fromisoformat(r["last_day"]),
                value=r["value"],
                grew=bool(r["grew"]),
                id=r["id"],
            )
        )
    return out


def _grew(was: float | None, now: float) -> bool:
    return was is not None and now >= ESCALATE_RATIO * was and now - was >= ESCALATE_MIN_CM


# --- what's new ----------------------------------------------------------------------


@dataclass
class Item:
    """One thing to tell, at one location."""

    kind: ItemKind
    loc_id: str
    name: str
    today: date  # the location's today
    day: date  # the day it's about (a storm: its first day)
    end: date  # a storm's last day (else the same as `day`)
    value: float  # cm, a danger level or km/h
    was: float | None = None
    detail: str | None = None  # freezing rain: the band
    storm: SnowEvent | None = field(default=None, repr=False)  # powder: its storm


@dataclass
class _Place:
    """The location being looked at, collecting its items."""

    loc_id: str
    name: str
    today: date
    items: list[Item]

    def add(
        self,
        kind: ItemKind,
        day: date,
        value: float,
        *,
        end: date | None = None,
        was: float | None = None,
        detail: str | None = None,
        storm: SnowEvent | None = None,
    ) -> None:
        self.items.append(
            Item(
                kind, self.loc_id, self.name, self.today, day, end or day, value, was, detail, storm
            )
        )


def plan(conn: sqlite3.Connection, world: World, sub: push.Sub) -> tuple[list[Item], list[Told]]:
    """What's new for this device, and the told events to save once it's sent."""
    want = set(sub.types)
    min_cm = powder_cm(sub, world.flags)
    ahead = 1 if evening(sub) else 0
    told = _ledgers(conn, sub.endpoint)
    items: list[Item] = []
    writes: list[Told] = []
    for loc in world.locations:
        if sub.locations and loc.id not in sub.locations:
            continue
        snap = world.snaps.get(loc.id)
        tz = _zone(snap.location.tz if snap else None) or _zone(loc.tz) or ZoneInfo("UTC")
        today = world.now.astimezone(tz).date()
        focus = today + timedelta(days=ahead)
        ledger = Ledger(loc.id, told.get(loc.id, []))
        place = _Place(loc.id, loc.name, today, items)
        if snap is not None:
            _snow(ledger, place, snap, focus, min_cm, want)
            _wind(ledger, place, snap, focus, world.flags, want)
            _freezing_rain(ledger, place, snap, focus, want)
        _avalanche(ledger, place, world.avalanche.get(loc.id), focus, want)
        writes += ledger.writes()
    return items, writes


def _snow(
    ledger: Ledger, place: _Place, snap: Snapshot, focus: date, min_cm: float, want: set[str]
) -> None:
    for ev in snow_events(snap.days, place.today, min_cm):
        storm = ev.total >= STORM_FACTOR * min_cm
        storm_row = ledger.find("storm", ev.start, ev.end)
        powder_row = ledger.find("powder", ev.start, ev.end)
        for row in (storm_row, powder_row):
            if row is not None:
                ledger.seen(row, ev.start, ev.end)
        powder_now = focus in ev.powder and "powder_day" in want
        heads_up = storm and "storm_incoming" in want
        if powder_now and powder_row is None:
            cm = ev.new[focus]
            longer = ev.end > ev.start and ev.total > cm
            place.add("powder", focus, cm, storm=ev if longer else None)
            ledger.tell("powder", ev.start, ev.end, cm)
            # The same message tells the storm, or how much it has grown.
            if heads_up and storm_row is None:
                ledger.tell("storm", ev.start, ev.end, ev.total)
            elif heads_up and storm_row and not storm_row.grew and _grew(storm_row.value, ev.total):
                ledger.retell(storm_row, ev.total)
        elif heads_up and storm_row is None:
            place.add("storm", ev.start, ev.total, end=ev.end)
            ledger.tell("storm", ev.start, ev.end, ev.total)
        elif heads_up and storm_row and not storm_row.grew and _grew(storm_row.value, ev.total):
            place.add("grew", ev.start, ev.total, end=ev.end, was=storm_row.value)
            ledger.retell(storm_row, ev.total)
        elif (
            powder_now
            and powder_row
            and not powder_row.grew
            and _grew(powder_row.value, ev.new[focus])
        ):
            place.add("more_powder", focus, ev.new[focus], was=powder_row.value)
            ledger.retell(powder_row, ev.new[focus])


def _wind(
    ledger: Ledger, place: _Place, snap: Snapshot, focus: date, flags: FlagConfig, want: set[str]
) -> None:
    if "wind_hold" not in want or snap.location.kind != "resort":
        return
    by_day = {date.fromisoformat(d.date): d for d in snap.days}

    def windy(day: date) -> bool:
        d = by_day.get(day)
        return d is not None and (d.gust_max_kmh or 0) >= flags.wind_hold_kmh

    if not windy(focus):
        return
    end = focus
    while windy(end + ONE_DAY):
        end += ONE_DAY
    row = ledger.find("wind", focus, end)
    if row is None:
        gust = by_day[focus].gust_max_kmh or 0
        place.add("wind", focus, gust)
        ledger.tell("wind", focus, end, gust)
    else:
        ledger.seen(row, focus, end)


def _freezing_rain(
    ledger: Ledger, place: _Place, snap: Snapshot, focus: date, want: set[str]
) -> None:
    if "freezing_rain" not in want:
        return
    flag = next(
        (f for f in snap.flags if f.type == "freezing_rain" and f.date == focus.isoformat()), None
    )
    if flag is None:
        return
    row = ledger.find("freezing_rain", focus, focus)
    if row is None:
        place.add("freezing_rain", focus, flag.value or 0, detail=flag.detail)
        ledger.tell("freezing_rain", focus, focus, flag.value)
    else:
        ledger.seen(row, focus, focus)


def _avalanche(
    ledger: Ledger,
    place: _Place,
    view: avalanche.AvalancheView | None,
    focus: date,
    want: set[str],
) -> None:
    """The day looked at, or today when tomorrow's bulletin isn't out yet. A rating held
    past its bulletin's expiry is shown in the app but never told as news."""
    today = place.today
    if "avalanche_danger" not in want or view is None or view.status != "current" or not view.doc:
        return
    if view.held:
        return
    levels: dict[str, int] = {}
    for d in view.doc.days:
        rated = [lvl for lvl in (d.alpine, d.treeline, d.below) if lvl is not None]
        if rated:
            levels[d.date] = max(rated)
    day = next((d for d in (focus, today) if d.isoformat() in levels), None)
    if day is None or levels[day.isoformat()] < 4:
        return
    level = float(levels[day.isoformat()])
    row = ledger.find("avalanche", day, day)
    if row is None:
        place.add("avalanche", day, level)
        ledger.tell("avalanche", day, day, level)
        return
    ledger.seen(row, day, day)
    if level > (row.value or 0) and not row.grew:
        place.add("avalanche", day, level, was=row.value)
        ledger.retell(row, level)


# --- wording ----------------------------------------------------------------------------


def _snow_text(cm: float, units: str) -> str:
    return f"{cm / 2.54:.0f} in" if units == "imperial" else f"{cm:.0f} cm"


def _speed(kmh: float, units: str) -> str:
    return f"{kmh * 0.621371:.0f} mph" if units == "imperial" else f"{kmh:.0f} km/h"


def _wd(d: date) -> str:
    return _WEEKDAYS[d.weekday()]


def _when(d: date, today: date) -> str:
    if d == today:
        return "today"
    if d == today + ONE_DAY:
        return "tomorrow"
    return _wd(d)


def _span(first: date, last: date, today: date) -> str:
    if first <= today:
        return "today" if last <= today else f"through {_wd(last)}"
    if first == last:
        return _when(first, today)
    return f"{_wd(first)}–{_wd(last)}"


def _names(parts: list[str]) -> str:
    rest = len(parts) - NAMES
    return ", ".join(parts[:NAMES]) + (f" +{rest} more" if rest > 0 else "")


def _cycles(items: list[Item]) -> list[list[Item]]:
    """Storms at different locations whose days overlap, as one storm."""
    out: list[list[Item]] = []
    for it in sorted(items, key=lambda i: (i.day, -i.value)):
        if out and it.day <= max(i.end for i in out[-1]):
            out[-1].append(it)
        else:
            out.append([it])
    return out


def _line(kind: ItemKind, group: list[Item], units: str) -> str:
    group = sorted(group, key=lambda i: -i.value)
    top = group[0]
    when = _when(top.day, top.today)
    one = len(group) == 1
    snow = [f"{i.name} {_snow_text(i.value, units)}" for i in group]
    if kind in ("powder", "more_powder"):
        lead = "Powder" if kind == "powder" else "Even more powder"
        if one:
            return f"{lead} {when} at {top.name}: {_snow_text(top.value, units)}"
        return f"{lead} {when}: {_names(snow)}"
    if kind == "avalanche":
        if one:
            now = "now " if top.was is not None else ""
            return f"Avalanche danger {now}{DANGER[int(top.value)]} {when} at {top.name}"
        levels = [f"{i.name} {DANGER[int(i.value)]}" for i in group]
        return f"Avalanche danger {when}: {_names(levels)}"
    if kind == "storm":
        return f"Storm {_cycle_span(group)}: {_names(snow)}"
    if kind == "grew":
        if one:
            was = _snow_text(top.was or 0, units)
            return (
                f"Storm {_cycle_span(group)} grew: "
                f"{top.name} now {_snow_text(top.value, units)} (was {was})"
            )
        grown = [f"{i.name} now {_snow_text(i.value, units)}" for i in group]
        return f"Storm {_cycle_span(group)} grew: {_names(grown)}"
    if kind == "wind":
        if one:
            return f"Lift holds likely {when} at {top.name}: gusts {_speed(top.value, units)}"
        gusts = [f"{i.name} {_speed(i.value, units)}" for i in group]
        return f"Lift holds likely {when}: {_names(gusts)}"
    # freezing_rain
    if one:
        where = f" ({top.detail})" if top.detail and top.detail != "base" else ""
        return f"Freezing rain {when} at {top.name}{where}"
    return f"Freezing rain {when}: {_names([i.name for i in group])}"


def _cycle_span(group: list[Item]) -> str:
    return _span(min(i.day for i in group), max(i.end for i in group), group[0].today)


def compose(items: list[Item], units: str) -> dict[str, str]:
    """One notification: the most important news as the title, the rest below."""
    lines: list[str] = []
    for kind in ORDER:
        mine = [i for i in items if i.kind == kind]
        if not mine:
            continue
        if kind in ("storm", "grew"):
            groups = _cycles(mine)
        else:  # by the day they're about ("today" and "tomorrow" don't share a line)
            days = sorted({(i.day - i.today).days for i in mine})
            groups = [[i for i in mine if (i.day - i.today).days == n] for n in days]
        lines += [_line(kind, g, units) for g in groups]
    # A powder day inside a longer storm: the storm in a line of its own, below.
    details = [
        f"{i.name}: {_snow_text(i.storm.total, units)} in all, "
        f"{_span(i.storm.start, i.storm.end, i.today)}"
        for i in sorted(items, key=lambda i: -i.value)
        if i.kind == "powder" and i.storm is not None
    ]
    body = lines[1:] + details
    if len(body) > LINES:
        body = [*body[: LINES - 1], f"+{len(body) - (LINES - 1)} more"]
    places = {i.loc_id for i in items}
    return {
        "title": lines[0],
        "body": "\n".join(body) or "Tap for the forecast.",
        "url": f"/location/{next(iter(places))}" if len(places) == 1 else "/",
        "tag": TAG,
    }


def clock(send_at: str, units: str) -> str:
    """18:00 as "6 pm" (imperial) or "18:00" (metric)."""
    h, m = (int(x) for x in send_at.split(":"))
    if units != "imperial":
        return send_at
    suffix = "am" if h < 12 else "pm"
    h12 = h % 12 or 12
    return f"{h12}:{m:02d} {suffix}" if m else f"{h12} {suffix}"


def hello(sub: push.Sub) -> dict[str, str]:
    """The test message when there's nothing to preview."""
    return {
        "title": "Snow Watch alerts are on",
        "body": f"One message a day at {clock(sub.send_at, sub.units)}, "
        "only when there's something new.",
        "url": "/settings",
        "tag": "test",
    }


def preview(conn: sqlite3.Connection, world: World, sub: push.Sub) -> dict[str, str]:
    """What the next briefing would say now (nothing is saved as told), for "Send a test"."""
    items, _ = plan(conn, world, sub)
    if not items:
        return hello(sub)
    msg = compose(items, sub.units)
    return {**msg, "title": f"Preview: {msg['title']}", "tag": "test"}


# --- sending ----------------------------------------------------------------------------


def save(
    conn: sqlite3.Connection, sub: push.Sub, day: date, writes: list[Told], *, delivered: bool
) -> None:
    """Mark the device's day done, and keep what it was told (only once it got it)."""
    told_on = day.isoformat()
    with conn:
        conn.execute(
            "UPDATE push_subs SET last_briefing_on = ? WHERE endpoint = ?",
            (told_on, sub.endpoint),
        )
        for t in writes:
            first, last = t.span()
            if t.id is None:
                if delivered:
                    conn.execute(
                        "INSERT INTO push_told (endpoint, location_id, kind, first_day, "
                        "last_day, value, grew, told_on) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                        (
                            sub.endpoint,
                            t.location_id,
                            t.kind,
                            first.isoformat(),
                            last.isoformat(),
                            t.value,
                            int(t.grew),
                            told_on,
                        ),
                    )
            elif delivered and t.told_now:
                conn.execute(
                    "UPDATE push_told SET first_day = ?, last_day = ?, value = ?, grew = ?, "
                    "told_on = ? WHERE id = ?",
                    (first.isoformat(), last.isoformat(), t.value, int(t.grew), told_on, t.id),
                )
            else:
                conn.execute(
                    "UPDATE push_told SET first_day = ?, last_day = ? WHERE id = ?",
                    (first.isoformat(), last.isoformat(), t.id),
                )


def run(
    conn: sqlite3.Connection,
    settings: Settings,
    flags: FlagConfig,
    now: datetime | None = None,
    sender: push.Sender = push.webpush_sender,
) -> int:
    """Send the briefings that are due now. Returns how many were sent."""
    if not push.enabled(settings):
        return 0
    now = now or datetime.now(UTC)
    subs = push.subscriptions(conn)
    if not subs:
        return 0
    locs = list_locations(conn)
    due_now = [(s, day) for s in subs if (day := due(s, device_tz(s, locs), now))]
    if not due_now:
        return 0
    world = load_world(conn, flags, now, locs)
    sent = 0
    for sub, day in due_now:
        items, writes = plan(conn, world, sub)
        ok = bool(items) and push.send(conn, settings, sub, compose(items, sub.units), sender)
        save(conn, sub, day, writes, delivered=ok)
        sent += ok
    return sent
