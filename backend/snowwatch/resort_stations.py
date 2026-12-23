"""Ski areas' and avalanche centers' own weather stations, for the map's stations layer.

The stations at Crystal's base, Green Valley, Campbell Basin and summit (and at Alpental,
Alta, Jackson Hole, Mammoth and some 200 other spots) belong to resorts and avalanche
centers. They share their readings with NOAA, whose public API (api.weather.gov, open
data, no key) serves them with every other station in the country. Each station there
names the network it came from, so the stations are found by network, not listed by hand:
a station one of them adds turns up by itself.

NOAA's copy has temperature, humidity and wind. It has no snow depth, and these stations'
precipitation doesn't come through, so they're kept apart from the snow stations
(`stations.py`), which correct forecasts and fill the Observed tab with their depths.

The worker reads the station lists once a week, state by state (`sites.json`), and every
station's readings every hour: the newest of each, and the last five days, one an hour
(`resort-days.json`, which the Observed tab reads around a location: `near`). The map's
file, `resort.json`, has the same with the last 48 hours. After the first time it asks
only for the last few hours and adds them to what it has. Readings can come in hours late
(NWAC's by about three) and the newest are often blank, so "now" is each value's newest
reading, if it's recent. A station or a state that fails keeps what it had.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel

from snowwatch.geo import haversine_km
from snowwatch.http import Fetcher, FetchError
from snowwatch.sources.base import Request, fetch
from snowwatch.sources.eccc import nice_name
from snowwatch.sources.nws import BASE
from snowwatch.stations import Box, _inside

log = logging.getLogger("snowwatch.resort_stations")

SOURCE = "nws-stations"
STATES = ("WA", "OR", "ID", "MT", "WY", "UT", "CO", "CA", "NV", "NM", "AZ")
# NOAA's tag for each network: whose stations they are, and the mountain to put before
# their names where the names leave it out ("Chair 1 Top").
NETWORKS: dict[str, tuple[str, str]] = {
    "MesoWest:NWAVAL": ("Northwest Avalanche Center", ""),
    "MesoWest:AVALANCHE": ("Avalanche center", ""),
    "MesoWest:BTAVAL": ("Bridger-Teton Avalanche Center", ""),
    "MesoWest:SHASAVAL": ("Mount Shasta Avalanche Center", ""),
    "MesoWest:GNP": ("Avalanche center", ""),
    "MesoWest:SNOWNET": ("SnowNet", ""),
    "MesoWest:DEERVLY": ("Deer Valley", "Deer Valley"),
    "MesoWest:PCMR": ("Park City Mountain", "Park City"),
    "MesoWest:SNOWBIRD": ("Snowbird", "Snowbird"),
    "MesoWest:TAOS": ("Taos Ski Valley", "Taos"),
    "MesoWest:MAMMOTH": ("Mammoth Mountain", "Mammoth"),
    "MesoWest:TAHOE": ("Palisades Tahoe", ""),
}
# In those networks, but not on a mountain: Salt Lake City's airport and weather office.
NOT_MOUNTAIN = {"SLCBY", "SLCCF", "SLCNW"}
STATION_PAGE = "https://www.weather.gov/wrh/timeseries?site={id}"

SITES_DAYS = 7  # how often a state's station list is read again
MAX_PAGES = 40  # of 500 stations; California has 17
HOURS = 120  # hourly readings kept, before the hour now: the Observed tab's five days
MAP_HOURS = 48  # of them, the map's
STUCK_H = 24  # nothing but zeros for this long: an anemometer iced up, not a calm
FULL_PAGE = 500  # readings in an answer at most: two days from a station reading every 5 min
READING_PAGES = 5
OVERLAP_H = 8  # asked for again each time: readings come in late
NOW_H = 4  # a value older than this isn't "now"
STALE_H = 24  # a station silent for longer is left off
# The Observed tab's: this close to a location first, then this far if there are few, and
# no more than its chart has colours for.
NEAR_KM = 5.0
FAR_KM = 10.0
NEAR_MAX = 4
GIVE_UP = 3  # failures in a row before the rest wait for the next hour
# NOAA's own verdict on a reading: X failed its checks, B a person called it bad.
BAD_QC = {"X", "B"}
# Outside these it's a fault, not weather (°C, %, km/h, km/h, degrees).
LIMITS: dict[str, tuple[float, float]] = {
    "temp_c": (-60, 50),
    "humidity": (0, 105),
    "wind_kmh": (0, 350),
    "gust_kmh": (0, 400),
    "wind_dir": (0, 360),
}
FIELDS = {
    "temp_c": "temperature",
    "humidity": "relativeHumidity",
    "wind_kmh": "windSpeed",
    "gust_kmh": "windGust",
    "wind_dir": "windDirection",
}


class Site(BaseModel):
    """A station as the weekly list has it."""

    id: str
    name: str
    network: str
    lat: float
    lon: float
    elev_m: float | None
    tz: str


class StateSites(BaseModel):
    read_at: datetime
    sites: list[Site]


class SitesFile(BaseModel):
    states: dict[str, StateSites] = {}


class ResortHours(BaseModel):
    """One of each an hour from the file's `hours_from` on; null where it sent nothing."""

    temp_c: list[float | None]
    humidity: list[float | None]
    wind_kmh: list[float | None]
    gust_kmh: list[float | None]  # the strongest of the hour before
    wind_dir: list[float | None]


