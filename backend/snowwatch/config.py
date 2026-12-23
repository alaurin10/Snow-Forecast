"""Forecast configuration (`config/forecast.yaml`)."""

from __future__ import annotations

import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import AfterValidator, AliasChoices, BaseModel, Field, field_validator

from snowwatch.analysis.backcountry import BackcountryConfig
from snowwatch.analysis.flags import FlagConfig
from snowwatch.analysis.skiday import SkiDayConfig
from snowwatch.analysis.snowlevel import PhysicsConfig
from snowwatch.analysis.visibility import VisibilityConfig
from snowwatch.settings import get_settings
from snowwatch.wx.board import BoardRefs


class ModelSets(BaseModel):
    global_: list[str] = Field(alias="global")
    short_range: dict[str, list[str]] = {}
    upper_air_exclude: list[str] = []
    # One model per country for each location's cloud layers (the map's 3D clouds): the
    # cloud cover at every pressure level from it. A country not listed takes the first.
    clouds: dict[str, str] = {"US": "gfs_seamless", "CA": "gem_seamless"}


class SlrBand(BaseModel):
    min_c: float | None
    ratio: float
    label: str


def _hhmm(v: str) -> str:
    if not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
        raise ValueError(f"{v!r} is not a HH:MM time")
    return v


HHMM = Annotated[str, AfterValidator(_hhmm)]


class Schedule(BaseModel):
    # "data": run each location a few minutes after a model it uses has a new run (at
    # most every 40 min, at least every 3 h; snowwatch/modelwatch.py), only with a
    # self-hosted Open-Meteo server. "fixed" (and always without one): runs_utc.
    refresh: Literal["data", "fixed"] = "data"
    runs_utc: list[HHMM] = Field(min_length=1)
    # When each ensemble system's runs are usually on the public API (UTC): a run asks a
    # system on the public API again once one of its times has passed since the last
    # answer (snowwatch/budget.py may use every other time). Systems the self-hosted
    # server answers are read every run instead.
    ensemble_runs: dict[str, list[HHMM]] = {}
    # Before milestone 4: one list for every system (still read when ensemble_runs is empty).
    ensemble_runs_utc: list[HHMM] = []

    def runs_for(self, system: str) -> list[str]:
        """A system's public-API times, sorted."""
        return sorted(self.ensemble_runs.get(system) or self.ensemble_runs_utc)

    backup_utc: HHMM = "10:00"
    # Avalanche centers publish 6–10 am Mountain time; check again after the runs.
    avalanche_utc: list[HHMM] = []
    vacuum_weekday: Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"] = "sun"


