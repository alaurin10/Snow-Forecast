"""Avalanche forecasts: fetch, normalise, store, and decide what may be shown.

The forecasts come from avalanche.org (US centers) and Avalanche Canada. Their
terms ask that danger ratings are shown as published and expired on time, so
they are stored apart from the forecast snapshots and checked against the clock
on every request (`view`): an expired forecast shows as Expired, never as
current. The text is the center's own, with HTML tags removed.
"""

from __future__ import annotations

import html
import json
import logging
import re
import sqlite3
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, field_validator

from snowwatch.geo import contains
from snowwatch.http import Fetcher, FetchError
from snowwatch.models import Location
from snowwatch.sources import avalanche_ca, avalanche_us
from snowwatch.sources.base import Request, fetch
from snowwatch.store.db import utcnow_iso
from snowwatch.urls import clean_url

log = logging.getLogger("snowwatch.avalanche")

WORDS = {1: "Low", 2: "Moderate", 3: "Considerable", 4: "High", 5: "Extreme"}
CA_LEVELS = {"low": 1, "moderate": 2, "considerable": 3, "high": 4, "extreme": 5}
Status = Literal["current", "expired", "no_rating", "none"]


class AvyDay(BaseModel):
    date: str
    alpine: int | None  # 1–5, None = no rating
    treeline: int | None
    below: int | None


class AvyProblem(BaseModel):
    name: str
    likelihood: str | None = None
    size: str | None = None  # e.g. "1–1.5"
    aspects: list[str] = []  # N, NE, …
    elevations: list[str] = []  # alpine, treeline, below


class AvalancheDoc(BaseModel):
    """One location's forecast, normalised from either provider."""

    provider: str  # nac or avcan
    center: str | None
    center_id: str | None
    zone: str | None
    link: str | None
    issued_at: str | None  # UTC ISO
    expires_at: str | None
    days: list[AvyDay] = []
    problems: list[AvyProblem] = []
    summary: str | None = None  # the center's bottom line, as published (tags removed)
    off_season: bool = False

    @field_validator("link")
    @classmethod
    def _safe_link(cls, v: str | None) -> str | None:
        return clean_url(v)


class AvalancheView(BaseModel):
    """What the app may show right now."""

    location_id: str
    status: Status
    doc: AvalancheDoc | None
    today_max: int | None  # the highest rating for today, when current
    # Past its expiry, held over until the next bulletin replaces it (`HOLD`): the
    # rating is the expired bulletin's, as published, and says so wherever it's shown.
    held: bool = False


# --- parsing -----------------------------------------------------------------

_TAG = re.compile(r"<[^>]+>")
_BREAK = re.compile(r"</p>|<br\s*/?>", re.IGNORECASE)


def plain_text(raw: str | None) -> str | None:
    """HTML to plain text, keeping paragraph breaks. The wording is left alone."""
    if not raw:
        return None
    text = _BREAK.sub("\n", raw)
    text = html.unescape(_TAG.sub("", text))
    lines = [" ".join(line.split()) for line in text.splitlines()]
    out = "\n".join(line for line in lines if line)
    return out or None


def _level(v: Any) -> int | None:
    if isinstance(v, bool):
        return None
    if isinstance(v, int | float):
        return int(v) if 1 <= v <= 5 else None
    if isinstance(v, str):
        if v.strip().isdigit():
            return _level(int(v))
        return CA_LEVELS.get(v.strip().lower())
    return None


def _utc(text: Any) -> str | None:
    if not isinstance(text, str) or not text:
        return None
    try:
        t = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if t.tzinfo is None:
        t = t.replace(tzinfo=UTC)
    return t.astimezone(UTC).isoformat(timespec="minutes")


def _forecast_day(issued_utc: str | None, tz: ZoneInfo) -> date | None:
    """The day a forecast is for: afternoon and evening issues are for the next day."""
    if not issued_utc:
        return None
    local = datetime.fromisoformat(issued_utc).astimezone(tz)
    return local.date() + timedelta(days=1) if local.hour >= 12 else local.date()


_ASPECTS = {
    "north": "N",
    "northeast": "NE",
    "east": "E",
    "southeast": "SE",
    "south": "S",
    "southwest": "SW",
    "west": "W",
    "northwest": "NW",
}
_US_ELEV = {"upper": "alpine", "middle": "treeline", "lower": "below"}


