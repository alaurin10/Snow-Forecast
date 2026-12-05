"""Push briefings: at most one message a day per device, each event told once."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Mapping, Sequence
from datetime import UTC, date, datetime, timedelta
from functools import cache
from typing import Any
from zoneinfo import ZoneInfo

import pytest

from snowwatch import briefing, push
from snowwatch.avalanche import AvalancheDoc, AvalancheView, AvyDay
from snowwatch.briefing import World
from snowwatch.doc import Flag, Snapshot
from snowwatch.locations import service
from snowwatch.push import SubscribeIn
from snowwatch.settings import Settings
from snowwatch.store import repo
from tests.helpers import SEED, config, fixture_snapshot, seed
from tests.test_push import PRIVATE, PUBLIC, FakeSender, sub_json

LA = ZoneInfo("America/Los_Angeles")
MON = date(2026, 12, 7)  # a Monday
FLAGS = config().flags  # powder days from 15 cm (6 in), lift holds from 72 km/h


def at(day: date, hh: int = 18, mm: int = 5, tz: ZoneInfo = LA) -> datetime:
    return datetime(day.year, day.month, day.day, hh, mm, tzinfo=tz).astimezone(UTC)


@cache
def _base() -> Snapshot:
    return fixture_snapshot("whistler")


def forecast(
    loc_id: str,
    start: date,
    snow: Sequence[float],
    *,
    gusts: Sequence[float] = (),
    freezing: date | None = None,
    made: datetime | None = None,
) -> Snapshot:
    """A location's forecast from `start`: each day's new snow (cm) and summit gusts."""
    loc = seed()[loc_id]
    s = _base().model_copy(deep=True)
    s.location = s.location.model_copy(
        update={"id": loc.id, "name": loc.name, "kind": loc.kind, "tz": loc.tz}
    )
    s.generated_at = (made or at(start, 12, 0)).isoformat(timespec="seconds")
    s.days = [
        s.days[0].model_copy(
            update={
                "date": (start + timedelta(days=i)).isoformat(),
                "overnight_cm": float(snow[i]) if i < len(snow) else 0.0,
                "day_cm": 0.0,
                "quality": "Average",
                "gust_max_kmh": float(gusts[i]) if i < len(gusts) else 20.0,
            }
        )
        for i in range(10)
    ]
    s.flags = (
        [
            Flag(
                type="freezing_rain",
                severity="warning",
                date=freezing.isoformat(),
                detail="base",
                value=3,
            )
        ]
        if freezing
        else []
    )
    return s


def rating(loc_id: str, levels: Mapping[date, int]) -> AvalancheView:
    days = [
        AvyDay(date=d.isoformat(), alpine=v, treeline=v, below=v - 1) for d, v in levels.items()
    ]
    doc = AvalancheDoc(
        provider="nac", center="NWAC", center_id="NWAC", zone="z", link=None, issued_at=None,
        expires_at=None, days=days,
    )  # fmt: skip
    return AvalancheView(location_id=loc_id, status="current", doc=doc, today_max=None)


class Device:
    """One subscribed device and its daily briefings (6 pm Pacific unless it chose)."""

    def __init__(self, conn: sqlite3.Connection, n: int = 1, **choices: Any) -> None:
        self.conn = conn
        body = {"subscription": sub_json(n), "tz": "America/Los_Angeles", **choices}
        push.subscribe(conn, SubscribeIn.model_validate(body))
        self.endpoint = body["subscription"]["endpoint"]

    @property
    def sub(self) -> push.Sub:
        return next(s for s in push.subscriptions(self.conn) if s.endpoint == self.endpoint)

    def world(
        self, day: date, snaps: Sequence[Snapshot], avy: Mapping[str, AvalancheView] | None = None
    ) -> World:
        h, m = (int(x) for x in self.sub.send_at.split(":"))
        return World(
            now=at(day, h, m + 5),
            flags=FLAGS,
            locations=list(seed().values()),
            snaps={s.location.id: s for s in snaps},
            avalanche=dict(avy or {}),
        )

    def briefing(
        self,
        day: date,
        snaps: Sequence[Snapshot] = (),
        avy: Mapping[str, AvalancheView] | None = None,
    ) -> dict[str, str] | None:
        sub = self.sub
        items, writes = briefing.plan(self.conn, self.world(day, snaps, avy), sub)
        msg = briefing.compose(items, sub.units) if items else None
        briefing.save(self.conn, sub, day, writes, delivered=msg is not None)
        return msg

    def week(self, loc_id: str, forecasts: Sequence[Sequence[float]]) -> list[str | None]:
        """A briefing a day from MON, each with that day's forecast. Their titles."""
        out = []
        for i, snow in enumerate(forecasts):
            day = MON + timedelta(days=i)
            msg = self.briefing(day, [forecast(loc_id, day, snow)])
            out.append(msg["title"] if msg else None)
        return out


