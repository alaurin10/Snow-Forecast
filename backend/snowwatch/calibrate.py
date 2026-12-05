"""Learning from history (docs/OPEN-METEO-PLAN.md, milestone 5).

Each location's snow station and each model's past forecasts at the station's own spot
and elevation give, per model and part of the winter, how far its amounts run high or
low there and how close it tends to be:

1. **Station history** (`obs_history`): SNOTEL's daily readings (snow water, the
   season's precipitation, depth) and BC's daily snow-pillow archive (snow water at
   16:00 UTC), November to April of every season since 2021.
2. **Model history** (`model_history`): each model's precipitation and snow water over
   each of the station's days. Two kinds:
   - `archive`: the self-hosted server's history, asked with `start_date`/`end_date`,
     one request per model per season. It is the start of each model run stitched
     together (short range), so it shows a model's consistent bias in amounts, not its
     day-5 skill. The seamless models' history is their short-range part (HRRR for GFS
     in the US, HRDPS for GEM where it reaches), so their longer range is learnt from
     their global model too (`LONG_RANGE`: GFS, GEM, ICON global).
   - `run`: a true day-ahead forecast (lead ~14–38 h), asked with `run=` from the
     model runs the public data keeps (~3 months). Preferred where both exist; the
     record of them grows a week at a time.
3. **Skill** (`model_skill`), per (location, model, months): on wet days (either side
   ≥ 1 mm), the multiplicative bias (forecast ÷ observed water), the mean absolute
   error before and after taking it out, the hit rate on big days (≥ 12.7 mm), and
   the sample sizes. From those: the bias factor (pulled toward 1 while wet days are
   few; a part of the winter pulled toward the whole) and a weight from the inverse
   relative error (pulled toward equal while the sample is small).

The observed water for a day is the larger of the gauge's catch and the pillow's
snow-water gain (gauges under-catch windy snow; the pillow misses rain that runs off).
Where there's no gauge (BC), only days the models call snow (their median share of
snow ≥ 80 %) count, so a rain day's runoff isn't scored as a model's excess.
"""

from __future__ import annotations

import logging
import math
import sqlite3
import statistics
from collections import defaultdict
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from snowwatch.analysis.consensus import (
    ALL_MONTHS,
    LONG_RANGE,
    MONTHS,
    Calibration,
    months_key,
    weighted_median,
)
from snowwatch.config import ForecastConfig
from snowwatch.geo import haversine_km
from snowwatch.http import Fetcher, FetchError
from snowwatch.models import Location
from snowwatch.sources import bc_asws, snotel
from snowwatch.sources.openmeteo import FORECAST_URL
from snowwatch.store import repo

log = logging.getLogger("snowwatch.calibrate")

SOURCE = "calibrate"
FIRST_SEASON = 2021  # 2021–22: the oldest season the server's GFS 0.11° covers fully
WINTER_MONTHS = (11, 12, 1, 2, 3, 4)
ALL = ALL_MONTHS
RUN_DAYS = 85  # the public data keeps ~3 months of runs
RUN_LEAD_H = 12  # a day's run is the last 6-hourly one at least this long before it starts
MAX_RUN_REQUESTS = 400  # per station and pass: a first pass fills the rest next time
WET_MM = 1.0
BIG_MM = 12.7
SNOW_SHARE = 0.8  # without a gauge, only days the model calls snow count
GAUGE_FAULT_MM = -5.0
SHRINK_DAYS = 20.0  # wet days at which a factor or weight is halfway to its own value
MIN_WATER_MM = 20.0  # observed water on wet days below this: no bias worked out
FACTOR_MIN, FACTOR_MAX = 0.6, 1.6
SNOWFALL_CM_PER_MM = 0.7  # Open-Meteo's snowfall is snow water × 0.7


def is_bc(station: str) -> bool:
    return bc_asws.is_bc(station)


