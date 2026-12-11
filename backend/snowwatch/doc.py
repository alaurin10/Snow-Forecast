"""The snapshot document: everything the UI shows for one location, built once per run.

Metric units throughout (cm of snow, mm of water, °C, m, km/h); the browser
converts. Snow depths are the headline depth (config `depth_method`: the
temperature-based snow-to-liquid ratio, or Open-Meteo's fixed 7:1) unless a field
says otherwise (`*_raw` is 7:1, `*_slr` the temperature-based ratio). Times are
local ISO strings with their UTC offset. Hourly data is columnar (one list per
field) to keep the gzipped document small.
"""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator

from snowwatch.models import Webcam
from snowwatch.urls import clean_links

DOC_VERSION = 3


class EnsStats(BaseModel):
    p10: float | None
    p50: float | None
    p90: float | None
    mean: float | None
    n: int
    estimated: bool = False  # scaled from the mid band, not run at this elevation


class PeriodOut(BaseModel):
    key: str
    date: str
    kind: str
    label: str
    start: str
    hours: int
    snow_cm: float | None  # headline depth (config depth_method)
    snow_cm_raw: float | None  # model snowfall, 7:1
    snow_cm_slr: float | None  # snow water × temperature-based ratio
    swe_mm: float | None
    water_mm: float | None
    rain_mm: float | None
    basis: str | None
    nmodels: int
    models: dict[str, float | None]  # cm per model, None where a model has ended
    blend_cm: float | None
    ens: EnsStats | None
    ptype: str
    slr: float | None
    quality: str | None
    tmin_c: float | None
    tmax_c: float | None
    snow_level_min_m: float | None
    wind_max_kmh: float | None
    gust_max_kmh: float | None
    cloud_mean: float | None
    pop_max: float | None
    # Milestone 3 (a self-hosted Open-Meteo server); None/empty without its data.
    slr_col: float | None = None  # the column snow ratio (warmest air up to 500 hPa, wind)
    wetbulb_min_c: float | None = None
    wetbulb_max_c: float | None = None
    # How the snow level was found over most of the period: "wb" from the wet-bulb
    # profile, "fl" the freezing level less a fixed offset.
    snow_level_how: str | None = None
    frz: str | None = None  # "freezing_rain" or "sleet" in some hour of the period
    frz_h: int = 0  # hours of it
    cape_max: float | None = None  # J/kg, the high-resolution blend
    showery: bool = False  # snowy with enough CAPE for bursts heavier than the totals


class WindowOut(BaseModel):
    snow_cm: float | None  # the sum of the periods' snow_cm
    snow_cm_raw: float | None
    snow_cm_slr: float | None
    ens: EnsStats | None
    ens_raw: EnsStats | None = None
    ens_slr: EnsStats | None
    # Sorted member totals for exceedance curves (mid band only; other bands
    # multiply by `scale`).
    members_cm: list[float] = []
    members_cm_raw: list[float] = []
    scale: float | None = None


class HourlyOut(BaseModel):
    t: list[str]
    snow_cm: list[float | None]
    swe_mm: list[float | None]
    water_mm: list[float | None]
    rain_mm: list[float | None]
    ptype: list[str]
    temp_c: list[float | None]
    temp_lo: list[float | None]
    temp_hi: list[float | None]
    fl_m: list[float | None]
    fl_lo: list[float | None]
    fl_hi: list[float | None]
    snow_level_m: list[float | None]
    wind_kmh: list[float | None]
    wind_hi: list[float | None]
    gust_kmh: list[float | None]
    wdir: list[float | None]
    cloud: list[float | None]
    cloud_low: list[float | None]
    cloud_mid: list[float | None]
    cloud_high: list[float | None]
    pop: list[float | None]
    visibility_m: list[float | None]
    is_day: list[float | None]
    wcode: list[float | None]
    # Snow-to-liquid ratio from the temperature (the configured bands); None when it is
    # too warm for snow. Empty in snapshots built before this field existed.
    slr: list[float | None] = []
    # Milestone 3: wet-bulb temperature (°C), how the snow level was found ("wb" or
    # "fl", as PeriodOut), and freezing rain or sleet in the hour. Empty without the data.
    wetbulb_c: list[float | None] = []
    snow_level_how: list[str | None] = []
    frz: list[str | None] = []
    # Air pressure (hPa) at the band's own elevation (what a barometer there reads), and
    # the same reduced to sea level (what weather maps draw). Empty without the data.
    pressure_hpa: list[float | None] = []
    msl_hpa: list[float | None] = []