# --- a storm: a heads-up, the night before, and then quiet --------------------------------


def test_a_long_storm_is_a_heads_up_then_powder_the_night_before_then_quiet(
    conn: sqlite3.Connection,
) -> None:
    """Thu–Sun storm. It used to alert every day it was in the forecast."""
    titles = Device(conn).week(
        "crystal",
        [
            [0, 0, 0, 10, 25, 20, 12],  # Mon: Thu–Sat in view (5 days out), 55 cm
            [0, 0, 10, 25, 20, 12],  # Tue: Sunday comes into view, 67 cm: not "a lot" more
            [0, 10, 25, 20, 12],  # Wed: tomorrow 10 cm, not a powder day
            [10, 25, 20, 12],  # Thu: tomorrow 25 cm
            [25, 20, 12],  # Fri: tomorrow 20 cm, the same storm
            [20, 12],  # Sat
            [12],  # Sun
        ],
    )
    assert titles == [
        "Storm Thu–Sat: Crystal Mountain 22 in",
        None,
        None,
        "Powder tomorrow at Crystal Mountain: 10 in",
        None,
        None,
        None,
    ]


def test_the_night_before_says_how_much_the_whole_storm_brings(
    conn: sqlite3.Connection,
) -> None:
    d = Device(conn)
    d.week("crystal", [[0, 0, 0, 10, 25, 20, 12], [0, 0, 10, 25, 20, 12], [0, 10, 25, 20, 12]])
    msg = d.briefing(
        MON + timedelta(days=3), [forecast("crystal", MON + timedelta(days=3), [10, 25, 20, 12])]
    )
    assert msg == {
        "title": "Powder tomorrow at Crystal Mountain: 10 in",
        "body": "Crystal Mountain: 26 in in all, through Sun",
        "url": "/location/crystal",
        "tag": briefing.TAG,
    }


def test_a_storm_and_its_first_powder_day_new_together_are_one_line(
    conn: sqlite3.Connection,
) -> None:
    titles = Device(conn).week("crystal", [[0, 20, 20], [20, 20], [20]])
    assert titles == ["Powder tomorrow at Crystal Mountain: 8 in", None, None]


def test_a_storm_that_grows_a_lot_is_told_once_more(conn: sqlite3.Connection) -> None:
    titles = Device(conn).week(
        "crystal",
        [
            [0, 0, 0, 10, 10, 10],  # Mon: Thu–Sat, 30 cm
            [0, 0, 20, 20, 20],  # Tue: 60 cm, twice as much
            [0, 30, 30, 30],  # Wed: tomorrow's powder (the storm grew again: no more)
            [30, 40, 40],  # Thu: tomorrow 40 cm, less than 1.5× the 30 cm told
            [40, 70],  # Fri: tomorrow 70 cm: told once more
            [70, 120],  # Sat: no more
        ],
    )
    assert titles == [
        "Storm Thu–Sat: Crystal Mountain 12 in",
        "Storm Thu–Sat grew: Crystal Mountain now 24 in (was 12 in)",
        "Powder tomorrow at Crystal Mountain: 12 in",
        None,
        "Even more powder tomorrow at Crystal Mountain: 28 in",
        None,
    ]


