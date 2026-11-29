"""Backtest the past days behind the forecast chart against snow stations
(docs/PAST-DAY-PLAN.md, "Proving it's accurate").

Each source of the past is scored at snow stations over a stretch of past days, cut into
the forecast's day (06–18) and night (18–06) halves:

- **water** (mm): what the source says fell against the station's water (the larger of the
  gauge's catch and the pillow's gain, `analysis/past.station_water`), on halves where
  either has at least 2 mm;
- **new snow** (cm): the source's snow against the station's depth gain (each end the
  median of three hours). A deep snowpack settles a few cm a half, so the depth gain
  reads low against new snow (2025-26: about 0.5 cm per mm of water on snowy halves);
  read this score for spread more than bias. Halves count when cold enough for depth
  to tell (any hour at or below +2 °C: wet snow piles up at +1 °C, as on 26 Nov 2026 at
  Morse Lake);
- **temperature** (°C): the source's hours against the station's.

Sources so far: `model`, the app's own past days: Open-Meteo's `best_match` past at the
station's spot and elevation, split into snow and rain and turned into depth exactly as
`analysis/build._past_out` does. Stations and analyses of observations join it in later
milestones, each scored leave-one-out (a station never helps make its own past). A
source ships only where it beats the one below it.

The model's past comes from Open-Meteo's archive of its past runs, stitched (the same
data `past_days` returns): the public Historical Forecast API by default, or the
self-hosted server with --server. Stations come from NRCS AWDB, hourly.

    uv run python scripts/backtest_past.py --state WA --begin 2025-12-01 --end 2026-03-31

Responses are kept in --cache (default /tmp/backtest-past), so re-runs are instant.
"""

from __future__ import annotations

import argparse
import json
import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from snowwatch.analysis import past
from snowwatch.analysis.build import Depth, _past_out
from snowwatch.analysis.past import (
    Readings,
    StationPast,
    correct,
    halves,
    replace_water,
    station_new_snow,
    station_water,
)
from snowwatch.analysis.series import parse_point
from snowwatch.config import ForecastConfig, load_forecast_config
from snowwatch.geo import haversine_km
from snowwatch.http import Fetcher
from snowwatch.settings import REPO_ROOT
from snowwatch.sources import snotel
from snowwatch.sources.base import Request, fetch

ARCHIVE = "https://historical-forecast-api.open-meteo.com"
MODEL_HOURLY = [
    "precipitation",
    "snowfall",
    "rain",
    "showers",
    "temperature_2m",
    "relative_humidity_2m",
]
ELEMENTS = "SNWD,WTEQ,PREC,TOBS"
WET_MM = 2.0  # a half counts for water when either side has this much
SNOW_CM = 2.0  # … and for new snow
COLD_C = 2.0  # depth tells new snow only when some hour is this cold (wet snow falls near +1 °C)
NEAR = 0.25  # "close": within a quarter …
NEAR_MM, NEAR_CM = 2.0, 2.0  # … or this much


def cached(path: Path, get: Callable[[], Any]) -> Any:
    if path.exists():
        return json.loads(path.read_text())
    data = get()
    path.write_text(json.dumps(data))
    return data


@dataclass
class Station:
    triplet: str
    name: str
    lat: float
    lon: float
    elev_m: float
    utc_offset_h: float  # AWDB's hourly times are local standard time all year
    depth: Readings = field(default_factory=dict)  # cm
    swe: Readings = field(default_factory=dict)  # mm
    prec: Readings = field(default_factory=dict)  # mm, the gauge's running total
    temp: Readings = field(default_factory=dict)  # °C
    nohrsc: Readings = field(default_factory=dict)  # cm in the 24 h ending at each time


@dataclass
class Hours:
    """A source's past at a station, keyed by the hour each value ends (Open-Meteo's
    precipitation is the hour before its time stamp; temperature is at it)."""

    water: Readings = field(default_factory=dict)
    snow: Readings = field(default_factory=dict)
    temp: Readings = field(default_factory=dict)
    snow_water: Readings = field(default_factory=dict)


Source = Callable[[Station], Hours]


