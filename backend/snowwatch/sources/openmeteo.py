"""Open-Meteo request builders.

Every call uses `timeformat=unixtime` with `timezone=auto`: timestamps are true
instants and the response names the location's timezone, so local periods are
built with zoneinfo and daylight-saving changes come out right.
"""

from __future__ import annotations

from collections.abc import Collection
from datetime import date, timedelta
from typing import Any

from snowwatch.config import ForecastConfig
from snowwatch.models import Location
from snowwatch.sources.base import Request

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
ENSEMBLE_URL = "https://ensemble-api.open-meteo.com/v1/ensemble"
ELEVATION_URL = "https://api.open-meteo.com/v1/elevation"
SOURCE = "open-meteo"

BLEND_HOURLY = [
    "temperature_2m",
    "apparent_temperature",
    "precipitation",
    "rain",
    "showers",
    "snowfall",
    "precipitation_probability",
    "freezing_level_height",
    "weather_code",
    "cloud_cover",
    "cloud_cover_low",
    "cloud_cover_mid",
    "cloud_cover_high",
    "visibility",
    "wind_speed_10m",
    "wind_gusts_10m",
    "wind_direction_10m",
    "is_day",
    # Air pressure (hPa): at each band's own elevation (Open-Meteo works it out from the
    # sea-level pressure for the requested elevation and temperature), and at sea level.
    "surface_pressure",
    "pressure_msl",
]
PRESSURE_HOURLY = ("surface_pressure", "pressure_msl")
BLEND_DAILY = ["sunrise", "sunset", "daylight_duration"]

# Surface fields per model, at every band's point.
MULTI_HOURLY = [
    "snowfall",
    "precipitation",
    "rain",
    "temperature_2m",
    "freezing_level_height",
    "wind_speed_10m",
    "wind_gusts_10m",
    "wind_direction_10m",
    "cloud_cover",
]

# Free-air fields per model, at one point. Pressure-level values don't depend on
# the requested elevation, so one point serves all three bands.
PRESSURE_LEVELS = (850, 700, 600, 500)
UPPER_HOURLY = [
    "wind_speed_850hPa",
    "wind_direction_850hPa",
    "wind_speed_700hPa",
    "wind_direction_700hPa",
    *[f"temperature_{p}hPa" for p in PRESSURE_LEVELS],
    *[f"geopotential_height_{p}hPa" for p in PRESSURE_LEVELS],
]

# Richer lists (docs/OPEN-METEO-PLAN.md milestone 3), asked for only from a self-hosted
# server (`rich=True`), where requests cost nothing; the public API keeps the lean lists
# above. Names and which models carry them were checked against the server on
# 27 Nov 2026 (docs/SOURCES.md). A model without a field answers with empty values,
# which `split_models` drops, so every one is optional.
SURFACE_EXTRA = [
    "relative_humidity_2m",
    "dew_point_2m",
    "wet_bulb_temperature_2m",
    "shortwave_radiation",
    "direct_radiation",
    "diffuse_radiation",
    "snow_depth",
    "cape",
]
# Model-specific: NBM's snow level and chances (US), GFS's and HRRR's freezing-rain flag,
# ECMWF's precipitation type (WMO code table 4.201: 3 freezing rain, 8 ice pellets,
# 12 freezing drizzle).
MODEL_EXTRA = [
    "snowfall_height",
    "snowfall_probability",
    "freezing_rain_probability",
    "ice_pellets_probability",
    "categorical_freezing_rain",
    "precipitation_type",
]
RICH_LEVELS = (850, 800, 750, 700, 650, 600, 500)
UPPER_HOURLY_RICH = [
    f"{v}_{p}hPa"
    for p in RICH_LEVELS
    for v in (
        "temperature",
        "relative_humidity",
        "wind_speed",
        "wind_direction",
        "geopotential_height",
    )
]
BLEND_HOURLY_RICH = [*BLEND_HOURLY, *SURFACE_EXTRA]
MULTI_HOURLY_RICH = [*MULTI_HOURLY, *SURFACE_EXTRA, *MODEL_EXTRA]