def test_a_storm_that_moves_a_day_is_the_same_storm(conn: sqlite3.Connection) -> None:
    titles = Device(conn).week("crystal", [[0, 0, 15, 15], [0, 0, 15, 15], [0, 0, 15, 15]])
    assert titles == ["Storm Wed–Thu: Crystal Mountain 12 in", None, None]


def test_a_storm_after_two_dry_days_is_a_new_storm(conn: sqlite3.Connection) -> None:
    titles = Device(conn).week(
        "crystal",
        [
            [0, 10, 10, 10, 0, 0],  # Mon: Tue–Thu
            [10, 10, 10, 0, 0, 15],  # Tue: Sunday's 15 cm alone is no storm
            [10, 10, 0, 0, 15, 15],  # Wed: Sun–Mon, 30 cm, after two dry days
        ],
    )
    assert titles == [
        "Storm Tue–Thu: Crystal Mountain 12 in",
        None,
        "Storm Sun–Mon: Crystal Mountain 12 in",
    ]


def test_a_storm_that_splits_stays_one_storm(conn: sqlite3.Connection) -> None:
    titles = Device(conn).week("crystal", [[0, 10, 10, 10, 10], [10, 2, 10, 10]])
    assert titles == ["Storm Tue–Fri: Crystal Mountain 16 in", None]


def test_storms_beyond_five_days_wait(conn: sqlite3.Connection) -> None:
    titles = Device(conn).week("crystal", [[0, 0, 0, 0, 0, 0, 35], [0, 0, 0, 0, 0, 35]])
    assert titles == [None, "Storm Sun: Crystal Mountain 14 in"]


# --- each device's own choices -------------------------------------------------------------


def test_each_device_its_own_amount(conn: sqlite3.Connection) -> None:
    snaps = [forecast("crystal", MON, [0, 18, 22])]
    default, big = Device(conn, 1), Device(conn, 2, min_cm=25.0, units="metric")
    assert default.briefing(MON, snaps) == {
        "title": "Powder tomorrow at Crystal Mountain: 7 in",
        "body": "Crystal Mountain: 16 in in all, Tue–Wed",
        "url": "/location/crystal",
        "tag": briefing.TAG,
    }
    assert big.briefing(MON, snaps) is None  # 18 cm and 40 cm: under 25 cm and 50 cm
    bigger = [forecast("crystal", MON + timedelta(days=1), [18, 30, 25])]
    msg = big.briefing(MON + timedelta(days=1), bigger)
    assert msg is not None and msg["title"] == "Powder tomorrow at Crystal Mountain: 30 cm"


def test_the_amount_is_never_below_the_servers(conn: sqlite3.Connection) -> None:
    d = Device(conn, min_cm=2.0)
    assert briefing.powder_cm(d.sub, FLAGS) == FLAGS.powder_cm
    assert d.briefing(MON, [forecast("crystal", MON, [0, 10])]) is None


def test_only_the_alerts_and_locations_chosen(conn: sqlite3.Connection) -> None:
    snaps = [forecast("crystal", MON, [0, 20, 20]), forecast("whistler", MON, [0, 20, 20])]
    only_storms = Device(conn, 1, types=["storm_incoming"], locations=["whistler"])
    msg = only_storms.briefing(MON, snaps)
    assert msg is not None and msg["title"] == "Storm Tue–Wed: Whistler 16 in"


def test_a_morning_briefing_looks_at_today(conn: sqlite3.Connection) -> None:
    d = Device(conn, send_at="07:00")
    assert d.week("crystal", [[20, 5], [5]]) == ["Powder today at Crystal Mountain: 8 in", None]


# --- lift holds, freezing rain, avalanche danger ------------------------------------------