class MapConfig(BaseModel):
    """The Map page's weather pictures (see docs/MAP-PLAN.md)."""

    # The box they cover: south, west, north, east in degrees. Widened only to take in
    # a location outside it.
    region: tuple[float, float, float, float] = (31.0, -134.0, 57.0, -102.0)
    # Picture width in pixels (1700 over the default box is about 1.5 km a pixel).
    width: int = Field(1700, ge=200, le=4000)
    radar_minutes: int = Field(6, ge=1)
    # Radar beyond the box (docs/RADAR-PLAN.md M6): a coarser loop of radar and nowcast
    # over most of North America, drawn beneath the box's own. None: none.
    wide_region: tuple[float, float, float, float] | None = (15.0, -170.0, 72.0, -50.0)
    wide_width: int = Field(1800, ge=200, le=4000)  # about 4–7 km a pixel
    wide_minutes: int = Field(12, ge=1)
    # The pressure layer's box: highs and lows are ~1000 km across and come from far
    # away, so the whole world to 80° (Web Mercator stretches the poles out of reach).
    pressure_region: tuple[float, float, float, float] = (-80.0, -180.0, 80.0, 180.0)
    forecast_minutes: int = Field(30, ge=5)
    totals_minutes: int = Field(60, ge=10)
    # The other weather layers: snow level, wind, snow on the ground, observed snowfall
    # and clouds (each redrawn only when its sources change).
    layers_minutes: int = Field(30, ge=5)
    # NOAA NBM runs (UTC hours) used for the US beyond 48 h and for US snow totals. Only
    # the 00, 06, 12 and 18 UTC runs reach 10 days; each new run is ~60–80 MB to fetch.
    nbm_cycles: list[int] = [0, 12]
    # Recent satellite (Sentinel-2 round each location, docs/MAP-PLAN.md B6): how often to
    # look for new passes; how far back the stitched newest-clear view looks; how far
    # back whole scenes are looked for, what share of the 24 km area a whole scene must
    # see clearly and may miss, and how many are kept.
    sat_hours: int = Field(6, ge=1, le=48)
    sat_days: int = Field(30, ge=3, le=90)
    sat_scene_days: int = Field(60, ge=3, le=120)
    sat_min_clear: float = Field(0.85, gt=0, le=1)
    sat_max_nodata: float = Field(0.03, ge=0, lt=1)
    sat_keep: int = Field(3, ge=1, le=10)
    sat_wide_km: float = Field(36.0, ge=0, le=60)
    # Snow stations (SNOTEL and BC snow pillows) and Avalanche Canada's field reports
    # (Mountain Information Network): how often to fetch, and how far back reports go.
    stations_minutes: int = Field(60, ge=15)
    # Weather stations (snowwatch/wx/), hourly: from NOAA's public API the ski areas' and
    # avalanche centers' own and those near a ski area or a location (about 1,000 requests),
    # from Environment Canada western Canada's (about 200), and the snow stations' hours.
    weather_stations: bool = Field(
        True, validation_alias=AliasChoices("weather_stations", "resort_stations")
    )
    # What the ski areas' and avalanche centers' own gauges catch (wx/madis.py), about
    # 95 MB a day. NOAA asks to be told before it's put on a web page, so off until then.
    base_gauges: bool = False
    obs_minutes: int = Field(60, ge=15)
    obs_days: int = Field(14, ge=1, le=30)
    # Observations and their photos from NWAC's observations page (snowwatch/nwac_obs.py),
    # read in a headless browser this often while a location is in NWAC's area.
    nwac_obs: bool = True
    nwac_obs_minutes: int = Field(180, ge=60)
    # ECMWF's weeks and months ahead against the usual (the Long range layer,
    # snowwatch/longrange.py): 0.5° over the box from a self-hosted Open-Meteo server,
    # else 2° from the public API, EC46 every other day and SEAS5 a month a day (~480
    # calls a day, kept aside from the ensembles' budget).
    long_range: bool = True
    # The Long range layer's box with a self-hosted server: wider than the map's (taking
    # it in too), as the server's calls cost nothing (~28k points at 0.5°: ~4 minutes for
    # both systems' runs, ~4 MB of files and ~20 MB of pictures). None: the map's box.
    long_range_local_region: tuple[float, float, float, float] | None = (
        15.0,
        -170.0,
        72.0,
        -50.0,
    )

    # The Long range layer's months with NOAA's models over the ocean too (Temp, Precip,
    # Pattern and the sea's temperature): the box with the layer's own, where beyond
    # ECMWF's grid NOAA's models show alone, and down to 15° S for El Niño. NMME's whole
    # world comes in one file, so it costs no calls. None: the layer's own box.
    long_range_ocean_region: tuple[float, float, float, float] | None = (
        -15.0,
        -180.0,
        72.0,
        -75.0,
    )

    @field_validator("region", "long_range_local_region", "long_range_ocean_region")
    @classmethod
    def _box(
        cls, v: tuple[float, float, float, float] | None
    ) -> tuple[float, float, float, float] | None:
        if v is None:
            return v
        south, west, north, east = v
        if not (-85 <= south < north <= 85 and -180 <= west < east <= 180):
            raise ValueError("map.region is [south, west, north, east] in degrees")
        return v