def day_start_hour(station: str, tz: str | None) -> int:
    """The UTC hour the station's day starts: 16:00 for BC's daily archive, local
    standard midnight for SNOTEL (its daily readings)."""
    if is_bc(station):
        return bc_asws.ARCHIVE_HOUR_UTC
    jan = datetime(2026, 1, 15, 12, tzinfo=ZoneInfo(tz or "America/Los_Angeles"))
    offset = jan.utcoffset() or timedelta(0)
    return int(-offset.total_seconds() // 3600) % 24


def history_models(cfg: ForecastConfig, country: str) -> list[str]:
    """Every model asked for at a location's station: the location's own and the
    seamless models' global ones."""
    out: list[str] = []
    for m in cfg.models_for(country):
        for name in (m, LONG_RANGE.get(m)):
            if name and name not in out:
                out.append(name)
    return out


def seasons(today: date) -> list[tuple[date, date]]:
    """(1 Nov, 30 Apr) of each season since FIRST_SEASON, the last cut two days back (later
    days hold forecast hours, not history yet)."""
    out = []
    last = today.year if today.month >= 11 else today.year - 1
    for y in range(FIRST_SEASON, last + 1):
        begin, end = date(y, 11, 1), min(date(y + 1, 4, 30), today - timedelta(days=2))
        if begin <= end:
            out.append((begin, end))
    return out


# --- Observations ---------------------------------------------------------------------


def snotel_rows(
    blob: Any, triplet: str
) -> list[tuple[str, float | None, float | None, float | None]]:
    """(date, snow water, season precipitation, depth) at the start of each day."""
    s = snotel.parse_snotel(triplet, blob, [])
    return [(d.date, d.swe_mm, d.precip_mm, d.depth_cm) for d in s.daily]


def bc_rows(
    texts: Iterable[str], station: str, since: str = f"{FIRST_SEASON}-10-31"
) -> list[tuple[str, float | None, None, None]]:
    """(date, snow water at 16:00 UTC, -, -) from BC's archive and current CSVs, from
    `since` (the archive goes back to the 1960s; the models' history to 2021)."""
    sid = bc_asws.station_id(station)
    by: dict[str, float] = {}
    for text in texts:
        series = bc_asws.parse_wide_csv(text, keep=[sid]).get(sid, [])
        for d, v in bc_asws.daily_readings(series).items():
            if d >= since:
                by.setdefault(d, v)
    return [(d, v, None, None) for d, v in sorted(by.items())]


def save_obs(conn: sqlite3.Connection, station: str, rows: Iterable[Sequence[Any]]) -> int:
    values = [(station, *r) for r in rows]
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO obs_history (station, date, swe_mm, precip_mm, depth_cm) "
            "VALUES (?, ?, ?, ?, ?)",
            values,
        )
    return len(values)


@dataclass(frozen=True)
class ObsDay:
    water_mm: float  # max(gauge catch, snow-water gain), ≥ 0
    gauge: bool  # the gauge's catch was known


def observed(conn: sqlite3.Connection, station: str) -> dict[str, ObsDay]:
    """Each day's observed water: the next day's reading less this day's."""
    rows = {
        r["date"]: r
        for r in conn.execute(
            "SELECT date, swe_mm, precip_mm FROM obs_history WHERE station = ?", (station,)
        )
    }
    out: dict[str, ObsDay] = {}
    for d, r in rows.items():
        nxt = rows.get((date.fromisoformat(d) + timedelta(days=1)).isoformat())
        if nxt is None:
            continue
        gain = catch = None
        if r["swe_mm"] is not None and nxt["swe_mm"] is not None:
            gain = max(0.0, nxt["swe_mm"] - r["swe_mm"])
        if r["precip_mm"] is not None and nxt["precip_mm"] is not None:
            diff = nxt["precip_mm"] - r["precip_mm"]
            catch = None if diff < GAUGE_FAULT_MM else max(0.0, diff)
        if gain is None and catch is None:
            continue
        out[d] = ObsDay(max(gain or 0.0, catch or 0.0), catch is not None)
    return out


# --- Model history --------------------------------------------------------------------


def day_sums(data: Mapping[str, Any], start_h: int) -> dict[str, tuple[float | None, float | None]]:
    """{date: (precipitation, snow water)} for whole days starting at `start_h` UTC.
    An hourly value at t is the hour before t, so a day holds start+1 h … start+24 h."""
    h = data.get("hourly") or {}
    times = h.get("time") or []
    precip = h.get("precipitation") or [None] * len(times)
    snow = h.get("snowfall") or [None] * len(times)
    acc: dict[str, list[Any]] = defaultdict(lambda: [0.0, 0.0, 0, 0])
    for t, p, s in zip(times, precip, snow, strict=False):
        start = datetime.fromtimestamp(int(t) - 3600, UTC) - timedelta(hours=start_h)
        a = acc[start.date().isoformat()]
        if p is not None:
            a[0] += p
            a[2] += 1
        if s is not None:
            a[1] += s / SNOWFALL_CM_PER_MM
            a[3] += 1
    return {
        d: (round(p, 2) if n == 24 else None, round(s, 2) if m == 24 else None)
        for d, (p, s, n, m) in acc.items()
        if n == 24 or m == 24
    }