def test_lift_holds_once_per_windy_spell(conn: sqlite3.Connection) -> None:
    d = Device(conn, types=["wind_hold"])
    out = []
    for i, gusts in enumerate([[20, 80], [80, 85], [85, 30], [30, 90], [90]]):
        day = MON + timedelta(days=i)
        msg = d.briefing(
            day,
            [forecast("crystal", day, [], gusts=gusts), forecast("rainy", day, [], gusts=gusts)],
        )
        out.append(msg["title"] if msg else None)
    # Backcountry zones have no lifts.
    assert out == [
        "Lift holds likely tomorrow at Crystal Mountain: gusts 50 mph",
        None,
        None,
        "Lift holds likely tomorrow at Crystal Mountain: gusts 56 mph",
        None,
    ]


def test_freezing_rain_once_per_spell(conn: sqlite3.Connection) -> None:
    d = Device(conn, types=["freezing_rain"])
    out = []
    for i in range(3):
        day = MON + timedelta(days=i)
        msg = d.briefing(day, [forecast("crystal", day, [], freezing=day + timedelta(days=1))])
        out.append(msg["title"] if msg else None)
    assert out == ["Freezing rain tomorrow at Crystal Mountain", None, None]


def test_avalanche_danger_once_per_spell_and_again_when_it_rises(
    conn: sqlite3.Connection,
) -> None:
    d = Device(conn, types=["avalanche_danger"])
    out = []
    for i, (today, tomorrow) in enumerate([(3, 4), (4, 4), (4, 5), (5, 5), (5, 3), (3, 4)]):
        day = MON + timedelta(days=i)
        view = rating("rainy", {day: today, day + timedelta(days=1): tomorrow})
        msg = d.briefing(day, avy={"rainy": view})
        out.append(msg["title"] if msg else None)
    assert out == [
        "Avalanche danger High tomorrow at Heather–Maple / Rainy Pass",
        None,
        "Avalanche danger now Extreme tomorrow at Heather–Maple / Rainy Pass",
        None,
        None,
        "Avalanche danger High tomorrow at Heather–Maple / Rainy Pass",
    ]


def test_avalanche_danger_today_when_tomorrows_bulletin_isnt_out(conn: sqlite3.Connection) -> None:
    d = Device(conn, types=["avalanche_danger"])
    msg = d.briefing(MON, avy={"rainy": rating("rainy", {MON: 4})})
    assert msg is not None
    assert msg["title"] == "Avalanche danger High today at Heather–Maple / Rainy Pass"
    expired = rating("rainy", {MON: 5}).model_copy(update={"status": "expired"})
    assert Device(conn, 2, types=["avalanche_danger"]).briefing(MON, avy={"rainy": expired}) is None
    # Held past its expiry: still on the map, never told as news.
    held = rating("rainy", {MON: 5}).model_copy(update={"held": True})
    assert Device(conn, 3, types=["avalanche_danger"]).briefing(MON, avy={"rainy": held}) is None


# --- one message for every location ---------------------------------------------------------


def test_one_message_for_every_location(conn: sqlite3.Connection) -> None:
    d = Device(conn, types=list(push.ALERT_TYPES))
    msg = d.briefing(
        MON,
        [
            forecast("crystal", MON, [0, 0, 0, 10, 25, 20]),  # storm Thu–Sat
            forecast("snoqualmie", MON, [0, 0, 0, 0, 20, 15], gusts=[20, 90]),  # storm Fri–Sat
            forecast("whistler", MON, [0, 30, 5]),  # powder tomorrow
            forecast("revelstoke", MON, [0, 20, 0]),  # powder tomorrow
        ],
        {"rainy": rating("rainy", {MON + timedelta(days=1): 4})},
    )
    assert msg == {
        "title": "Powder tomorrow: Whistler 12 in, Revelstoke 8 in",
        "body": "\n".join(
            [
                "Avalanche danger High tomorrow at Heather–Maple / Rainy Pass",
                "Storm Thu–Sat: Crystal Mountain 22 in, Snoqualmie Pass 14 in",
                "Lift holds likely tomorrow at Snoqualmie Pass: gusts 56 mph",
                "Whistler: 14 in in all, Tue–Wed",
            ]
        ),
        "url": "/",
        "tag": briefing.TAG,
    }