def station_hours(blob: Any, st: Station) -> None:
    """AWDB's hourly values into the station, metric, keyed by Unix time."""
    scale = {"SNWD": 2.54, "WTEQ": 25.4, "PREC": 25.4}
    into = {"SNWD": st.depth, "WTEQ": st.swe, "PREC": st.prec, "TOBS": st.temp}
    for s in blob or []:
        for d in s.get("data", []):
            code = d.get("stationElement", {}).get("elementCode")
            if code not in into:
                continue
            for v in d.get("values", []):
                if v.get("value") is None:
                    continue
                t = datetime.fromisoformat(v["date"]) - timedelta(hours=st.utc_offset_h)
                key = int(t.replace(tzinfo=ZoneInfo("UTC")).timestamp())
                x = float(v["value"])
                into[code][key] = (x - 32) * 5 / 9 if code == "TOBS" else x * scale[code]


def model_source(blobs: dict[str, Any], cfg: ForecastConfig) -> Source:
    """The app's past days at the station, from the model's archived past."""
    depth = Depth.of(cfg)

    def run(st: Station) -> Hours:
        point = parse_point(blobs[st.triplet])
        hours = sorted(point.get("temperature_2m"))
        if not hours:
            return Hours()
        tz = ZoneInfo("UTC")
        past, _, _ = _past_out(point, hours[0], hours[-1] + 3600, {}, tz, cfg, depth)
        if past is None:
            return Hours()
        out = Hours()
        for k, t in enumerate(past.t):
            h = int(datetime.fromisoformat(t).timestamp())
            if (w := past.water_mm[k]) is not None:
                out.water[h] = w
            if (s := past.snow_cm[k]) is not None:
                out.snow[h] = s
            if (sw := past.swe_mm[k]) is not None:
                out.snow_water[h] = sw
            if (c := past.temp_c[k]) is not None:
                out.temp[h] = c
        return out

    return run


NEIGHBOUR_KM = 15.0  # a station that may correct another's past: this close …
NEIGHBOUR_M = 500.0  # … and this near in height (the plan's numbers for map points)


def neighbour(st: Station, others: list[Station]) -> Station | None:
    """The nearest other station close enough to correct this one's past."""
    near = [
        (haversine_km(st.lat, st.lon, o.lat, o.lon), o)
        for o in others
        if o.triplet != st.triplet and abs(o.elev_m - st.elev_m) <= NEIGHBOUR_M
    ]
    near = [(d, o) for d, o in near if d <= NEIGHBOUR_KM]
    return min(near, key=lambda x: x[0])[1] if near else None


def restrict(h: Hours, keep: set[int]) -> Hours:
    """Only the hours another source covers, so sources are scored on the same halves."""
    return Hours(
        {k: v for k, v in h.water.items() if k in keep},
        {k: v for k, v in h.snow.items() if k in keep},
        {k: v for k, v in h.temp.items() if k in keep},
        {k: v for k, v in h.snow_water.items() if k in keep},
    )