def _params(st: Station, model: str) -> dict[str, str]:
    return {
        "latitude": f"{st.lat:g}",
        "longitude": f"{st.lon:g}",
        "elevation": f"{st.elev_m:.0f}",
        "models": model,
        "hourly": "precipitation,snowfall",
        "timeformat": "unixtime",
    }


def archive_request(st: Station, model: str, begin: date, end: date) -> dict[str, str]:
    """A season of one model's history at the station (GMT, a day either side so every
    station day is whole)."""
    return {
        **_params(st, model),
        "start_date": (begin - timedelta(days=1)).isoformat(),
        "end_date": (end + timedelta(days=1)).isoformat(),
    }


def run_for(day: date, start_h: int) -> datetime:
    """The model run a station day's day-ahead forecast comes from: the last 6-hourly
    run at least RUN_LEAD_H before the day starts (the scorecard's forecast is the
    last run issued before the day began)."""
    start = datetime(day.year, day.month, day.day, start_h, tzinfo=UTC)
    t = start - timedelta(hours=RUN_LEAD_H)
    return t.replace(hour=t.hour - t.hour % 6, minute=0, second=0, microsecond=0)


def run_request(st: Station, model: str, run: datetime) -> dict[str, str]:
    return {**_params(st, model), "run": run.strftime("%Y-%m-%dT%H:%M"), "forecast_days": "3"}


def save_model(
    conn: sqlite3.Connection,
    station: str,
    model: str,
    kind: str,
    sums: Mapping[str, tuple[float | None, float | None]],
    days: tuple[str, str] = ("", "9999"),
) -> int:
    """Store the days from days[0] to days[1] (ISO dates, inclusive)."""
    values = [
        (station, model, d, kind, p, s)
        for d, (p, s) in sums.items()
        if days[0] <= d <= days[1] and (p is not None or s is not None)
    ]
    with conn:
        conn.executemany(
            "INSERT OR REPLACE INTO model_history "
            "(station, model, date, kind, precip_mm, snow_mm) VALUES (?, ?, ?, ?, ?, ?)",
            values,
        )
    return len(values)


def model_days(
    conn: sqlite3.Connection, station: str
) -> dict[str, dict[str, tuple[float | None, float | None, str]]]:
    """{model: {date: (precipitation, snow water, kind)}}, a run's day-ahead forecast
    over the archive's where both exist."""
    out: dict[str, dict[str, tuple[float | None, float | None, str]]] = defaultdict(dict)
    for r in conn.execute(
        "SELECT model, date, kind, precip_mm, snow_mm FROM model_history WHERE station = ? "
        "AND kind != 'empty' "
        "ORDER BY kind",  # archive before run: a run overwrites
        (station,),
    ):
        out[r["model"]][r["date"]] = (r["precip_mm"], r["snow_mm"], r["kind"])
    return out


# --- Skill ----------------------------------------------------------------------------


@dataclass
class Skill:
    model: str
    months: str
    n_days: int = 0
    n_wet: int = 0
    n_run: int = 0
    bias: float | None = None
    mae_mm: float | None = None
    mae_cal_mm: float | None = None
    hit_rate: float | None = None
    factor: float = 1.0
    weight: float = 1.0
    first_day: str | None = None
    last_day: str | None = None
    rel_mae: float | None = field(default=None, repr=False)


def snow_days(
    history: Mapping[str, Mapping[str, tuple[float | None, float | None, str]]],
) -> set[str]:
    """Days the models call snow: the median share of snow in their precipitation is at
    least SNOW_SHARE, among at least two models with snowfall (GFS and ECMWF have none in
    some seasons' history)."""
    shares: dict[str, list[float]] = defaultdict(list)
    for days in history.values():
        for d, (p, s, _) in days.items():
            if p is not None and s is not None and p >= WET_MM:
                shares[d].append(min(1.0, s / p))
    return {d for d, v in shares.items() if len(v) >= 2 and statistics.median(v) >= SNOW_SHARE}


def pairs(
    obs: Mapping[str, ObsDay],
    days: Mapping[str, tuple[float | None, float | None, str]],
    snowy: set[str] | None = None,
) -> list[tuple[str, float, float, str]]:
    """(date, forecast water, observed water, kind) for the winter days both have.
    Without a gauge (BC), only the days the models call snow (`snowy`)."""
    out = []
    for d, (p, _, kind) in sorted(days.items()):
        o = obs.get(d)
        if p is None or o is None or int(d[5:7]) not in WINTER_MONTHS:
            continue
        if not o.gauge and (snowy is None or d not in snowy):
            continue
        out.append((d, p, o.water_mm, kind))
    return out