def test_a_briefing_for_50_locations_stays_small(conn: sqlite3.Connection) -> None:
    crystal = seed()["crystal"]
    locs = [
        crystal.model_copy(update={"id": f"loc{i:02d}", "name": f"A Long Ski Area Name {i}"})
        for i in range(50)
    ]
    snaps = []
    for i, loc in enumerate(locs):
        s = forecast("crystal", MON, [0, 16 + i % 7, 20, 0, 0, 30 + i])
        s.location = s.location.model_copy(update={"id": loc.id, "name": loc.name})
        snaps.append(s)
    d = Device(conn, types=list(push.ALERT_TYPES))
    world = World(
        now=at(MON), flags=FLAGS, locations=locs, snaps={s.location.id: s for s in snaps},
        avalanche={},
    )  # fmt: skip
    items, _ = briefing.plan(conn, world, d.sub)
    msg = briefing.compose(items, "imperial")
    lines = msg["body"].split("\n")
    assert msg["title"].startswith("Powder tomorrow: ") and msg["title"].endswith(" +48 more")
    assert len(lines) == briefing.LINES and lines[-1].startswith("+")
    assert lines[0].startswith("Storm Sat: ")  # every location's Saturday storm on one line
    assert len(json.dumps(msg).encode()) < 1500


# --- when ----------------------------------------------------------------------------------


def test_due_once_a_day_at_the_devices_time(conn: sqlite3.Connection) -> None:
    sub = Device(conn).sub
    assert briefing.due(sub, LA, at(MON, 17, 59)) is None
    assert briefing.due(sub, LA, at(MON, 18, 0)) == MON
    assert briefing.due(sub, LA, at(MON, 19, 59)) == MON
    assert briefing.due(sub, LA, at(MON, 20, 0)) is None  # missed: skipped, not sent late
    sub.last_briefing_on = MON.isoformat()
    assert briefing.due(sub, LA, at(MON, 18, 30)) is None
    # Across the change from daylight time (1 November 2026): still 6 pm local.
    nov1 = date(2026, 11, 1)
    assert briefing.due(sub, LA, at(nov1, 18, 0)) == nov1
    assert briefing.due(sub, LA, datetime(2026, 11, 2, 1, 30, tzinfo=UTC)) is None  # 5:30 pm


def test_a_devices_time_zone_or_its_locations() -> None:
    locs = list(seed().values())
    sub = push.Sub("e", {}, "imperial", [], [], tz="Europe/Paris")
    assert briefing.device_tz(sub, locs) == ZoneInfo("Europe/Paris")
    sub.tz = None  # subscribed before briefings
    assert briefing.device_tz(sub, locs) == ZoneInfo("America/Los_Angeles")
    sub.locations = ["sunshine"]
    assert briefing.device_tz(sub, locs) == ZoneInfo("America/Edmonton")


# --- sending ------------------------------------------------------------------------------


@pytest.fixture
def on(settings: Settings) -> Settings:
    return settings.model_copy(update={"vapid_public_key": PUBLIC, "vapid_private_key": PRIVATE})


@pytest.fixture
def stored(conn: sqlite3.Connection) -> sqlite3.Connection:
    """The seed locations, with Crystal's forecast saved (a storm, powder tomorrow)."""
    service.import_yaml(conn, SEED, max_locations=25)
    with conn:
        conn.execute(
            "INSERT INTO runs (id, kind, started_at, status) VALUES (1, 'full', 'x', 'ok')"
        )
    repo.save_snapshot(conn, "crystal", 1, forecast("crystal", MON, [0, 20, 20]))
    return conn


