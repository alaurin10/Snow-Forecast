"""What a station measures and how it's kept: one of each value an hour for five days, and
what it reads now. The same for every source, so the map and the Observed tab needn't
know where a station came from."""

from __future__ import annotations

import json
from collections.abc import Iterable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ValidationError

from snowwatch.geo import haversine_km

Box = tuple[float, float, float, float]  # south, west, north, east

HOURS = 120  # hourly readings kept, before the hour now: the Observed tab's five days
STUCK_H = 24  # nothing but zeros for this long: an anemometer iced up, not a calm
STALE_H = 24  # a station silent for longer is left off
NOW_H = 4  # a value older than this isn't "now"…
SNOW_NOW_H = 24  # …but the snow on the ground changes slowly

# Every value a station can have. Outside these it's a fault, not weather (°C, %, km/h,
# km/h, degrees, cm, mm of water, mm in the hour before).
LIMITS: dict[str, tuple[float, float]] = {
    "temp_c": (-60, 50),
    "humidity": (0, 105),
    "wind_kmh": (0, 350),
    "gust_kmh": (0, 400),
    "wind_dir": (0, 360),
    "depth_cm": (0, 1200),
    "swe_mm": (0, 6000),
    "precip_mm": (0, 80),
}
FIELDS = tuple(LIMITS)
SNOW = ("depth_cm", "swe_mm")
_DIGITS = {"temp_c": 1, "depth_cm": 1, "precip_mm": 1}

# Whose it is, in the order the map's labels and the Observed tab prefer them: a ski
# area's or avalanche center's, a snow station, any other weather station, a highway's
# or a utility's, someone's own at home.
Kind = Literal["mountain", "snow", "weather", "road", "home"]
RANK: dict[str, int] = {"mountain": 0, "snow": 1, "weather": 2, "road": 3, "home": 4}

# The Observed tab's: this close to a location first, then this far, then this far where
# there's next to nothing; and no more than its chart has colours for.
NEAR_KM = 5.0
FAR_KM = 10.0
WIDE_KM = 25.0
NEAR_MAX = 4
APART_M = 60.0  # another at the same height says much the same

Reading = tuple[datetime, dict[str, float]]


class Site(BaseModel):
    """A station: what it is and where."""

    id: str
    name: str
    network: str  # whose station it is, in words
    kind: Kind
    lat: float
    lon: float
    elev_m: float | None
    tz: str
    url: str | None = None


class StationSeries(BaseModel):
    """One of each an hour from the file's `hours_from` on, null where it sent nothing; the
    whole list null for what it doesn't measure."""

    temp_c: list[float | None] | None = None
    humidity: list[float | None] | None = None
    wind_kmh: list[float | None] | None = None
    gust_kmh: list[float | None] | None = None  # the strongest of the hour before
    wind_dir: list[float | None] | None = None
    depth_cm: list[float | None] | None = None
    swe_mm: list[float | None] | None = None
    precip_mm: list[float | None] | None = None  # water in the hour before


class StationNow(BaseModel):
    """A station as the map draws it: each value its newest reading, null when that's too
    old to be now (or it doesn't measure it)."""

    id: str
    name: str
    network: str
    kind: Kind
    lat: float
    lon: float
    elev_m: float | None = None
    obs_time: str  # UTC, ISO: its newest reading of anything
    temp_c: float | None = None
    humidity: float | None = None
    wind_kmh: float | None = None
    gust_kmh: float | None = None
    wind_dir: float | None = None  # degrees, where it blows from
    depth_cm: float | None = None
    swe_mm: float | None = None
    new24_cm: float | None = None  # depth now less 24 hours ago (settling: negative)
    precip24_mm: float | None = None  # water over the last 24 hours


class WeatherStation(StationNow):
    """A station with its last five days."""

    tz: str
    url: str | None = None
    hourly: StationSeries


class StationsNowOut(BaseModel):
    generated_at: str
    stations: list[StationNow]
    errors: list[str] = []


class StationDaysOut(BaseModel):
    """One station's last five days."""

    hours_from: str  # UTC, ISO: the first hour of `hourly`
    station: WeatherStation


class Days(BaseModel):
    """A source's file, as the worker keeps it."""

    generated_at: str
    hours_from: str
    stations: dict[str, WeatherStation] = {}
    errors: list[str] = []

    @property
    def start(self) -> datetime:
        return datetime.fromisoformat(self.hours_from)


Hours = dict[datetime, dict[str, float]]


def inside(box: Box, lat: float, lon: float) -> bool:
    s, w, n, e = box
    return s <= lat <= n and w <= lon <= e