# The cloud cover through the air above a location: one model's for its cloud layers (the
# map's 3D clouds), and from a self-hosted server every model's, for how much each band is
# in cloud (analysis/visibility.py). Every ~50 hPa (~500 m) through the heights mountains
# reach, coarser above; 925 hPa for ECMWF, whose levels skip 950 and 900. The pressure
# levels' heights come with them. A model without a level answers it empty.
CLOUD_LEVELS = (1000, 950, 925, 900, 850, 800, 750, 700, 650, 600, 500, 400, 300)
# Each level's cloud and height, and the model's own low, mid and high cloud, which the
# levels are scaled to (analysis/clouds.py). From a self-hosted server also each level's
# humidity and temperature: Open-Meteo's cloud at a level misses cold cloud, and
# clouds.py raises it for ice. The upper-air request already carries both at
# RICH_LEVELS for the same models, so the clouds request asks only for the other levels
# and the two are joined (inputs.fill_cloud_levels).
CLOUD_HOURLY = [
    *[f"cloud_cover_{p}hPa" for p in CLOUD_LEVELS],
    *[f"geopotential_height_{p}hPa" for p in CLOUD_LEVELS],
    "cloud_cover_low",
    "cloud_cover_mid",
    "cloud_cover_high",
]
CLOUD_OWN_LEVELS = tuple(p for p in CLOUD_LEVELS if p not in RICH_LEVELS)
CLOUD_SHARED_VARS = ("relative_humidity", "temperature")
CLOUD_HOURLY_RICH = [
    *CLOUD_HOURLY,
    *[f"{v}_{p}hPa" for v in CLOUD_SHARED_VARS for p in CLOUD_OWN_LEVELS],
]
CLOUD_DAYS = 10  # the map's timeline

# Per model at the snow station's own spot and elevation, for the scorecard only: the
# bands stay where the location puts them.
STATION_HOURLY = ["snowfall", "precipitation"]

ENSEMBLE_HOURLY = ["snowfall"]
ENSEMBLE_MEMBERS = {"gfs_seamless": 31, "ecmwf_ifs025": 51, "gem_global": 21, "icon_seamless": 40}


def estimate_weight(*, points: int, days: int, variables: int) -> float:
    """Open-Meteo's fractional call count, roughly.

    A call counts as more than one when it asks for more than 10 variables
    (variables multiply by models and ensemble members) or more than 14 days;
    each location counts separately.
    """
    return round(points * max(1.0, days / 14) * max(1.0, variables / 10), 2)


def _coords(loc: Location) -> dict[str, str]:
    return {
        "latitude": ",".join(f"{b.lat:g}" for b in loc.bands),
        "longitude": ",".join(f"{b.lon:g}" for b in loc.bands),
        "elevation": ",".join(f"{b.elev_m:g}" for b in loc.bands),
    }


def _common() -> dict[str, str]:
    return {"timezone": "auto", "timeformat": "unixtime"}


# Whole days before today the blend returns every run (the Backcountry tab's past 72
# hours, the Observed tab's newest days).
BLEND_PAST_DAYS = 3


def blend_request(
    loc: Location, *, past_days: int = BLEND_PAST_DAYS, forecast_days: int = 16, rich: bool = False
) -> Request:
    """The high-resolution blend (`best_match`) at every band: 16 days (milestone 4B),
    today and the next 15, as far as the multi-model forecast. The self-hosted server's
    blend carries every column to the end of day 16 (checked 28 Nov 2026); on the
    public API 19 days with the past ones weigh ~8.6 instead of 6.3."""
    hourly = BLEND_HOURLY_RICH if rich else BLEND_HOURLY
    params = {
        **_coords(loc),
        **_common(),
        "hourly": ",".join(hourly),
        "daily": ",".join(BLEND_DAILY),
        "past_days": str(past_days),
        "forecast_days": str(forecast_days),
    }
    w = estimate_weight(
        points=3,
        days=past_days + forecast_days,
        variables=len(hourly) + len(BLEND_DAILY),
    )
    lean = blend_request(loc, past_days=past_days, forecast_days=forecast_days) if rich else None
    return Request("blend", SOURCE, FORECAST_URL, params, w, lean)


