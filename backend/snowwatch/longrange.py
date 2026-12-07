"""ECMWF's long range on the map (docs/LONG-RANGE-PLAN.md, milestones 1 and 2): the weeks
and months ahead against the usual, from ECMWF's 46-day ensemble (EC46) and its seasonal
forecast (SEAS5).

EC46 runs daily (101 members, 46 days); SEAS5 monthly (51 members, 7 months). Open-Meteo
keeps their weekly (Monday to Sunday) and monthly averages as open data (CC BY 4.0) and
serves them by point, each with its anomaly against the model's own climate (ECMWF's
re-forecasts of the past 20 years) and, for some of EC46's, the members' chance of
above-usual (SEAS5's monthly files have none):

  seasonal-api.open-meteo.com/v1/seasonal?models=ecmwf_ec46&weekly=...&start_date=...
  seasonal-api.open-meteo.com/v1/seasonal?models=ecmwf_seas5&monthly=...&start_date=...

`usual = mean - anomaly`, so "% of usual" is `mean / (mean - anomaly)`. One request takes
many points. With a self-hosted server (OPEN_METEO_URL) it goes there (http.py routes it;
the server reads the same open data): 0.5° over the map's box once a run, free. Without
one, the public API at 2° over the box: EC46's six weeks every other run, weighing about
3 calls a point (Open-Meteo counts every 14 days), ~255 points ≈ 765 calls; SEAS5's
months past what EC46 covers (five, from the run's month + 2) one month a day, ~560 calls
each, and only on a day nothing else went to the public API, so the day's spend stays
near what the budget planner keeps aside (`public_daily_weight`, budget.py). Each run
and its end come from the data's own meta.json, which the worker reads first: nothing is
asked again until there's a newer run.

Kept as one small file a run (`data/longrange/ec46-<YYYYMMDD>.npz`, `seas5-…`, tenths; a
SEAS5 run still filling month by month is `seas5-<YYYYMMDD>.part.npz`), read by the map's
Long range layer (maps/layers.py) and by a tap on the map (GET /api/map/point).
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from pydantic import BaseModel

from snowwatch import nmme
from snowwatch.maps.files import write_atomic
from snowwatch.sources.openmeteo import estimate_weight

if TYPE_CHECKING:
    from snowwatch.config import ForecastConfig
    from snowwatch.http import Fetcher
    from snowwatch.maps.region import Region
    from snowwatch.models import Location

log = logging.getLogger("snowwatch.longrange")

URL = "https://seasonal-api.open-meteo.com/v1/seasonal"
DATA_URL = "https://openmeteo.s3.amazonaws.com/data"
SOURCE = "open-meteo-seasonal"
DAY = 86400
WEEK = 7 * DAY


@dataclass(frozen=True)
class System:
    """One of ECMWF's long-range forecasts as Open-Meteo serves it."""

    key: str  # file names and the index's sources: "ec46", "seas5"
    model: str  # the API's `models`
    label: str  # as the app names it
    period: str  # the API's `weekly` or `monthly`
    folder: str  # the data's folder, for its meta.json
    fields: dict[str, str]  # short name → the API's

    @property
    def meta_url(self) -> str:
        return f"{DATA_URL}/{self.folder}/static/meta.json"


