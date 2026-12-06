"""ECMWF's long range on the map (docs/LONG-RANGE-PLAN.md, milestone 1): the weeks ahead
against the usual, from ECMWF's 46-day ensemble (EC46).

EC46 runs daily (101 members, 46 days). Open-Meteo keeps its weekly averages (Monday to
Sunday) as open data (CC BY 4.0) and serves them by point, each with its anomaly against
the model's own climate (ECMWF's re-forecasts of the past 20 years) and, for some, the
members' chance of above-usual:

  seasonal-api.open-meteo.com/v1/seasonal?models=ecmwf_ec46&weekly=...&start_date=...

`usual = mean - anomaly`, so "% of usual" is `mean / (mean - anomaly)`. One request takes
many points. With a self-hosted server (OPEN_METEO_URL) it goes there (http.py routes it;
the server reads the same open data): 0.5° over the map's box once a run, free. Without
one, the public API at 2° over the box every other run: six weeks weigh about 3 calls a
point (Open-Meteo counts every 14 days), ~255 points ≈ 765 calls every other day, which
the budget planner keeps aside (`public_daily_weight`, budget.py). The run and its last
week come from the data's own meta.json, which the worker reads first: nothing is asked
again until there's a newer run.

Kept as one small file a run (`data/longrange/ec46-<YYYYMMDD>.npz`, tenths), read by the
map's Long range layer (maps/layers.py) and by a tap on the map (GET /api/map/point).
"""

from __future__ import annotations

import contextlib
import io
import json
import logging
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from pydantic import BaseModel

from snowwatch.maps.files import write_atomic
from snowwatch.sources.openmeteo import estimate_weight

if TYPE_CHECKING:
    from snowwatch.config import ForecastConfig
    from snowwatch.http import Fetcher
    from snowwatch.maps.region import Region
    from snowwatch.models import Location

log = logging.getLogger("snowwatch.longrange")

URL = "https://seasonal-api.open-meteo.com/v1/seasonal"
META_URL = "https://openmeteo.s3.amazonaws.com/data/ecmwf_ec46_weekly/static/meta.json"
MODEL = "ecmwf_ec46"
SOURCE = "open-meteo-seasonal"
DAY = 86400
WEEK = 7 * DAY
# What's kept of each week (short name → the API's): snowfall and precipitation (mm of
# water over the week), the temperature's anomaly (K = °C), sea-level pressure's (hPa),
# and the members' chance (%) of a warmer or wetter week than usual.
FIELDS: dict[str, str] = {
    "snow": "snowfall_water_equivalent_mean",
    "snow_anom": "snowfall_water_equivalent_anomaly",
    "t_anom": "temperature_2m_anomaly",
    "t_gt0": "temperature_2m_anomaly_gt0",
    "precip": "precipitation_mean",
    "precip_anom": "precipitation_anomaly",
    "precip_gt0": "precipitation_anomaly_gt0",
    "msl_anom": "pressure_msl_anomaly",
}
LOCAL_STEP = 0.5  # degrees between points with a self-hosted server…
PUBLIC_STEP = 2.0  # …and on the public API
PUBLIC_EVERY_DAYS = 2  # the public API is asked for every other run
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


def request_weight(points: int, weeks: int) -> float:
    """What a request costs on the public API (`estimate_weight`)."""
    return estimate_weight(points=points, days=weeks * 7, variables=len(FIELDS))


def public_daily_weight(box: Box, weeks: int = 6) -> float:
    """The layer's public calls a day without a self-hosted server: the box at
    PUBLIC_STEP, every PUBLIC_EVERY_DAYS."""
    lats, lons = grid_points(box, PUBLIC_STEP)
    return round(request_weight(lats.size * lons.size, weeks) / PUBLIC_EVERY_DAYS, 1)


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
class Weeks:
    """A run's weeks over the box: each field (FIELDS) per week on a regular grid (rows
    north to south, columns west to east), NaN where missing."""

    run: int  # Unix seconds (00 UTC)
    weeks: np.ndarray  # each week's Monday, 00 UTC
    lats: np.ndarray
    lons: np.ndarray
    fields: dict[str, np.ndarray] = field(default_factory=dict)  # (weeks, rows, cols)
    local: bool = False  # from a self-hosted server (0.5°) rather than the public API
    fetched: int = 0

    @property
    def step(self) -> float:
        return float(self.lats[0] - self.lats[1]) if self.lats.size > 1 else 0.0

    def get(self, name: str) -> np.ndarray:
        out = self.fields.get(name)
        if out is None:
            return np.full((self.weeks.size, self.lats.size, self.lons.size), np.nan, np.float32)
        return out

    def on_region(self, name: str, i: int, region: Region) -> np.ndarray:
        """Week i of a field on the region's pixels, between the grid's points (missing
        ones left out of the blend; NaN off the grid)."""
        lon, lat = region.lonlats()
        return _regrid(self.get(name)[i], self.lats, self.lons, lat, lon)

    def at(self, lat: float, lon: float) -> list[dict[str, float | None]] | None:
        """Every field each week at a point, between the grid's points; None off it."""
        if not (_inside(self.lats, lat) and _inside(self.lons, lon)):
            return None
        la, lo = np.array([lat]), np.array([lon])
        out: list[dict[str, float | None]] = []
        for i in range(self.weeks.size):
            row: dict[str, float | None] = {}
            for name in FIELDS:
                v = float(_regrid(self.get(name)[i], self.lats, self.lons, la, lo)[0, 0])
                row[name] = round(v, 1) if math.isfinite(v) else None
            out.append(row)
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