def parse_us(
    product: Mapping[str, Any] | None,
    layer: Mapping[str, Any] | None,
    zone_id: str,
    tz: ZoneInfo,
) -> AvalancheDoc:
    """avalanche.org: the zone's forecast product, with the map layer as a fallback."""
    product = product or {}
    props = (layer or {}).get("properties") or {}
    center = product.get("avalanche_center") or {}
    zone_name = props.get("name")
    link = props.get("link")
    for z in product.get("forecast_zone") or []:
        if str(z.get("id")) == str(zone_id):
            zone_name = z.get("name") or zone_name
            link = z.get("url") or link
    issued = _utc(product.get("published_time"))
    expires = _utc(product.get("expires_time"))
    days: list[AvyDay] = []
    first = _forecast_day(issued, tz)
    for d in product.get("danger") or []:
        offset = {"current": 0, "tomorrow": 1}.get(str(d.get("valid_day")))
        if offset is None or first is None:
            continue
        days.append(
            AvyDay(
                date=(first + timedelta(days=offset)).isoformat(),
                alpine=_level(d.get("upper")),
                treeline=_level(d.get("middle")),
                below=_level(d.get("lower")),
            )
        )
    start = _utc(props.get("start_date"))
    if not days and _level(props.get("danger_level")) is not None:
        # No product detail: the map layer's single rating for the whole zone.
        lvl = _level(props.get("danger_level"))
        expires = expires or _utc(props.get("end_date"))
        day = _forecast_day(start, tz)
        if day is not None:
            days.append(AvyDay(date=day.isoformat(), alpine=lvl, treeline=lvl, below=lvl))
    # Without a product, when the layer's entry was issued (so an unrated zone's bulletin
    # can be told from the rated one before it: `replaces`).
    issued = issued or start
    problems = []
    for p in sorted(
        product.get("forecast_avalanche_problems") or [], key=lambda x: x.get("rank") or 0
    ):
        aspects: list[str] = []
        elevations: list[str] = []
        for spot in p.get("location") or []:
            words = str(spot).lower().split()
            if len(words) == 2:
                a, e = _ASPECTS.get(words[0]), _US_ELEV.get(words[1])
                if a and a not in aspects:
                    aspects.append(a)
                if e and e not in elevations:
                    elevations.append(e)
        size = p.get("size") or []
        problems.append(
            AvyProblem(
                name=str(p.get("name") or "Avalanche problem"),
                likelihood=p.get("likelihood"),
                size="–".join(str(x) for x in size) if size else None,
                aspects=aspects,
                elevations=[e for e in ("alpine", "treeline", "below") if e in elevations],
            )
        )
    return AvalancheDoc(
        provider="nac",
        center=center.get("name") or props.get("center"),
        center_id=center.get("id") or props.get("center_id"),
        zone=zone_name,
        link=link or center.get("url"),
        issued_at=issued,
        expires_at=expires,
        days=days,
        problems=problems,
        summary=plain_text(product.get("bottom_line")),
        off_season=bool(props.get("off_season")) or product.get("product_type") == "summary",
    )


def find_ca_area(areas: Mapping[str, Any], lat: float, lon: float) -> str | None:
    for f in areas.get("features") or []:
        geom = f.get("geometry")
        if geom and contains(geom, lat, lon):
            return str(f.get("id"))
    return None


_LIKELY = ("unlikely", "possible", "likely", "very likely", "almost certain")


def _ca_likelihood(display: Any) -> str | None:
    """Avalanche Canada's likelihood in words: "veryLikely_likely" is "likely–very likely".
    Anything that isn't one of its codes stays as published."""
    if not isinstance(display, str) or not display.strip():
        return None
    words = [
        re.sub(r"(?<=[a-z])(?=[A-Z])", " ", w).lower().strip()
        for w in re.split(r"_|\s+-\s+|–", display)
    ]
    if len(words) > 2 or any(w not in _LIKELY for w in words):
        return display
    return "–".join(sorted(words, key=_LIKELY.index))