def corrected_source(
    blobs: dict[str, Any],
    cfg: ForecastConfig,
    stations: list[Station],
    only_pairs: bool,
    mrms: dict[str, Readings] | None = None,
) -> Source:
    """Leave-one-out: the model's past at a station, corrected with its nearest
    neighbour (never itself). With `only_pairs` and no neighbour, nothing (so the model
    can be scored on the same stations); otherwise the model alone where there's none."""
    depth = Depth.of(cfg)
    utc = ZoneInfo("UTC")

    def model_hours(point: Any) -> tuple[list[int], Any]:
        hours = sorted(point.get("temperature_2m"))
        past, _, _ = _past_out(point, hours[0], hours[-1] + 3600, {}, utc, cfg, depth)
        return hours, past

    def run(st: Station) -> Hours:
        nb = neighbour(st, stations)
        if nb is None and only_pairs:
            return Hours()
        point = parse_point(blobs[st.triplet])
        _, past = model_hours(point)
        if past is None:
            return Hours()
        keys = [int(datetime.fromisoformat(t).timestamp()) for t in past.t]
        sw = dict(zip(keys, past.swe_mm, strict=True))
        lq = dict(zip(keys, past.rain_mm, strict=True))
        tt = dict(zip(keys, past.temp_c, strict=True))
        factors = {h: depth.hour_factor(tt.get(h)) for h in keys}
        if mrms is not None:
            sw, lq = replace_water(sw, lq, tt, mrms.get(st.triplet, {}))
        if nb is not None:
            npoint = parse_point(blobs[nb.triplet])
            _, npast = model_hours(npoint)
            nkeys = [int(datetime.fromisoformat(t).timestamp()) for t in npast.t]
            if mrms is not None:
                nsw, nlq = replace_water(
                    dict(zip(nkeys, npast.swe_mm, strict=True)),
                    dict(zip(nkeys, npast.rain_mm, strict=True)),
                    dict(zip(nkeys, npast.temp_c, strict=True)),
                    mrms.get(nb.triplet, {}),
                )
                npast.swe_mm = [nsw.get(h) for h in nkeys]
                npast.rain_mm = [nlq.get(h) for h in nkeys]
            sp = StationPast(
                elev_m=nb.elev_m,
                depth=nb.depth,
                swe=nb.swe,
                prec=nb.prec,
                temp=nb.temp,
                model_water={
                    h: (a or 0.0) + (b or 0.0)
                    for h, a, b in zip(nkeys, npast.swe_mm, npast.rain_mm, strict=True)
                },
                model_snow_water=dict(zip(nkeys, npast.swe_mm, strict=True)),
                model_temp={
                    h: v for h, v in zip(nkeys, npast.temp_c, strict=True) if v is not None
                },
                name=nb.name,
            )
            got = correct(
                keys,
                sw,
                lq,
                tt,
                point.get("relative_humidity_2m"),
                st.elev_m,
                sp,
                utc,
                cfg.physics,
                depth.hour_factor,
            )
            sw, lq, tt, factors = got.snow_water, got.liquid, got.temp, got.cm_per_mm
        out = Hours()
        for h in keys:
            a, b = sw.get(h), lq.get(h)
            if a is not None or b is not None:
                out.water[h] = (a or 0.0) + (b or 0.0)
            if a is not None:
                out.snow[h] = a * (factors.get(h) or 0.0)
                out.snow_water[h] = a
            if (c := tt.get(h)) is not None:
                out.temp[h] = c
        return restrict(out, set(mrms.get(st.triplet, {}))) if mrms is not None else out

    return run


MRMS_URL = (
    "https://noaa-mrms-pds.s3.amazonaws.com/CONUS/MultiSensor_QPE_01H_Pass2_00.00/"
    "{d:%Y%m%d}/MRMS_MultiSensor_QPE_01H_Pass2_00.00_{d:%Y%m%d-%H}0000.grib2.gz"
)


def storm_days(stations: list[Station], tz: ZoneInfo, begin: date, end: date, n: int) -> list[date]:
    """The `n` local days (06-06) with the most water across the stations."""
    scored = []
    d = begin
    while d < end:
        s0 = int(datetime.combine(d, datetime.min.time(), tzinfo=tz).timestamp()) + 6 * 3600
        got = [station_water(st.prec, st.swe, s0, s0 + 86400, st.depth, st.temp) for st in stations]
        vals = [v for v in got if v is not None]
        if vals:
            scored.append((sum(vals) / len(vals), d))
        d += timedelta(days=1)
    return sorted(d for _, d in sorted(scored, reverse=True)[:n])


def mrms_at(
    cache: Path, days: list[date], tz: ZoneInfo, stations: list[Station]
) -> dict[str, Readings]:
    """MRMS's hourly gauge-corrected radar (Pass 2) at each station, mm in the hour ending
    at each time, over each storm day's two halves. Each file is decoded once and only
    the station cells kept (cache/mrms/<stamp>.json)."""
    import gzip
    from concurrent.futures import ThreadPoolExecutor

    import gribberish  # type: ignore[import-untyped]
    import httpx
    import numpy as np

    folder = cache / "mrms"
    folder.mkdir(exist_ok=True)
    cells = {
        st.triplet: (round((54.995 - st.lat) / 0.01), round((st.lon + 129.995) / 0.01))
        for st in stations
    }
    client = httpx.Client(timeout=120)
    utc = ZoneInfo("UTC")

    def one(t: datetime) -> tuple[int, dict[str, float]]:
        path = folder / f"{t:%Y%m%d-%H}.json"
        if path.exists():
            return int(t.timestamp()), json.loads(path.read_text())
        out: dict[str, float] = {}
        for _ in range(3):
            try:
                r = client.get(MRMS_URL.format(d=t))
                if r.status_code != 200:
                    break
                msg = gribberish.parse_grib_message(gzip.decompress(r.content), 0)
                vals = np.asarray(msg.data(), dtype=np.float32).reshape(msg.metadata.grid_shape)
                for trip, (row, col) in cells.items():
                    v = float(vals[row, col])
                    if v >= 0:
                        out[trip] = v
                break
            except (httpx.HTTPError, OSError, ValueError):
                continue
        path.write_text(json.dumps(out))
        return int(t.timestamp()), out

    hours = set()
    for d in days:
        s0 = datetime.combine(d, datetime.min.time(), tzinfo=tz) + timedelta(hours=7)
        for k in range(24):
            hours.add((s0 + timedelta(hours=k)).astimezone(utc))
    data: dict[str, Readings] = {st.triplet: {} for st in stations}
    with ThreadPoolExecutor(6) as pool:
        for ts, vals in pool.map(one, sorted(hours)):
            for trip, v in vals.items():
                data[trip][ts] = v
    return data