class SkyOut(BaseModel):
    """How well you'll see on the mountain, hour by hour, as far as the cloud data reaches
    (~10 days; analysis/visibility.py). An estimate: the models' levels are ~500 m apart.

    Kept small, one character an hour. A chance is in tenths: "0" under 5%, "9" 85% or
    more. "-": no data that hour."""

    start: str  # the first hour (local ISO): the same as the bands' hourly `t[0]`
    step_h: int = 1
    # The cross-section's heights above sea level, lowest first: the mountain's own
    # heights closely spaced, then on up through the mid and high cloud to ~10 km.
    z_m: list[int]
    # Each hour: the cloud cover at each height, the models' mean (one digit per height;
    # "" no data).
    cloud: list[str]
    # Each band, base first: one letter an hour, "c" clear, "a" above the clouds, "g"
    # overcast (grey, under the cloud), "f" flat light (fog, in cloud), "w" whiteout.
    vis: list[str]
    in_cloud: list[str]  # each band: the chance the band is in cloud, a digit an hour
    sources: list[str]  # the models behind it ("nbm": NBM's cloud heights)


class ElevationOut(BaseModel):
    temp_now_c: float | None
    tmin24_c: float | None
    tmax24_c: float | None
    last24_cm: float | None  # snowfall over the past 24 h (high-res blend)
    next24_cm: float | None
    next5_cm: float | None
    d6_10_cm: float | None


class PastSources(BaseModel):
    """Where each past hour's values came from, aligned with `BandOut.past.t`: "stn"
    (measured nearby), "obs" (an analysis of observations) or "mdl" (the model's
    estimate). One list per group of values (docs/PAST-DAY-PLAN.md)."""

    water: list[str | None]  # precipitation, snow and rain
    temp: list[str | None]  # temperature, wet-bulb, snow ratio
    wind: list[str | None]  # wind, gusts, direction
    cloud: list[str | None]  # cloud cover, visibility
    # The model's own water for each hour (mm), before any station or analysis: what the
    # correction started from (and what the daily check compares, milestone 6).
    model_mm: list[float | None] = []


class PastInfo(BaseModel):
    """What the past days behind the chart are made from, for the About card."""

    start: str  # local midnight two days before today
    station: str | None = None  # the snow station that corrected them
    station_elev_m: float | None = None
    sources: list[str] = []  # the analyses used ("mrms", "urma", "capa", …), best first


class BandOut(BaseModel):
    band: str
    label: str
    elev_m: float
    periods: list[PeriodOut]
    windows: dict[str, WindowOut]
    hourly: HourlyOut
    stats: ElevationOut
    # The past days before `hourly` (which starts now): the same fields, from local
    # midnight two days before today up to now, and each value's source. None in
    # snapshots built before it existed.
    past: HourlyOut | None = None
    past_src: PastSources | None = None
    # Snow on the ground here each morning of the last 8 days, oldest first, from SNODAS
    # (US) or CaLDAS (Canada) read at this band's height (snowwatch/ground.py).
    past_depth: list[DepthDay] | None = None


class DepthDay(BaseModel):
    date: str
    depth_cm: float
    src: str  # "snodas" | "caldas"


class DailyEns(BaseModel):
    p10: float | None
    p50: float | None
    p90: float | None
    n: int


class DailyRow(BaseModel):
    date: str
    hours: int
    models: dict[str, float | None]  # cm per model for the day
    models_cum: dict[str, float | None]
    ens_cum: dict[str, DailyEns | None]  # per ensemble system, running total
    pooled_cum: DailyEns | None
    # Set once the pooled band has stopped (the shortest ensemble ended): the
    # system whose own band in ens_cum carries on.
    pooled_tail: str | None
    ens_day: DailyEns | None  # this day alone, all members pooled
    snow_level_min_m: float | None