def _shrink(log_value: float, toward: float, n: float) -> float:
    return toward + (log_value - toward) * n / (n + SHRINK_DAYS)


def clamp_factor(f: float) -> float:
    return min(FACTOR_MAX, max(FACTOR_MIN, f))


def skill_of(
    model: str, months: str, ps: Sequence[tuple[str, float, float, str]], toward: float = 1.0
) -> Skill:
    """One model's record over these days. `toward`: the factor a small sample is
    pulled toward (1, or the whole winter's for a part of it)."""
    sk = Skill(model, months, n_days=len(ps))
    if ps:
        sk.first_day, sk.last_day = ps[0][0], ps[-1][0]
    wet = [(f, o, k) for _, f, o, k in ps if f >= WET_MM or o >= WET_MM]
    sk.n_wet = len(wet)
    sk.n_run = sum(1 for _, _, k in wet if k == "run")
    if not wet:
        sk.factor = clamp_factor(toward)
        return sk
    fsum, osum = sum(f for f, _, _ in wet), sum(o for _, o, _ in wet)
    sk.mae_mm = sum(abs(f - o) for f, o, _ in wet) / len(wet)
    big = [(f, o) for f, o, _ in wet if o >= BIG_MM]
    if big:
        sk.hit_rate = sum(1 for f, _ in big if f >= BIG_MM) / len(big)
    if osum >= MIN_WATER_MM and fsum > 0:
        sk.bias = fsum / osum
        sk.factor = clamp_factor(
            math.exp(_shrink(math.log(1 / sk.bias), math.log(toward), len(wet)))
        )
    else:
        sk.factor = clamp_factor(toward)
    sk.mae_cal_mm = sum(abs(f * sk.factor - o) for f, o, _ in wet) / len(wet)
    if osum > 0:
        sk.rel_mae = sk.mae_cal_mm / (osum / len(wet))
    return sk


def weigh(skills: Sequence[Skill]) -> None:
    """Weights from the inverse relative error after the bias is taken out, scaled to a
    mean of 1 over the models, each pulled toward 1 while its wet days are few."""
    inv = {id(s): 1 / s.rel_mae for s in skills if s.rel_mae}
    if not inv:
        return
    mean_inv = sum(inv.values()) / len(inv)
    for s in skills:
        raw = inv.get(id(s), mean_inv) / mean_inv
        s.weight = round(math.exp(_shrink(math.log(raw), 0.0, s.n_wet)), 3)


def skills_for(
    obs: Mapping[str, ObsDay],
    history: Mapping[str, Mapping[str, tuple[float | None, float | None, str]]],
    models: Sequence[str],
) -> list[Skill]:
    """Every model's record over the whole winter and each part of it."""
    out: list[Skill] = []
    by_months: dict[str, list[Skill]] = defaultdict(list)
    snowy = snow_days(history)
    for m in models:
        ps = pairs(obs, history.get(m, {}), snowy)
        whole = skill_of(m, ALL, ps)
        by_months[ALL].append(whole)
        for key, ms in MONTHS.items():
            part = [p for p in ps if int(p[0][5:7]) in ms]
            by_months[key].append(skill_of(m, key, part, toward=whole.factor))
    for group in by_months.values():
        weigh([s for s in group if s.n_days])
        out += group
    return out


def save_skill(
    conn: sqlite3.Connection, location_id: str, station: str, skills: Iterable[Skill]
) -> int:
    now = datetime.now(UTC).isoformat(timespec="seconds")

    def r(v: float | None, nd: int = 3) -> float | None:
        return None if v is None else round(v, nd)

    rows = [
        (
            location_id,
            s.model,
            s.months,
            station,
            s.n_days,
            s.n_wet,
            s.n_run,
            r(s.bias),
            r(s.mae_mm, 2),
            r(s.mae_cal_mm, 2),
            r(s.hit_rate),
            round(s.factor, 3),
            s.weight,
            s.first_day,
            s.last_day,
            now,
        )
        for s in skills
        if s.n_days
    ]
    with conn:
        conn.execute("DELETE FROM model_skill WHERE location_id = ?", (location_id,))
        conn.executemany(
            "INSERT INTO model_skill (location_id, model, months, station, n_days, n_wet, "
            "n_run, bias, mae_mm, mae_cal_mm, hit_rate, factor, weight, first_day, last_day, "
            "updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
    return len(rows)


def load_skill(conn: sqlite3.Connection, location_id: str) -> list[dict[str, Any]]:
    return [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM model_skill WHERE location_id = ? ORDER BY model, months",
            (location_id,),
        )
    ]