def mrms_only(model: Source, mrms: dict[str, Readings], stations: list[Station]) -> Source:
    """The model's past with its water replaced by MRMS at the station (paired stations)."""

    def run(st: Station) -> Hours:
        if neighbour(st, stations) is None:
            return Hours()
        h = model(st)
        sw, lq = replace_water(
            {k: v for k, v in h.snow_water.items()},
            {k: (h.water.get(k) or 0.0) - (h.snow_water.get(k) or 0.0) for k in h.water},
            h.temp,
            mrms.get(st.triplet, {}),
        )
        out = Hours(temp=dict(h.temp))
        for k in set(sw) | set(lq):
            a, b = sw.get(k) or 0.0, lq.get(k) or 0.0
            out.water[k] = a + b
            out.snow_water[k] = a
            old = h.snow_water.get(k) or 0.0
            out.snow[k] = a * ((h.snow.get(k) or 0.0) / old if old > 0 else 1.0)
        return out

    return run


BC_BOX = (48.5, -126.0, 52.5, -116.0)  # south, west, north, east: the south coast and interior


def bc_stations(f: Any, cache: Path) -> list[Station]:
    """BC's snow pillows inside BC_BOX with this water year's hourly snow water, depth and
    temperature (no gauge), from the CSVs the app reads."""
    from snowwatch.sources import bc_asws

    wfs = cached(cache / "bc_stations.json", lambda: fetch(f, bc_asws.stations_request()))
    data = {}
    for el in bc_asws.ELEMENTS:
        path = cache / f"bc_{el}.csv"
        if not path.exists():
            path.write_text(f.get_text(f"{bc_asws.DATA}/{el}.csv", source="bc-asws"))
        data[el] = bc_asws.parse_wide_csv(path.read_text())
    s_, w_, n_, e_ = BC_BOX
    out = []
    for r in bc_asws.station_rows(wfs):
        if not (s_ <= r["lat"] <= n_ and w_ <= r["lon"] <= e_) or r["elev_m"] is None:
            continue
        sid = bc_asws.station_id(r["triplet"])
        st = Station(r["triplet"], r["name"], r["lat"], r["lon"], r["elev_m"], 0.0)
        for el, into in (("SW", st.swe), ("SD", st.depth), ("TA", st.temp)):
            for t, v in data[el].get(sid, []):
                into[int(datetime.fromisoformat(t).timestamp())] = v
        if st.swe:
            out.append(st)
    return out


CAPA_WCS = (
    "https://geo.weather.gc.ca/geomet?service=WCS&version=2.0.1&request=GetCoverage"
    "&coverageId=RDPA.6F_PR&format=image/tiff&subsettingCrs=EPSG:4326"
    "&subset=lat({s},{n})&subset=long({w},{e})&RESOLUTION=lat(0.09)&RESOLUTION=long(0.09)"
    "&TIME={t}"
)


