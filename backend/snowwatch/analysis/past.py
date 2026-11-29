"""The past days behind the forecast chart (docs/PAST-DAY-PLAN.md).

For each band, the hours from local midnight two days before today up to now, in the
same shape as the forecast's hourly series so the chart reads both alike. Every value
carries its source, best first: measured nearby (`stn`), an analysis of observations
(`obs`), the model's estimate (`mdl`). Milestone 1 has the model's estimate only:
Open-Meteo's blend stitches its earlier runs into the past hours it returns with
`past_days`. Measurements and analyses replace it, value by value, in later milestones.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from snowwatch.analysis.series import Hourly, PointData, local, r
from snowwatch.analysis.slr import hourly_slr, ptype
from snowwatch.analysis.snowlevel import PhysicsConfig, snow_fraction, wet_bulb_c
from snowwatch.config import ForecastConfig
from snowwatch.doc import HourlyOut, PastSources

# Sources, best first. The app words them; the snapshot keeps the codes.
MEASURED = "stn"
OBSERVED = "obs"
MODEL = "mdl"
SOURCES = (MEASURED, OBSERVED, MODEL)

# Whole days shown before today.
PAST_DAYS = 2


def past_start(now_h: int, tz: ZoneInfo, days: int = PAST_DAYS) -> int:
    """Local midnight `days` days before today, as a Unix time."""
    today = local(now_h, tz).date()
    start = datetime.combine(today - timedelta(days=days), time(0), tzinfo=tz)
    return int(start.timestamp())


def past_hours(blend: PointData, start_h: int, now_h: int) -> list[int]:
    """The past hours the blend has a temperature for, oldest first."""
    temps = blend.get("temperature_2m")
    return [h for h in range(start_h, now_h, 3600) if temps.get(h) is not None]


def lowest_source(codes: Sequence[str | None]) -> str | None:
    """The least certain source among some values: what a mixed step may claim."""
    got = [c for c in codes if c is not None]
    return max(got, key=SOURCES.index) if got else None


def model_past(
    blend: PointData,
    hours: Sequence[int],
    snow_water: Hourly,
    liquid: Hourly,
    freezing_m: Hourly,
    tz: ZoneInfo,
    cfg: ForecastConfig,
    cm_per_mm: Hourly,
    *,
    temps: Hourly | None = None,
    sources: PastSources | None = None,
) -> tuple[HourlyOut, PastSources]:
    """The band's past hours from the model alone.

    `snow_water` and `liquid` are the hour's precipitation split (mm), as the forecast
    splits it; `cm_per_mm` the depth factor for each hour (its own temperature's ratio,
    as `Depth.hour_factor` gives it); `freezing_m` the location's freezing level.
    Fields the past has no spread or chance for (`temp_lo`, `temp_hi`, `fl_lo`, `fl_hi`,
    `wind_hi`, `pop`) are null.
    """
    phys = cfg.physics
    t2 = temps if temps is not None else blend.get("temperature_2m")
    rh = blend.get("relative_humidity_2m")
    wb_given = blend.get("wet_bulb_temperature_2m")

    def wb(h: int) -> float | None:
        v = wb_given.get(h)
        return v if v is not None else wet_bulb_c(t2.get(h), rh.get(h))

    have_wb = any(wb(h) is not None for h in hours)
    none: list[float | None] = [None] * len(hours)

    def sw(h: int) -> float | None:
        return snow_water.get(h)

    def lq(h: int) -> float | None:
        return liquid.get(h)

    def depth(h: int) -> float | None:
        v = sw(h)
        f = cm_per_mm.get(h)
        return None if v is None or f is None else v * f

    def water(h: int) -> float | None:
        a, b = sw(h), lq(h)
        return None if a is None and b is None else (a or 0.0) + (b or 0.0)

    def level(h: int) -> float | None:
        f = freezing_m.get(h)
        return None if f is None else max(0.0, f - cfg.snow_level_offset_m)

    hourly = HourlyOut(
        t=[local(h, tz).isoformat(timespec="minutes") for h in hours],
        snow_cm=[r(depth(h), 2) for h in hours],
        swe_mm=[r(sw(h), 2) for h in hours],
        water_mm=[r(water(h), 2) for h in hours],
        rain_mm=[r(lq(h), 2) for h in hours],
        ptype=[ptype(sw(h) or 0.0, lq(h) or 0.0) for h in hours],
        temp_c=[r(t2.get(h)) for h in hours],
        temp_lo=none,
        temp_hi=none,
        fl_m=[r(freezing_m.get(h), -1) for h in hours],
        fl_lo=none,
        fl_hi=none,
        snow_level_m=[r(level(h), -1) for h in hours],
        wind_kmh=[r(blend.get("wind_speed_10m").get(h), 0) for h in hours],
        wind_hi=none,
        gust_kmh=[r(blend.get("wind_gusts_10m").get(h), 0) for h in hours],
        wdir=[r(blend.get("wind_direction_10m").get(h), 0) for h in hours],
        cloud=[r(blend.get("cloud_cover").get(h), 0) for h in hours],
        cloud_low=[blend.get("cloud_cover_low").get(h) for h in hours],
        cloud_mid=[blend.get("cloud_cover_mid").get(h) for h in hours],
        cloud_high=[blend.get("cloud_cover_high").get(h) for h in hours],
        pop=none,
        visibility_m=[blend.get("visibility").get(h) for h in hours],
        is_day=[blend.get("is_day").get(h) for h in hours],
        wcode=[blend.get("weather_code").get(h) for h in hours],
        slr=[hourly_slr(t2.get(h), cfg.slr_bands, wb(h), phys.wb_rain_min_c) for h in hours],
        wetbulb_c=[r(wb(h)) for h in hours] if have_wb else [],
        snow_level_how=["fl" if level(h) is not None else None for h in hours],
        frz=[],
    )
    if sources is None:
        model = [MODEL] * len(hours)
        sources = PastSources(water=model, temp=list(model), wind=list(model), cloud=list(model))
    return hourly, sources


# ---- Reading a snow station's hours (milestone 2 and the backtest) --------------------
# A station's hourly readings as {Unix time: value}: depth (cm), snow water (mm), the
# gauge's running total (mm), temperature (°C). Each check below drops a reading or a
# period rather than guess (docs/PAST-DAY-PLAN.md, "Quality control").

Readings = dict[int, float]

# Hours either side of a boundary whose median is the reading there. Hourly depth jumps
# by ±1 in and sometimes 3 in (Morse Lake, 24 Nov 2026 18:00: 15 → 12 → 15 in).
EDGE_H = 1
MIN_COVERAGE = 0.8  # share of a period's hours that must have a reading
MAX_WATER_MM_H = 25.0  # more than this an hour is a broken sensor, not weather
# Gauge and pillow this far apart mean a broken sensor, and neither is trusted. Closer
# than that they differ for good reasons: rain runs through the snowpack past the
# pillow (Morse Lake, 26 Nov 2026: gauge 36 mm, pillow 18 mm), and gauges catch too
# little snow in wind.
DISAGREE = 3.0
DISAGREE_MIN_MM = 10.0


def reading_at(series: Readings, t: int, edge_h: int = EDGE_H) -> float | None:
    """The median reading within `edge_h` hours of `t`; None with fewer than two."""
    got = sorted(
        v
        for h in range(t - edge_h * 3600, t + edge_h * 3600 + 1, 3600)
        if (v := series.get(h)) is not None
    )
    if len(got) < 2:
        return None
    mid = len(got) // 2
    return got[mid] if len(got) % 2 else (got[mid - 1] + got[mid]) / 2


def coverage(series: Readings, start: int, end: int) -> float:
    hours = range(start, end + 1, 3600)
    return sum(1 for h in hours if series.get(h) is not None) / len(hours)


def gain(series: Readings, start: int, end: int) -> float | None:
    """How much a running reading rose from `start` to `end` (never negative); None
    when the period is too gappy to tell."""
    if coverage(series, start, end) < MIN_COVERAGE:
        return None
    a, b = reading_at(series, start), reading_at(series, end)
    if a is None or b is None:
        return None
    return max(0.0, b - a)


def station_water(prec: Readings, swe: Readings, start: int, end: int) -> float | None:
    """The water that fell (mm): the larger of the gauge's catch and the pillow's gain,
    as calibration counts it (gauges catch too little snow in wind). None when neither
    can tell, when it's more than any storm brings, or when the two disagree by more
    than `DISAGREE` times over a wet period."""
    g, p = gain(prec, start, end), gain(swe, start, end)
    got = [v for v in (g, p) if v is not None]
    if not got:
        return None
    hi = max(got)
    if hi > MAX_WATER_MM_H * (end - start) / 3600:
        return None
    if g is not None and p is not None and hi >= DISAGREE_MIN_MM and hi > DISAGREE * min(g, p):
        return None
    return hi


def station_new_snow(depth: Readings, start: int, end: int) -> float | None:
    """Depth gained (cm) from `start` to `end`, each end the median of three hours."""
    return gain(depth, start, end)


def mean_temp(temps: Readings, start: int, end: int) -> float | None:
    if coverage(temps, start, end - 3600) < MIN_COVERAGE:
        return None
    got = [v for h in range(start, end, 3600) if (v := temps.get(h)) is not None and -45 <= v <= 35]
    return sum(got) / len(got) if got else None


def halves(
    start: int, end: int, tz: ZoneInfo, day_h: int = 6, night_h: int = 18
) -> list[tuple[int, int]]:
    """The day (06–18) and night (18–06) halves wholly between `start` and `end`, in
    local time, as the forecast's periods are cut."""
    out: list[tuple[int, int]] = []
    d = local(start, tz).date() - timedelta(days=1)
    last = local(end, tz).date()
    while d <= last:
        midnight = datetime.combine(d, time(0), tzinfo=tz)
        for a, b in ((day_h, night_h), (night_h, day_h + 24)):
            # Aware-datetime arithmetic is on the local clock, so a half across the
            # clock change is 11 or 13 hours long, as the forecast's periods are.
            si = int((midnight + timedelta(hours=a)).timestamp())
            ei = int((midnight + timedelta(hours=b)).timestamp())
            if start <= si and ei <= end:
                out.append((si, ei))
        d += timedelta(days=1)
    return out