# The Observed tab's last 7 days (docs/OBSERVED-REDESIGN-PLAN.md) reach further back than
# the blend's past: the older days come from one request a day (`older_past_request`),
# since finished days don't change. Asked from this many days before today …
OLDER_PAST_FROM = 7
# … to this many (one more each end than the window needs, so a day in UTC rather than
# local time still covers it; the blend's own hours win where the two overlap).
OLDER_PAST_TO = BLEND_PAST_DAYS


def older_past_request(loc: Location, today: date) -> Request:
    """The blend at every band for the days before its own past (the Observed tab's
    last 7 days): the same variables, `today` the location's date. 5 days: weight 6 on
    the public API, once a day."""
    params = {
        **_coords(loc),
        **_common(),
        "hourly": ",".join(BLEND_HOURLY),
        "start_date": (today - timedelta(days=OLDER_PAST_FROM)).isoformat(),
        "end_date": (today - timedelta(days=OLDER_PAST_TO)).isoformat(),
    }
    w = estimate_weight(
        points=3, days=OLDER_PAST_FROM - OLDER_PAST_TO + 1, variables=len(BLEND_HOURLY)
    )
    return Request("blend_before", SOURCE, FORECAST_URL, params, w)


def multimodel_request(
    loc: Location, models: list[str], *, forecast_days: int = 16, rich: bool = False
) -> Request:
    hourly = MULTI_HOURLY_RICH if rich else MULTI_HOURLY
    params = {
        **_coords(loc),
        **_common(),
        "hourly": ",".join(hourly),
        "models": ",".join(models),
        "forecast_days": str(forecast_days),
    }
    w = estimate_weight(points=3, days=forecast_days, variables=len(hourly) * len(models))
    lean = multimodel_request(loc, models, forecast_days=forecast_days) if rich else None
    return Request("multi", SOURCE, FORECAST_URL, params, w, lean)


def upper_air_request(
    loc: Location,
    models: list[str],
    *,
    forecast_days: int = 16,
    past_days: int = 3,
    rich: bool = False,
) -> Request:
    """Free-air fields at the summit. The past days feed the wind-loading rose."""
    top = loc.band("summit")
    hourly = UPPER_HOURLY_RICH if rich else UPPER_HOURLY
    params = {
        "latitude": f"{top.lat:g}",
        "longitude": f"{top.lon:g}",
        **_common(),
        "hourly": ",".join(hourly),
        "models": ",".join(models),
        "past_days": str(past_days),
        "forecast_days": str(forecast_days),
    }
    w = estimate_weight(
        points=1, days=forecast_days + past_days, variables=len(hourly) * len(models)
    )
    lean = (
        upper_air_request(loc, models, forecast_days=forecast_days, past_days=past_days)
        if rich
        else None
    )
    return Request("upper", SOURCE, FORECAST_URL, params, w, lean)


def clouds_request(
    loc: Location,
    model: str,
    *,
    forecast_days: int = CLOUD_DAYS,
    rich: bool = False,
    fallback: bool = True,
) -> Request:
    """One model's cloud cover at every pressure level over the location's middle.
    `rich` (a self-hosted server): with the levels' humidity and temperature too, and a
    fallback asks the public API for the lean request; `fallback=False`: none at all."""
    mid = loc.band("mid")
    hourly = CLOUD_HOURLY_RICH if rich else CLOUD_HOURLY
    params = {
        "latitude": f"{mid.lat:g}",
        "longitude": f"{mid.lon:g}",
        **_common(),
        "hourly": ",".join(hourly),
        "models": model,
        "forecast_days": str(forecast_days),
    }
    w = estimate_weight(points=1, days=forecast_days, variables=len(hourly))
    lean = clouds_request(loc, model) if rich and fallback else None
    return Request("clouds", SOURCE, FORECAST_URL, params, w, lean, fallback)