# What's kept of each week (short name → the API's): snowfall and precipitation (mm of
# water over the week), the temperature's anomaly (K = °C), sea-level pressure's (hPa),
# the 10 m wind's (km/h, east and north parts: the flow the pattern adds), and the
# members' chance (%) of a warmer or wetter week than usual. Ten fields: Open-Meteo counts
# a request once up to ten, so the wind costs nothing more.
EC46 = System(
    "ec46",
    "ecmwf_ec46",
    "EC46",
    "weekly",
    "ecmwf_ec46_weekly",
    {
        "snow": "snowfall_water_equivalent_mean",
        "snow_anom": "snowfall_water_equivalent_anomaly",
        "t_anom": "temperature_2m_anomaly",
        "t_gt0": "temperature_2m_anomaly_gt0",
        "precip": "precipitation_mean",
        "precip_anom": "precipitation_anomaly",
        "precip_gt0": "precipitation_anomaly_gt0",
        "msl_anom": "pressure_msl_anomaly",
        "u_anom": "wind_u_component_10m_anomaly",
        "v_anom": "wind_v_component_10m_anomaly",
    },
)
# Each month the same, without chances (SEAS5's monthly files have none).
SEAS5 = System(
    "seas5",
    "ecmwf_seas5",
    "SEAS5",
    "monthly",
    "ecmwf_seas5_monthly",
    {k: v for k, v in EC46.fields.items() if not k.endswith("_gt0")},
)
SYSTEMS = (EC46, SEAS5)
FIELDS = EC46.fields
# SEAS5's months from the run's month + this many: the run comes out on the 5th, and by
# then EC46's six weeks always cover the next month for more than half (the map leaves
# such a month out: `months_shown`).
MONTHS_SKIP = 2
LOCAL_STEP = 0.5  # degrees between points with a self-hosted server…
PUBLIC_STEP = 2.0  # …and on the public API
PUBLIC_EVERY_DAYS = 2  # the public API is asked for EC46's every other run
BATCH = 200  # points a request (a GET's URL stays under ~5 KB)
# After a failed try, wait this long before the next (the public API may have charged
# for the batches that did answer).
RETRY_LOCAL_S = 3600
RETRY_PUBLIC_S = 6 * 3600
KEEP = 2  # runs kept on disk
MISSING = -32768  # stored where there's no value (tenths otherwise)
# Little snow usually falls (mm of water a week): "% of usual" means nothing there.
MIN_USUAL_SNOW_MM = 3.0
# Below this much usual precipitation (mm a week) a dry place's "% of usual" is noise.
MIN_USUAL_PRECIP_MM = 2.0
Box = tuple[float, float, float, float]  # south, west, north, east


# ---- The grid ----------------------------------------------------------------------------


def grid_points(box: Box, step: float) -> tuple[np.ndarray, np.ndarray]:
    """The points over a box, on whole multiples of `step` from its edges outwards:
    latitudes north to south, longitudes west to east."""
    south, west, north, east = box
    s = max(-89.0, math.floor(south / step) * step)
    n = min(89.0, math.ceil(north / step) * step)
    w = max(-180.0, math.floor(west / step) * step)
    e = min(180.0, math.ceil(east / step) * step)
    lats = np.round(np.arange(n, s - step / 2, -step), 4)
    lons = np.round(np.arange(w, e + step / 2, step), 4)
    return lats, lons


def request_weight(system: System, points: int, days: int) -> float:
    """What a request costs on the public API (`estimate_weight`)."""
    return estimate_weight(points=points, days=days, variables=len(system.fields))


def public_daily_weight(box: Box, weeks: int = 6, months: int = 5) -> float:
    """The layer's public calls a day without a self-hosted server, over the box at
    PUBLIC_STEP: EC46's weeks every PUBLIC_EVERY_DAYS, and SEAS5's months once a month
    (a month a request, about 31 days each)."""
    lats, lons = grid_points(box, PUBLIC_STEP)
    n = lats.size * lons.size
    ec46 = request_weight(EC46, n, weeks * 7) / PUBLIC_EVERY_DAYS
    seas5 = months * request_weight(SEAS5, n, 31) / 30
    return round(ec46 + seas5, 1)


def daily_reserve(cfg: ForecastConfig, locs: Iterable[Location], local: bool) -> float:
    """The public calls a day to keep aside for the layer: none with a self-hosted server
    (or with the layer off), else `public_daily_weight` over the map's box (widened for
    locations outside it, as the worker's)."""
    from snowwatch.maps.region import widen_box

    if local or not cfg.map.long_range:
        return 0.0
    box = widen_box(cfg.map.region, ((b.lat, b.lon) for loc in locs for b in loc.bands[:1]))
    return public_daily_weight(box)