# --- readings to hours -------------------------------------------------------------------


def valid(k: str, v: object) -> float | None:
    """A number within its limits, or None."""
    if not isinstance(v, int | float) or isinstance(v, bool):
        return None
    lo, hi = LIMITS[k]
    if not lo <= v <= hi:
        return None
    return min(float(v), 100.0) if k == "humidity" else float(v)


def by_hour(readings: Iterable[Reading]) -> Hours:
    """One of each value an hour: the reading nearest the hour, up to half an hour either
    side; the gust, the strongest of the hour before it."""
    out: Hours = {}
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
    return None if v is None else round(v, _DIGITS.get(k, 0))


def hourly(hours: Mapping[datetime, Mapping[str, float]], start: datetime) -> StationSeries:
    times = [start + timedelta(hours=i) for i in range(HOURS + 1)]
    got = {k: [_digits(k, hours.get(t, {}).get(k)) for t in times] for k in FIELDS}
    return StationSeries(**{k: v for k, v in got.items() if any(x is not None for x in v)})


def hours_of(s: WeatherStation, start: datetime) -> Hours:
    out: Hours = {}
    for k in FIELDS:
        for i, v in enumerate(getattr(s.hourly, k) or []):
            if v is not None:
                out.setdefault(start + timedelta(hours=i), {})[k] = v
    return out


def shifted(s: WeatherStation, was: datetime, start: datetime) -> WeatherStation:
    """A station with its hours moved onto another file's."""
    return s if was == start else s.model_copy(update={"hourly": hourly(hours_of(s, was), start)})


def _change24(depth: list[float | None] | None) -> float | None:
    """The newest depth less the one 24 hours before it (within 3 hours of then)."""
    d = depth or []
    last = next((i for i in range(len(d) - 1, -1, -1) if d[i] is not None), -1)
    then = next((i for i in range(last - 24, last - 28, -1) if i >= 0 and d[i] is not None), None)
    if then is None:
        return None
    return round(d[last] - d[then], 1)  # type: ignore[operator]


def _sum24(water: list[float | None] | None) -> float | None:
    """The last day's water, if most of its hours came in."""
    w = water or []
    last = next((i for i in range(len(w) - 1, -1, -1) if w[i] is not None), -1)
    got = [v for v in w[max(0, last - 23) : last + 1] if v is not None]
    return round(sum(got), 1) if len(got) >= 20 else None


def station(
    site: Site,
    readings: list[Reading],
    asked_from: datetime,
    old: Mapping[datetime, Mapping[str, float]],
    hours_from: datetime,
    now: datetime,
) -> WeatherStation | None:
    """The station with its readings, or None when it has been silent for a day. `old`:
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
        age = now - t
        if age > timedelta(hours=SNOW_NOW_H):
            break
        for k, v in vals.items():
            if k != "precip_mm" and age <= timedelta(hours=SNOW_NOW_H if k in SNOW else NOW_H):
                latest.setdefault(k, v)
    return WeatherStation(
        **site.model_dump(),
        obs_time=readings[-1][0].isoformat(timespec="minutes"),
        **{k: _digits(k, v) for k, v in latest.items()},
        hourly=hourly(hours, hours_from),
    )


def kept(s: WeatherStation, was: datetime, start: datetime, now: datetime) -> WeatherStation | None:
    """What a station that sent nothing new still says, until it's a day old."""
    age = now - datetime.fromisoformat(s.obs_time)
    if age > timedelta(hours=STALE_H):
        return None
    s = shifted(s, was, start)
    if age > timedelta(hours=NOW_H):
        s = s.model_copy(update={k: None for k in FIELDS if k not in SNOW and k != "precip_mm"})
    return s


def merge(
    prev: Days | None,
    got: Iterable[tuple[Site, list[Reading]]],
    asked_from: datetime,
    now: datetime,
) -> list[WeatherStation]:
    """A source read all at once: its stations with what they sent joined to the hours
    kept. One that sent nothing stands until it's a day old."""
    start = first_hour(now)
    out: list[WeatherStation] = []
    before = prev.stations if prev else {}
    was = prev.start if prev else start
    for site, readings in got:
        old = before.get(site.id)
        hours = hours_of(old, was) if old else {}
        s = station(site, readings, asked_from, hours, start, now)
        if s or (old and (s := kept(old, was, start, now))):
            out.append(s)
    return out


def first_hour(now: datetime) -> datetime:
    return now.replace(minute=0, second=0, microsecond=0) - timedelta(hours=HOURS)


# --- what's shown ------------------------------------------------------------------------