def calibration_for(conn: sqlite3.Connection, location_id: str) -> Calibration | None:
    """A location's model factors and weights (milestone 5), or None before it has
    been calibrated."""
    try:
        rows = conn.execute(
            "SELECT k.model, k.months, k.factor, k.weight, k.station, s.name AS station_name "
            "FROM model_skill k LEFT JOIN snotel_stations s ON s.triplet = k.station "
            "WHERE k.location_id = ? AND k.n_days > 0",
            (location_id,),
        ).fetchall()
    except sqlite3.OperationalError:  # not migrated yet
        return None
    if not rows:
        return None
    return Calibration(
        skill={(r["model"], r["months"]): (r["factor"], r["weight"]) for r in rows},
        station=rows[0]["station"],
        station_name=rows[0]["station_name"],
    )


SPOT_KM = 15.0  # a spot uses a calibrated location's factors when its station is this close…
SPOT_ELEV_M = 300.0  # …and this near the spot's elevation


def spot_calibration(
    conn: sqlite3.Connection, locations: Iterable[Location], lat: float, lon: float, elev_m: float
) -> Calibration | None:
    """For a spot (milestone 5, `spots.calibration`): the calibration of the location
    whose station is nearest, if within SPOT_KM and SPOT_ELEV_M of the spot."""
    best: tuple[float, Location] | None = None
    for loc in locations:
        if not loc.snotel:
            continue
        meta = repo.station_meta(conn, loc.snotel)
        if meta is None or meta.get("latitude") is None or meta.get("elevation") is None:
            continue
        km = haversine_km(lat, lon, float(meta["latitude"]), float(meta["longitude"]))
        if km > SPOT_KM or abs(float(meta["elevation"]) * 0.3048 - elev_m) > SPOT_ELEV_M:
            continue
        if best is None or km < best[0]:
            best = (km, loc)
    if best is None:
        return None
    cal = calibration_for(conn, best[1].id)
    if cal is None:
        return None
    return replace(cal, location_id=best[1].id, location_name=best[1].name, km=round(best[0], 1))


# --- Fetching -------------------------------------------------------------------------


@dataclass(frozen=True)
class Station:
    triplet: str
    lat: float
    lon: float
    elev_m: float
    start_h: int  # the UTC hour its day starts


def station_for(conn: sqlite3.Connection, fetcher: Fetcher, loc: Location) -> Station | None:
    """The location's station and where it is (from the stations table, fetched once
    if missing)."""
    if not loc.snotel:
        return None
    meta = repo.station_meta(conn, loc.snotel)
    if meta is None:
        if is_bc(loc.snotel):
            req = bc_asws.stations_request()
            wfs = fetcher.get_json(req.url, req.params, source=req.source)
            repo.save_station_rows(conn, bc_asws.station_rows(wfs))
        else:
            req = snotel.stations_request(loc.snotel.split(":")[1])
            repo.save_stations(conn, fetcher.get_json(req.url, req.params, source=req.source))
        meta = repo.station_meta(conn, loc.snotel)
    if meta is None or meta.get("latitude") is None or meta.get("elevation") is None:
        return None
    return Station(
        loc.snotel,
        float(meta["latitude"]),
        float(meta["longitude"]),
        float(meta["elevation"]) * 0.3048,
        day_start_hour(loc.snotel, loc.tz),
    )


@dataclass
class Result:
    location_id: str
    station: str | None = None
    obs_days: int = 0
    archive_days: int = 0
    run_days: int = 0
    requests: int = 0
    skills: list[Skill] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


class BcCache:
    """BC's daily archive and current CSV, fetched once per pass for every BC station."""

    def __init__(self, fetcher: Fetcher) -> None:
        self.fetcher = fetcher
        self.texts: list[str] | None = None

    def get(self) -> list[str]:
        if self.texts is None:
            self.texts = [
                self.fetcher.get_text(bc_asws.daily_archive_request().url, source=bc_asws.SOURCE),
                self.fetcher.get_text(bc_asws.csv_request("SW").url, source=bc_asws.SOURCE),
            ]
        return self.texts


def _have_archive(
    conn: sqlite3.Connection, station: str, model: str, begin: date, end: date
) -> bool:
    """A finished season is fetched once: it's there if any day of it is, or if it was
    asked for and came back empty (a model that didn't reach back that far)."""
    row = conn.execute(
        "SELECT 1 FROM model_history WHERE station = ? AND model = ? "
        "AND kind IN ('archive', 'empty') AND date BETWEEN ? AND ? LIMIT 1",
        (station, model, begin.isoformat(), end.isoformat()),
    ).fetchone()
    return row is not None