class SunDay(BaseModel):
    date: str
    sunrise: str | None
    sunset: str | None
    daylight_s: float | None


class Alert(BaseModel):
    event: str | None
    headline: str | None
    severity: str | None
    onset: str | None
    ends: str | None
    url: str | None


class SnotelDay(BaseModel):
    date: str
    depth_cm: float | None
    swe_mm: float | None
    temp_c: float | None
    precip_mm: float | None
    tmin_c: float | None = None  # the day's own low and high
    tmax_c: float | None = None


class StationHours(BaseModel):
    """The snow station's hourly readings over the Observed tab's days: one a hour from
    `start` (the past's first hour) to now, None where it sent none."""

    start: str
    depth_cm: list[float | None]
    swe_mm: list[float | None]
    prec_mm: list[float | None]  # the gauge's running total
    temp_c: list[float | None]


class SnowSeason(BaseModel):
    """The snow station's snow water this season beside its median (swemedian.py), by
    day from `start` (1 Oct): this season's to today, the median for the whole season."""

    start: str
    swe_mm: list[float | None]
    median_mm: list[float | None]


class Snotel(BaseModel):
    triplet: str
    name: str | None
    elev_m: float | None
    obs_time: str | None
    depth_cm: float | None
    swe_mm: float | None
    change24_cm: float | None
    change72_cm: float | None
    daily: list[SnotelDay]
    network: str = "NRCS SNOTEL"
    distance_km: float | None = None  # from the mid band
    season: SnowSeason | None = None
    hours: StationHours | None = None


class MountainDay(BaseModel):
    """One day at a weather station on the mountain, as it recorded it (an observer's
    board and gauge, or a snowpack sensor's change by the next morning)."""

    date: str  # the local day
    new_snow_cm: float | None  # snowfall that day (a sensor's: how much deeper it got)
    rain_mm: float | None
    # All the water: rain and melted snow (a pillow with no gauge: what the snowpack gained)
    precip_mm: float | None
    depth_cm: float | None  # snow on the ground
    tmin_c: float | None
    tmax_c: float | None


class MountainStation(BaseModel):
    """A weather station on the mountain itself (docs/OBSERVED-PLAN.md): within 10 km of
    the resort and within its elevations, found in the station networks or listed in
    config/resort-stations.yaml. Unlike a snow station in another valley, it speaks for
    its own elevation of the resort."""

    band: str | None  # the location's elevation it's nearest (base, mid, summit), if close
    id: str  # as its network names it ("1108906", "642:WA:SNTL", "2A06P:BC:ASWS", "USC00453859")
    name: str
    network: str  # "Environment Canada", "NRCS SNOTEL", …
    elev_m: float | None
    # How its new snow is measured: "observer" (on a snow board, each day), "sensor" (how
    # much deeper the snow got, which settling makes read low), None (it doesn't).
    snow_method: Literal["observer", "sensor"] | None = None
    distance_km: float | None = None  # from the nearest band point
    url: str | None = None
    daily: list[MountainDay]  # oldest first; the newest days can be missing (published late)


class Flag(BaseModel):
    """Something worth a look (see docs/ARCHITECTURE.md). The browser words it in your units."""

    type: str  # powder_day, storm_incoming, model_outlier, low_confidence, rain_on_snow, …
    severity: str  # info, notice, warning
    date: str | None = None
    period_key: str | None = None
    value: float | None = None  # metric: cm, mm, km/h, m or °C, depending on the type
    value2: float | None = None
    model: str | None = None  # model_outlier: which model
    detail: str | None = None  # e.g. below_base / above_mid, the rating, the NWS event
    first_run: int | None = None  # the run that first raised it (for "New")


class RidgeOut(BaseModel):
    """Free-air wind at summit height, aligned with each band's `hourly.t`."""

    level_m: float
    kmh: list[float | None]
    dir: list[float | None]