def capa_at(
    cache: Path, begin: date, end: date, stations: list[Station], model: Source
) -> dict[str, Readings]:
    """CaPA (RDPA, 10 km): Environment Canada's 6 h precipitation from gauges and radar, at
    each station, spread over each window's hours as the model spread its own water there
    (evenly where the model had none). mm in the hour ending at each time."""
    import httpx

    from snowwatch.maps.geomet import read_grid

    folder = cache / "capa"
    folder.mkdir(exist_ok=True)
    client = httpx.Client(timeout=120, headers={"User-Agent": "snowwatch-backtest"})
    s_, w_, n_, e_ = BC_BOX
    utc = ZoneInfo("UTC")
    t = datetime.combine(begin, datetime.min.time(), tzinfo=utc) + timedelta(hours=6)
    stop = datetime.combine(end, datetime.min.time(), tzinfo=utc)
    totals: dict[str, dict[int, float]] = {st.triplet: {} for st in stations}
    while t <= stop:
        path = folder / f"{t:%Y%m%d%H}.tif"
        if not path.exists():
            url = CAPA_WCS.format(s=s_, n=n_, w=w_, e=e_, t=t.strftime("%Y-%m-%dT%H:%M:%SZ"))
            body = b""
            for _ in range(4):
                try:
                    r = client.get(url)
                    body = r.content if r.status_code == 200 else b""
                    break
                except httpx.HTTPError:
                    continue
            path.write_bytes(body)
        grid = read_grid(path.read_bytes()) if path.stat().st_size else None
        if grid is not None:
            rows, cols = grid.data.shape
            for st in stations:
                r_ = int((grid.lat0 - st.lat) / abs(grid.dlat))
                c_ = int((st.lon - grid.lon0) / grid.dlon)
                if 0 <= r_ < rows and 0 <= c_ < cols and (v := float(grid.data[r_, c_])) >= 0:
                    totals[st.triplet][int(t.timestamp())] = v
        t += timedelta(hours=6)
    out: dict[str, Readings] = {}
    for st in stations:
        mh = model(st).water
        hourly: Readings = {}
        for e, tot in totals[st.triplet].items():
            hours = range(e - 5 * 3600, e + 1, 3600)
            shape = [mh.get(h) or 0.0 for h in hours]
            whole = sum(shape)
            for h, w in zip(hours, shape, strict=True):
                hourly[h] = tot * (w / whole if whole > 0 else 1 / 6)
        out[st.triplet] = hourly
    return out


def model_where_paired(model: Source, stations: list[Station]) -> Source:
    """The model alone, at the stations that have a neighbour: the fair comparison."""

    def run(st: Station) -> Hours:
        return model(st) if neighbour(st, stations) else Hours()

    return run


def total(series: Readings, start: int, end: int) -> float | None:
    """The sum over the hours ending after `start` up to `end`; None when any is missing."""
    got = [series.get(h) for h in range(start + 3600, end + 1, 3600)]
    return None if any(v is None for v in got) else sum(v or 0.0 for v in got)


STORM_MM = 10.0  # a half the station caught this much in: a storm


@dataclass
class Score:
    phase: list[bool] = field(default_factory=list)  # snow or rain called right
    nohrsc: list[tuple[float, float]] = field(default_factory=list)  # (source, NOHRSC) cm, 24 h
    water: list[tuple[float, float]] = field(default_factory=list)  # (source, station)
    snow: list[tuple[float, float]] = field(default_factory=list)
    temp: list[float] = field(default_factory=list)  # source − station, hourly

    def add(self, other: Score) -> None:
        self.nohrsc += other.nohrsc
        self.phase += other.phase
        self.water += other.water
        self.snow += other.snow
        self.temp += other.temp


def score(st: Station, got: Hours, tz: ZoneInfo, begin: int, end: int) -> Score:
    out = Score()
    own = StationPast(st.elev_m, st.depth, st.swe, st.prec, st.temp, {}, {}, {})
    for s, e in halves(begin, end, tz):
        said = past._phase(own, s, e)
        wet, snowy = total(got.water, s, e), total(got.snow_water, s, e)
        if said and wet and wet >= WET_MM and snowy is not None:
            out.phase.append((snowy / wet >= 0.5) == (said == "snow"))
        obs_w = station_water(st.prec, st.swe, s, e, st.depth, st.temp)
        src_w = total(got.water, s, e)
        if obs_w is not None and src_w is not None and max(obs_w, src_w) >= WET_MM:
            out.water.append((src_w, obs_w))
        temps = [v for h in range(s, e + 1, 3600) if (v := st.temp.get(h)) is not None]
        cold = bool(temps) and min(temps) <= COLD_C
        obs_s = station_new_snow(st.depth, s, e)
        src_s = total(got.snow, s, e)
        if cold and obs_s is not None and src_s is not None and max(obs_s, src_s) >= SNOW_CM:
            out.snow.append((src_s, obs_s))
    for h, v in got.temp.items():
        if begin <= h < end and (o := st.temp.get(h)) is not None and -45 <= o <= 35:
            out.temp.append(v - o)
    # New snow against NOHRSC's 24 h snowfall analysis (observers' snow boards, stations
    # and radar): the check depth gain can't be, as a snowpack settles.
    for e, analysed in st.nohrsc.items():
        if begin <= e - 86400 and e <= end:
            src = total(got.snow, e - 86400, e)
            if src is not None and max(src, analysed) >= SNOW_CM:
                out.nohrsc.append((src, analysed))
    return out