def _have_runs(conn: sqlite3.Connection, station: str, model: str) -> set[str]:
    return {
        r[0]
        for r in conn.execute(
            "SELECT date FROM model_history WHERE station = ? AND model = ? AND kind = 'run'",
            (station, model),
        )
    }


def refresh_history(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    st: Station,
    models: Sequence[str],
    today: date,
    bc: BcCache,
    res: Result,
    *,
    runs: bool = True,
) -> None:
    """Fetch what's missing: the station's readings, each model's seasons (a finished
    one once; the current one from its last stored day), and day-ahead runs."""
    first = date(FIRST_SEASON, 10, 31)
    if is_bc(st.triplet):
        res.obs_days = save_obs(conn, st.triplet, bc_rows(bc.get(), st.triplet))
    else:
        req = snotel.daily_request(st.triplet, first, today)
        blob = fetcher.get_json(req.url, req.params, source=req.source)
        res.obs_days = save_obs(conn, st.triplet, snotel_rows(blob, st.triplet))
    res.requests += 1
    for m in models:
        for begin, end in seasons(today):
            is_current = end >= today - timedelta(days=2)  # still going
            if not is_current and _have_archive(conn, st.triplet, m, begin, end):
                continue
            if is_current:
                last = conn.execute(
                    "SELECT MAX(date) FROM model_history WHERE station = ? AND model = ? "
                    "AND kind = 'archive' AND date >= ?",
                    (st.triplet, m, begin.isoformat()),
                ).fetchone()[0]
                if last:
                    begin = max(begin, date.fromisoformat(last) - timedelta(days=2))
            try:
                data = fetcher.get_json(
                    FORECAST_URL,
                    archive_request(st, m, begin, end),
                    source=SOURCE,
                    allow_fallback=False,
                )
            except FetchError as e:
                res.errors.append(f"{m} {begin.year}–{end.year}: {e}")
                continue
            res.requests += 1
            lo, hi = begin.isoformat(), end.isoformat()
            got = save_model(conn, st.triplet, m, "archive", day_sums(data, st.start_h), (lo, hi))
            res.archive_days += got
            if not got and not is_current:
                with conn:  # remembered, so an empty season isn't asked for every week
                    conn.execute(
                        "INSERT OR REPLACE INTO model_history (station, model, date, kind) "
                        "VALUES (?, ?, ?, 'empty')",
                        (st.triplet, m, lo),
                    )
    if runs:
        _refresh_runs(conn, fetcher, st, models, today, res)


def _refresh_runs(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    st: Station,
    models: Sequence[str],
    today: date,
    res: Result,
) -> None:
    """Day-ahead forecasts for the winter days of the last RUN_DAYS not stored yet (the
    newest first), at most MAX_RUN_REQUESTS a pass."""
    budget = MAX_RUN_REQUESTS
    days = [
        today - timedelta(days=i)
        for i in range(2, RUN_DAYS)
        if (today - timedelta(days=i)).month in WINTER_MONTHS
    ]
    for m in models:
        have = _have_runs(conn, st.triplet, m)
        for d in days:
            if budget <= 0:
                return
            if d.isoformat() in have:
                continue
            budget -= 1
            data = None
            # Models that run only at 00z and 12z (GEM global) refuse 06z and 18z: the
            # run 6 h before then. Refused both ways, the day is past what the public
            # data keeps, and older days won't do better: the model's turn ends.
            for back in (0, 6):
                run = run_for(d, st.start_h) - timedelta(hours=back)
                try:
                    data = fetcher.get_json(
                        FORECAST_URL, run_request(st, m, run), source=SOURCE, allow_fallback=False
                    )
                    break
                except FetchError as e:
                    if e.status != 400:
                        res.errors.append(f"{m} run for {d}: {e}")
                        break
            else:
                break
            if data is None:
                continue
            res.requests += 1
            key = d.isoformat()
            res.run_days += save_model(
                conn, st.triplet, m, "run", day_sums(data, st.start_h), (key, key)
            )