# ---- Correcting the past with a snow station (milestone 2) ---------------------------
# The station never replaces the band's values: the band is at its own spot and height.
# Over each day or night half, the station is compared with the *same model at the
# station's spot*, and how far the model was off there carries over to the band: a
# ratio for water, a difference for temperature, both fading with the band's height
# above or below the station. Numbers set by scripts/backtest_past.py.

FADE_FULL_M = 300.0  # full weight within this height of the station …
FADE_NONE_M = 900.0  # … none beyond this
RATIO_MIN, RATIO_MAX = 0.5, 2.0
RATIO_WET_MM = 2.0  # the ratio needs this much on one side or the other
MISSED_MM = 3.0  # the station caught this much …
MISSED_MODEL_MM = 0.5  # … where the model had less than this: the model missed it
BIAS_MAX_C = 3.0
MEASURED_WEIGHT = 0.5  # a value is "measured nearby" when the station carries this much
DEPTH_MATCH_M = 300.0  # the band's new snow follows the station's depth gain this close
DEPTH_GAIN_CM = 2.0
TAIL_MIN_H = 3  # a last, unfinished half needs this many hours of readings
# How far back the ratio and the temperature difference are taken, ending with each
# half: the model's error is mostly steady over a storm, and one half alone is noisy.
RATIO_WINDOW_H = 12
TEMP_WINDOW_H = 12