class ResortStation(BaseModel):
    id: str
    name: str
    network: str  # whose station it is, in words
    lat: float
    lon: float
    elev_m: float | None
    tz: str
    obs_time: str  # UTC, ISO: its newest reading of anything
    # Now: each its newest reading, null when that's more than a few hours old.
    temp_c: float | None
    humidity: float | None
    wind_kmh: float | None
    gust_kmh: float | None
    wind_dir: float | None  # degrees, where it blows from
    hourly: ResortHours
    url: str


class ResortStationsOut(BaseModel):
    generated_at: str
    hours_from: str  # UTC, ISO: the first hour of every station's `hourly`
    stations: list[ResortStation]
    errors: list[str] = []


# --- the stations -----------------------------------------------------------------------

# "9,875ft", "7075'", "Base 6200"; not Park City's lift called 9990.
_HEIGHT = re.compile(r"(\s*-\s*|\s+)(\d{1,2},\d{3}\s*(ft\b)?|\d{4,5}')|(?<=Base)\s+\d{4}$")
_DASH = re.compile(r"\s+-\s*|\s*-\s+|(?<=HOLE)-|(?<=VALLEY)-|(?<=^OV)-|(?<=^AM)-")
_SHORT = {"DV": "", "PC": "", "OV": "Palisades", "AM": "Alpine Meadows"}


def station_name(name: str, mountain: str) -> str:
    """'DV - BALD EAGLE' → 'Deer Valley - Bald Eagle': the network's shorthand spelled
    out, capitals settled and the height, which has its own place, dropped."""
    parts = [p.strip() for p in _DASH.sub("\n", _HEIGHT.sub("", name)).split("\n") if p.strip()]
    if len(parts) > 1 and parts[0] in _SHORT:
        parts[0] = _SHORT[parts[0]]
    if mountain:
        parts.insert(0, mountain)
    text = " - ".join(p for p in parts if p)
    letters = [c for p in parts[1 if mountain else 0 :] for c in p if c.isalpha()]
    shouting = bool(letters) and all(c.isupper() for c in letters)
    return (nice_name(text) or text).replace(" Of ", " of ") if shouting else " ".join(text.split())