class RoseOut(BaseModel):
    """Where wind would drift new snow: snowfall × ridge wind per sector (N first, clockwise)."""

    window: str  # past72, next48 (the Backcountry tab), past48, next24, next72 (the map)
    sectors: list[float]  # share of the loading, wind blowing from that sector
    snow_cm: float  # summit snowfall in the window
    mean_kmh: float | None
    wind_from: str | None
    loading: list[str]  # lee aspects
    label: str


class WarmingOut(BaseModel):
    """The biggest 24 h warming in the next 72 h, and rain falling on snow."""

    fl_rise_m: float | None
    fl_rise_at: str | None
    temp_rise_c: float | None  # mid band
    temp_rise_at: str | None
    rain_on_snow_mm: float | None  # rain at mid in the next 48 h when snow is on the ground


class RefreezeNight(BaseModel):
    date: str  # the date the night starts
    band: str
    status: str  # Good, Partial, None, Unknown
    low_c: float | None
    clear_frac: float | None


class SkyDay(BaseModel):
    """Daytime sky at the summit: mean cloud per layer (%) and the lowest visibility."""

    date: str
    cloud_low: float | None
    cloud_mid: float | None
    cloud_high: float | None
    vis_min_m: float | None
    # Daylight hours with rime or icing likely (very humid air between −10 and 0 °C) and
    # with fog or flat light likely (very humid with low cloud or poor visibility). None
    # without humidity (milestone 3's data).
    rime_h: int | None = None
    fog_h: int | None = None


class StormOut(BaseModel):
    past72_cm: float | None  # summit, high-res blend
    next48_cm: float | None


class OutlookLevels(BaseModel):
    """How hard each weather factor pushes on the snowpack: 0 nothing, 1 some,
    2 strong, 3 very strong (thresholds in config `backcountry:`)."""

    snow: int  # new snow: the day's, or the 72 h total
    wind: int  # drifting: sustained ridge wind with snow to move
    rain: int  # rain onto snow
    warm: int  # a sharp warm-up, or a thaw at the summit
    sun: int = 0  # strong sun on slopes (an estimate: 0 without radiation data)


class OutlookDay(BaseModel):
    """One calendar day of avalanche weather: what the forecast would do to the
    snowpack, and the day's touring weather. Not a danger rating: it knows nothing of
    the snowpack itself. Snow, wind, sky and the thaw are the summit's; rain, the
    freezing level and warming are mid's."""

    date: str
    new_cm: float | None  # summit snowfall in the day (today: measured so far + forecast)
    storm_cm: float | None  # summit snowfall over the 72 h to the end of the day
    wind_kmh: float | None  # ridge wind, the mean of the day's strongest 6 h
    wind_from: str | None  # e.g. "SW" or "SW–W"
    loading: list[str] = []  # lee aspects, while there is recent snow to move
    rain_mm: float | None  # rain at mid; None with no snow for it to fall on
    rain_to_m: float | None  # the highest snow level while it rains
    fl_max_m: float | None  # the day's highest freezing level
    thaw_h: int  # hours above freezing at the summit
    temp_rise_c: float | None  # the biggest 24 h warming that ends in the day (mid)
    refreeze: list[RefreezeNight] = []  # the night before, per band
    sky: SkyDay | None = None  # daytime cloud and visibility at the summit
    # Sunshine on 35° slopes facing N, E, S and W at the summit (kWh/m² in the day), an
    # estimate from the radiation forecast; None without it.
    sun_kwh: dict[str, float | None] | None = None
    levels: OutlookLevels
    stress: int  # 0 little, 1 some, 2 strong, 3 very strong
    trend: str | None  # rising, steady or easing against the day before


class OutlookSteps(BaseModel):
    """The values where each outlook factor becomes some, strong and very strong
    (config `backcountry:`), so the page can say what its levels mean."""

    snow_cm: list[float]  # new snow in the day at the summit
    storm_cm: list[float]  # or over 72 h
    wind_kmh: list[float]  # ridge wind, the day's strongest 6 h
    rain_mm: list[float]  # rain onto snow at mid
    rise_c: list[float]  # warming within 24 h at mid
    thaw_h: list[float]  # hours above freezing at the summit: some, strong
    sun_kwh: list[float] = []  # the sunniest aspect's sunshine in the day (kWh/m²)