@dataclass
class StationPast:
    """A snow station's hours and the model's at its spot, keyed by Unix time. Water
    values are keyed by the hour they end (Open-Meteo's precipitation is the hour
    before its time stamp; a gauge's reading at a time is the total up to it)."""

    elev_m: float
    depth: Readings
    swe: Readings
    prec: Readings  # empty without a gauge (BC's pillows)
    temp: Readings
    model_water: Readings
    model_snow_water: Readings
    model_temp: Readings
    name: str | None = None


@dataclass
class Corrected:
    """A band's past after the station: the precipitation split, temperature, depth
    factor and each hour's source."""

    snow_water: Hourly
    liquid: Hourly
    temp: Hourly
    cm_per_mm: Hourly
    water_src: dict[int, str]
    temp_src: dict[int, str]


def fade(dz_m: float) -> float:
    """How much a station `dz_m` above or below the band counts (0–1)."""
    dz = abs(dz_m)
    if dz <= FADE_FULL_M:
        return 1.0
    if dz >= FADE_NONE_M:
        return 0.0
    return (FADE_NONE_M - dz) / (FADE_NONE_M - FADE_FULL_M)


def _sum(series: Readings | Hourly, start: int, end: int) -> float | None:
    got = [series.get(h) for h in range(start + 3600, end + 1, 3600)]
    return None if any(v is None for v in got) else sum(v or 0.0 for v in got)