def parse_sites(page: Any) -> list[Site]:
    """The resorts' and avalanche centers' stations in one page of NOAA's list."""
    out = []
    for f in (page.get("features") or []) if isinstance(page, dict) else []:
        try:
            p = f["properties"]
            tag = next((t for t in p.get("dataProviders") or [] if t in NETWORKS), None)
            sid = str(p["stationIdentifier"])
            if tag is None or sid in NOT_MOUNTAIN or not re.fullmatch(r"[A-Za-z0-9]{2,12}", sid):
                continue
            lon, lat = (float(x) for x in f["geometry"]["coordinates"][:2])
            elev = (p.get("elevation") or {}).get("value")
            network, mountain = NETWORKS[tag]
            out.append(
                Site(
                    id=sid,
                    name=station_name(str(p.get("name") or sid), mountain),
                    network=network,
                    lat=round(lat, 5),
                    lon=round(lon, 5),
                    elev_m=None if elev is None else round(float(elev)),
                    tz=str(p.get("timeZone") or "America/Denver"),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _state_sites(fetcher: Fetcher, state: str) -> list[Site]:
    """Every page of a state's list. The next page's address comes with each one."""
    out: list[Site] = []
    req = Request("nws_sites", SOURCE, f"{BASE}/stations", {"state": state, "limit": "500"})
    for _ in range(MAX_PAGES):
        page = fetch(fetcher, req)
        if not isinstance(page, dict) or not isinstance(page.get("features"), list):
            raise ValueError(f"{state}: not a station list")
        out += parse_sites(page)
        nxt = (page.get("pagination") or {}).get("next")
        if not page["features"] or not nxt:
            return out
        if urlsplit(nxt).netloc != urlsplit(BASE).netloc:
            raise ValueError(f"{state}: the next page is on another host")
        req = Request("nws_sites", SOURCE, nxt)
    return out


def sites(path: Path, fetcher: Fetcher, now: datetime, errors: list[str]) -> list[Site]:
    """The stations, from the weekly list; a state whose turn has come is read again, and
    keeps what it had if that fails."""
    try:
        have = SitesFile.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        have = SitesFile()
    changed = False
    for state in STATES:
        got = have.states.get(state)
        if got and now - got.read_at < timedelta(days=SITES_DAYS):
            continue
        try:
            have.states[state] = StateSites(read_at=now, sites=_state_sites(fetcher, state))
            changed = True
        except (FetchError, ValueError, TypeError) as e:
            errors.append(f"station list {state}: {e}")
    if changed:
        _write(path, have.model_dump_json())
    out: list[Site] = []
    spots: set[tuple[float, float]] = set()
    for state in STATES:
        for s in have.states[state].sites if state in have.states else []:
            # The same instruments listed twice (Sun Valley's, by the hour and by the minute).
            if (s.lat, s.lon) not in spots:
                spots.add((s.lat, s.lon))
                out.append(s)
    return out


# --- their readings ---------------------------------------------------------------------

Reading = tuple[datetime, dict[str, float]]


def parse_readings(blob: Any) -> list[Reading]:
    """A station's readings, oldest first: each time with the values it has. NOAA gives
    °C, % and km/h whatever the station measures in; a value in anything else is dropped."""
    units = {"temperature": "degC", "relativeHumidity": "percent", "windDirection": "degree"}
    out = []
    feats = blob.get("features") if isinstance(blob, dict) else None
    if not isinstance(feats, list):
        raise ValueError("not a list of observations")
    for f in feats:
        try:
            p = f["properties"]
            t = datetime.fromisoformat(p["timestamp"]).astimezone(UTC)
        except (KeyError, TypeError, ValueError):
            continue
        got: dict[str, float] = {}
        for ours, theirs in FIELDS.items():
            q = p.get(theirs)
            v = q.get("value") if isinstance(q, dict) else None
            if not isinstance(v, int | float) or isinstance(v, bool):
                continue
            if q.get("qualityControl") in BAD_QC:
                continue
            if units.get(theirs, "km_h-1") not in str(q.get("unitCode")):
                continue
            lo, hi = LIMITS[ours]
            if lo <= v <= hi:
                got[ours] = min(float(v), 100.0) if ours == "humidity" else float(v)
        if got:
            out.append((t, got))
    out.sort(key=lambda r: r[0])
    return out


def by_hour(readings: Iterable[Reading]) -> dict[datetime, dict[str, float]]:
    """One of each value an hour: the reading nearest the hour, up to half an hour either
    side; the gust, the strongest of the hour before it."""
    out: dict[datetime, dict[str, float]] = {}
    gap: dict[tuple[datetime, str], timedelta] = {}
    for t, vals in readings:
        floor = t.replace(minute=0, second=0, microsecond=0)
        near = floor + timedelta(hours=1) if t - floor > timedelta(minutes=30) else floor
        after = floor if t == floor else floor + timedelta(hours=1)
        for k, v in vals.items():
            if k == "gust_kmh":
                row = out.setdefault(after, {})
                row[k] = max(v, row.get(k, 0.0))
                continue
            off = abs(t - near)
            if off < gap.get((near, k), timedelta.max):
                gap[(near, k)] = off
                out.setdefault(near, {})[k] = v
    return out


def _digits(k: str, v: float | None) -> float | None:
    return None if v is None else round(v, 1 if k == "temp_c" else 0)


def _hourly(
    hours: Mapping[datetime, Mapping[str, float]], start: datetime, n: int = HOURS
) -> ResortHours:
    times = [start + timedelta(hours=i) for i in range(n + 1)]
    return ResortHours(**{k: [_digits(k, hours.get(t, {}).get(k)) for t in times] for k in FIELDS})


def _old_hours(old: ResortStation, start: datetime) -> dict[datetime, dict[str, float]]:
    out: dict[datetime, dict[str, float]] = {}
    for k in FIELDS:
        for i, v in enumerate(getattr(old.hourly, k)):
            if v is not None:
                out.setdefault(start + timedelta(hours=i), {})[k] = v
    return out


def station(
    site: Site,
    readings: list[Reading],
    asked_from: datetime,
    old: Mapping[datetime, Mapping[str, float]],
    hours_from: datetime,
    now: datetime,
) -> ResortStation | None:
    """The station as the map shows it, or None when it has been silent for a day. `old`:
    the hours already kept; what was asked for again replaces them, except the first hour
    asked for, of which only the end was."""
    if not readings or now - readings[-1][0] > timedelta(hours=STALE_H):
        return None
    hours = {t: dict(v) for t, v in old.items()}
    for t, vals in by_hour(readings).items():
        if t > asked_from or t not in hours:
            hours.setdefault(t, {}).update(vals)
    latest: dict[str, float] = {}
    for t, vals in reversed(readings):
        if now - t > timedelta(hours=NOW_H):
            break
        for k, v in vals.items():
            latest.setdefault(k, v)

    return ResortStation(
        **site.model_dump(),
        obs_time=readings[-1][0].isoformat(timespec="minutes"),
        **{k: _digits(k, latest.get(k)) for k in FIELDS},
        hourly=_hourly(hours, hours_from),
        url=STATION_PAGE.format(id=site.id),
    )


def read(path: Path) -> ResortStationsOut | None:
    try:
        return ResortStationsOut.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        return None


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def _shifted(old: ResortStation, was: datetime, start: datetime, n: int = HOURS) -> ResortStation:
    """A station with its hours moved onto another file's."""
    return old.model_copy(update={"hourly": _hourly(_old_hours(old, was), start, n)})


def without_stuck_wind(s: ResortStation) -> ResortStation:
    """Rime stops an anemometer, which then reports exactly 0 for days while the next ridge
    blows 35 km/h. Wind (or gusts) at 0 in every reading for a day or more is taken out, now
    included. Only from what's shown: the file keeps the readings, to know how long it's been."""
    hourly: dict[str, list[float | None]] = {}
    now: dict[str, None] = {}
    for k in ("wind_kmh", "gust_kmh"):
        v = list(getattr(s.hourly, k))
        run: list[int] = []
        for i, x in [*enumerate(v), (len(v), 1.0)]:
            if x == 0:
                run.append(i)
            elif x is not None:
                if run and run[-1] - run[0] >= STUCK_H:
                    for j in run:
                        v[j] = None
                    if i == len(v) and not getattr(s, k):
                        now[k] = None
                run = []
        hourly[k] = v
    return s.model_copy(update={**now, "hourly": s.hourly.model_copy(update=hourly)})


def _read_station(fetcher: Fetcher, site: Site, since: datetime) -> list[Reading]:
    """A station's readings from `since` on. An answer has the newest 500 at most and the
    address of the ones before; if those fail, the newest are still worth having."""
    req = Request(
        "nws_readings",
        SOURCE,
        f"{BASE}/stations/{site.id}/observations",
        {"start": since.strftime("%Y-%m-%dT%H:%M:%SZ")},
    )
    out: list[Reading] = []
    for page in range(READING_PAGES):
        try:
            blob = fetch(fetcher, req)
            got = parse_readings(blob)
        except (FetchError, ValueError, TypeError):
            if page == 0:
                raise
            break
        out += got
        nxt = (blob.get("pagination") or {}).get("next")
        if len(blob["features"]) < FULL_PAGE or not got or got[0][0] <= since or not nxt:
            break
        if urlsplit(nxt).netloc != urlsplit(BASE).netloc:
            break
        req = Request("nws_readings", SOURCE, nxt)
    return sorted((r for r in out if r[0] >= since), key=lambda r: r[0])


def near(
    stations: Iterable[ResortStation], lat: float, lon: float
) -> list[tuple[ResortStation, float]]:
    """The stations on the mountain around a point, highest first, each with its distance
    in km. Where there are more than the chart can show, two at about the same height say
    much the same: of the two closest in height the farther goes, until few enough are
    left, so the ones kept cover the mountain from bottom to top."""
    found = [
        (s, d)
        for s in stations
        if s.elev_m is not None and (d := haversine_km(lat, lon, s.lat, s.lon)) <= FAR_KM
    ]
    found.sort(key=lambda x: x[1])
    close = [x for x in found if x[1] <= NEAR_KM]
    keep = close if len(close) >= NEAR_MAX else found[:NEAR_MAX]
    keep.sort(key=lambda x: -(x[0].elev_m or 0))
    while len(keep) > NEAR_MAX:
        i = min(
            range(len(keep) - 1),
            key=lambda i: (keep[i][0].elev_m or 0) - (keep[i + 1][0].elev_m or 0),
        )
        keep.pop(i if keep[i][1] > keep[i + 1][1] else i + 1)
    return [(without_stuck_wind(s), round(d, 1)) for s, d in keep]


def for_map(days: ResortStationsOut) -> ResortStationsOut:
    """The same stations with the map's hours only."""
    was = datetime.fromisoformat(days.hours_from)
    start = was + timedelta(hours=HOURS - MAP_HOURS)
    return days.model_copy(
        update={
            "hours_from": start.isoformat(timespec="minutes"),
            "stations": [
                _shifted(without_stuck_wind(s), was, start, MAP_HOURS) for s in days.stations
            ],
        }
    )


def refresh(
    path: Path,
    days_path: Path,
    sites_path: Path,
    fetcher: Fetcher,
    box: Box,
    now: datetime | None = None,
) -> ResortStationsOut:
    """Read every station and write the map's file (`path`) and the five days
    (`days_path`). A few minutes: a request a station, spaced out as NOAA asks."""
    now = now or datetime.now(UTC)
    hour = now.replace(minute=0, second=0, microsecond=0)
    start = hour - timedelta(hours=HOURS)
    errors: list[str] = []
    prev = read(days_path)
    was = datetime.fromisoformat(prev.hours_from) if prev else start
    before = {s.id: s for s in prev.stations} if prev else {}

    def since(old: ResortStation | None) -> datetime:
        """From when to ask: its last reading, less the time readings take to come in."""
        if old is None:
            return start
        last = datetime.fromisoformat(old.obs_time).replace(minute=0, second=0, microsecond=0)
        return max(start, last - timedelta(hours=OVERLAP_H))

    out: list[ResortStation] = []
    failed = in_a_row = 0
    for site in sites(sites_path, fetcher, now, errors):
        if not _inside(box, site.lat, site.lon):
            continue
        old = before.get(site.id)
        asked_from = since(old)
        if in_a_row < GIVE_UP:
            try:
                got = station(
                    site,
                    _read_station(fetcher, site, asked_from),
                    asked_from,
                    _old_hours(old, was) if old else {},
                    start,
                    now,
                )
                in_a_row = 0
                if got:
                    out.append(got)
                    continue
                # Nothing new: what it last sent stands until it's a day old.
            except (FetchError, ValueError, TypeError) as e:
                # A station NOAA doesn't know any more isn't a failure.
                if not (isinstance(e, FetchError) and e.status == 404):
                    failed += 1
                    in_a_row += 1
                log.info("resort stations: %s: %s", site.id, e)
        else:
            failed += 1
        if old and now - datetime.fromisoformat(old.obs_time) <= timedelta(hours=STALE_H):
            kept = _shifted(old, was, start)
            if now - datetime.fromisoformat(old.obs_time) > timedelta(hours=NOW_H):
                kept = kept.model_copy(update=dict.fromkeys(FIELDS))
            out.append(kept)
    if failed:
        errors.append(f"{failed} stations not read")
    result = ResortStationsOut(
        generated_at=now.isoformat(timespec="seconds"),
        hours_from=start.isoformat(timespec="minutes"),
        stations=out,
        errors=errors,
    )
    for p, d in ((days_path, result), (path, for_map(result))):
        _write(p, json.dumps(d.model_dump(), separators=(",", ":")))
    return result