NOHRSC_BASE = "https://www.nohrsc.noaa.gov/snowfall_v2/data"


def nohrsc_days(cache: Path, begin: date, end: date, stations: list[Station]) -> None:
    """NOHRSC's 24 h snowfall ending 12 UTC each day, at each station (cm)."""
    import httpx

    from snowwatch.maps.geomet import read_grid

    client = httpx.Client(timeout=120, headers={"User-Agent": "snowwatch-backtest"})
    folder = cache / "nohrsc"
    folder.mkdir(exist_ok=True)
    d = begin + timedelta(days=1)
    while d <= end:
        name = f"sfav2_CONUS_24h_{d:%Y%m%d}12.tif"
        path = folder / name
        if not path.exists():
            body = b""
            for _ in range(3):
                try:
                    r = client.get(f"{NOHRSC_BASE}/{d:%Y%m}/{name}")
                    body = r.content if r.status_code == 200 else b""
                    break
                except httpx.HTTPError:
                    continue
            path.write_bytes(body or b"")
        grid = read_grid(path.read_bytes()) if path.stat().st_size else None
        if grid is not None:
            e = int(datetime(d.year, d.month, d.day, 12, tzinfo=ZoneInfo("UTC")).timestamp())
            rows, cols = grid.data.shape
            for st in stations:
                r = int((grid.lat0 - st.lat) / abs(grid.dlat))
                c = int((st.lon - grid.lon0) / grid.dlon)
                if 0 <= r < rows and 0 <= c < cols and (v := float(grid.data[r, c])) > -1:
                    st.nohrsc[e] = v * 2.54
        d += timedelta(days=1)


def describe(pairs: list[tuple[float, float]], near: float) -> str:
    """n, the total's bias, the mean error, and how often it was close."""
    if not pairs:
        return f"{0:>4} {'':>7} {'':>7} {'':>6}"
    src = sum(p[0] for p in pairs)
    obs = sum(p[1] for p in pairs)
    bias = f"{(src - obs) / obs * 100:+.0f}%" if obs else "–"
    mae = statistics.fmean(abs(a - b) for a, b in pairs)
    close = sum(1 for a, b in pairs if abs(a - b) <= max(near, NEAR * b)) / len(pairs)
    return f"{len(pairs):>4} {bias:>7} {mae:>7.1f} {close * 100:>5.0f}%"


def temp_text(errs: list[float]) -> str:
    if not errs:
        return f"{'':>6} {'':>6}"
    return f"{statistics.fmean(errs):+6.1f} {statistics.fmean(abs(e) for e in errs):6.1f}"


def depth_vs_nohrsc(st: Station) -> list[tuple[float, float]]:
    """The station's own depth gain against NOHRSC, the same 24 h windows."""
    out = []
    for e, analysed in st.nohrsc.items():
        g = station_new_snow(st.depth, e - 86400, e)
        if g is not None and max(g, analysed) >= SNOW_CM:
            out.append((g, analysed))
    return out


def phase_text(sc: Score) -> str:
    """How often the source had snow or rain where the station's snowpack showed it."""
    if not sc.phase:
        return f"{0:>4} {'':>6}"
    return f"{len(sc.phase):>4} {sum(sc.phase) / len(sc.phase) * 100:>5.0f}%"


def storms(sc: Score) -> str:
    """Water on the halves the station caught at least STORM_MM in: there AWDB's 0.1 in
    (2.5 mm) steps don't decide the score."""
    return describe([p for p in sc.water if p[1] >= STORM_MM], NEAR_MM)


HEAD = (
    f"{'':28} {'water: n':>8} {'bias':>7} {'MAE mm':>7} {'close':>6}"
    f" {'snow: n':>8} {'bias':>7} {'MAE cm':>7} {'close':>6}  {'temp bias':>9} {'MAE °C':>6}"
)