class TerrainConfig(BaseModel):
    """The map's Avalanche layer (docs/MAP-PLAN.md, B7.2 and B7.3)."""

    # Terrain matching a listed problem, where the app's own estimate is off
    # (HAZARD_INDEX): the lowest slope that counts.
    problem_slope_deg: Literal[25, 30, 35] = 30
    # The experimental concern index: score = (base + wind + sun) × slope × match.
    # Slope factor at each angle, in between by straight lines: [degrees, factor]; 0
    # below the first, the last one's from there up.
    concern_slope: list[tuple[float, float]] = [
        (25, 0.3),
        (30, 0.75),
        (35, 1.0),
        (42, 1.0),
        (48, 0.7),
        (55, 0.35),
        (65, 0.15),
    ]
    # In a listed problem the match is its likelihood's factor × its largest size's.
    concern_likelihood: dict[str, float] = {
        "unlikely": 0.7,
        "possible": 0.85,
        "likely": 1.0,
        "very likely": 1.1,
        "almost certain": 1.2,
    }
    concern_size: list[tuple[float, float]] = [(1, 0.85), (2, 1.0), (3, 1.1), (4, 1.2)]
    concern_match_other: float = 0.6  # not in any listed problem
    concern_match_none: float = 0.8  # the bulletin lists no problems
    concern_wind_loaded: float = 0.5  # where the wind effect says loaded…
    concern_wind_scoured: float = -0.25  # …and where it says scoured
    concern_wind_effect: float = Field(0.2, gt=0, le=1)  # effect beyond this counts
    concern_wind_snow_cm: float = 20  # new snow (last 48 h) that brings in wind loading
    concern_sun: float = 0.5  # sunny E–S–W slopes on a wet-snow day
    concern_sun_hours: float = 3  # at least this much direct sun that day
    # Score thresholds for the elevated, high and very high classes.
    concern_classes: tuple[float, float, float] = (1.5, 2.5, 3.5)
    # Runouts: from terrain in a listed problem of at least this class (1 is elevated),
    # this steep, in patches of at least this area…
    runout_min_class: int = Field(1, ge=0, le=3)
    runout_slope: tuple[float, float] = (30, 55)
    runout_min_area_m2: float = Field(1000, ge=0)
    # …down to where the line back up to the start falls to this angle: [size, degrees],
    # in between by straight lines.
    runout_angle: list[tuple[float, float]] = [(1, 38), (2, 32), (3, 27), (4, 24), (5, 21)]
    # The most height a slide's speed can be worth, metres (v = √(2·g·h)).
    runout_max_head_m: float = Field(270, gt=0)

    @field_validator("concern_slope")
    @classmethod
    def _rising(cls, v: list[tuple[float, float]]) -> list[tuple[float, float]]:
        angles = [a for a, _ in v]
        if not v or angles != sorted(angles) or any(not 0 <= f <= 1 for _, f in v):
            raise ValueError("concern_slope: rising angles, factors from 0 to 1")
        return v

    @field_validator("concern_size")
    @classmethod
    def _sizes(cls, v: list[tuple[float, float]]) -> list[tuple[float, float]]:
        if not v or [a for a, _ in v] != sorted(a for a, _ in v) or any(f <= 0 for _, f in v):
            raise ValueError("concern_size: rising sizes, factors above 0")
        return v

    @field_validator("runout_angle")
    @classmethod
    def _angles(cls, v: list[tuple[float, float]]) -> list[tuple[float, float]]:
        degs = [d for _, d in v]
        if (
            not v
            or [a for a, _ in v] != sorted(a for a, _ in v)
            or degs != sorted(degs, reverse=True)
            or any(not 10 <= d <= 60 for d in degs)
        ):
            raise ValueError("runout_angle: rising sizes, falling angles from 60 to 10")
        return v

    @field_validator("concern_classes")
    @classmethod
    def _classes(cls, v: tuple[float, float, float]) -> tuple[float, float, float]:
        if not v[0] < v[1] < v[2]:
            raise ValueError("concern_classes must rise")
        return v


class SpotConfig(BaseModel):
    """Forecasts for any point (spots, docs/OPEN-METEO-PLAN.md milestone 2), offered only
    with a self-hosted Open-Meteo server (OPEN_METEO_URL)."""

    # Public Open-Meteo weight a day that spots' ensembles may use (each new point's
    # ensembles cost ~11.8): what the self-hosted server can't answer (milestone 1b).
    ensemble_allowance: int = Field(2000, ge=0)
    # A spot's ensembles are kept this long per 0.25° cell and 100 m of elevation.
    ensemble_cache_h: float = Field(6, gt=0, le=24)
    # A built spot is kept this long (until the models update) and for this many points.
    cache_minutes: int = Field(60, ge=1, le=360)
    cache_entries: int = Field(300, ge=1, le=5000)
    # With `calibration: apply`, a spot uses the nearest calibrated location's model
    # factors and weights when its station is within 15 km and 300 m of the spot.
    calibration: bool = False


class MountainRef(BaseModel):
    """A weather station on the mountain, for one of a location's elevations
    (config/resort-stations.yaml)."""

    band: Literal["base", "mid", "summit"]
    # Environment Canada's daily climate records: the one network listed by hand.
    network: Literal["eccc"]
    id: str = Field(pattern=r"^[0-9A-Z]{4,10}$")  # ECCC's climate identifier
    elev_m: float = Field(ge=-500, le=9000)  # ECCC's daily records don't carry it


