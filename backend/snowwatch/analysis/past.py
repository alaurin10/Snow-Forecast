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
