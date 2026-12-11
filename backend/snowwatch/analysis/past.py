"""The past days behind the forecast chart (docs/PAST-DAY-PLAN.md).

For each band, the hours from local midnight four days before today up to now, in the
same shape as the forecast's hourly series so the chart reads both alike. Every value
carries its source, best first: measured nearby (`stn`), an analysis of observations
(`obs`), the model's estimate (`mdl`). Milestone 1 has the model's estimate only:
Open-Meteo's blend stitches its earlier runs into the past hours it returns with
`past_days`. Measurements and analyses replace it, value by value, in later milestones.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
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

# Whole days shown before today: with today, the Observed tab's last 5 days (its chart's
# 5-day range), all of them in the blend's own past (`past_days`, in the location's time).
PAST_DAYS = 4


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
    # The air pressure, the model's (no station here measures it).
    for key, var in (("pressure_hpa", "surface_pressure"), ("msl_hpa", "pressure_msl")):
        values = [r(blend.get(var).get(h)) for h in hours]
        setattr(hourly, key, values if any(v is not None for v in values) else [])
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


# A gauge's fluid swells and shrinks with the cold, so its total creeps: Morse Lake's
# rose 0.2 in on the clear night of 27-28 Nov 2026 while the pillow and depth stayed put
# and the air fell to -4 °C. A catch the snowpack didn't answer, in air this cold, didn't
# fall. (A thermometer that reads clearly cold is believed; an iced one reads near 0.)
DRIFT_PILLOW_SHARE = 0.25
DRIFT_COLD_C = -0.5


def median_temp(temps: Readings, start: int, end: int) -> float | None:
    got = sorted(v for h in range(start, end + 1, 3600) if (v := temps.get(h)) is not None)
    return got[len(got) // 2] if got else None


def station_water(
    prec: Readings,
    swe: Readings,
    start: int,
    end: int,
    depth: Readings | None = None,
    temps: Readings | None = None,
) -> float | None:
    """The water that fell (mm): the larger of the gauge's catch and the pillow's gain,
    as calibration counts it (gauges catch too little snow in wind). None when neither
    can tell or when it's more than any storm brings. The two can differ a lot for good
    reasons: rain runs through the snowpack past the pillow (Morse Lake, 26 Nov 2026:
    gauge 36 mm, pillow 18 mm), and gauges catch too little snow in wind. With `depth`
    and `temps`, a gauge creeping in the cold while the snowpack doesn't answer is left
    out (`DRIFT_*`)."""
    g, p = gain(prec, start, end), gain(swe, start, end)
    if g is not None and p is not None and depth is not None and temps is not None:
        dg = gain(depth, start, end)
        cold = median_temp(temps, start, end)
        if (
            g > 0
            and p < DRIFT_PILLOW_SHARE * g
            and dg is not None
            and dg <= 0
            and cold is not None
            and cold < DRIFT_COLD_C
        ):
            g = None
    got = [v for v in (g, p) if v is not None]
    if not got:
        return None
    hi = max(got)
    if hi > MAX_WATER_MM_H * (end - start) / 3600:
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
# Water: over the past 72 hours the station is compared with the *same model at the
# station's spot*, and the ratio carries over to the band. Snow or rain: read from the
# station's snowpack (depth and pillow against the gauge), never its thermometer, and the
# model's temperature moved only as far as that evidence needs. Both fade with the
# band's height above or below the station. Numbers set by scripts/backtest_past.py.

FADE_FULL_M = 300.0  # full weight within this height of the station …
FADE_NONE_M = 900.0  # … none beyond this
RATIO_MIN, RATIO_MAX = 0.5, 2.0
RATIO_WET_MM = 2.0  # the ratio needs this much on one side or the other
MISSED_MM = 3.0  # the station caught this much …
MISSED_MODEL_MM = 0.5  # … where the model had less than this: the model missed it
MEASURED_WEIGHT = 0.5  # a value is "measured nearby" when the station carries this much
TAIL_MIN_H = 3  # a last, unfinished half needs this many hours of readings
# How far back the ratio and the temperature difference are taken, ending with each
# half: the model's error is mostly steady over a storm, and one half alone is noisy.
# 72 h for the ratio: the whole past, so the model's timing errors cancel (backtest 2025-26).
RATIO_WINDOW_H = 72
# Snow or rain at the station, read from its snowpack, not its thermometer: station
# thermometers ice up in storms (Morse Lake read +1 °C all through 27 Nov 2026 while 7.6 cm
# of light, 15:1 snow fell on 5 mm of water). With at least PHASE_MM of water in a half:
# depth up SNOW_GAIN_CM or more is snow; depth not up while the pillow kept under half of
# what the gauge caught is rain (it ran through the snowpack).
PHASE_MM = 5.0
SNOW_GAIN_CM = 2.0
RAIN_PILLOW_SHARE = 0.5
SNOW_AT_C = 0.0  # snowing at the station: the model there is cooled to this at most
RAIN_AT_C = 2.0  # raining there: warmed to this at least
# Light snow: with this much water and depth gain the ratio is more than AWDB's 0.1 in and
# 1 in steps, and bands at or above the station get snow at least that light (it's colder
# up there). A lower bound: the snowpack's settling only makes the gain read low.
LIGHT_MM = 5.0
LIGHT_GAIN_CM = 5.0
ABOVE_M = -100.0  # "at or above the station": no more than this below it
# Snow at the station says nothing about a band well below it (the snow line can be in
# between: Callaghan Creek's snow, 1,017 m, made Whistler's 675 m village snowy on 3 Dec
# 2026 while Nesters there read +0.2 °C), nor rain about a band well above it. So snow
# cools only bands at or above the station, rain warms only bands at or below it.
BELOW_M = -ABOVE_M  # "at or below the station": no more than this above it
FAR_KM = 15.0  # a snow station farther than this from the resort corrects nothing
PRECIP_RH = 95.0  # humidity taken while it's precipitating, where the model gave none
ADDED_SNOW_C = 0.5  # water the station adds where the model had none: snow at or below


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


def replace_water(
    snow_water: Hourly, liquid: Hourly, temp: Hourly, water: Mapping[int, float]
) -> tuple[Hourly, Hourly]:
    """The hours' water replaced by an analysis's (MRMS), split as the model split it, or
    by the temperature where the model had none."""
    sw, lq = dict(snow_water), dict(liquid)
    for h, m in water.items():
        if h not in sw and h not in lq:
            continue
        a, b = sw.get(h) or 0.0, lq.get(h) or 0.0
        t = temp.get(h)
        frac = a / (a + b) if a + b > 0 else (1.0 if t is not None and t <= 0.5 else 0.0)
        sw[h], lq[h] = m * frac, m * (1 - frac)
    return sw, lq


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
    ratio_window_h: int | None = None,
) -> Corrected:
    """The band's past corrected with the station (see the notes above). An hour the
    station can't speak for (a gappy half, a broken gauge, too far in height) keeps the
    model's value and says so."""
    w = fade(band_elev_m - st.elev_m)
    sw, lq, tt = dict(snow_water), dict(liquid), dict(temp)
    water_src = {h: MODEL for h in hours}
    temp_src = dict(water_src)
    floors: dict[int, float] = {}  # light snow measured: the least cm per mm
    resplit: set[int] = set()
    readings = [h for h in (*st.prec, *st.swe) if h <= hours[-1] + 3600] if hours else []
    last = max(readings) if readings else None
    inside = set(hours)
    for s, e in chunks(hours, last, tz) if w > 0 else []:
        span = [h for h in range(s + 3600, e + 1, 3600) if h in inside]
        if not span:
            continue
        label = MEASURED if w >= MEASURED_WEIGHT else MODEL
        # Snow or rain, from the snowpack: the model's temperature is moved only as far
        # as the station's evidence needs, and the same move carries to the band.
        phase = _phase(st, s, e)
        shift = 0.0
        if phase == "snow" and band_elev_m - st.elev_m < ABOVE_M:
            phase = None  # below the station: the snow line may be between
        elif phase == "rain" and band_elev_m - st.elev_m > BELOW_M:
            phase = None  # above it: snow may have fallen up here
        if phase is not None:
            at_stn = _wet_mean(st, s, e)
            if at_stn is not None:
                if phase == "snow":
                    shift = min(0.0, SNOW_AT_C - at_stn) * w
                    light = _light(st, s, e)
                    if light and band_elev_m - st.elev_m >= ABOVE_M:
                        for h in span:
                            floors[h] = light
                else:
                    shift = max(0.0, RAIN_AT_C - at_stn) * w
        if shift:
            for h in span:
                if (v := tt.get(h)) is not None:
                    tt[h] = v + shift
                    temp_src[h] = label
            resplit.update(span)
        obs = water_at(st, s, e)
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
            k = _ratio(st, s, e, obs, base, ratio_window_h)
            new = {h: v * (1 + w * (k - 1)) for h, v in water.items()}
        for h in span:
            tot = (sw.get(h) or 0.0) + (lq.get(h) or 0.0)
            scale = new[h] / tot if tot > 0 else None
            if scale is None:
                # The model had nothing this hour: snow or rain by the band's temperature.
                t = tt.get(h)
                snowy = t is not None and t <= ADDED_SNOW_C
                sw[h], lq[h] = (new[h], 0.0) if snowy else (0.0, new[h])
                resplit.add(h)
            else:
                sw[h], lq[h] = (sw.get(h) or 0.0) * scale, (lq.get(h) or 0.0) * scale
            water_src[h] = label
    # Hours whose temperature moved fall as snow or rain by the new wet-bulb.
    for h in resplit:
        tot = (sw.get(h) or 0.0) + (lq.get(h) or 0.0)
        frac = _snow_share(sw.get(h), lq.get(h), tt.get(h), rh.get(h), phys)
        sw[h], lq[h] = tot * frac, tot * (1 - frac)
    # Depth at the temperature's ratio, as the forecast's, but no denser than light snow
    # the station measured. Not set to the station's depth gain: a deep snowpack settles
    # a few cm a half, which hides new snow from a depth sensor (2025-26: 0.5 cm per mm).
    factors: Hourly = {}
    for h in hours:
        f = hour_factor(tt.get(h))
        if h in floors:
            f = max(f, w * floors[h] + (1 - w) * f)
        factors[h] = f
    return Corrected(sw, lq, tt, factors, water_src, temp_src)