class ForecastConfig(BaseModel):
    models: ModelSets
    ensembles: list[str]
    short_range_hours: int = 48
    consensus_min_models: int = 3
    blend_periods: int = 4
    periods: int = 32  # day and night halves: 16 days (milestone 4B)
    hourly_hours: int = 384
    day_start_hour: int = 6
    night_start_hour: int = 18
    min_period_hours: int = 6
    ensemble_min_members: int = 10
    ensemble_max_age_h: float = 13
    snowfall_cm_per_mm: float = 0.7
    snow_level_offset_m: float = 305
    slr_bands: list[SlrBand] = Field(min_length=1)
    # "column": the column snow ratio (milestone 3) where its data is, else "slr"'s.
    depth_method: Literal["raw", "slr", "column"] = "raw"
    # Each model's bias and weight at the location from its station's past winters
    # (milestone 5): "off"; "score" (the calibrated consensus is scored as cons_cal, the
    # headline unchanged); "apply" (the headline uses it).
    calibration: Literal["off", "score", "apply"] = "off"
    schedule: Schedule
    skiday: SkiDayConfig = SkiDayConfig()
    backcountry: BackcountryConfig = BackcountryConfig()
    visibility: VisibilityConfig = VisibilityConfig()
    flags: FlagConfig = FlagConfig()
    map: MapConfig = MapConfig()
    terrain: TerrainConfig = TerrainConfig()
    spots: SpotConfig = SpotConfig()
    physics: PhysicsConfig = PhysicsConfig()
    # Verification: the snow-to-water ratio for the observed-SWE depth estimate, and the
    # one that turns forecast snow water into settled snow, as a depth sensor sees it.
    verify_swe_ratio: float = 10
    verify_settled_ratio: float = Field(8, gt=0)
    # The past days behind the chart (docs/PAST-DAY-PLAN.md): correct the model's past
    # with the location's snow station. On only where scripts/backtest_past.py showed
    # it beats the model alone.
    past_station: bool = False
    # Weather stations on the mountain itself, by location id: from resort-stations.yaml
    # beside forecast.yaml (docs/OBSERVED-PLAN.md).
    mountain_stations: dict[str, list[MountainRef]] = {}
    # The stations on the Observed tab, by location id: from observed-stations.yaml beside
    # forecast.yaml. A location that isn't there gets its own by rule (wx/board.py).
    observed_stations: dict[str, BoardRefs] = {}

    @field_validator("slr_bands")
    @classmethod
    def _bands_warm_to_cold(cls, v: list[SlrBand]) -> list[SlrBand]:
        """Each band's lower bound is colder than the one before; the last is open-ended."""
        bounds = [b.min_c for b in v[:-1]]
        if any(b is None for b in bounds) or bounds != sorted(bounds, reverse=True):  # type: ignore[type-var]
            raise ValueError("slr_bands must go from warm to cold, ending with min_c: null")
        return v

    def models_for(self, country: str) -> list[str]:
        return [*self.models.global_, *self.models.short_range.get(country, [])]

    def short_range_for(self, country: str) -> list[str]:
        return list(self.models.short_range.get(country, []))

    def upper_air_models(self, country: str) -> list[str]:
        return [m for m in self.models_for(country) if m not in self.models.upper_air_exclude]

    def cloud_model(self, country: str) -> str | None:
        """The model for a location's cloud layers, or None if none is set."""
        clouds = self.models.clouds
        return clouds.get(country) or next(iter(clouds.values()), None)


def load_forecast_config(path: Path | None = None) -> ForecastConfig:
    path = path or get_settings().config_dir / "forecast.yaml"
    raw = yaml.safe_load(path.read_text())
    stations = path.parent / "resort-stations.yaml"
    if stations.exists() and "mountain_stations" not in raw:
        raw["mountain_stations"] = yaml.safe_load(stations.read_text()) or {}
    observed = path.parent / "observed-stations.yaml"
    if observed.exists() and "observed_stations" not in raw:
        raw["observed_stations"] = yaml.safe_load(observed.read_text()) or {}
    return ForecastConfig.model_validate(raw)


@lru_cache
def get_forecast_config() -> ForecastConfig:
    return load_forecast_config()