def parse_ca(product: Mapping[str, Any]) -> AvalancheDoc:
    report = product.get("report") or {}
    days = []
    for d in report.get("dangerRatings") or []:
        when = _utc((d.get("date") or {}).get("value"))
        if not when:
            continue
        tz = safe_zone(report.get("timezone"), "America/Vancouver")
        ratings = d.get("ratings") or {}

        def lvl(key: str, ratings: Mapping[str, Any] = ratings) -> int | None:
            return _level((((ratings.get(key) or {}).get("rating")) or {}).get("value"))

        days.append(
            AvyDay(
                date=datetime.fromisoformat(when).astimezone(tz).date().isoformat(),
                alpine=lvl("alp"),
                treeline=lvl("tln"),
                below=lvl("btl"),
            )
        )
    problems = []
    for p in report.get("problems") or []:
        data = p.get("data") or {}
        size = data.get("expectedSize") or {}
        problems.append(
            AvyProblem(
                name=str((p.get("type") or {}).get("display") or "Avalanche problem"),
                likelihood=_ca_likelihood((data.get("likelihood") or {}).get("display")),
                size=f"{size.get('min')}–{size.get('max')}" if size.get("min") else None,
                aspects=[str(a.get("value")).upper() for a in data.get("aspects") or []],
                elevations=[
                    {"alp": "alpine", "tln": "treeline", "btl": "below"}.get(e.get("value"), "")
                    for e in data.get("elevations") or []
                    if e.get("value") in ("alp", "tln", "btl")
                ],
            )
        )
    title = report.get("title")
    return AvalancheDoc(
        provider="avcan",
        center=report.get("forecaster") or "Avalanche Canada",
        center_id="avcan",
        # Early and late season, one forecast covers many regions and the title
        # lists them all; show the forecaster's name instead of that list.
        zone=title if isinstance(title, str) and len(title) <= 40 else None,
        link=product.get("url"),
        issued_at=_utc(report.get("dateIssued")),
        expires_at=_utc(report.get("validUntil")),
        days=days[:2],
        problems=problems,
        summary=plain_text(report.get("highlights")),
    )


def carry_today(
    new: AvalancheDoc, old: AvalancheDoc | None, now: datetime, tz: ZoneInfo
) -> AvalancheDoc:
    """Keep today's rating from the earlier bulletin until midnight.

    Centers publish tomorrow's bulletin in the evening, and it rates tomorrow onwards
    only. The rating published for today still stands for the rest of today, so it's
    carried over (as published) when the new bulletin has none for today; `view` drops
    it at midnight like any past day.
    """
    today = now.astimezone(tz).date().isoformat()
    if old is None or old.off_season or new.off_season:
        return new
    if any(d.date == today and _rated(d) for d in new.days):
        return new
    kept = next((d for d in old.days if d.date == today and _rated(d)), None)
    if kept is None:
        return new
    days = [kept, *(d for d in new.days if d.date != today)]
    return new.model_copy(update={"days": sorted(days, key=lambda d: d.date)})


def _rated(d: AvyDay) -> bool:
    return any(lvl is not None for lvl in (d.alpine, d.treeline, d.below))


def needs_today(doc: AvalancheDoc, now: datetime, tz: ZoneInfo) -> bool:
    """An in-force bulletin that rates days after today but not today: the evening
    bulletin, issued before the day it replaces is over."""
    if doc.off_season or (doc.expires_at and now >= datetime.fromisoformat(doc.expires_at)):
        return False
    today = now.astimezone(tz).date().isoformat()
    rated = [d.date for d in doc.days if _rated(d)]
    return today not in rated and any(day > today for day in rated)


def _before(doc: AvalancheDoc, now: datetime) -> datetime:
    """Just before the bulletin was issued: when the one it replaced was in force."""
    issued = datetime.fromisoformat(doc.issued_at) if doc.issued_at else now
    return min(issued, now) - timedelta(minutes=1)