def calibrate_location(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    loc: Location,
    cfg: ForecastConfig,
    *,
    today: date | None = None,
    bc: BcCache | None = None,
    fetch: bool = True,
    runs: bool = True,
) -> Result:
    """Bring one location's history up to date and work out its skill."""
    today = today or datetime.now(UTC).date()
    res = Result(loc.id, loc.snotel)
    if not loc.snotel:
        res.errors.append("no snow station")
        return res
    models = history_models(cfg, loc.country)
    if fetch and not fetcher.local_url:
        res.errors.append("model history needs a self-hosted Open-Meteo server (OPEN_METEO_URL)")
        fetch = False
    if fetch:
        try:
            st = station_for(conn, fetcher, loc)
        except FetchError as e:
            res.errors.append(f"station: {e}")
            return res
        if st is None:
            res.errors.append(f"{loc.snotel}: position unknown")
            return res
        try:
            refresh_history(
                conn, fetcher, st, models, today, bc or BcCache(fetcher), res, runs=runs
            )
        except FetchError as e:
            res.errors.append(str(e))
    obs = observed(conn, loc.snotel)
    res.skills = skills_for(obs, model_days(conn, loc.snotel), models)
    save_skill(conn, loc.id, loc.snotel, res.skills)
    return res


def needs_calibration(conn: sqlite3.Connection, locs: Iterable[Location]) -> list[Location]:
    """Locations with a station and no skill worked out yet (new ones)."""
    have = {r[0] for r in conn.execute("SELECT DISTINCT location_id FROM model_skill")}
    return [loc for loc in locs if loc.snotel and loc.id not in have]


# --- The report: held-out results -----------------------------------------------------

REPORT_MIN_DAYS = 60  # a season needs this many scored days to be the test season


def season_of(day: str) -> int:
    """The year a winter starts in (Nov 2025 – Apr 2026 → 2025)."""
    y, m = int(day[:4]), int(day[5:7])
    return y if m >= 7 else y - 1


def season_label(year: int) -> str:
    return f"{year}–{(year + 1) % 100:02d}"


@dataclass
class Score:
    n: int = 0
    bias_mm: float | None = None  # mean forecast − observed
    mae_mm: float | None = None
    ratio: float | None = None  # forecast ÷ observed water
    hits: int = 0  # days of 12.7 mm or more observed and forecast
    big: int = 0  # days of 12.7 mm or more observed


def _score(pairs: Sequence[tuple[float, float]]) -> Score:
    if not pairs:
        return Score()
    osum = sum(o for _, o in pairs)
    return Score(
        n=len(pairs),
        bias_mm=sum(f - o for f, o in pairs) / len(pairs),
        mae_mm=sum(abs(f - o) for f, o in pairs) / len(pairs),
        ratio=sum(f for f, _ in pairs) / osum if osum > 0 else None,
        hits=sum(1 for f, o in pairs if o >= BIG_MM and f >= BIG_MM),
        big=sum(1 for _, o in pairs if o >= BIG_MM),
    )


@dataclass
class Report:
    location_id: str
    station: str | None
    test_season: int | None = None
    train_seasons: list[int] = field(default_factory=list)
    models: list[str] = field(default_factory=list)
    # By part of the winter ("all" first): (uncorrected, corrected).
    scores: dict[str, tuple[Score, Score]] = field(default_factory=dict)
    note: str | None = None


def report(
    conn: sqlite3.Connection, loc: Location, cfg: ForecastConfig, min_models: int = 3
) -> Report:
    """Train on the earlier seasons, test on the last one with enough days: on each wet
    day of it (either side ≥ 1 mm), the plain median of the location's models against
    the calibrated one (each scaled by its factor, the median weighted), both against
    the station. The history is short range: the models' first hours."""
    out = Report(loc.id, loc.snotel)
    if not loc.snotel:
        out.note = "no snow station"
        return out
    models = cfg.models_for(loc.country)
    obs = observed(conn, loc.snotel)
    history = model_days(conn, loc.snotel)
    snowy = snow_days(history)

    def day_values(d: str) -> dict[str, float]:
        vals = {}
        for m in models:
            got = history.get(m, {}).get(d)
            if got is not None and got[0] is not None:
                vals[m] = got[0]
        return vals

    usable = [
        d
        for d, o in sorted(obs.items())
        if int(d[5:7]) in WINTER_MONTHS
        and (o.gauge or d in snowy)
        and len(day_values(d)) >= min_models
    ]
    by_season: dict[int, list[str]] = defaultdict(list)
    for d in usable:
        by_season[season_of(d)].append(d)
    tests = [y for y, ds in by_season.items() if len(ds) >= REPORT_MIN_DAYS]
    if not tests:
        out.note = f"no season with {REPORT_MIN_DAYS} days of {min_models} or more models yet"
        return out
    test = max(tests)
    out.test_season, out.models = test, models
    out.train_seasons = sorted(
        {season_of(d) for m in models for d in history.get(m, {}) if d in obs}
        - set(range(test, test + 100))
    )
    if not out.train_seasons:
        out.note = f"no season before {season_label(test)} to train on"
        return out
    train_obs = {d: o for d, o in obs.items() if season_of(d) < test}
    train_hist = {
        m: {d: v for d, v in days.items() if season_of(d) < test} for m, days in history.items()
    }
    skills = skills_for(train_obs, train_hist, models)
    cal = Calibration(skill={(s.model, s.months): (s.factor, s.weight) for s in skills if s.n_days})
    plain: dict[str, list[tuple[float, float]]] = defaultdict(list)
    fixed: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for d in by_season[test]:
        vals = day_values(d)
        o = obs[d].water_mm
        month = int(d[5:7])
        p = statistics.median(vals.values())
        got = {m: cal.get(m, True, month) for m in vals}
        c = weighted_median([(v * got[m][0], got[m][1]) for m, v in vals.items()])
        if c is None or (o < WET_MM and p < WET_MM and c < WET_MM):
            continue
        for key in (ALL, months_key(month)):
            plain[key].append((p, o))
            fixed[key].append((c, o))
    for key in (ALL, *MONTHS):
        if plain.get(key):
            out.scores[key] = (_score(plain[key]), _score(fixed[key]))
    return out