class CornWindow(BaseModel):
    aspect: str  # E, S or W
    start: str  # when that aspect has likely softened
    end: str


class CornDay(BaseModel):
    """A spring corn window: after a refreeze, when sunny aspects soften (an estimate
    from the sun on 35° slopes and the temperature at mid)."""

    date: str
    refreeze: str  # the night before at mid: Good or Partial
    windows: list[CornWindow]


class BackcountryOut(BaseModel):
    rose: list[RoseOut]
    warming: WarmingOut
    refreeze: list[RefreezeNight]
    sky: list[SkyDay]
    storm: StormOut
    # Today and the days after it; empty in snapshots built before this existed.
    outlook: list[OutlookDay] = []
    # The outlook's thresholds; None in snapshots built before this existed.
    outlook_steps: OutlookSteps | None = None
    corn: list[CornDay] = []  # milestone 3: empty without radiation data


class Reason(BaseModel):
    """Why a day got its rating. The browser words it in the viewer's units."""

    code: str  # new_snow, heavy_wet, clear, above_clouds, grey, rain, gusts, flat_light, very_cold
    value: float | None = None


class DayOut(BaseModel):
    """One day for Plan a day and the ski-day rating. Snow and temperatures at mid."""

    date: str
    label: str  # "Today", "Thu"
    overnight_cm: float | None  # the night before
    day_cm: float | None
    quality: str | None
    rating: str | None  # resorts only: Powder, Great, Good, Fair, Poor
    score: int | None  # 5 = Powder … 1 = Poor
    reasons: list[Reason] = []
    gust_max_kmh: float | None  # summit, lift hours
    rain_mm: float | None  # mid, lift hours
    tmax_c: float | None
    tmin_c: float | None
    cloud_low: float | None
    vis_min_m: float | None
    wcode: float | None  # the day's most significant weather code at mid


class LocationMeta(BaseModel):
    id: str
    name: str
    kind: str
    region: str
    country: str
    tz: str
    lat: float
    lon: float
    links: dict[str, str]
    webcams: list[Webcam] = []

    @field_validator("links")
    @classmethod
    def _safe_links(cls, v: dict[str, str]) -> dict[str, str]:
        return clean_links(v)


class CloudsOut(BaseModel):
    """The cloud layers above a location hour by hour, from one model's cloud cover at each
    pressure level (analysis/clouds.py): an approximation, for the map's 3D clouds."""

    model: str
    start: int  # the first hour's start (Unix seconds)
    step_h: int = 1
    # Each hour's layers, lowest first: [base m, top m, cover %], heights above sea level.
    layers: list[list[Annotated[list[int], Field(min_length=3, max_length=3)]]]
    cover: list[int | None]  # each hour's layers together as one cover (%)


class SpotNearest(BaseModel):
    """The saved location nearest a spot."""

    id: str
    name: str
    km: float


class SpotPeak(BaseModel):
    """The named peak a spot is named after: on it (`bearing` None, within 0.5 km), or
    `km` away with the spot to its `bearing` (N, NE …). The app words the distance."""

    name: str
    km: float
    bearing: str | None = None


class SpotInfo(BaseModel):
    """A forecast for a point tapped on the map (a spot), made on request
    (snowwatch/spots.py). Its three bands share the point and differ in elevation."""

    lat: float  # the point, rounded to ~100 m
    lon: float
    elev_m: float  # the terrain's elevation there
    band: Literal["base", "mid", "summit"]  # the band that holds the point ("this spot")
    # How the bands were chosen from the terrain within 2.5 km: top (the point is near
    # the highest ground: summit = the point), bottom (near the lowest: base = the point),
    # slope (between: mid = the point), flat (bands 300 m below and above the point).
    method: Literal["top", "bottom", "slope", "flat"]
    # Ensembles: fresh (fetched for this spot), cached (fetched for a nearby one in the
    # last hours), allowance_spent (the day's public allowance is used up, so some or all
    # are missing), unavailable (none could be had).
    ensembles: Literal["fresh", "cached", "allowance_spent", "unavailable"]
    nearest: SpotNearest | None = None  # within 100 km
    peak: SpotPeak | None = None  # named after a peak within 6 km