def earlier_us(
    fetcher: Fetcher,
    memo: Memo | None,
    center: str,
    zone: str,
    doc: AvalancheDoc,
    now: datetime,
    tz: ZoneInfo,
) -> AvalancheDoc | None:
    """The zone's bulletin before `doc`, from avalanche.org's archive."""
    before = _before(doc, now)
    day = before.astimezone(tz).date()
    listed = fetch_once(
        fetcher,
        avalanche_us.products_request(
            center, (day - timedelta(days=1)).isoformat(), (day + timedelta(days=1)).isoformat()
        ),
        memo,
    )
    found: tuple[datetime, str] | None = None
    for p in listed if isinstance(listed, list) else []:
        if not isinstance(p, dict) or p.get("product_type") != "forecast":
            continue
        if zone not in {str(z.get("id")) for z in p.get("forecast_zone") or []}:
            continue
        published = _utc(p.get("published_time"))
        if not published or p.get("id") is None:
            continue
        t = datetime.fromisoformat(published)
        if t <= before and (found is None or t > found[0]):
            found = (t, str(p["id"]))
    if found is None:
        return None
    product = fetch_once(fetcher, avalanche_us.product_by_id_request(found[1]), memo)
    return parse_us(product, None, zone, tz) if isinstance(product, dict) else None


def earlier_ca(
    fetcher: Fetcher,
    memo: Memo | None,
    area: str,
    point: tuple[float, float] | None,
    doc: AvalancheDoc,
    now: datetime,
) -> AvalancheDoc | None:
    """The area's bulletin before `doc`, from Avalanche Canada's archive. Area ids can
    change from one day to the next; then the earlier area is the one holding `point`."""
    at = _before(doc, now).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    prods = fetch_once(fetcher, avalanche_ca.products_request(at), memo)
    by_area = {str((p.get("area") or {}).get("id")): p for p in prods or [] if isinstance(p, dict)}
    if area not in by_area and point is not None:
        areas = fetch_once(fetcher, avalanche_ca.areas_request(at), memo)
        area = find_ca_area(areas, *point) or area
    product = by_area.get(area)
    return parse_ca(product) if product else None


def replaces(new: AvalancheDoc, old: AvalancheDoc | None) -> bool:
    """Whether `new` is a bulletin of its own rather than the provider having dropped the
    zone's rating: avalanche.org's map layer shows a zone as unrated once its bulletin
    expires, before the next one is out. A rated, newer or off-season bulletin replaces."""
    if old is None or new.off_season or old.off_season or any(_rated(d) for d in new.days):
        return True
    if not any(_rated(d) for d in old.days):
        return True
    if new.issued_at and old.issued_at:
        # The layer's start time can differ from the product's publish time by minutes.
        later = datetime.fromisoformat(old.issued_at) + timedelta(hours=1)
        return datetime.fromisoformat(new.issued_at) > later
    return bool(new.issued_at and not old.issued_at)


def keep_today(
    doc: AvalancheDoc,
    prev: AvalancheDoc | None,
    now: datetime,
    tz: ZoneInfo,
    earlier: Callable[[], AvalancheDoc | None],
) -> AvalancheDoc:
    """`doc` with today's rating as published, once a bulletin for tomorrow replaced it:
    from the last stored bulletin, else from the provider's archive (`earlier`)."""
    kept = carry_today(doc, prev, now, tz)
    if kept is not doc or not needs_today(doc, now, tz):
        return kept
    try:
        return carry_today(doc, earlier(), now, tz)
    except Exception as e:  # the archive is a nicety: the new bulletin stands without it
        log.warning("avalanche archive for %s %s: %s", doc.center_id, doc.zone, e)
        return doc


# --- what may be shown ---------------------------------------------------------

# How long past its expiry a bulletin's rating stays on show while the next one is
# awaited. Centers publish around the time the last one expires, and the worker
# fetches every so often, so there is usually a gap of minutes to hours; a center
# that stops publishing goes grey after this.
HOLD = timedelta(hours=24)


def _held(location_id: str, doc: AvalancheDoc, now: datetime, tz: ZoneInfo) -> AvalancheView | None:
    """An expired bulletin's rating, held until the next one comes in (`HOLD`).

    Today's rating as published, or, once the bulletin's last rated day is past, that
    day's rating carried into today. None when there is nothing to hold.
    """
    if doc.off_season or not doc.expires_at:
        return None
    if now >= datetime.fromisoformat(doc.expires_at) + HOLD:
        return None
    today = now.astimezone(tz).date().isoformat()
    rated = [d for d in doc.days if _rated(d)]
    if not rated:
        return None
    days = [d for d in rated if d.date >= today]
    if not any(d.date == today for d in days):
        past = [d for d in rated if d.date < today]
        if not past:
            return None
        days = [past[-1].model_copy(update={"date": today}), *days]
    levels = [lvl for lvl in (days[0].alpine, days[0].treeline, days[0].below) if lvl is not None]
    return AvalancheView(
        location_id=location_id,
        status="current",
        doc=doc.model_copy(update={"days": days}),
        today_max=max(levels),
        held=True,
    )