def cloud_models(cfg: ForecastConfig, country: str, *, rich: bool) -> tuple[str, list[str]] | None:
    """The clouds request's models: the map's one, and with a self-hosted server every
    other model with pressure levels (the visibility's agreement). None: no clouds."""
    model = cfg.cloud_model(country)
    if not model:
        return None
    others = [m for m in cfg.upper_air_models(country) if m != model] if rich else []
    return model, others


def cloud_requests(loc: Location, cfg: ForecastConfig, *, rich: bool) -> dict[str, Request]:
    """The clouds, one request per model (the self-hosted server reads one request's
    models in turn, so they're asked for at once and joined with `merge_models`): the
    map's model first, then the others, the longest first. A short-range model is asked
    only for the days its runs reach; only the map's model falls back to the public API."""
    got = cloud_models(cfg, loc.country, rich=rich)
    if not got:
        return {}
    model, others = got
    short = set(cfg.short_range_for(loc.country))
    short_days = -(-cfg.short_range_hours // 24) + 1  # from local midnight today
    days = {m: short_days if m in short else CLOUD_DAYS for m in others}
    out = {model: clouds_request(loc, model, rich=rich)}
    for m in sorted(others, key=lambda m: -days[m]):
        out[m] = clouds_request(loc, m, forecast_days=days[m], rich=True, fallback=False)
    return out


def station_request(
    lat: float, lon: float, elev_m: float, models: list[str], *, forecast_days: int = 3
) -> Request:
    """Each model's snowfall and precipitation at the snow station, so the scorecard
    compares the station with a forecast for where it is, not for the mid band. Three
    days covers every forecast the scorecard keeps (up to two days ahead)."""
    params = {
        "latitude": f"{lat:g}",
        "longitude": f"{lon:g}",
        "elevation": f"{elev_m:.0f}",
        **_common(),
        "hourly": ",".join(STATION_HOURLY),
        "models": ",".join(models),
        "forecast_days": str(forecast_days),
    }
    w = estimate_weight(points=1, days=forecast_days, variables=len(STATION_HOURLY) * len(models))
    return Request("station", SOURCE, FORECAST_URL, params, w)


STATION_PAST_HOURLY = [
    "precipitation",
    "snowfall",
    "rain",
    "showers",
    "temperature_2m",
    "relative_humidity_2m",
]


def station_past_request(lat: float, lon: float, elev_m: float) -> Request:
    """The blend's past three days at the snow station's own spot and height: what the
    station is compared with before it corrects the bands' past days (the same model,
    like with like; docs/PAST-DAY-PLAN.md). One point, four days: weight 1."""
    params = {
        "latitude": f"{lat:g}",
        "longitude": f"{lon:g}",
        "elevation": f"{elev_m:.0f}",
        **_common(),
        "hourly": ",".join(STATION_PAST_HOURLY),
        "past_days": "3",
        "forecast_days": "1",
    }
    w = estimate_weight(points=1, days=4, variables=len(STATION_PAST_HOURLY))
    return Request("station_past", SOURCE, FORECAST_URL, params, w)


def ensemble_request(
    loc: Location, system: str, *, forecast_days: int = 16, bands: bool = True
) -> Request:
    """One system's members' snowfall for 16 days (days 11–16 show in the Confidence
    tab's running totals and day chart). `bands`: at base, mid and summit in one request
    (three points, weight × 3; milestone 4), so each band has its own ensemble; else mid
    only, which the other bands scale."""
    pts = loc.bands if bands else [loc.band("mid")]
    params = {
        "latitude": ",".join(f"{b.lat:g}" for b in pts),
        "longitude": ",".join(f"{b.lon:g}" for b in pts),
        "elevation": ",".join(f"{b.elev_m:g}" for b in pts),
        **_common(),
        "hourly": ",".join(ENSEMBLE_HOURLY),
        "models": system,
        "forecast_days": str(forecast_days),
    }
    members = ENSEMBLE_MEMBERS.get(system, 30)
    w = estimate_weight(
        points=len(pts), days=forecast_days, variables=len(ENSEMBLE_HOURLY) * members
    )
    return Request(f"ens_{system}", SOURCE, ENSEMBLE_URL, params, w)


def elevation_request(points: list[tuple[float, float]]) -> Request:
    params = {
        "latitude": ",".join(f"{lat:g}" for lat, _ in points),
        "longitude": ",".join(f"{lon:g}" for _, lon in points),
    }
    return Request("elevation", SOURCE, ELEVATION_URL, params, 0.0)


def location_requests(
    loc: Location, cfg: ForecastConfig, *, ensembles: bool = True, rich: bool = False
) -> list[Request]:
    """Every Open-Meteo request one full run makes for one location. `rich`: the longer
    variable lists, for a self-hosted server."""
    reqs = [
        blend_request(loc, rich=rich),
        multimodel_request(loc, cfg.models_for(loc.country), rich=rich),
        upper_air_request(loc, cfg.upper_air_models(loc.country), rich=rich),
    ]
    reqs += list(cloud_requests(loc, cfg, rich=rich).values())
    if ensembles:
        reqs += [ensemble_request(loc, s) for s in cfg.ensembles]
    return reqs


def public_daily_weight(loc: Location, cfg: ForecastConfig, local: Collection[str] = ()) -> float:
    """Estimated weight per day of one location's ensembles on the public API at their
    richest (all three bands, every scheduled run; `snowwatch/budget.py` picks the tier
    actually used): every system but those the self-hosted server answers (`local`,
    milestone 1b), which are free."""
    ens = sum(
        ensemble_request(loc, s).weight * len(cfg.schedule.runs_for(s))
        for s in cfg.ensembles
        if s not in local
    )
    return round(ens, 1)


def local_daily_weight(loc: Location, cfg: ForecastConfig) -> float:
    """Estimated weight per day of everything else (forecasts at every band, upper air,
    clouds): free on a self-hosted server, public otherwise."""
    base = sum(r.weight for r in location_requests(loc, cfg, ensembles=False))
    older = older_past_request(loc, date(2026, 1, 1)).weight  # once a day
    return round(base * len(cfg.schedule.runs_utc) + older, 1)


def daily_weight(loc: Location, cfg: ForecastConfig) -> float:
    """Estimated Open-Meteo weight per day for one location on the default schedule."""
    return round(public_daily_weight(loc, cfg) + local_daily_weight(loc, cfg), 1)


def merge_models(answers: dict[str, Any]) -> Any:
    """Single-model answers (`{model: answer}`, each from a request with one `models`)
    joined into the answer one request for all of them gives: each hourly field gets the
    model's suffix (`snowfall` → `snowfall_gfs_seamless`), aligned on the first answer's
    hours. Multi-point answers (lists) are joined point by point.

    The self-hosted server reads one request's models one after another; asked for one
    model each, at once, a new area's multi-model forecast came back in 3.8 s instead of
    13 s (spots, docs/OPEN-METEO-PLAN.md milestone 2)."""
    models = list(answers)
    if not models:
        raise ValueError("no answers to merge")
    first = answers[models[0]]
    if isinstance(first, list):
        return [
            _merge_point({m: answers[m][i] for m in models if i < len(answers[m])})
            for i in range(len(first))
        ]
    return _merge_point(answers)


def _merge_point(answers: dict[str, Any]) -> dict[str, Any]:
    base = next(iter(answers.values()))
    times = list((base.get("hourly") or {}).get("time") or [])
    out = {k: v for k, v in base.items() if k not in ("hourly", "hourly_units")}
    hourly: dict[str, list[Any]] = {"time": times}
    units: dict[str, Any] = {"time": (base.get("hourly_units") or {}).get("time", "unixtime")}
    for model, ans in answers.items():
        h = ans.get("hourly") or {}
        own = h.get("time") or []
        at = {t: i for i, t in enumerate(own)}
        same = list(own) == times
        for key, values in h.items():
            if key == "time":
                continue
            name = f"{key}_{model}"
            if same:
                hourly[name] = list(values)
            else:
                hourly[name] = [values[at[t]] if t in at else None for t in times]
            units[name] = (ans.get("hourly_units") or {}).get(key)
    out["hourly"] = hourly
    out["hourly_units"] = units
    return out