def test_run_sends_each_device_its_briefing_once(on: Settings, stored: sqlite3.Connection) -> None:
    evening, morning = Device(stored, 1), Device(stored, 2, send_at="07:00")
    fake = FakeSender()
    assert briefing.run(stored, on, FLAGS, at(MON, 17, 0), fake) == 0  # not time yet
    assert briefing.run(stored, on, FLAGS, at(MON, 18, 5), fake) == 1
    assert briefing.run(stored, on, FLAGS, at(MON, 18, 10), fake) == 0  # once a day
    (sent,) = fake.sent
    assert sent[0] == evening.endpoint
    assert sent[1]["title"] == "Powder tomorrow at Crystal Mountain: 8 in"
    # The morning device looks at its own today, Tuesday: the same storm, its own news.
    tue = MON + timedelta(days=1)
    assert briefing.run(stored, on, FLAGS, at(tue, 7, 5), fake) == 1
    assert fake.sent[-1][0] == morning.endpoint
    assert fake.sent[-1][1]["title"] == "Powder today at Crystal Mountain: 8 in"
    # The next evening: told already.
    assert briefing.run(stored, on, FLAGS, at(tue, 18, 5), fake) == 0


def test_old_forecasts_are_left_out(on: Settings, stored: sqlite3.Connection) -> None:
    Device(stored)
    fake = FakeSender()
    assert briefing.run(stored, on, FLAGS, at(MON + timedelta(days=2), 18, 5), fake) == 0


def test_a_briefing_that_doesnt_arrive_is_told_the_next_day(
    on: Settings, stored: sqlite3.Connection
) -> None:
    d = Device(stored)
    assert briefing.run(stored, on, FLAGS, at(MON, 18, 5), FakeSender(500)) == 0
    assert d.sub.last_briefing_on == MON.isoformat()  # one try a day
    assert stored.execute("SELECT COUNT(*) FROM push_told").fetchone()[0] == 0
    tue = MON + timedelta(days=1)
    repo.save_snapshot(stored, "crystal", 1, forecast("crystal", tue, [20, 20]))
    fake = FakeSender()
    assert briefing.run(stored, on, FLAGS, at(tue, 18, 5), fake) == 1
    assert fake.sent[0][1]["title"] == "Powder tomorrow at Crystal Mountain: 8 in"


def test_a_preview_tells_nothing(on: Settings, stored: sqlite3.Connection) -> None:
    d = Device(stored)
    world = briefing.load_world(stored, FLAGS, at(MON, 15, 0))
    msg = briefing.preview(stored, world, d.sub)
    assert msg["title"] == "Preview: Powder tomorrow at Crystal Mountain: 8 in"
    assert msg["tag"] == "test"
    assert stored.execute("SELECT COUNT(*) FROM push_told").fetchone()[0] == 0
    fake = FakeSender()
    assert briefing.run(stored, on, FLAGS, at(MON, 18, 5), fake) == 1


def test_nothing_new_is_a_hello(conn: sqlite3.Connection) -> None:
    d = Device(conn, units="metric", send_at="06:30")
    msg = briefing.preview(conn, d.world(MON, []), d.sub)
    assert msg["title"] == "Snow Watch alerts are on"
    assert msg["body"] == "One message a day at 06:30, only when there's something new."
    assert briefing.clock("06:30", "imperial") == "6:30 am"
    assert briefing.clock("12:00", "imperial") == "12 pm"


def test_unsubscribing_forgets_what_was_told(on: Settings, stored: sqlite3.Connection) -> None:
    d = Device(stored)
    briefing.run(stored, on, FLAGS, at(MON, 18, 5), FakeSender())
    assert stored.execute("SELECT COUNT(*) FROM push_told").fetchone()[0] == 2  # powder, storm
    push.unsubscribe(stored, d.endpoint)
    assert stored.execute("SELECT COUNT(*) FROM push_told").fetchone()[0] == 0