def view(location_id: str, doc: AvalancheDoc | None, now: datetime, tz: ZoneInfo) -> AvalancheView:
    """Apply expiry against the clock. Past days are never shown as current; an expired
    bulletin's rating is held, marked `held`, until the next one replaces it (`HOLD`)."""
    if doc is None:
        return AvalancheView(location_id=location_id, status="none", doc=None, today_max=None)
    if doc.expires_at and now >= datetime.fromisoformat(doc.expires_at):
        held = _held(location_id, doc, now, tz)
        if held is not None:
            return held
        hidden = doc.model_copy(update={"days": [], "problems": []})
        return AvalancheView(location_id=location_id, status="expired", doc=hidden, today_max=None)
    today = now.astimezone(tz).date().isoformat()
    days = [d for d in doc.days if d.date >= today]
    shown = doc.model_copy(update={"days": days})
    rated = [lvl for d in days for lvl in (d.alpine, d.treeline, d.below) if lvl is not None]
    if not rated:
        return AvalancheView(location_id=location_id, status="no_rating", doc=shown, today_max=None)
    today_levels = [
        lvl
        for d in days
        if d.date == today
        for lvl in (d.alpine, d.treeline, d.below)
        if lvl is not None
    ]
    return AvalancheView(
        location_id=location_id,
        status="current",
        doc=shown,
        today_max=max(today_levels) if today_levels else None,
    )


# --- fetch and store -----------------------------------------------------------


@dataclass
class RefreshResult:
    saved: int = 0
    errors: list[str] = field(default_factory=list)


Memo = dict[str, Any]


def fetch_once(fetcher: Fetcher, req: Request, memo: Memo | None) -> Any:
    """Fetch, or reuse what this refresh already fetched (the zones map shares answers)."""
    if memo is None:
        return fetch(fetcher, req)
    key = req.url + "?" + "&".join(f"{k}={v}" for k, v in sorted(req.params.items()))
    if key not in memo:
        try:
            memo[key] = fetch(fetcher, req)
        except FetchError as e:
            memo[key] = e
    got = memo[key]
    if isinstance(got, FetchError):
        raise got
    return got