def without_stuck_wind(s: WeatherStation) -> WeatherStation:
    """Rime stops an anemometer, which then reports exactly 0 for days while the next ridge
    blows 35 km/h. Wind (or gusts) at 0 in every reading for a day or more is taken out, now
    included. Only from what's shown: the file keeps the readings, to know how long it's been."""
    hours: dict[str, list[float | None]] = {}
    now: dict[str, None] = {}
    for k in ("wind_kmh", "gust_kmh"):
        v = list(getattr(s.hourly, k) or [])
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
        if v:
            hours[k] = v
    if not hours:
        return s
    return s.model_copy(update={**now, "hourly": s.hourly.model_copy(update=hours)})


def as_now(s: WeatherStation) -> StationNow:
    """A station for the map: what it reads now and the last day's snow and water."""
    s = without_stuck_wind(s)
    vals = {k: getattr(s, k) for k in StationNow.model_fields}
    vals["new24_cm"] = _change24(s.hourly.depth_cm) if s.depth_cm is not None else None
    vals["precip24_mm"] = _sum24(s.hourly.precip_mm)
    return StationNow(**vals)


def near(stations: Iterable[StationNow], lat: float, lon: float) -> list[tuple[StationNow, float]]:
    """The stations on the mountain around a point, highest first, each with its distance
    in km. A ski area's own come first, then the other kinds (`RANK`) where there's room.
    Of more of a kind than fit, two at about the same height say much the same: of the two
    closest in height the farther goes, so the ones kept cover the mountain from bottom to
    top. Where the mountain has next to nothing, the nearest farther off."""
    found = [
        (s, d)
        for s in stations
        if s.elev_m is not None and (d := haversine_km(lat, lon, s.lat, s.lon)) <= WIDE_KM
    ]
    found.sort(key=lambda x: x[1])

    def elev(x: tuple[StationNow, float]) -> float:
        return x[0].elev_m or 0.0

    def thin(xs: list[tuple[StationNow, float]]) -> list[tuple[StationNow, float]]:
        xs = sorted(xs, key=lambda x: -elev(x))
        while len(xs) > NEAR_MAX:
            i = min(range(len(xs) - 1), key=lambda i: elev(xs[i]) - elev(xs[i + 1]))
            xs.pop(i if xs[i][1] > xs[i + 1][1] else i + 1)
        return xs

    own = [x for x in found if x[0].kind == "mountain"]
    close = [x for x in own if x[1] <= NEAR_KM]
    keep = thin(close if len(close) >= NEAR_MAX else [x for x in own if x[1] <= FAR_KM][:NEAR_MAX])
    for within in (FAR_KM, WIDE_KM):
        if within == WIDE_KM and len(keep) > 1:
            break
        rest = [x for x in found if x[1] <= within and x not in keep]
        for x in sorted(rest, key=lambda x: (RANK[x[0].kind], x[1])):
            if len(keep) >= NEAR_MAX:
                break
            if all(abs(elev(x) - elev(k)) >= APART_M for k in keep):
                keep.append(x)
    keep.sort(key=lambda x: -elev(x))
    return [(s, round(d, 1)) for s, d in keep]


# --- the files ---------------------------------------------------------------------------


def days_path(folder: Path, source: str) -> Path:
    return folder / f"days-{source}.jsonl"


def now_path(folder: Path, source: str) -> Path:
    return folder / f"now-{source}.json"


def write_text(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(text)
    tmp.replace(path)


def write(
    folder: Path, source: str, stations: list[WeatherStation], now: datetime, errors: list[str]
) -> StationsNowOut:
    """A source's two files. The days are a line a station after a first line about them
    all, so one station can be read without the rest (`store`)."""
    generated = now.astimezone(UTC).isoformat(timespec="seconds")
    head = {
        "generated_at": generated,
        "hours_from": first_hour(now).isoformat(timespec="minutes"),
        "errors": errors,
    }
    lines = [json.dumps(head), *(s.model_dump_json(exclude_none=True) for s in stations)]
    out = StationsNowOut(
        generated_at=generated, stations=[as_now(s) for s in stations], errors=errors
    )
    write_text(days_path(folder, source), "\n".join(lines) + "\n")
    write_text(now_path(folder, source), out.model_dump_json(exclude_none=True))
    return out


def read_days(folder: Path, source: str) -> Days | None:
    """What the worker had of a source; a line that can't be read is a station lost."""
    try:
        head, *lines = days_path(folder, source).read_text().splitlines()
        days = Days.model_validate_json(head)
    except (OSError, ValueError):
        return None
    for line in lines:
        try:
            s = WeatherStation.model_validate_json(line)
        except ValidationError:
            continue
        days.stations[s.id] = s
    return days