@dataclass
class Outlook:
    """A run's weeks (EC46) or months (SEAS5) over the box: each field per period on a
    regular grid (rows north to south, columns west to east), NaN where missing."""

    system: str  # System.key
    run: int  # Unix seconds (00 UTC)
    starts: np.ndarray  # each period's start, 00 UTC (a Monday, or the 1st)
    ends: np.ndarray  # and its end (the next one's start)
    lats: np.ndarray
    lons: np.ndarray
    fields: dict[str, np.ndarray] = field(default_factory=dict)  # (periods, rows, cols)
    local: bool = False  # from a self-hosted server (0.5°) rather than the public API
    fetched: int = 0

    @property
    def step(self) -> float:
        return float(self.lats[0] - self.lats[1]) if self.lats.size > 1 else 0.0

    def get(self, name: str) -> np.ndarray:
        out = self.fields.get(name)
        if out is None:
            return np.full((self.starts.size, self.lats.size, self.lons.size), np.nan, np.float32)
        return out

    def on_region(self, name: str, i: int, region: Region) -> np.ndarray:
        """Period i of a field on the region's pixels, between the grid's points (missing
        ones left out of the blend; NaN off the grid)."""
        lon, lat = region.lonlats()
        return _regrid(self.get(name)[i], self.lats, self.lons, lat, lon)

    def at(self, lat: float, lon: float) -> list[dict[str, float | None]] | None:
        """Every field each period at a point, between the grid's points; None off it."""
        if not (_inside(self.lats, lat) and _inside(self.lons, lon)):
            return None
        la, lo = np.array([lat]), np.array([lon])
        out: list[dict[str, float | None]] = []
        for i in range(self.starts.size):
            row: dict[str, float | None] = {}
            for name in self.fields:
                v = float(_regrid(self.get(name)[i], self.lats, self.lons, la, lo)[0, 0])
                row[name] = round(v, 1) if math.isfinite(v) else None
            out.append(row)
        return out


def months_shown(weeks: Outlook | None, months: Outlook | None, now: float) -> list[int]:
    """SEAS5's months for the map: those not yet over, and not ones whose days are mostly
    past or covered by EC46's weeks (the slider never shows two answers for the same
    days)."""
    if months is None:
        return []
    out = []
    for i, (a, b) in enumerate(zip(months.starts.tolist(), months.ends.tolist(), strict=True)):
        if b <= now:
            continue
        taken = max(0.0, min(now, b) - a)  # its days already past
        if weeks is not None:
            for s, e in zip(weeks.starts.tolist(), weeks.ends.tolist(), strict=True):
                lo, hi = max(a, s, now), min(b, e)
                taken += max(0.0, hi - lo)
        if taken <= (b - a) / 2:
            out.append(i)
    return out


def _inside(axis: np.ndarray, v: float) -> bool:
    return bool(axis.size) and min(axis[0], axis[-1]) <= v <= max(axis[0], axis[-1])


def _regrid(
    a: np.ndarray, lats: np.ndarray, lons: np.ndarray, lat: np.ndarray, lon: np.ndarray
) -> np.ndarray:
    """A grid's values at points (rows `lat`, columns `lon`), bilinear between the four
    points round each, leaving missing ones out of the blend."""
    rows, cols = lats.size, lons.size
    if rows < 2 or cols < 2:
        return np.full((lat.size, lon.size), np.nan, np.float32)
    fi = (float(lats[0]) - lat) / (float(lats[0]) - float(lats[1]))
    fj = (lon - float(lons[0])) / (float(lons[1]) - float(lons[0]))
    inside = ((fi >= 0) & (fi <= rows - 1))[:, None] & ((fj >= 0) & (fj <= cols - 1))[None, :]
    i0 = np.clip(np.floor(fi).astype(np.int64), 0, rows - 2)
    j0 = np.clip(np.floor(fj).astype(np.int64), 0, cols - 2)
    wi = np.clip(fi - i0, 0, 1)[:, None]
    wj = np.clip(fj - j0, 0, 1)[None, :]
    total = np.zeros((lat.size, lon.size), np.float64)
    weight = np.zeros_like(total)
    for di, dj, w in (
        (0, 0, (1 - wi) * (1 - wj)),
        (0, 1, (1 - wi) * wj),
        (1, 0, wi * (1 - wj)),
        (1, 1, wi * wj),
    ):
        v = a[i0 + di][:, j0 + dj]
        ok = np.isfinite(v)
        total += np.where(ok, v, 0.0) * w
        weight += np.where(ok, w, 0.0)
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(inside & (weight > 1e-6), total / weight, np.nan)
    return out.astype(np.float32)