def read_meta(fetcher: Fetcher) -> tuple[int, int] | None:
    """The newest run and the end of its data (Unix seconds), from the data's meta.json;
    None if it can't be read."""
    try:
        meta = fetcher.get_json(META_URL, source="open-meteo-meta")
    except Exception as e:  # FetchError, or a body that isn't what's expected
        log.warning("long range: EC46's meta.json failed: %s", e)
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
    points: Sequence[tuple[float, float]],
    weeks: list[int],
) -> list[dict[str, list[float]]]:
    """One request's points: each point's fields (FIELDS) by week. Raises ValueError for
    an answer that doesn't fit the request."""
    params = {
        "latitude": ",".join(f"{la:g}" for la, _ in points),
        "longitude": ",".join(f"{lo:g}" for _, lo in points),
        "models": MODEL,
        "weekly": ",".join(FIELDS.values()),
        "start_date": _day(weeks[0]),
        "end_date": _day(weeks[-1] + WEEK - DAY),
        "timeformat": "unixtime",
    }
    data = fetcher.get_json(
        URL,
        params,
        source=SOURCE,
        weight=request_weight(len(points), len(weeks)),
        # The self-hosted grid would cost the public API tens of thousands of calls.
        allow_fallback=False,
        optional=True,
    )
    answers = data if isinstance(data, list) else [data]
    if len(answers) != len(points):
        raise ValueError(f"{len(answers)} answers for {len(points)} points")
    out: list[dict[str, list[float]]] = []
    for a in answers:
        weekly = a.get("weekly") if isinstance(a, dict) else None
        if not isinstance(weekly, dict) or [_utc(t) for t in weekly.get("time", [])] != weeks:
            raise ValueError("an answer's weeks aren't the ones asked for")
        row: dict[str, list[float]] = {}
        for name, var in FIELDS.items():
            vals = weekly.get(var)
            if not isinstance(vals, list) or len(vals) != len(weeks):
                vals = [None] * len(weeks)
            row[name] = [float(v) if isinstance(v, (int, float)) else math.nan for v in vals]
        out.append(row)
    return out


def fetch(
    fetcher: Fetcher, run: int, weeks: list[int], box: Box, step: float, now: int
) -> Weeks | None:
    """The run's weeks over the box at `step`; None if any request fails or nothing came
    back (why is logged)."""
    lats, lons = grid_points(box, step)
    points = [(float(la), float(lo)) for la in lats for lo in lons]
    rows: list[dict[str, list[float]]] = []
    try:
        for k in range(0, len(points), BATCH):
            rows += _batch(fetcher, points[k : k + BATCH], weeks)
    except Exception as e:  # FetchError, ValueError: the next try starts over
        log.warning("long range: EC46 %s failed: %s", _day(run), e)
        return None
    shape = (len(weeks), lats.size, lons.size)
    fields = {
        name: np.asarray([r[name] for r in rows], np.float32).T.reshape(shape) for name in FIELDS
    }
    if not np.isfinite(fields["t_anom"]).any():
        log.warning("long range: EC46 %s came back empty", _day(run))
        return None
    return Weeks(run, np.asarray(weeks, np.int64), lats, lons, fields, bool(fetcher.local_url), now)


# ---- On disk -----------------------------------------------------------------------------


def path_for(folder: Path, run: int) -> Path:
    return folder / f"ec46-{_day(run).replace('-', '')}.npz"


def _tenths(a: np.ndarray) -> np.ndarray:
    out = np.where(np.isfinite(a), np.round(a * 10), MISSING)
    return out.clip(MISSING, 32767).astype(np.int16)