def row(name: str, sc: Score) -> str:
    return (
        f"{name[:28]:28} {describe(sc.water, NEAR_MM):>31}"
        f" {describe(sc.snow, NEAR_CM):>32}  {temp_text(sc.temp):>16}"
    )


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--state", default="WA", help="every SNOTEL station in this state")
    p.add_argument("--stations", nargs="*", help="these triplets instead, e.g. 642:WA:SNTL")
    p.add_argument("--min-elev-m", type=float, default=900, help="leave out lower stations")
    p.add_argument("--begin", type=date.fromisoformat, required=True)
    p.add_argument("--end", type=date.fromisoformat, required=True)
    p.add_argument("--tz", default="America/Los_Angeles", help="where the halves are cut")
    p.add_argument("--server", help="a self-hosted Open-Meteo server instead of the archive")
    p.add_argument("--cache", type=Path, default=Path("/tmp/backtest-past"))
    p.add_argument("--out", type=Path, help="also write the tables here")
    p.add_argument("--ratio-window", type=int, help="hours the station ratio is taken over")
    p.add_argument("--neighbour-km", type=float, help="how close a correcting station must be")
    p.add_argument("--no-light", action="store_true", help="no light-snow floor above the station")
    p.add_argument("--nohrsc", action="store_true", help="also score new snow against NOHRSC")
    p.add_argument("--mrms", type=int, metavar="DAYS", help="also score MRMS on the stormiest days")
    p.add_argument(
        "--bc", action="store_true", help="BC's snow pillows (this water year), and CaPA"
    )
    args = p.parse_args()
    args.cache.mkdir(parents=True, exist_ok=True)
    global NEIGHBOUR_KM
    if args.ratio_window:
        past.RATIO_WINDOW_H = args.ratio_window
    if args.neighbour_km:
        NEIGHBOUR_KM = args.neighbour_km
    if args.no_light:
        past.LIGHT_GAIN_CM = float("inf")
    cfg = load_forecast_config(REPO_ROOT / "config" / "forecast.yaml")
    tz = ZoneInfo(args.tz)
    model_url = f"{(args.server or ARCHIVE).rstrip('/')}/v1/forecast"
    span = f"{args.begin}_{args.end}"

    with Fetcher(user_agent="snowwatch-backtest", tries=3, timeout_s=300) as f:
        states = sorted({t.split(":")[1] for t in args.stations}) if args.stations else [args.state]
        meta: dict[str, dict[str, Any]] = {}
        for state in [] if args.bc else states:
            blob = cached(
                args.cache / f"stations_{state}.json",
                lambda state=state: fetch(f, snotel.stations_request(state)),
            )
            meta |= {s["stationTriplet"]: s for s in blob if isinstance(s, dict)}
        wanted = args.stations or sorted(meta)
        stations: list[Station] = []
        for trip in wanted:
            m = meta.get(trip)
            if not m or m.get("elevation") is None or m.get("latitude") is None:
                continue
            elev = float(m["elevation"]) * 0.3048
            if elev < args.min_elev_m:
                continue
            st = Station(
                trip,
                m.get("name") or trip,
                float(m["latitude"]),
                float(m["longitude"]),
                elev,
                float(m.get("dataTimeZone") or -8),
            )
            key = trip.replace(":", "_")
            req = Request(
                "snotel_hourly",
                snotel.SOURCE,
                f"{snotel.BASE}/data",
                {
                    "stationTriplets": trip,
                    "elements": ELEMENTS,
                    "duration": "HOURLY",
                    "beginDate": f"{args.begin.isoformat()} 00:00",
                    "endDate": f"{args.end.isoformat()} 23:59",
                },
            )
            station_hours(
                cached(args.cache / f"{key}_hourly_{span}.json", lambda r=req: fetch(f, r)), st
            )
            if st.prec or st.swe:
                stations.append(st)
        if args.bc:
            stations = [st for st in bc_stations(f, args.cache) if st.elev_m >= args.min_elev_m]
        print(f"{len(stations)} stations with hourly snow water or precipitation")

        blobs: dict[str, Any] = {}
        for st in stations:
            params = {
                "latitude": f"{st.lat}",
                "longitude": f"{st.lon}",
                "elevation": f"{st.elev_m:.0f}",
                "models": "best_match",
                "hourly": ",".join(MODEL_HOURLY),
                "timeformat": "unixtime",
                "start_date": args.begin.isoformat(),
                "end_date": args.end.isoformat(),
            }
            key = st.triplet.replace(":", "_")
            blobs[st.triplet] = cached(
                args.cache / f"{key}_model_{span}.json",
                lambda params=params: f.get_json(model_url, params, source="backtest"),
            )

    model = model_source(blobs, cfg)
    if args.nohrsc:
        nohrsc_days(args.cache, args.begin, args.end, stations)
    mrms = None
    if args.mrms:
        days = storm_days(stations, tz, args.begin, args.end, args.mrms)
        print("storm days:", ", ".join(d.isoformat() for d in days))
        mrms = mrms_at(args.cache, days, tz, stations)
    capa = capa_at(args.cache, args.begin, args.end, stations, model) if args.bc else None
    sources: dict[str, Source] = {
        "model": model,
        "model, paired stations": model_where_paired(model, stations),
        "+ neighbour station": corrected_source(blobs, cfg, stations, only_pairs=True),
    }
    if capa is not None:
        sources |= {
            "CaPA alone (paired)": mrms_only(model, capa, stations),
            "CaPA + neighbour station": corrected_source(blobs, cfg, stations, True, capa),
        }
    if mrms is not None:
        m = mrms

        def on_storms(src: Source) -> Source:
            return lambda st: restrict(src(st), set(m.get(st.triplet, {})))

        sources |= {
            "model, storm days (paired)": on_storms(model_where_paired(model, stations)),
            "model + neighbour, storm days": on_storms(
                corrected_source(blobs, cfg, stations, only_pairs=True)
            ),
            "MRMS, storm days (paired)": on_storms(mrms_only(model, m, stations)),
            "MRMS + neighbour station": corrected_source(blobs, cfg, stations, True, m),
        }
    begin = int(datetime.combine(args.begin, datetime.min.time(), tzinfo=tz).timestamp())
    end = int(datetime.combine(args.end, datetime.min.time(), tzinfo=tz).timestamp())
    lines = [
        f"Past days against {len(stations)} snow stations, {args.begin} to {args.end}"
        f" (halves cut in {args.tz}). Ratio over {past.RATIO_WINDOW_H} h,"
        f" neighbours within {NEIGHBOUR_KM:g} km.",
        "water: halves with ≥ 2 mm either side; snow: depth gain on cold halves;"
        " close: within 25 % or 2 mm / 2 cm. temp: against SNOTEL thermometers, which"
        " ice up in storms (Morse Lake, 27 Nov 2026), so not a fair judge.",
        "",
        HEAD,
    ]
    per_station: dict[str, list[str]] = {name: [] for name in sources}
    nohrsc_lines: list[str] = []
    storm_lines = [
        "",
        f"Storm halves (station ≥ {STORM_MM:g} mm):",
        f"{'':28} {'water: n':>8} {'bias':>7} {'MAE mm':>7} {'close':>6}",
    ]
    for name, src in sources.items():
        overall = Score()
        for st in stations:
            sc = score(st, src(st), tz, begin, end)
            overall.add(sc)
            per_station[name].append(row(f"{st.name} ({st.elev_m:.0f} m)", sc))
        lines.append(row(f"{name}: all stations", overall))
        storm_lines.append(f"{name[:28]:28} {storms(overall):>31}   {phase_text(overall)}")
        nohrsc_lines.append(f"{name[:28]:28} {describe(overall.nohrsc, NEAR_CM):>31}")
    lines += storm_lines
    if args.nohrsc:
        lines += [
            "",
            "New snow over 24 h (12-12 UTC) against NOHRSC's snowfall analysis, cm:",
            f"{'':28} {'snow: n':>8} {'bias':>7} {'MAE cm':>7} {'close':>6}",
            *nohrsc_lines,
            f"{'station depth gain':28} "
            f"{describe([p for st in stations for p in depth_vs_nohrsc(st)], NEAR_CM):>31}",
        ]
    for name, rows in per_station.items():
        lines += ["", f"{name}, by station:", HEAD, *rows]
    text = "\n".join(lines)
    print(text)
    if args.out:
        args.out.write_text(text + "\n")


if __name__ == "__main__":
    main()