def refresh(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    locations: Iterable[Location],
    memo: Memo | None = None,
) -> RefreshResult:
    """Fetch the current forecast for every active location's zone and store it.

    Each US zone is fetched once however many locations share it; Canada's
    products and areas are fetched once. A failed fetch keeps the stored forecast.
    `memo` keeps the answers for the zones map, which needs many of the same.
    """
    out = RefreshResult()
    now = datetime.now(UTC)
    stored = latest(conn)
    locs = [loc for loc in locations if loc.active and loc.avy is not None]
    us = [
        loc
        for loc in locs
        if loc.avy and loc.avy.provider == "nac" and loc.avy.center_id and loc.avy.zone_id
    ]
    ca = [loc for loc in locs if loc.avy and loc.avy.provider == "avcan"]
    layer: dict[str, Any] = {}
    if us:
        try:
            data = fetch_once(fetcher, avalanche_us.map_layer_request(), memo)
            layer = {str(f.get("id")): f for f in data.get("features") or []}
        except Exception as e:  # a missing or reshaped layer: products still work
            out.errors.append(f"avalanche.org map layer: {e}")
    products: dict[tuple[str, str], Any] = {}
    for loc in us:
        center, zone = loc.avy.center_id or "", loc.avy.zone_id or ""  # type: ignore[union-attr]
        key = (center, zone)
        if key not in products:
            try:
                products[key] = fetch_once(fetcher, avalanche_us.product_request(*key), memo)
            except FetchError as e:
                out.errors.append(f"avalanche.org {center} {zone}: {e}")
                products[key] = None
        # Without the product, the map layer alone is a thin forecast: use it only
        # when nothing is stored yet, so a failed fetch keeps the full one.
        if products[key] is None and (zone not in layer or has_forecast(conn, loc.id)):
            continue
        try:
            tz = safe_zone(loc.tz)
            doc = parse_us(products[key], layer.get(zone), zone, tz)
            doc = keep_today(
                doc,
                stored.get(loc.id),
                now,
                tz,
                partial(earlier_us, fetcher, memo, center, zone, doc, now, tz),
            )
            save(conn, loc.id, doc)
            out.saved += 1
        except Exception as e:  # one odd product must not stop the others
            log.exception("avalanche forecast for %s failed", loc.id)
            out.errors.append(f"avalanche.org {center} {zone}: {type(e).__name__}: {e}")
    if ca:
        try:
            areas = fetch_once(fetcher, avalanche_ca.areas_request(), memo)
            prods = fetch_once(fetcher, avalanche_ca.products_request(), memo)
            by_area = {str((p.get("area") or {}).get("id")): p for p in prods or []}
        except Exception as e:
            out.errors.append(f"Avalanche Canada: {e}")
        else:
            for loc in ca:
                try:
                    mid = loc.band("mid")
                    area = find_ca_area(areas, mid.lat, mid.lon)
                    if area is None or area not in by_area:
                        continue
                    doc = parse_ca(by_area[area])
                    tz = safe_zone(loc.tz)
                    doc = keep_today(
                        doc,
                        stored.get(loc.id),
                        now,
                        tz,
                        partial(earlier_ca, fetcher, memo, area, (mid.lat, mid.lon), doc, now),
                    )
                    save(conn, loc.id, doc)
                    out.saved += 1
                except Exception as e:
                    log.exception("avalanche forecast for %s failed", loc.id)
                    out.errors.append(f"Avalanche Canada {loc.id}: {type(e).__name__}: {e}")
    for err in out.errors:
        log.warning(err)
    return out


def safe_zone(name: str | None, default: str = "UTC") -> ZoneInfo:
    """A timezone from upstream data or settings; an unknown name falls back."""
    try:
        return ZoneInfo(name or default)
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo(default)


def has_forecast(conn: sqlite3.Connection, location_id: str) -> bool:
    row = conn.execute("SELECT 1 FROM avalanche WHERE location_id = ? LIMIT 1", (location_id,))
    return row.fetchone() is not None


def save(conn: sqlite3.Connection, location_id: str, doc: AvalancheDoc) -> None:
    with conn:
        conn.execute(
            "INSERT OR REPLACE INTO avalanche (location_id, fetched_at, issued_at, expires_at, "
            "center, zone, ratings_json, problems_json, url, doc_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                location_id,
                utcnow_iso(),
                doc.issued_at,
                doc.expires_at,
                doc.center,
                doc.zone,
                json.dumps([d.model_dump() for d in doc.days]),
                json.dumps([p.model_dump() for p in doc.problems]),
                doc.link,
                doc.model_dump_json(),
            ),
        )


def latest(conn: sqlite3.Connection) -> dict[str, AvalancheDoc]:
    """The newest stored forecast per location."""
    rows = conn.execute(
        "SELECT a.location_id, a.doc_json FROM avalanche a "
        "JOIN (SELECT location_id, MAX(fetched_at) AS f FROM avalanche GROUP BY location_id) m "
        "ON a.location_id = m.location_id AND a.fetched_at = m.f "
        "WHERE a.doc_json IS NOT NULL"
    ).fetchall()
    return {r[0]: AvalancheDoc.model_validate_json(r[1]) for r in rows}


def prune(conn: sqlite3.Connection, keep_days: int = 30) -> int:
    cutoff = (datetime.now(UTC) - timedelta(days=keep_days)).isoformat(timespec="seconds")
    with conn:
        return conn.execute("DELETE FROM avalanche WHERE fetched_at < ?", (cutoff,)).rowcount


def views(
    conn: sqlite3.Connection, tz_of: Mapping[str, str], now: datetime | None = None
) -> dict[str, AvalancheView]:
    now = now or datetime.now(UTC)
    docs = latest(conn)
    return {
        loc_id: view(loc_id, docs.get(loc_id), now, ZoneInfo(tz or "UTC"))
        for loc_id, tz in tz_of.items()
    }