class CalibrationOut(BaseModel):
    """The consensus is calibrated (milestone 5, `calibration: apply`): each model's
    amounts scaled by its bias at a snow station over past winters, the median
    weighted by how close each tended to be. For a spot, the nearest calibrated
    location's station (`location_id`, `km`)."""

    station: str | None = None
    station_name: str | None = None
    location_id: str | None = None
    location_name: str | None = None
    km: float | None = None


class SnowpackOut(BaseModel):
    """The models' snow on the ground at mid (milestone 3): for places with no station
    (every spot), and as a line beside a station's depth."""

    elev_m: float
    dates: list[str]  # each local day, its value at the start of the day
    depth_cm: list[float | None]  # the high-resolution blend
    now_cm: float | None
    models: dict[str, float | None]  # each model now


class PressureDay(BaseModel):
    """One local day of the air pressure (hPa), its mean over the day."""

    date: str
    # "forecast": the hourly forecast (the high-resolution blend); "ensemble": past its end,
    # NOAA's GEFS ensemble average, a rough guide to the pattern (highs and lows) only;
    # "long": past GEFS's 35 days, NOAA's CFS (four runs averaged), rougher still.
    source: Literal["forecast", "ensemble", "long"]
    msl: float | None  # at sea level
    # Ensemble and long-range days: the members' spread about their average (one standard deviation
    # either side, about two in three members); None on forecast days.
    msl_lo: float | None = None
    msl_hi: float | None = None
    # At each band's elevation, base first (Snapshot.bands' order), and the spread there.
    bands: list[float | None]
    bands_lo: list[float | None] = []
    bands_hi: list[float | None] = []


class PressureOut(BaseModel):
    """The air pressure day by day, as far ahead as there is any (snowwatch/outlook.py):
    the forecast's days, then GEFS's ensemble average to about 35 days, then CFS's
    average to about 60."""

    days: list[PressureDay]
    # The GEFS run the ensemble days come from (UTC, ISO); None without them.
    ensemble_run: str | None = None


class Snapshot(BaseModel):
    version: int = DOC_VERSION
    location: LocationMeta
    run_id: int | None
    generated_at: str
    now: str
    depth_method: str  # what snow_cm means: "slr" (temperature-based ratio) or "raw" (7:1)
    models: list[str]
    ensembles: dict[str, int]  # system → member count
    basis_switch: str | None  # start of the first period that uses the ensemble mean
    bands: list[BandOut]
    daily: list[DailyRow]
    sun: list[SunDay]
    alerts: list[Alert] = []
    snotel: Snotel | None = None
    # Weather stations on the mountain, by elevation (base first); empty where none is set.
    on_mountain: list[MountainStation] = []
    ridge: RidgeOut | None = None
    backcountry: BackcountryOut | None = None
    days: list[DayOut] = []
    flags: list[Flag] = Field(default_factory=list)
    warnings: list[str] = []
    clouds: CloudsOut | None = None
    # The cloud through the mountain's heights, for the chart's cloud view.
    sky: SkyOut | None = None
    spot: SpotInfo | None = None  # a forecast for a tapped point, not a saved location
    snowpack: SnowpackOut | None = None  # model snow depth (milestone 3)
    # Each model's latest run when this was made: model -> initialisation time (UTC, ISO),
    # from the model watcher (milestone 4); empty before it has looked.
    model_runs: dict[str, str] = {}
    # Where the forecast becomes less certain (milestone 4B): 5 and 10 days from now, as
    # local times. The chart marks both; days 11–16 have no ski-day rating.
    less_certain_from: list[str] = []
    # What the bands' past days are made from (docs/PAST-DAY-PLAN.md).
    past_info: PastInfo | None = None
    # Set when the consensus is calibrated from a station's past winters (milestone 5).
    calibration: CalibrationOut | None = None
    # The air pressure day by day to ~35 days; None without pressure in the forecast.
    pressure: PressureOut | None = None