# ---- What a field means -----------------------------------------------------------------


def percent_of_usual(mean: np.ndarray, anom: np.ndarray, min_usual: float) -> np.ndarray:
    """The week's amount as % of the usual (`mean - anom`); NaN where the usual is below
    `min_usual` (mm), where a percentage says nothing."""
    usual = mean - anom
    with np.errstate(invalid="ignore", divide="ignore"):
        out = np.where(usual >= min_usual, 100 * np.maximum(mean, 0) / usual, np.nan)
    return out.astype(np.float32)


# ---- Fetching ----------------------------------------------------------------------------


def _utc(ts: Any) -> int | None:
    return int(ts) if isinstance(ts, (int, float)) and ts > 0 else None


def monday_on_or_after(t: int) -> int:
    """The first Monday 00 UTC at or after t (1 Jan 1970 was a Thursday)."""
    day = -(-t // DAY)  # the first midnight at or after t
    return (day + (-(day - 4) % 7)) * DAY


def run_weeks(run: int, data_end: int) -> list[int]:
    """The run's whole weeks (each Monday 00 UTC): from the first Monday at or after the
    run to the data's end. A week begun before the run holds older runs' days."""
    first = monday_on_or_after(run)
    return list(range(first, data_end - WEEK + 1, WEEK))


def _month(y: int, m: int) -> int:
    """The 1st of a month (m may run past 12), 00 UTC."""
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return int(datetime(y, m, 1, tzinfo=UTC).timestamp())


def run_months(run: int, data_end: int, skip: int = MONTHS_SKIP) -> list[tuple[int, int]]:
    """The run's whole months as (start, end), from the run's month + `skip` to the
    data's end."""
    d = datetime.fromtimestamp(run, UTC)
    out: list[tuple[int, int]] = []
    k = skip
    while True:
        a, b = _month(d.year, d.month + k), _month(d.year, d.month + k + 1)
        if b > data_end:
            return out
        out.append((a, b))
        k += 1


def read_meta(fetcher: Fetcher, system: System = EC46) -> tuple[int, int] | None:
    """The newest run and the end of its data (Unix seconds), from the data's meta.json;
    None if it can't be read."""
    try:
        meta = fetcher.get_json(system.meta_url, source="open-meteo-meta")
    except Exception as e:  # FetchError, or a body that isn't what's expected
        log.warning("long range: %s's meta.json failed: %s", system.label, e)
        return None
    if not isinstance(meta, dict):
        return None
    run = _utc(meta.get("last_run_initialisation_time"))
    end = _utc(meta.get("data_end_time"))
    if run is None or end is None or end <= run:
        return None
    return run, end


def _day(t: int) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%d")


def _batch(
    fetcher: Fetcher,
    system: System,
    points: Sequence[tuple[float, float]],
    starts: list[int],
    ends: list[int],
) -> list[dict[str, list[float]]]:
    """One request's points: each point's fields by period. Raises ValueError for an
    answer that doesn't fit the request."""
    params = {
        "latitude": ",".join(f"{la:g}" for la, _ in points),
        "longitude": ",".join(f"{lo:g}" for _, lo in points),
        "models": system.model,
        system.period: ",".join(system.fields.values()),
        "start_date": _day(starts[0]),
        "end_date": _day(ends[-1] - DAY),
        "timeformat": "unixtime",
    }
    data = fetcher.get_json(
        URL,
        params,
        source=SOURCE,
        weight=request_weight(system, len(points), (ends[-1] - starts[0]) // DAY),
        # The self-hosted grid would cost the public API tens of thousands of calls.
        allow_fallback=False,
        optional=True,
    )
    answers = data if isinstance(data, list) else [data]
    if len(answers) != len(points):
        raise ValueError(f"{len(answers)} answers for {len(points)} points")
    n = len(starts)
    out: list[dict[str, list[float]]] = []
    for a in answers:
        got = a.get(system.period) if isinstance(a, dict) else None
        if not isinstance(got, dict) or [_utc(t) for t in got.get("time", [])] != starts:
            raise ValueError(f"an answer's {system.period} times aren't the ones asked for")
        row: dict[str, list[float]] = {}
        for name, var in system.fields.items():
            vals = got.get(var)
            if not isinstance(vals, list) or len(vals) != n:
                vals = [None] * n
            row[name] = [float(v) if isinstance(v, (int, float)) else math.nan for v in vals]
        out.append(row)
    return out


def fetch(
    fetcher: Fetcher,
    system: System,
    run: int,
    periods: Sequence[tuple[int, int]],
    box: Box,
    step: float,
    now: int,
) -> Outlook | None:
    """The run's periods ((start, end) each) over the box at `step`; None if any request
    fails or nothing came back (why is logged)."""
    lats, lons = grid_points(box, step)
    points = [(float(la), float(lo)) for la in lats for lo in lons]
    starts = [a for a, _ in periods]
    ends = [b for _, b in periods]
    rows: list[dict[str, list[float]]] = []
    try:
        for k in range(0, len(points), BATCH):
            rows += _batch(fetcher, system, points[k : k + BATCH], starts, ends)
    except Exception as e:  # FetchError, ValueError: the next try starts over
        log.warning("long range: %s %s failed: %s", system.label, _day(run), e)
        return None
    shape = (len(starts), lats.size, lons.size)
    fields = {
        name: np.asarray([r[name] for r in rows], np.float32).T.reshape(shape)
        for name in system.fields
    }
    if not np.isfinite(fields["t_anom"]).any():
        log.warning("long range: %s %s came back empty", system.label, _day(run))
        return None
    return Outlook(
        system.key,
        run,
        np.asarray(starts, np.int64),
        np.asarray(ends, np.int64),
        lats,
        lons,
        fields,
        bool(fetcher.local_url),
        now,
    )


# ---- On disk -----------------------------------------------------------------------------


def path_for(folder: Path, run: int, system: System = EC46, part: bool = False) -> Path:
    tail = ".part.npz" if part else ".npz"
    return folder / f"{system.key}-{_day(run).replace('-', '')}{tail}"


def _tenths(a: np.ndarray) -> np.ndarray:
    out = np.where(np.isfinite(a), np.round(a * 10), MISSING)
    return out.clip(MISSING, 32767).astype(np.int16)


def save(path: Path, w: Outlook) -> None:
    arrays: dict[str, Any] = {
        "system": np.str_(w.system),
        "run": np.int64(w.run),
        "starts": w.starts.astype(np.int64),
        "ends": w.ends.astype(np.int64),
        "lats": w.lats.astype(np.float32),
        "lons": w.lons.astype(np.float32),
        "local": np.bool_(w.local),
        "fetched": np.int64(w.fetched),
        **{f"f_{name}": _tenths(a) for name, a in w.fields.items()},
    }
    buf = io.BytesIO()
    np.savez_compressed(buf, **arrays)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, buf.getvalue())


def _runs(folder: Path, system: System) -> list[Path]:
    """A system's whole runs on disk, oldest first (not one still filling)."""
    name = re.compile(rf"{system.key}-\d{{8}}\.npz")
    return sorted(p for p in folder.glob(f"{system.key}-*.npz") if name.fullmatch(p.name))


def newest(folder: Path, system: System = EC46) -> Path | None:
    got = _runs(folder, system)
    return got[-1] if got else None


def load(folder: Path | None, system: System = EC46) -> Outlook | None:
    """The newest whole run kept, or None."""
    if folder is None:
        return None
    path = newest(folder, system)
    return _read(path) if path is not None else None


def _read(path: Path) -> Outlook | None:
    try:
        return _load(str(path), path.stat().st_mtime)
    except OSError:
        return None


@lru_cache(maxsize=4)
def _load(path: str, mtime: float) -> Outlook | None:
    try:
        with np.load(path) as z:
            fields = {
                k[2:]: np.where(z[k] == MISSING, np.nan, z[k] / 10.0).astype(np.float32)
                for k in z.files
                if k.startswith("f_")
            }
            # Milestone 1's files: EC46's weeks, as "weeks".
            starts = (z["starts"] if "starts" in z.files else z["weeks"]).astype(np.int64)
            ends = z["ends"].astype(np.int64) if "ends" in z.files else starts + WEEK
            return Outlook(
                system=str(z["system"]) if "system" in z.files else EC46.key,
                run=int(z["run"]),
                starts=starts,
                ends=ends,
                lats=z["lats"].astype(np.float64),
                lons=z["lons"].astype(np.float64),
                fields=fields,
                local=bool(z["local"]),
                fetched=int(z["fetched"]),
            )
    except (OSError, ValueError, KeyError) as e:
        log.warning("long range %s unreadable: %s", path, e)
        return None


def _failed_path(folder: Path, system: System = EC46) -> Path:
    return folder / f"failed-{system.key}.json"


def _failed(folder: Path, system: System = EC46) -> tuple[int, int] | None:
    """The run that failed last and when: (run, at)."""
    try:
        d = json.loads(_failed_path(folder, system).read_text())
        return int(d["run"]), int(d["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def _fail(folder: Path, system: System, run: int, now: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(_failed_path(folder, system), json.dumps({"run": run, "at": now}).encode())


def _public_day_path(folder: Path) -> Path:
    return folder / "public-day.json"


def _public_today(folder: Path, now: int) -> bool:
    """Whether the layer has asked the public API for anything today (UTC)."""
    try:
        day = json.loads(_public_day_path(folder).read_text()).get("day")
    except (OSError, ValueError, AttributeError):
        return False
    return bool(day == _day(now))


def _note_public(folder: Path, now: int) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(_public_day_path(folder), json.dumps({"day": _day(now)}).encode())


def _same_grid(have: Outlook, box: Box, local: bool) -> bool:
    lats, lons = grid_points(box, LOCAL_STEP if local else PUBLIC_STEP)
    return np.array_equal(have.lats, lats) and np.array_equal(have.lons, lons)


def due(
    have: Outlook | None,
    run: int,
    local: bool,
    box: Box,
    failed: tuple[int, int] | None,
    now: int,
    system: System = EC46,
) -> str | None:
    """Why the newest run should be fetched now, or None: not while the file holds it
    over this box with every field; on the public API EC46 not until it's
    PUBLIC_EVERY_DAYS newer; and not again for a while after a failed try."""
    wait = RETRY_LOCAL_S if local else RETRY_PUBLIC_S
    if failed is not None and failed[0] == run and now - failed[1] < wait:
        return None
    if have is None:
        return "no run kept"
    if not _same_grid(have, box, local):
        return "the box changed"
    if not set(system.fields) <= set(have.fields):
        return "new fields"
    if run <= have.run:
        return None
    if system is EC46 and not local and run < have.run + PUBLIC_EVERY_DAYS * DAY:
        return None
    return "a newer run"


def _prune(folder: Path, system: System) -> None:
    """Keep the newest KEEP whole runs, and no part of a run as old as the newest."""
    runs = _runs(folder, system)
    for old in runs[:-KEEP]:
        with contextlib.suppress(OSError):
            old.unlink()
    if not runs:
        return
    newest_run = runs[-1].name.removesuffix(".npz")  # "seas5-20261201": names sort by date
    for part in folder.glob(f"{system.key}-*.part.npz"):
        if part.name.removesuffix(".part.npz") <= newest_run:
            with contextlib.suppress(OSError):
                part.unlink()


def _merge(a: Outlook, b: Outlook) -> Outlook:
    """Two parts of one run, in time order."""
    order = np.argsort(np.concatenate([a.starts, b.starts]), kind="stable")
    fields = {k: np.concatenate([a.get(k), b.get(k)])[order] for k in set(a.fields) | set(b.fields)}
    return Outlook(
        a.system,
        a.run,
        np.concatenate([a.starts, b.starts])[order],
        np.concatenate([a.ends, b.ends])[order],
        a.lats,
        a.lons,
        fields,
        a.local,
        b.fetched,
    )


def refresh_ec46(folder: Path, box: Box, fetcher: Fetcher, now: int) -> int | None:
    """Fetch EC46's newest run over the box into the folder when it's due (`due`); drop
    older runs past KEEP. Returns the run written, or None."""
    meta = read_meta(fetcher, EC46)
    if meta is None:
        return None
    run, end = meta
    weeks = run_weeks(run, end)
    if not weeks:
        log.warning("long range: EC46 %s has no whole week", _day(run))
        return None
    local = bool(fetcher.local_url)
    why = due(load(folder, EC46), run, local, box, _failed(folder, EC46), now, EC46)
    if why is None:
        return None
    step = LOCAL_STEP if local else PUBLIC_STEP
    if not local:
        _note_public(folder, now)
    got = fetch(fetcher, EC46, run, [(w, w + WEEK) for w in weeks], box, step, now)
    if got is None:
        _fail(folder, EC46, run, now)
        return None
    save(path_for(folder, run, EC46), got)
    with contextlib.suppress(OSError):
        _failed_path(folder, EC46).unlink()
    _prune(folder, EC46)
    log.info(
        "long range: EC46 %s (%s), %d weeks, %d points at %g°",
        _day(run),
        why,
        len(weeks),
        got.lats.size * got.lons.size,
        step,
    )
    return run


def refresh_seas5(folder: Path, box: Box, fetcher: Fetcher, now: int) -> int | None:
    """Fetch SEAS5's newest run over the box when it's due: every month at once from a
    self-hosted server; from the public API one month at a time, on a day nothing else of
    the layer's went there, into a part file that becomes the run once whole (the last
    whole run is shown meanwhile). Returns the run once written whole, or None."""
    meta = read_meta(fetcher, SEAS5)
    if meta is None:
        return None
    run, end = meta
    months = run_months(run, end)
    if not months:
        log.warning("long range: SEAS5 %s has no month past EC46's weeks", _day(run))
        return None
    local = bool(fetcher.local_url)
    why = due(load(folder, SEAS5), run, local, box, _failed(folder, SEAS5), now, SEAS5)
    if why is None:
        return None
    step = LOCAL_STEP if local else PUBLIC_STEP
    part_path = path_for(folder, run, SEAS5, part=True)
    part = None if local else _read(part_path) if part_path.exists() else None
    if part is not None and not (_same_grid(part, box, local) and part.run == run):
        part = None
    if local:
        wanted = months
    else:
        if _public_today(folder, now):
            return None
        have = set(part.starts.tolist()) if part is not None else set()
        wanted = [m for m in months if m[0] not in have][:1]
        _note_public(folder, now)
    got = fetch(fetcher, SEAS5, run, wanted, box, step, now)
    if got is None:
        _fail(folder, SEAS5, run, now)
        return None
    with contextlib.suppress(OSError):
        _failed_path(folder, SEAS5).unlink()
    whole = got if part is None else _merge(part, got)
    if whole.starts.size < len(months):
        save(part_path, whole)
        log.info("long range: SEAS5 %s, %d of %d months", _day(run), whole.starts.size, len(months))
        return None
    save(path_for(folder, run, SEAS5), whole)
    with contextlib.suppress(OSError):
        part_path.unlink()
    _prune(folder, SEAS5)
    log.info(
        "long range: SEAS5 %s (%s), %d months, %d points at %g°",
        _day(run),
        why,
        len(months),
        whole.lats.size * whole.lons.size,
        step,
    )
    return run


def refresh(folder: Path, box: Box, fetcher: Fetcher, now: int) -> list[str]:
    """EC46 then SEAS5 (`refresh_ec46`, `refresh_seas5`): the systems with a new whole
    run written."""
    out = []
    if refresh_ec46(folder, box, fetcher, now) is not None:
        out.append(EC46.key)
    if refresh_seas5(folder, box, fetcher, now) is not None:
        out.append(SEAS5.key)
    return out


# ---- A tap on the map ---------------------------------------------------------------------


class LongRangeWeek(BaseModel):
    """One week of EC46 at a point (GET /api/map/point)."""

    start: int  # the week's Monday, 00 UTC
    snow_mm: float | None  # the members' average snowfall over the week, mm of water
    snow_usual_mm: float | None  # what the model's own climate gives for the week
    t_anom_c: float | None  # the 2 m temperature against the usual
    t_warmer_pct: float | None  # the members' chance of a warmer week than usual
    precip_mm: float | None
    precip_usual_mm: float | None
    precip_wetter_pct: float | None
    msl_anom_hpa: float | None  # sea-level pressure against the usual


class SystemMonth(BaseModel):
    """One of NMME's seasonal systems for a month at a point (nmme.py)."""

    name: str  # "CFSv2"
    centre: str  # "NOAA"
    t_anom_c: float | None
    precip_mm: float | None
    precip_usual_mm: float | None


class LongRangeMonth(BaseModel):
    """One month of SEAS5 at a point: the same, without chances; and NMME's systems for
    the same month, when there are."""

    start: int  # the 1st, 00 UTC
    end: int  # the next month's 1st
    snow_mm: float | None
    snow_usual_mm: float | None
    t_anom_c: float | None
    precip_mm: float | None
    precip_usual_mm: float | None
    msl_anom_hpa: float | None
    systems: list[SystemMonth] = []


class LongRangePoint(BaseModel):
    """EC46's weeks and SEAS5's months past them at a point: the area's pattern, from
    cells ~36 km across."""

    model: str = "ecmwf_ec46"
    run: int
    weeks: list[LongRangeWeek]
    seas5_run: int | None = None
    months: list[LongRangeMonth] = []
    nmme_run: int | None = None  # the run of NMME's systems in the months, if any


def _usual(mean: float | None, anom: float | None) -> float | None:
    if mean is None or anom is None:
        return None
    return round(mean - anom, 1)


def _week_at(start: int, r: dict[str, float | None]) -> LongRangeWeek:
    return LongRangeWeek(
        start=start,
        snow_mm=r["snow"],
        snow_usual_mm=_usual(r["snow"], r["snow_anom"]),
        t_anom_c=r["t_anom"],
        t_warmer_pct=r.get("t_gt0"),
        precip_mm=r["precip"],
        precip_usual_mm=_usual(r["precip"], r["precip_anom"]),
        precip_wetter_pct=r.get("precip_gt0"),
        msl_anom_hpa=r["msl_anom"],
    )


def _month_at(start: int, end: int, r: dict[str, float | None]) -> LongRangeMonth:
    return LongRangeMonth(
        start=start,
        end=end,
        snow_mm=r["snow"],
        snow_usual_mm=_usual(r["snow"], r["snow_anom"]),
        t_anom_c=r["t_anom"],
        precip_mm=r["precip"],
        precip_usual_mm=_usual(r["precip"], r["precip_anom"]),
        msl_anom_hpa=r["msl_anom"],
    )


def point(folder: Path | None, lat: float, lon: float, now: float) -> LongRangePoint | None:
    """The newest runs' weeks not yet over and the months the map shows (`months_shown`)
    at a point, or None (no file, or off them)."""
    w = load(folder, EC46)
    m = load(folder, SEAS5)
    weeks: list[LongRangeWeek] = []
    rows = w.at(lat, lon) if w is not None else None
    if w is not None and rows is not None:
        weeks = [
            _week_at(int(a), r)
            for a, b, r in zip(w.starts, w.ends, rows, strict=True)
            if int(b) > now
        ]
    months: list[LongRangeMonth] = []
    shown = months_shown(w, m, now)
    mrows = m.at(lat, lon) if m is not None and shown else None
    if m is not None and mrows is not None:
        months = [_month_at(int(m.starts[i]), int(m.ends[i]), mrows[i]) for i in shown]
    nm = nmme.load(folder) if months else None
    for month in months:
        if nm is not None:
            month.systems = [
                SystemMonth(
                    name=nmme.label(r["system"]),
                    centre=nmme.centre(r["system"]),
                    t_anom_c=r["t_anom"],
                    precip_mm=r["precip"],
                    precip_usual_mm=_usual(r["precip"], r["precip_anom"]),
                )
                for r in nm.at(month.start, lat, lon)
            ]
    if not weeks and not months:
        return None
    return LongRangePoint(
        run=w.run if w is not None else 0,
        weeks=weeks,
        seas5_run=m.run if m is not None and months else None,
        months=months,
        nmme_run=nm.run if nm is not None and any(x.systems for x in months) else None,
    )