def water_at(st: StationPast, s: int, e: int) -> float | None:
    """`station_water` with the station's own checks against gauge drift."""
    return station_water(st.prec, st.swe, s, e, st.depth, st.temp)


def _phase(st: StationPast, s: int, e: int) -> str | None:
    """ "snow", "rain" or None: what the station's snowpack says fell over a half."""
    obs = water_at(st, s, e)
    gained = station_new_snow(st.depth, s, e)
    if obs is None or obs < PHASE_MM or gained is None:
        return None
    if gained >= SNOW_GAIN_CM:
        return "snow"
    caught, kept = gain(st.prec, s, e), gain(st.swe, s, e)
    air = median_temp(st.temp, s, e)
    if air is not None and air < DRIFT_COLD_C:
        return None  # it can't have rained: the thermometer reads clearly cold
    if gained <= 0 and caught and kept is not None and kept < RAIN_PILLOW_SHARE * caught:
        return "rain"
    return None


def _wet_mean(st: StationPast, s: int, e: int) -> float | None:
    """The model's mean temperature at the station over the half's wet hours."""
    hours = range(s + 3600, e + 1, 3600)
    wet = [h for h in hours if (st.model_water.get(h) or 0.0) >= 0.1] or list(hours)
    temps = [v for h in wet if (v := st.model_temp.get(h)) is not None]
    return sum(temps) / len(temps) if temps else None