def chunks(hours: Sequence[int], last_reading: int | None, tz: ZoneInfo) -> list[tuple[int, int]]:
    """The day and night halves the past hours fall in (whole ones, even where they
    begin before the past), and the half still running up to the station's last reading."""
    if not hours:
        return []
    first, last = hours[0], hours[-1]
    out = [
        (s, e) for s, e in halves(first - 24 * 3600, last + 24 * 3600, tz) if e > first and s < last
    ]
    done = [(s, e) for s, e in out if last_reading is None or e <= last_reading]
    if last_reading is not None:
        running = [(s, e) for s, e in out if s < last_reading < e]
        if running and (last_reading - running[0][0]) // 3600 >= TAIL_MIN_H:
            done.append((running[0][0], last_reading))
    return done


def _rises(st: StationPast, start: int, end: int) -> dict[int, float]:
    """Each hour's share of what the gauge (or pillow) gained over a half."""
    series = st.prec or st.swe
    steps = {
        h: max(0.0, b - a)
        for h in range(start + 3600, end + 1, 3600)
        if (a := series.get(h - 3600)) is not None and (b := series.get(h)) is not None
    }
    tot = sum(steps.values())
    return {h: v / tot for h, v in steps.items()} if tot > 0 else {}


def correct(
    hours: Sequence[int],
    snow_water: Hourly,
    liquid: Hourly,
    temp: Hourly,
    rh: Hourly,
    band_elev_m: float,
    st: StationPast,
    tz: ZoneInfo,
    phys: PhysicsConfig,
    hour_factor: Callable[[float | None], float],
) -> Corrected:
    """The band's past corrected with the station (see the notes above). An hour the
    station can't speak for (a gappy half, a broken gauge, too far in height) keeps the
    model's value and says so."""
    w = fade(band_elev_m - st.elev_m)
    sw, lq, tt = dict(snow_water), dict(liquid), dict(temp)
    water_src = {h: MODEL for h in hours}
    temp_src = dict(water_src)
    readings = [h for h in (*st.prec, *st.swe) if h <= hours[-1] + 3600] if hours else []
    last = max(readings) if readings else None
    inside = set(hours)
    for s, e in chunks(hours, last, tz) if w > 0 else []:
        span = [h for h in range(s + 3600, e + 1, 3600) if h in inside]
        if not span:
            continue
        label = MEASURED if w >= MEASURED_WEIGHT else MODEL
        # Temperature first: the split into snow and rain follows it.
        ts0 = min(s, e - TEMP_WINDOW_H * 3600)
        obs_t = [
            (v, m)
            for h in range(ts0, e, 3600)
            if (v := st.temp.get(h)) is not None
            and -45 <= v <= 35
            and (m := st.model_temp.get(h)) is not None
        ]
        if len(obs_t) >= MIN_COVERAGE * ((e - ts0) // 3600):
            bias = sum(v - m for v, m in obs_t) / len(obs_t)
            bias = max(-BIAS_MAX_C, min(BIAS_MAX_C, bias)) * w
            for h in span:
                if tt.get(h) is not None:
                    tt[h] = tt[h] + bias  # type: ignore[operator]
                    temp_src[h] = label
        obs = station_water(st.prec, st.swe, s, e)
        base = _sum(st.model_water, s, e)
        if obs is None or base is None:
            continue
        if not st.prec:
            # A pillow alone: rain soaks in or runs off, so only snowy halves count.
            snowy = _sum(st.model_snow_water, s, e) or 0.0
            if base > 0 and snowy / base < 0.5:
                continue
        water = {h: (sw.get(h) or 0.0) + (lq.get(h) or 0.0) for h in span}
        if max(obs, base) < RATIO_WET_MM:
            new = water  # dry, and the station agrees
        elif base < MISSED_MODEL_MM:
            if obs < MISSED_MM:
                continue  # a little where the model had nothing: no ratio to take
            share = _rises(st, s, e)
            new = {h: water[h] + obs * w * share.get(h, 0.0) for h in span}
        else:
            k = _ratio(st, s, e, obs, base)
            new = {h: v * (1 + w * (k - 1)) for h, v in water.items()}
        for h in span:
            frac = _snow_share(sw.get(h), lq.get(h), tt.get(h), rh.get(h), phys)
            sw[h], lq[h] = new[h] * frac, new[h] * (1 - frac)
            water_src[h] = label
    factors: Hourly = {h: hour_factor(tt.get(h)) for h in hours}
    if abs(band_elev_m - st.elev_m) <= DEPTH_MATCH_M:
        _match_depth(hours, sw, factors, st, tz, last)
    return Corrected(sw, lq, tt, factors, water_src, temp_src)


def _ratio(st: StationPast, s: int, e: int, obs: float, base: float) -> float:
    """Measured ÷ modelled at the station over the window ending with the half (the
    half's own when the window can't be read), capped."""
    ws = min(s, e - RATIO_WINDOW_H * 3600)
    if ws < s:
        obs_w = station_water(st.prec, st.swe, ws, e)
        base_w = _sum(st.model_water, ws, e)
        if obs_w is not None and base_w is not None and base_w >= RATIO_WET_MM:
            obs, base = obs_w, base_w
    return max(RATIO_MIN, min(RATIO_MAX, obs / base))


def _snow_share(
    sw: float | None, lq: float | None, t: float | None, rh: float | None, phys: PhysicsConfig
) -> float:
    """The share falling as snow: by the wet-bulb where there is one, else as before."""
    got = snow_fraction(wet_bulb_c(t, rh), phys)
    if got is not None:
        return got
    tot = (sw or 0.0) + (lq or 0.0)
    return (sw or 0.0) / tot if tot > 0 else (1.0 if (t is not None and t <= 0) else 0.0)


def _match_depth(
    hours: Sequence[int],
    sw: Hourly,
    factors: Hourly,
    st: StationPast,
    tz: ZoneInfo,
    last: int | None,
) -> None:
    """Where the station is about the band's height, the snow on the ground is what you
    ski: each half's new snow follows the station's depth gain, scaled by the band's
    snow water against the station's, by changing the hours' depth factors."""
    inside = set(hours)
    for s, e in chunks(hours, last, tz):
        gain_cm = station_new_snow(st.depth, s, e)
        obs = station_water(st.prec, st.swe, s, e)
        span = [h for h in range(s + 3600, e + 1, 3600) if h in inside]
        if gain_cm is None or gain_cm < DEPTH_GAIN_CM or not obs or not span:
            continue
        band_sw = sum(sw.get(h) or 0.0 for h in span)
        made = sum((sw.get(h) or 0.0) * (factors.get(h) or 0.0) for h in span)
        if band_sw <= 0 or made <= 0:
            continue
        want = gain_cm * min(RATIO_MAX, band_sw / obs)
        scale = want / made
        for h in span:
            factors[h] = (factors.get(h) or 0.0) * scale