def format_report(rep: Report) -> str:
    head = f"{rep.location_id} ({rep.station or 'no station'})"
    if rep.note or rep.test_season is None:
        return f"{head}: {rep.note}"
    lines = [
        f"{head}: trained on {', '.join(season_label(y) for y in rep.train_seasons)}, "
        f"tested on {season_label(rep.test_season)}",
        f"  wet days' water against the station (mm), the median of {len(rep.models)} "
        "models' short range",
        f"  {'':8} {'days':>4}   {'uncorrected':^28}   {'corrected':^28}",
        f"  {'':8} {'':>4}   {'bias':>6} {'MAE':>5} {'ratio':>5} {'big':>9}"
        f"   {'bias':>6} {'MAE':>5} {'ratio':>5} {'big':>9}",
    ]

    def f(v: float | None, fmt: str) -> str:
        return "–" if v is None else format(v, fmt)

    for key, (a, b) in rep.scores.items():
        cols = []
        for x in (a, b):
            cols.append(
                f"{f(x.bias_mm, '+6.1f')} {f(x.mae_mm, '5.1f')} {f(x.ratio, '5.2f')} "
                f"{f'{x.hits}/{x.big}':>9}"
            )
        lines.append(f"  {key:8} {a.n:4d}   {cols[0]}   {cols[1]}")
    return "\n".join(lines)


# --- Printing -------------------------------------------------------------------------

LABELS = {
    "gfs_seamless": "GFS (HRRR first in the US)",
    "gfs_global": "GFS global",
    "ecmwf_ifs025": "ECMWF",
    "gem_seamless": "GEM (HRDPS first)",
    "gem_global": "GEM global",
    "icon_seamless": "ICON",
    "icon_global": "ICON global",
    "ncep_hrrr_conus": "HRRR",
    "ncep_nbm_conus": "NBM",
    "gem_hrdps_continental": "HRDPS",
}


def format_skill(res: Result) -> str:
    lines = [
        f"{res.location_id} ({res.station or 'no station'}): {res.obs_days} station days, "
        f"{res.archive_days} archive and {res.run_days} run days fetched, "
        f"{res.requests} requests"
    ]
    lines.append(
        f"  {'model':28} {'days':>5} {'wet':>4} {'runs':>4} {'bias':>5} {'MAE':>6} "
        f"{'MAE cal':>7} {'hits':>5} {'factor':>6} {'weight':>6}"
    )
    for s in res.skills:
        if s.months != ALL or not s.n_days:
            continue

        def f(v: float | None, fmt: str) -> str:
            return "–" if v is None else format(v, fmt)

        lines.append(
            f"  {LABELS.get(s.model, s.model):28} {s.n_days:5d} {s.n_wet:4d} {s.n_run:4d} "
            f"{f(s.bias, '5.2f')} {f(s.mae_mm, '6.1f')} {f(s.mae_cal_mm, '7.1f')} "
            f"{f(s.hit_rate, '5.0%')} {s.factor:6.2f} {s.weight:6.2f}"
        )
    for e in res.errors:
        lines.append(f"  ! {e}")
    return "\n".join(lines)