def _light(st: StationPast, s: int, e: int) -> float | None:
    """cm per mm of the station's new snow, when there's enough to trust it."""
    obs = water_at(st, s, e)
    gained = station_new_snow(st.depth, s, e)
    if obs is None or gained is None or obs < LIGHT_MM or gained < LIGHT_GAIN_CM:
        return None
    return min(1.7, gained / obs)


def _ratio(
    st: StationPast, s: int, e: int, obs: float, base: float, window_h: int | None = None
) -> float:
    """Measured ÷ modelled at the station over the window ending with the half (the
    half's own when the window can't be read), capped."""
    ws = min(s, e - (RATIO_WINDOW_H if window_h is None else window_h) * 3600)
    if ws < s:
        obs_w = water_at(st, ws, e)
        base_w = _sum(st.model_water, ws, e)
        if obs_w is not None and base_w is not None and base_w >= RATIO_WET_MM:
            obs, base = obs_w, base_w
    return max(RATIO_MIN, min(RATIO_MAX, obs / base))


def _snow_share(
    sw: float | None, lq: float | None, t: float | None, rh: float | None, phys: PhysicsConfig
) -> float:
    """The share falling as snow: by the wet-bulb (the humidity taken as PRECIP_RH where
    the model gave none: it's precipitating), else as before."""
    got = snow_fraction(wet_bulb_c(t, PRECIP_RH if rh is None else rh), phys)
    if got is not None:
        return got
    tot = (sw or 0.0) + (lq or 0.0)
    return (sw or 0.0) / tot if tot > 0 else (1.0 if (t is not None and t <= 0) else 0.0)
