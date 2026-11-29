"""The past days behind the forecast chart (docs/PAST-DAY-PLAN.md).

For each band, the hours from local midnight two days before today up to now, in the
same shape as the forecast's hourly series so the chart reads both alike. Every value
carries its source, best first: measured nearby (`stn`), an analysis of observations
(`obs`), the model's estimate (`mdl`). Milestone 1 has the model's estimate only:
Open-Meteo's blend stitches its earlier runs into the past hours it returns with
`past_days`. Measurements and analyses replace it, value by value, in later milestones.
"""

from __future__ import annotations

from collections.abc import Sequence
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

from snowwatch.analysis.series import Hourly, PointData, local, r
from snowwatch.analysis.slr import hourly_slr, ptype
from snowwatch.analysis.snowlevel import wet_bulb_c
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
) -> tuple[HourlyOut, PastSources]:
    """The band's past hours from the model alone.

    `snow_water` and `liquid` are the hour's precipitation split (mm), as the forecast
    splits it; `cm_per_mm` the depth factor for each hour (its own temperature's ratio,
    as `Depth.hour_factor` gives it); `freezing_m` the location's freezing level.
    Fields the past has no spread or chance for (`temp_lo`, `temp_hi`, `fl_lo`, `fl_hi`,
    `wind_hi`, `pop`) are null.
    """
    phys = cfg.physics
    t2 = blend.get("temperature_2m")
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
DISAGREE = 2.0  # gauge and pillow this far apart (both counted) mean neither is trusted
DISAGREE_MIN_MM = 5.0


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