def save(path: Path, w: Weeks) -> None:
    arrays: dict[str, Any] = {
        "run": np.int64(w.run),
        "weeks": w.weeks.astype(np.int64),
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


def newest(folder: Path) -> Path | None:
    got = sorted(folder.glob("ec46-*.npz"))
    return got[-1] if got else None


def load(folder: Path | None) -> Weeks | None:
    """The newest run kept, or None."""
    if folder is None:
        return None
    path = newest(folder)
    if path is None:
        return None
    try:
        return _load(str(path), path.stat().st_mtime)
    except OSError:
        return None


@lru_cache(maxsize=2)
def _load(path: str, mtime: float) -> Weeks | None:
    try:
        with np.load(path) as z:
            fields = {
                k[2:]: np.where(z[k] == MISSING, np.nan, z[k] / 10.0).astype(np.float32)
                for k in z.files
                if k.startswith("f_")
            }
            return Weeks(
                run=int(z["run"]),
                weeks=z["weeks"].astype(np.int64),
                lats=z["lats"].astype(np.float64),
                lons=z["lons"].astype(np.float64),
                fields=fields,
                local=bool(z["local"]),
                fetched=int(z["fetched"]),
            )
    except (OSError, ValueError, KeyError) as e:
        log.warning("long range %s unreadable: %s", path, e)
        return None


def _failed_path(folder: Path) -> Path:
    return folder / "failed.json"


def _failed(folder: Path) -> tuple[int, int] | None:
    """The run that failed last and when: (run, at)."""
    try:
        d = json.loads(_failed_path(folder).read_text())
        return int(d["run"]), int(d["at"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


def due(
    have: Weeks | None, run: int, local: bool, box: Box, failed: tuple[int, int] | None, now: int
) -> str | None:
    """Why the newest run should be fetched now, or None: not while the file holds it
    over this box; on the public API not until it's PUBLIC_EVERY_DAYS newer; and not
    again for a while after a failed try."""
    wait = RETRY_LOCAL_S if local else RETRY_PUBLIC_S
    if failed is not None and failed[0] == run and now - failed[1] < wait:
        return None
    if have is None:
        return "no run kept"
    lats, lons = grid_points(box, LOCAL_STEP if local else PUBLIC_STEP)
    same_box = np.array_equal(have.lats, lats) and np.array_equal(have.lons, lons)
    if not same_box:
        return "the box changed"
    if run <= have.run:
        return None
    if not local and run < have.run + PUBLIC_EVERY_DAYS * DAY:
        return None
    return "a newer run"


def refresh(folder: Path, box: Box, fetcher: Fetcher, now: int) -> int | None:
    """Fetch EC46's newest run over the box into the folder when it's due (`due`); drop
    older runs past KEEP. Returns the run written, or None."""
    meta = read_meta(fetcher)
    if meta is None:
        return None
    run, end = meta
    weeks = run_weeks(run, end)
    if not weeks:
        log.warning("long range: EC46 %s has no whole week", _day(run))
        return None
    local = bool(fetcher.local_url)
    why = due(load(folder), run, local, box, _failed(folder), now)
    if why is None:
        return None
    step = LOCAL_STEP if local else PUBLIC_STEP
    got = fetch(fetcher, run, weeks, box, step, now)
    if got is None:
        folder.mkdir(parents=True, exist_ok=True)
        write_atomic(_failed_path(folder), json.dumps({"run": run, "at": now}).encode())
        return None
    path = path_for(folder, run)
    save(path, got)
    with contextlib.suppress(OSError):
        _failed_path(folder).unlink()
    for old in sorted(folder.glob("ec46-*.npz"))[:-KEEP]:
        with contextlib.suppress(OSError):
            old.unlink()
    log.info(
        "long range: EC46 %s (%s), %d weeks, %d points at %g°",
        _day(run),
        why,
        len(weeks),
        got.lats.size * got.lons.size,
        step,
    )
    return run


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


class LongRangePoint(BaseModel):
    """EC46's weeks at a point: the area's pattern, from cells ~36 km across."""

    model: str = "ecmwf_ec46"
    run: int
    weeks: list[LongRangeWeek]


def _usual(mean: float | None, anom: float | None) -> float | None:
    if mean is None or anom is None:
        return None
    return round(mean - anom, 1)


def point(folder: Path | None, lat: float, lon: float, now: float) -> LongRangePoint | None:
    """The newest run's weeks not yet over at a point, or None (no file, or off it)."""
    w = load(folder)
    if w is None:
        return None
    rows = w.at(lat, lon)
    if rows is None:
        return None
    weeks = [
        LongRangeWeek(
            start=int(t),
            snow_mm=r["snow"],
            snow_usual_mm=_usual(r["snow"], r["snow_anom"]),
            t_anom_c=r["t_anom"],
            t_warmer_pct=r["t_gt0"],
            precip_mm=r["precip"],
            precip_usual_mm=_usual(r["precip"], r["precip_anom"]),
            precip_wetter_pct=r["precip_gt0"],
            msl_anom_hpa=r["msl_anom"],
        )
        for t, r in zip(w.weeks, rows, strict=True)
        if int(t) + WEEK > now
    ]
    return LongRangePoint(run=w.run, weeks=weeks) if weeks else None
