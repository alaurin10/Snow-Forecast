"""The map's weather layers beside precipitation (docs/MAP-PLAN.md A5), drawn by the
`layers` job into the same folder and index as the frames (render.py):

  snowlevel  snow level, every 3 h to ~84 h: HRDPS-WEonG then RDPS-WEonG in Canada,
             NBM's SNOWLVL in the US, blended as numbers like the frames (blend.py);
             drawn as rain, mix or snow at the ground, and kept as the height above it
             (totaldata.encode_level) for the map to do the same at every elevation
  gust       wind gusts at 10 m, every 3 h to ~84 h: the same sources; with RDPS's 10 m
             wind direction as vectors for the map's moving lines, like the wind aloft's
  wind850    the free-air wind at three heights, low, mid and high: 850 hPa (about
  ridge      1,500 m), 700 hPa (about 3,000 m, ridge level; `ridge` for the wind effect
  wind250    and the loading roses) and 250 hPa (about 10,000 m, the jet stream). Fine
             over the box from RDPS every 3 h to ~84 h, which covers it all; with its
             direction kept for tap-for-numbers and as vectors for the map's arrows
  wide850    the same three heights coarse over the world (the pressure layer's box) from
  wide700    GFS at 1°, every 3 h to 84 h then every 6 h to 16 days, at the pressure
  wide250    layer's times: the map lays the box's fine pictures over them
  depth      snow on the ground, daily: SNODAS in the US, CaLDAS in Canada
  snowfall   snow that fell in the last 24, 48 and 72 h: NOHRSC (US only)
  clouds     GOES-West GeoColor, every half hour over the last 3 h; then the forecast
             cloud cover to 10 days (HRDPS, RDPS, GDPS in Canada, NBM in the US)
  temp       the 2 m temperature to 10 days, every 3 h then every 6 h (the same models as
             the forecast cloud cover), moved from each model's ground to the real one
  widetemp   the same round the world from GFS at 0.25°, every 3 h to 84 h then every 6 h to
             16 days: the map lays the box's fine numbers over it
  sst        the sea's temperature, daily, from the geostationary and polar satellites
  widesst    together: fine over the box and coarse over the world (seatemp.py)
  sstanom    the same against the usual (1991–2020)
  widesstanom
  coast      where the sea is, which the map leaves out of the temperature (seatemp.py)
  widecoast
  pressure   the sea-level pressure with isobars every 4 hPa: GFS every 3 h to 84 h, then
             every 6 h to 16 days; then GEFS's ensemble average every 12 h to ~35 days
  longsnow   the long range, from the files the worker keeps (longrange.py): a picture a
  longpattern week for six weeks from ECMWF's EC46, then a month to about six months out
  longtemp   from SEAS5, each against the usual: snowfall as % of it; the storm pattern
  longprecip (colder or milder, wetter or drier, as sure as the members are); the
  longpressure temperature; rain and snow; and the sea-level pressure, with lines every
             2 hPa and the wind's arrows, both against the usual. A month's pattern,
             temperature and rain and snow are SEAS5's and NMME's systems together
             (nmme.py): their average, as strong as they agree

Each picture is redrawn only when its inputs change (its key), like the frames. A layer
whose sources don't answer keeps the pictures it has.
"""

from __future__ import annotations

import hashlib
import logging
import math
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from snowwatch import longrange, nmme
from snowwatch.maps import cloudheights, isobars, land, seatemp, totaldata
from snowwatch.maps.bins import LAPSE_C_PER_M
from snowwatch.maps.blend import Layer, feather, feather_px, mosaic, north_weight
from snowwatch.maps.elevation import region_elevation
from snowwatch.maps.files import save_npy
from snowwatch.maps.geomet import (
    Grid,
    capabilities_dims,
    iso_ts,
    on_region,
    parse_times,
    ts_iso,
    wcs_grid,
)
from snowwatch.maps.palette import (
    DEPTH,
    JET,
    LONG_NEAR_PRECIP,
    LONG_NEAR_T_C,
    PRESSURE_REF,
    SNOWLEVEL,
    SNOWLINE,
    TEMP,
    TOTAL,
    WIND,
    agreement,
    paint_long_precip,
    paint_long_pressure,
    paint_long_sea,
    paint_long_snow,
    paint_long_temp,
    paint_pattern,
    sureness,
)
from snowwatch.maps.palette import LONG_PRESSURE_EVERY as LONG_LINES_HPA
from snowwatch.maps.region import (
    MAX_HEIGHT,
    Region,
    box_region,
    merc_x,
    merc_y,
    spread,
    stitch,
)
from snowwatch.maps.sources import gfs, gibs, nohrsc, snodas
from snowwatch.maps.sources.gfs import Gfs
from snowwatch.maps.sources.nbm import Nbm

if TYPE_CHECKING:
    from snowwatch.maps.render import LayerFrame, Renderer

log = logging.getLogger("snowwatch.precip")

HOUR = 3600
# Part of every snow level and gust picture's key: change it when how they're drawn changes,
# so pictures already on disk are redrawn.
DRAWING = 2
STEP_H = 3  # snow level and wind frames are 3-hourly
MS_TO_KMH = 3.6


@dataclass(frozen=True)
class Field:
    """A quantity from Canada's models and NBM, as one layer."""

    name: str  # the layer's name in the index
    prefix: str  # file name prefix
    hrdps: str  # GeoMet layers (WCS)
    rdps: str
    nbm_var: str  # NBM variable and level
    nbm_level: str
    valid: tuple[float, float]  # plausible values in the source's units
    scale: float  # source units → the picture's (m → m, m/s → km/h)
    ramp: list[tuple[float, str]]
    codes_to: float | None = None  # what GeoMet's negative codes mean (snow level: 0 m)
    drawing: int = DRAWING  # in each picture's key: change it to draw them again


SNOW_LEVEL = Field(
    "snowlevel",
    "sl",
    "HRDPS-WEonG_2.5km_SnowLevelHeight",
    "RDPS-WEonG_10km_SnowLevelHeight",
    "SNOWLVL",
    "0 m above mean sea level",
    (0.0, 9000.0),
    1.0,
    SNOWLEVEL,
    codes_to=0.0,
    drawing=3,  # 3: snow, mix or rain at the ground, with the numbers for the map
)
GUST = Field(
    "gust",
    "g",
    "HRDPS-WEonG_2.5km_WindGust",
    "RDPS-WEonG_10km_WindGust",
    "GUST",
    "10 m above ground",
    (0.0, 120.0),
    MS_TO_KMH,
    WIND,
    drawing=3,  # 3: with the 10 m wind's direction as vectors
)
GUST_DIR = "RDPS_10km_WindDir_10m"  # degrees, where the 10 m wind blows from
# Coded snow-level cells take a real value from up to this many cells away (HRDPS 2.5 km:
# ~15 km; RDPS 10 km: ~60 km): wide enough to cover a mountain range.
CODE_FILL_CELLS = 6
# Total cloud cover (%), Canada's models from finest to coarsest, and NBM's.
CLOUD_HRDPS = "HRDPS.CONTINENTAL_NT"  # hourly to 48 h; 0 outside HRDPS's domain
CLOUD_RDPS = "RDPS_10km_TotalCloudCover"  # hourly to 84 h
CLOUD_GDPS = "GDPS_15km_TotalCloudCover"  # hourly to 84 h, 3-hourly to 240 h
CLOUD_STEP_H = 3  # forecast cloud frames every 3 h…
CLOUD_LONG_STEP_H = 6  # …and every 6 h beyond RDPS's run
CLOUD_DRAWING = 3  # in each forecast cloud frame's key: change it to draw them again
# 2 m temperature (°C), Canada's models from finest to coarsest, and each one's ground
# (model orography, m: GeoMet has it with each model's WEonG layers; it never changes).
TEMP_HRDPS = "HRDPS.CONTINENTAL_TT"  # hourly to 48 h; 0 outside HRDPS's domain
TEMP_RDPS = "RDPS_10km_AirTemp_2m"  # hourly to 84 h
TEMP_GDPS = "GDPS_15km_AirTemp_2m"  # hourly to 84 h, 3-hourly to 240 h
GROUND = {
    "hrdps": "HRDPS-WEonG_2.5km_Orography",
    "rdps": "RDPS-WEonG_10km_Orography",
    "gdps": "GDPS-WEonG_15km_Orography",
}
GROUND_RANGE = (-500.0, 9000.0)
TEMP_RANGE_C = (-80.0, 60.0)
KELVIN = 273.15
TEMP_DRAWING = 2  # in each temperature frame's key: change it to draw them again
# The temperature round the world, on the sea's box (seatemp.WIDE_BOX).
WIDE_TEMP_WIDTH = 1440  # pixels across it: GFS's own 0.25°
WIDE_TEMP_DRAWING = 1  # in each of its frames' keys: change it to draw them again
RIDGE_SPEED = "RDPS_10km_WindSpeed_700mb"  # m/s
RIDGE_DIR = "RDPS_10km_WindDir_700mb"  # degrees, where the wind blows from
CALDAS = "CaLDAS-NSRPS_2.5km_SnowDepth"  # metres


@dataclass
class Run:
    """A GeoMet layer's newest run: its start (ISO) and its valid times."""

    ref: str
    times: list[int]


def run_of(r: Renderer, layer: str) -> Run | None:
    dims = capabilities_dims(r.net, layer)
    times = parse_times(dims.get("time", ""))
    if not times and dims.get("time.default"):
        # A single analysis ("t/t/PT0H"): the time is its default.
        try:
            times = [iso_ts(dims["time.default"])]
        except ValueError:
            times = []
    return Run(dims.get("reference_time.default", ""), times) if times else None


def grid(
    r: Renderer,
    layer: str,
    run: Run,
    t: int,
    region: Region,
    valid: tuple[float, float],
    smooth: bool = True,
    codes_to: float | None = None,
) -> np.ndarray | None:
    """One GeoMet layer at time t on the region (NaN where it has no value)."""
    g = wcs_grid(r.net, layer, ts_iso(t), region, ref=run.ref or None, cache_dir=r.wcs_dir)
    if g is None:
        return None
    if codes_to is not None:
        g = Grid(fill_codes(g.data, CODE_FILL_CELLS, codes_to), g.lon0, g.lat0, g.dlon, g.dlat)
    return on_region(g, region, valid, smooth=smooth)


def fill_codes(values: np.ndarray, passes: int, rest: float) -> np.ndarray:
    """GeoMet's snow level holds -1 or -2 where snow reaches the ground ("partially
    melted" or not at all): the snow level is somewhere below the ground there, not at sea
    level. On a mountain range standing above the snow level around it, the best guess is
    that surrounding level, so coded cells take their nearest real value within `passes`
    cells; wider areas (a cold air mass), beyond that reach, take `rest` (0 m: snow to
    the valleys)."""
    out = np.where(values < 0, -1.0, values).astype(np.float32)
    if (out == -1).any():
        out = spread(out, passes, empty=-1.0)
        out[out == -1] = rest
    return out


def draw(r: Renderer, region: Region) -> dict[str, list[LayerFrame]]:
    """Every layer that could be drawn this time; the others keep what they have."""
    old = r._layers_of(r._read(), region)
    out: dict[str, list[LayerFrame]] = {}
    parts: list[tuple[str, Callable[[], list[LayerFrame] | None]]] = [
        ("snowlevel", lambda: model_field(r, region, SNOW_LEVEL, old.get("snowlevel", []))),
        ("gust", lambda: model_field(r, region, GUST, old.get("gust", []))),
        *(
            (lv.local, lambda lv=lv: wind_local(r, region, lv, old.get(lv.local, [])))
            for lv in LEVELS
        ),
        ("depth", lambda: depth(r, region, old.get("depth", []))),
        ("snowfall", lambda: snowfall(r, region, old.get("snowfall", []))),
        ("clouds", lambda: clouds(r, region, old.get("clouds", []))),
        ("temp", lambda: temperature(r, region, old.get("temp", []))),
        ("widetemp", lambda: wide_temperature(r, old.get("widetemp", []))),
        ("pressure", lambda: pressure(r, region, old.get("pressure", []))),
        *(
            (name, lambda view=view, name=name: long_range(r, region, view, old.get(name, [])))
            for view, name in LONG_LAYERS.items()
        ),
    ]
    for name, job in parts:
        try:
            frames = job()
        except Exception:
            log.exception("map layer %s failed", name)
            frames = None
        if frames or (frames is not None and name in LONG_LAYERS.values() and name in old):
            # The long range's list is whole: weeks that are over leave it, and with the
            # layer off its pictures go.
            out[name] = frames
        elif name in old:
            log.warning("map layer %s: nothing new; keeping %d pictures", name, len(old[name]))
    # The wind aloft over the world: one GFS file a time gives all three heights, so one job.
    wide = {lv.wide: old.get(lv.wide, []) for lv in LEVELS}
    try:
        got = wind_wide(r, region, wide)
    except Exception:
        log.exception("map layer wind (world) failed")
        got = None
    for name, had in wide.items():
        if got and got.get(name):
            out[name] = got[name]
        elif had:
            log.warning("map layer %s: nothing new; keeping %d pictures", name, len(had))
    try:
        out |= seatemp.draw_coast(r, region, old)
    except Exception:
        log.exception("map layer coast failed")
    # The sea's temperature: its two boxes come one by one from a slow server, so last.
    try:
        out |= seatemp.draw(r, region, old)
    except Exception:
        log.exception("map layer sea temperature failed")
    return out


def _reuse(r: Renderer, old: list[LayerFrame]) -> dict[str, LayerFrame]:
    return {
        f.key: f
        for f in old
        if (r.dir / f.file).exists()
        and (not f.data or (r.dir / f.data).exists())
        and (not f.lines or (r.dir / f.lines).exists())
        and (not f.vectors or (r.dir / f.vectors).exists())
    }


def _parallel(jobs: list[Callable[[], LayerFrame | None]], workers: int = 2) -> list[LayerFrame]:
    with ThreadPoolExecutor(workers) as pool:
        return [f for f in pool.map(lambda j: j(), jobs) if f is not None]


# ---- Snow level and gusts ---------------------------------------------------------------


def model_field(
    r: Renderer, region: Region, spec: Field, old: list[LayerFrame]
) -> list[LayerFrame] | None:
    """Every 3 h to the end of RDPS's run: HRDPS where its domain reaches, RDPS beneath
    it (which covers everything), NBM in the US, fading across 48.5–49.5°N."""
    from snowwatch.maps.render import LayerFrame

    now = int(r.now())
    hr = run_of(r, spec.hrdps)
    rd = run_of(r, spec.rdps)
    if rd is None and hr is None:
        return None
    base = rd or hr
    assert base is not None
    times = [t for t in base.times if t > now and t % (STEP_H * HOUR) == 0]
    us: Nbm | None = r._nbm(region)
    prev = _reuse(r, old)
    w_hrdps = r._hrdps_weight(region) if hr is not None else None
    # The snow level is drawn as what falls on the ground: it needs the ground.
    ground = r._ground(region, region_elevation) if spec is SNOW_LEVEL else None
    if spec is SNOW_LEVEL and ground is None:
        return None
    gust_dir = run_of(r, GUST_DIR) if spec is GUST else None

    def job(t: int) -> Callable[[], LayerFrame | None]:
        def go() -> LayerFrame | None:
            use_h = hr is not None and w_hrdps is not None and t in hr.times
            use_r = rd is not None and t in rd.times
            lead = us.lead(t) if us is not None else 0
            use_n = us is not None and 1 <= lead <= 192
            key = "|".join(
                [
                    f"{spec.name}@{spec.drawing}",
                    str(t),
                    f"h:{hr.ref}" if use_h and hr else "-",
                    f"r:{rd.ref}" if use_r and rd else "-",
                    f"n:{us.run}:{lead}" if use_n and us else "-",
                    *(
                        [f"d:{gust_dir.ref}" if gust_dir and t in gust_dir.times else "-"]
                        if spec is GUST
                        else []
                    ),
                    region.key,
                ]
            )
            had = prev.get(key)
            if had is not None:
                return had
            layers: list[Layer] = []
            src: dict[str, str] = {}
            runs: dict[str, int] = {}
            if use_n and us is not None:
                v = us.field(lead, spec.nbm_var, spec.nbm_level)
                if v is not None:
                    v = np.where((v >= spec.valid[0]) & (v <= spec.valid[1]), v, np.nan)
                    layers.append(Layer("nbm", v * spec.scale, r._us_weight(region, v)))
                    src["south"] = "nbm"
                    runs["nbm"] = us.run
            north = ""
            if use_h and hr is not None and w_hrdps is not None:
                v = grid(r, spec.hrdps, hr, t, region, spec.valid, codes_to=spec.codes_to)
                if v is not None:
                    layers.append(Layer("hrdps", v * spec.scale, w_hrdps))
                    north = "hrdps"
                    runs["hrdps"] = _ts(hr.ref)
            if use_r and rd is not None:
                v = grid(r, spec.rdps, rd, t, region, spec.valid, codes_to=spec.codes_to)
                if v is not None:
                    layers.append(Layer("rdps", v * spec.scale, 1.0))
                    north = north or "rdps"
                    runs["rdps"] = _ts(rd.ref)
            if not north:
                return None  # try again next time rather than draw only the US
            src["north"] = north
            src.setdefault("south", north)
            value = mosaic(layers).amount
            if ground is None:
                name = r._save_ramp(value, spec.ramp, f"{spec.prefix}{t}")
                vectors = ""
                if spec is GUST and gust_dir is not None and t in gust_dir.times:
                    # The gusts blow the way the 10 m wind does: its direction (nearest
                    # cell, as the wind aloft's) with the gust's speed, for the moving lines.
                    direction = grid(r, GUST_DIR, gust_dir, t, region, (0.0, 360.0), smooth=False)
                    if direction is not None:
                        doc = region_vectors(value, direction, region)
                        vectors = r._save_vectors(doc, f"vg{t}")
                return LayerFrame(t, name, key, "forecast", 0, 0, src, runs, vectors=vectors)
            # Snow, mix or rain at the ground; the probe keeps the snow level itself. The
            # numbers let the map do the same at each pixel's own elevation.
            above = ground - value
            name = r._save_ramp(above, SNOWLINE, f"{spec.prefix}{t}", value)
            data = totaldata.encode_level(above, value)
            numbers = f"sd{t}-{hashlib.sha1(data).hexdigest()[:12]}.{totaldata.EXT}"
            r._store(numbers, data)
            return LayerFrame(t, name, key, "forecast", 0, 0, src, runs, numbers)

        return go

    return _parallel([job(t) for t in times])


def _ts(ref: str) -> int:
    try:
        return iso_ts(ref)
    except ValueError:
        return 0


# ---- Wind aloft ---------------------------------------------------------------------------
#
# The free-air wind at three heights, to read beside the sea-level pressure: low (850 hPa,
# about 1,500 m: the flow over the valleys and passes), mid (700 hPa, about 3,000 m: ridge
# level, what loads the slopes) and high (250 hPa, about 10,000 m: the jet stream, which
# steers the storms and feeds them). Each comes twice:
#
#   fine    over the region from Canada's RDPS (10 km), every 3 h to the end of its run
#           (~84 h): one model over the whole box, so nothing to blend;
#   coarse  over the world (the pressure layer's box) from NOAA's GFS at 1°, every 3 h to
#           84 h then every 6 h to 16 days, the pressure layer's times, small pictures (a
#           pixel is half a degree) with a probe every 1.5°.
#
# The map draws the coarse picture and lays the fine one over the box while there is one
# (fading it in from the box's edge), so the region keeps its detail for 3½ days and the
# rest of the world, and the days after, are still there to see. Each frame's probe keeps
# the speed (km/h) and the direction it blows from (degrees), and its vectors file the
# wind's east and north parts on a latitude/longitude grid (every 0.25° over the region,
# 2° over the world) for the map's arrows.


@dataclass(frozen=True)
class Level:
    """One height of the wind aloft."""

    hpa: int
    letter: str  # in its file names: l, m or h
    local: str  # the index's layer of fine pictures over the region
    wide: str  # and of coarse ones over the world
    ramp: list[tuple[float, str]]

    @property
    def speed(self) -> str:
        return f"RDPS_10km_WindSpeed_{self.hpa}mb"  # m/s

    @property
    def direction(self) -> str:
        return f"RDPS_10km_WindDir_{self.hpa}mb"  # degrees, where the wind blows from

    @property
    def picture(self) -> str:
        """The fine pictures' file name prefix (700 hPa keeps the ridge wind's "w")."""
        return "w" if self.hpa == 700 else f"{self.letter}w"


LEVELS = (
    Level(850, "l", "wind850", "wide850", WIND),
    Level(700, "m", "ridge", "wide700", WIND),
    Level(250, "h", "wind250", "wide250", JET),
)
WIND_DRAWING = 2  # in each wind aloft frame's key: change it to draw them again
WIND_VALID = (0.0, 150.0)  # plausible speeds (m/s); the strongest jets reach ~110
WIND_WIDE_WIDTH = 720  # pixels across the world box: half a degree, GFS's 1° blended
WIND_WIDE_PROBE = 3  # the coarse pictures' probe: every 3rd pixel (1.5° at the equator)
LOCAL_VECTOR_DEG = 0.25  # the arrows' grid over the region
WIDE_VECTOR_DEG = 2.0  # and over the world


def speed_dir(u: np.ndarray, v: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """The wind's speed (in u's units) and the direction it blows from (degrees, 0 from
    the north, 90 from the east) from its east (u) and north (v) parts."""
    speed: np.ndarray = np.hypot(u, v)
    direction: np.ndarray = np.degrees(np.arctan2(-u, -v)) % 360
    return speed, direction


def parts(speed: np.ndarray, direction: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """`speed_dir`'s inverse: the east and north parts of a wind blowing from
    `direction`."""
    rad = np.radians(direction)
    u: np.ndarray = -speed * np.sin(rad)
    v: np.ndarray = -speed * np.cos(rad)
    return u, v


def vectors_doc(
    u: np.ndarray,
    v: np.ndarray,
    lat0: float,
    lon0: float,
    dlat: float,
    dlon: float,
    digits: int = 0,
) -> dict[str, object]:
    """A wind frame's vectors for the map's arrows: the east and north parts (km/h, whole
    numbers or to `digits` places; null where there's none) on a latitude/longitude grid,
    row by row from the first row's latitude `lat0` (each `dlat` on, negative going south)
    and each row from `lon0` (each `dlon` east)."""

    def ints(a: np.ndarray) -> list[float | None]:
        return [
            None if not math.isfinite(x) else round(x, digits) if digits else round(x)
            for x in a.ravel().tolist()
        ]

    rows, cols = u.shape
    return {
        "lat0": round(lat0, 4),
        "lon0": round(lon0, 4),
        "dlat": dlat,
        "dlon": dlon,
        "rows": rows,
        "cols": cols,
        "u": ints(u),
        "v": ints(v),
    }


def region_vectors(
    kmh: np.ndarray, direction: np.ndarray, region: Region, deg: float = LOCAL_VECTOR_DEG
) -> dict[str, object]:
    """Vectors on a `deg` latitude/longitude grid over the region, each from the picture's
    pixel under it."""
    (south, west), (north, east) = region.bounds
    lat0 = math.floor(north / deg) * deg
    lon0 = math.ceil(west / deg) * deg
    lats = np.arange(lat0, south, -deg)
    lons = np.arange(lon0, east, deg)
    rows = np.clip(
        np.floor(
            (region.y1 - np.array([merc_y(float(a)) for a in lats]))
            / (region.y1 - region.y0)
            * region.height
        ).astype(int),
        0,
        region.height - 1,
    )
    cols = np.clip(
        np.floor(
            (np.array([merc_x(float(o)) for o in lons]) - region.x0)
            / (region.x1 - region.x0)
            * region.width
        ).astype(int),
        0,
        region.width - 1,
    )
    u, v = parts(kmh[rows][:, cols], direction[rows][:, cols])
    return vectors_doc(u, v, float(lat0), float(lon0), -deg, deg)


def world_vectors(
    u: np.ndarray,
    v: np.ndarray,
    lats: np.ndarray,
    lons: np.ndarray,
    box: Region,
    deg: float = WIDE_VECTOR_DEG,
) -> dict[str, object]:
    """Vectors on a `deg` grid from GFS's own (km/h; `lats` and `lons` are its axes,
    which must step evenly), over the box's latitudes and round the world from 180°W."""
    (south, _), (north, _) = box.bounds
    dlat = float(lats[1] - lats[0])
    dlon = float(lons[1] - lons[0])
    lat_rows = np.arange(math.floor(north / deg) * deg, south - 1e-6, -deg)
    lon_cols = np.arange(-180.0, 180.0 - 1e-6, deg)
    i = np.clip(np.rint((lat_rows - float(lats[0])) / dlat).astype(int), 0, lats.size - 1)
    j = np.rint(((lon_cols - float(lons[0])) % 360) / dlon).astype(int) % lons.size
    return vectors_doc(u[i][:, j], v[i][:, j], float(lat_rows[0]), -180.0, -deg, deg)


def wind_local(
    r: Renderer, region: Region, level: Level, old: list[LayerFrame]
) -> list[LayerFrame] | None:
    """One height's fine pictures: RDPS every 3 h over the whole box, with its direction
    kept beside the speed for tap-for-numbers (and, at 700 hPa, the wind-effect layer)."""
    from snowwatch.maps.render import LayerFrame

    now = int(r.now())
    run = run_of(r, level.speed)
    if run is None:
        return None
    prev = _reuse(r, old)

    def job(t: int) -> Callable[[], LayerFrame | None]:
        def go() -> LayerFrame | None:
            key = f"{level.local}@{WIND_DRAWING}|{t}|{run.ref}|{region.key}"
            had = prev.get(key)
            if had is not None:
                return had
            speed = grid(r, level.speed, run, t, region, WIND_VALID)
            if speed is None:
                return None
            # Directions are taken from the nearest cell: interpolating between 350° and
            # 10° would give 180°.
            direction = grid(r, level.direction, run, t, region, (0.0, 360.0), smooth=False)
            if direction is None:
                direction = np.full_like(speed, np.nan)
            kmh = speed * MS_TO_KMH
            name = r._save_ramp(kmh, level.ramp, f"{level.picture}{t}", np.stack([kmh, direction]))
            vectors = r._save_vectors(region_vectors(kmh, direction, region), f"v{level.letter}{t}")
            src = {"north": "rdps", "south": "rdps"}
            return LayerFrame(
                t, name, key, "forecast", 0, 0, src, {"rdps": _ts(run.ref)}, vectors=vectors
            )

        return go

    times = [t for t in run.times if t > now and t % (STEP_H * HOUR) == 0]
    return _parallel([job(t) for t in times])


def wind_box(r: Renderer, region: Region) -> Region:
    """The coarse wind's box: the pressure layer's (the world), or the region's own."""
    if r.pressure_box is None:
        return box_region(*_corners(region), WIND_WIDE_WIDTH)
    return box_region(*r.pressure_box, WIND_WIDE_WIDTH)


def _corners(region: Region) -> tuple[float, float, float, float]:
    (south, west), (north, east) = region.bounds
    return south, west, north, east


def wind_wide(
    r: Renderer, region: Region, old: dict[str, list[LayerFrame]]
) -> dict[str, list[LayerFrame]] | None:
    """Every height's coarse pictures over the world from GFS's newest run at 1°: every
    3 h to 84 h, then every 6 h to 384 h. Without a GFS run, the pictures each has are
    kept."""
    from snowwatch.maps.render import LayerFrame

    now = int(r.now())
    run = gfs.latest_run(r.net, now, GFS_CYCLES, res=gfs.WIND_RES)
    if run is None:
        return None
    box = wind_box(r, region)
    prev = {lv.wide: _reuse(r, old.get(lv.wide, [])) for lv in LEVELS}

    def key(lv: Level, t: int) -> str:
        return f"{lv.wide}@{WIND_DRAWING}|{t}|gfs:{run}|{box.key}"

    def job(t: int, fhour: int) -> Callable[[], dict[str, LayerFrame]]:
        def go() -> dict[str, LayerFrame]:
            got = {
                lv.wide: prev[lv.wide][key(lv, t)] for lv in LEVELS if key(lv, t) in prev[lv.wide]
            }
            todo = [lv for lv in LEVELS if lv.wide not in got]
            if not todo:
                return got
            fields = gfs.wind_fields(r.net, run, fhour, [lv.hpa for lv in todo])
            for lv in todo:
                if lv.hpa not in fields:
                    continue
                u, v, lats, lons = fields[lv.hpa]
                u_box = gfs.regrid(u, lats, lons, box)
                v_box = gfs.regrid(v, lats, lons, box)
                speed, direction = speed_dir(u_box, v_box)
                kmh = np.where(speed <= WIND_VALID[1], speed * MS_TO_KMH, np.nan)
                name = r._save_ramp(
                    kmh,
                    lv.ramp,
                    f"g{lv.letter}{t}",
                    np.stack([kmh, direction]),
                    probe_step=WIND_WIDE_PROBE,
                )
                doc = world_vectors(u * MS_TO_KMH, v * MS_TO_KMH, lats, lons, box)
                vectors = r._save_vectors(doc, f"u{lv.letter}{t}")
                got[lv.wide] = LayerFrame(
                    t,
                    name,
                    key(lv, t),
                    "forecast",
                    0,
                    0,
                    {"north": "gfs", "south": "gfs"},
                    {"gfs": run},
                    vectors=vectors,
                    bounds=box.bounds,
                    size=[box.width, box.height],
                )
            return got

        return go

    jobs: list[Callable[[], dict[str, LayerFrame]]] = []
    for fhour in range(1, gfs.LAST_H + 1):
        t = run + fhour * HOUR
        step = STEP_H if fhour <= PRESSURE_FINE_H else CLOUD_LONG_STEP_H
        if t > now and t % (step * HOUR) == 0:
            jobs.append(job(t, fhour))
    out: dict[str, list[LayerFrame]] = {lv.wide: [] for lv in LEVELS}
    with ThreadPoolExecutor(2) as pool:
        for frames in pool.map(lambda j: j(), jobs):
            for name, f in frames.items():
                out[name].append(f)
    return out


# ---- Snow on the ground ---------------------------------------------------------------


def depth(r: Renderer, region: Region, old: list[LayerFrame]) -> list[LayerFrame] | None:
    """One picture: SNODAS (1 km) in the US, CaLDAS (2.5 km) in Canada, fading across
    48.5–49.5°N and over SNODAS's last ~100 km."""
    from snowwatch.maps.render import LayerFrame

    day = snodas.latest(r.net, int(r.now()))
    cal = run_of(r, CALDAS)
    if day is None and cal is None:
        return None
    key = f"depth|{day or '-'}|{cal.ref if cal else '-'}|{region.key}"
    had = _reuse(r, old).get(key)
    if had is not None:
        return [had]
    layers: list[Layer] = []
    src: dict[str, str] = {}
    runs: dict[str, int] = {}
    if day is not None:
        tar = snodas.fetch(r.net, day)
        g = snodas.depth_grid(tar) if tar else None
        if g is not None:
            mm = on_region(g, region, (0, 40000))  # nearest cell: 1 km data, 1.5 km pixels
            cm = mm / 10
            w = feather(np.isfinite(cm), feather_px(region)) * (1 - north_weight(region))
            layers.append(Layer("snodas", cm, w))
            src["south"] = "snodas"
            runs["snodas"] = snodas.day_ts(day)
    if cal is not None:
        m = grid(r, CALDAS, cal, cal.times[-1], region, (0.0, 100.0))
        if m is not None:
            layers.append(Layer("caldas", m * 100, 1.0))
            src["north"] = "caldas"
            runs["caldas"] = cal.times[-1]
    if not layers:
        return None
    cm = mosaic(layers).amount
    t = max(runs.values())
    name = r._save_ramp(cm, DEPTH, f"d{t}")
    return [LayerFrame(t, name, key, "observed", 0, 0, src, runs)]


# ---- Observed snowfall ----------------------------------------------------------------


def snowfall(r: Renderer, region: Region, old: list[LayerFrame]) -> list[LayerFrame] | None:
    """NOHRSC's analysis of the last 24, 48 and 72 hours (the US only)."""
    from snowwatch.maps.render import LayerFrame

    names = nohrsc.latest(r.net, int(r.now()))
    if not names:
        return None
    prev = _reuse(r, old)
    out: list[LayerFrame] = []
    for hours, file in sorted(names.items()):
        key = f"obs|{file}|{region.key}"
        had = prev.get(key)
        if had is not None:
            out.append(had)
            continue
        g = nohrsc.fetch(r.net, file)
        if g is None:
            continue
        cm = on_region(g, region, (0.0, 500.0), smooth=True) * nohrsc.CM_PER_IN
        end = nohrsc.end_ts(file)
        name = r._save_ramp(cm, TOTAL, f"o{end}")
        src = {"south": "nohrsc"}
        out.append(LayerFrame(end, name, key, "observed", 0, hours, src, {"nohrsc": end}))
    return out


# ---- Clouds -----------------------------------------------------------------------------

CLOUD_HEIGHTS_TO_H = 84  # NBM's lowest cloud base reaches about this far


def cloud_heights(
    us: Nbm, lead: int, cover: np.ndarray, ground: np.ndarray
) -> cloudheights.Heights | None:
    """The clouds' heights at one forecast hour: NBM's layers to 36 h, then its lowest
    cloud's base with the frame's cover; None if it has neither."""
    got = us.cloud_layers(lead)
    if got is not None:
        lays, high = got
        return cloudheights.from_layers(lays, high, ground)
    base = us.cloud_base(lead)
    if base is None:
        return None
    return cloudheights.from_base(base, cover, ground)


def clouds(r: Renderer, region: Region, old: list[LayerFrame]) -> list[LayerFrame] | None:
    """The satellite's last 3 hours, then the forecast's cloud cover to 10 days, on one
    timeline. Either part keeps its pictures when its sources don't answer."""
    seen = satellite_clouds(r, region, [f for f in old if f.kind == "observed"])
    ahead = cloud_forecast(r, region, [f for f in old if f.kind == "forecast"])
    if seen is None and ahead is None:
        return None
    if seen is None:
        seen = [f for f in old if f.kind == "observed"]
    if ahead is None:
        ahead = [f for f in old if f.kind == "forecast" and f.t > int(r.now())]
    return seen + ahead


def satellite_clouds(r: Renderer, region: Region, old: list[LayerFrame]) -> list[LayerFrame] | None:
    """GOES-West GeoColor every half hour over the last 3 hours, stitched from GIBS's
    tiles onto the frames' grid and kept as WebP (it's imagery, not a palette)."""
    from snowwatch.maps.render import LayerFrame

    now = int(r.now())
    available = gibs.times(r.net, now - gibs.HISTORY_S - gibs.SLACK_S - gibs.STEP_S, now)
    wanted = gibs.pick(available, now)
    if not wanted:
        return None
    prev = _reuse(r, old)

    def job(t: int) -> Callable[[], LayerFrame | None]:
        def go() -> LayerFrame | None:
            key = f"clouds|{t}|{region.key}"
            had = prev.get(key)
            if had is not None:
                return had
            img = stitch(r.net, gibs.template(t), region, gibs.ZOOM)
            if img is None:
                return None
            name = r._save_webp(img, f"c{t}")
            return LayerFrame(t, name, key, "observed", 0, 0, {"north": "goes"}, {"goes": t})

        return go

    return _parallel([job(t) for t in wanted])


def cloud_forecast(r: Renderer, region: Region, old: list[LayerFrame]) -> list[LayerFrame] | None:
    """Total cloud cover every 3 h to the end of RDPS's run, then every 6 h to GDPS's
    (10 days): HRDPS where its domain reaches and RDPS beneath it, then GDPS, in Canada;
    NBM in the US; blended across the border like the other layers. Drawn as cloud (see
    Renderer._save_cloud), and kept as numbers with NBM's cloud heights where it has them
    (cloudheights.py)."""
    from snowwatch.maps.render import LayerFrame

    now = int(r.now())
    hr = run_of(r, CLOUD_HRDPS)
    rd = run_of(r, CLOUD_RDPS)
    gd = run_of(r, CLOUD_GDPS)
    if rd is None and gd is None:
        return None
    rd_end = max(rd.times) if rd else now
    times: list[int] = []
    for run, step in ((rd, CLOUD_STEP_H), (gd, CLOUD_LONG_STEP_H)):
        if run is None:
            continue
        start = times[-1] if times else now
        times += [t for t in run.times if t > start and t % (step * HOUR) == 0]
    # Days 11–16 (milestone 4B): GFS every 6 h past GDPS, in both countries.
    far: Gfs | None = r._gfs(region)
    far_from = times[-1] if times else now
    if far is not None:
        times += far.times(far_from)
    us: Nbm | None = r._nbm(region)
    prev = _reuse(r, old)
    w_hrdps = r._hrdps_weight(region) if hr is not None else None
    # NBM's cloud heights reach to 84 h: the ground under them is needed only then.
    heights_due = us is not None and any(1 <= us.lead(t) <= CLOUD_HEIGHTS_TO_H for t in times)
    grounded = heights_due and r._ground(region, region_elevation) is not None

    def job(t: int) -> Callable[[], LayerFrame | None]:
        def go() -> LayerFrame | None:
            use_h = hr is not None and w_hrdps is not None and t in hr.times
            base = rd if rd is not None and t in rd.times and t <= rd_end else None
            if base is None and gd is not None and t in gd.times:
                base = gd
            lead = us.lead(t) if us is not None else 0
            use_n = us is not None and 1 <= lead <= 264
            use_z = use_n and grounded and lead <= CLOUD_HEIGHTS_TO_H
            use_g = base is None and far is not None and t > far_from
            key = "|".join(
                [
                    f"cloudf@{CLOUD_DRAWING}",
                    str(t),
                    f"h:{hr.ref}" if use_h and hr else "-",
                    f"b:{base.ref}" if base else (f"g:{far.run}" if use_g and far else "-"),
                    f"n:{us.run}:{lead}" if use_n and us else "-",
                    "z" if use_z else "-",
                    region.key,
                ]
            )
            had = prev.get(key)
            if had is not None:
                return had
            layers: list[Layer] = []
            src: dict[str, str] = {}
            runs: dict[str, int] = {}
            if use_n and us is not None:
                v = us.field(lead, "TCDC", "surface")
                if v is not None:
                    v = np.where((v >= 0) & (v <= 100), v, np.nan)
                    layers.append(Layer("nbm", v, r._us_weight(region, v)))
                    src["south"] = "nbm"
                    runs["nbm"] = us.run
            north = ""
            if use_h and hr is not None and w_hrdps is not None:
                v = grid(r, CLOUD_HRDPS, hr, t, region, (0.0, 100.5))
                if v is not None:
                    layers.append(Layer("hrdps", v, w_hrdps))
                    north = "hrdps"
                    runs["hrdps"] = _ts(hr.ref)
            if base is not None:
                name = CLOUD_RDPS if base is rd else CLOUD_GDPS
                v = grid(r, name, base, t, region, (0.0, 100.5))
                if v is not None:
                    model = "rdps" if base is rd else "gdps"
                    layers.append(Layer(model, v, 1.0))
                    north = north or model
                    runs[model] = _ts(base.ref)
            elif use_g and far is not None:
                v = far.cloud_pct(t)
                if v is not None:
                    layers.append(Layer("gfs", v, 1.0))
                    north = "gfs"
                    runs["gfs"] = far.run
            if not north:
                return None  # try again next time rather than draw only the US
            src["north"] = north
            src.setdefault("south", north)
            cover = mosaic(layers).amount
            name = r._save_cloud(cover, f"k{t}")
            heights = None
            if use_z and us is not None:
                g = r._ground(region, region_elevation)
                heights = cloud_heights(us, lead, cover, g) if g is not None else None
            data = r._save_numbers(cloudheights.encode(cover, heights), f"kh{t}")
            return LayerFrame(t, name, key, "forecast", 0, 0, src, runs, data)

        return go

    return _parallel([job(t) for t in times])


# ---- Temperature ------------------------------------------------------------------------
#
# A model's 2 m temperature is for its own ground: a smooth surface at its grid's spacing
# (2.5 km for HRDPS and NBM, 10 km for RDPS, 15 km for GDPS), well below the peaks and above
# the valleys. Each model's temperature is first taken to sea level along a typical cooling
# with height (6.5 °C a km, as bins.py uses), from its own ground (GeoMet's model orography
# for Canada's models; for NBM, whose 2.5 km grid is already fitted to the terrain, the
# real ground's mean under each pixel). Those are blended across the border like the other
# layers, then brought back up to the real ground (elevation.py) along the same line. The
# probe keeps both the temperature at the ground and at sea level, so tap-for-numbers can
# give it at any height; and each frame is also written as numbers (totaldata.py), which
# the map colours itself, blending between frames and, zoomed in, giving each pixel the
# temperature at its own elevation. A typical cooling is an estimate: a valley
# inversion (cold air pooled under warm) isn't in it.


def temperature(r: Renderer, region: Region, old: list[LayerFrame]) -> list[LayerFrame] | None:
    """The 2 m temperature every 3 h to the end of RDPS's run, then every 6 h to GDPS's
    (10 days): HRDPS where its domain reaches and RDPS beneath it, then GDPS, in Canada;
    NBM in the US; on the real ground."""
    from snowwatch.maps.render import LayerFrame

    now = int(r.now())
    hr = run_of(r, TEMP_HRDPS)
    rd = run_of(r, TEMP_RDPS)
    gd = run_of(r, TEMP_GDPS)
    if rd is None and gd is None:
        return None
    ground = region_elevation(r.net, region, r.grids_dir)
    if ground is None:
        return None
    rd_end = max(rd.times) if rd else now
    times: list[int] = []
    for run, step in ((rd, CLOUD_STEP_H), (gd, CLOUD_LONG_STEP_H)):
        if run is None:
            continue
        start = times[-1] if times else now
        times += [t for t in run.times if t > start and t % (step * HOUR) == 0]
    # Days 11–16 (milestone 4B): GFS every 6 h past GDPS, in both countries.
    far: Gfs | None = r._gfs(region)
    far_from = times[-1] if times else now
    if far is not None:
        times += far.times(far_from)
    us: Nbm | None = r._nbm(region)
    prev = _reuse(r, old)
    w_hrdps = r._hrdps_weight(region) if hr is not None else None
    lift = ground * LAPSE_C_PER_M  # °C between sea level and the real ground

    def job(t: int) -> Callable[[], LayerFrame | None]:
        def go() -> LayerFrame | None:
            use_h = hr is not None and w_hrdps is not None and t in hr.times
            base = rd if rd is not None and t in rd.times and t <= rd_end else None
            if base is None and gd is not None and t in gd.times:
                base = gd
            lead = us.lead(t) if us is not None else 0
            use_n = us is not None and 1 <= lead <= 264
            use_g = base is None and far is not None and t > far_from
            key = "|".join(
                [
                    f"temp@{TEMP_DRAWING}",
                    str(t),
                    f"h:{hr.ref}" if use_h and hr else "-",
                    f"b:{base.ref}" if base else (f"g:{far.run}" if use_g and far else "-"),
                    f"n:{us.run}:{lead}" if use_n and us else "-",
                    region.key,
                ]
            )
            had = prev.get(key)
            if had is not None:
                return had
            layers: list[Layer] = []
            src: dict[str, str] = {}
            runs: dict[str, int] = {}
            if use_n and us is not None:
                v = us.field(lead, "TMP", "2 m above ground")
                if v is not None:
                    c = v - KELVIN
                    c = np.where((c >= TEMP_RANGE_C[0]) & (c <= TEMP_RANGE_C[1]), c, np.nan)
                    layers.append(Layer("nbm", c + lift, r._us_weight(region, c)))
                    src["south"] = "nbm"
                    runs["nbm"] = us.run
            north = ""
            if use_h and hr is not None and w_hrdps is not None:
                v = at_sea_level(r, region, "hrdps", TEMP_HRDPS, hr, t)
                if v is not None:
                    layers.append(Layer("hrdps", v, w_hrdps))
                    north = "hrdps"
                    runs["hrdps"] = _ts(hr.ref)
            if base is not None:
                model = "rdps" if base is rd else "gdps"
                v = at_sea_level(r, region, model, TEMP_RDPS if base is rd else TEMP_GDPS, base, t)
                if v is not None:
                    layers.append(Layer(model, v, 1.0))
                    north = north or model
                    runs[model] = _ts(base.ref)
            elif use_g and far is not None:
                gc, g_ground = far.temp_c(t), far.ground_m()
                if gc is not None and g_ground is not None:
                    gc = np.where((gc >= TEMP_RANGE_C[0]) & (gc <= TEMP_RANGE_C[1]), gc, np.nan)
                    layers.append(Layer("gfs", gc + g_ground * LAPSE_C_PER_M, 1.0))
                    north = "gfs"
                    runs["gfs"] = far.run
            if not north:
                return None  # try again next time rather than draw only the US
            src["north"] = north
            src.setdefault("south", north)
            sea = mosaic(layers).amount
            here = sea - lift
            # The first band holds anything colder (below a ramp's first step is clear).
            shown = np.where(np.isfinite(here), np.maximum(here, TEMP[0][0]), np.nan)
            name = r._save_ramp(shown, TEMP, f"tt{t}", np.stack([here, sea]))
            # The same as numbers, for the map to colour smoothly and adjust to the terrain.
            data = totaldata.encode_temp(here, sea, LAPSE_C_PER_M)
            numbers = f"td{t}-{hashlib.sha1(data).hexdigest()[:12]}.{totaldata.EXT}"
            r._store(numbers, data)
            return LayerFrame(t, name, key, "forecast", 0, 0, src, runs, numbers)

        return go

    return _parallel([job(t) for t in times])


def wide_temperature(r: Renderer, old: list[LayerFrame]) -> list[LayerFrame] | None:
    """The 2 m temperature round the world from GFS's newest run, taken from its ground to
    the real one like the box's: every 3 h to 84 h, then every 6 h to 384 h. Numbers only
    (totaldata.encode_wide_temp). Without a run the frames there are are kept, and an hour
    that doesn't come keeps the last run's."""
    from snowwatch.maps.render import LayerFrame, probe_sample

    now = int(r.now())
    run = gfs.latest_run(r.net, now, GFS_CYCLES)
    if run is None:
        return None
    box = box_region(*seatemp.WIDE_BOX, WIDE_TEMP_WIDTH)
    ground = region_elevation(r.net, box, r.grids_dir)
    if ground is None:
        return None
    lift = ground * LAPSE_C_PER_M
    # Its messages aren't kept on disk: each frame is drawn once a run.
    world = Gfs(r.net, run, box)
    prev = _reuse(r, old)
    before = {f.t: f for f in prev.values()}

    def job(t: int) -> Callable[[], LayerFrame | None]:
        def go() -> LayerFrame | None:
            key = f"widetemp@{WIDE_TEMP_DRAWING}|{t}|gfs:{run}|{box.key}"
            had = prev.get(key)
            if had is not None:
                return had
            c, model = world.temp_c(t), world.ground_m()
            if c is None or model is None:
                return before.get(t)
            c = np.where((c >= TEMP_RANGE_C[0]) & (c <= TEMP_RANGE_C[1]), c, np.nan)
            sea = c + model * LAPSE_C_PER_M
            here = sea - lift
            data = totaldata.encode_wide_temp(here, sea)
            file = f"tw{t}-{hashlib.sha1(data).hexdigest()[:12]}.{totaldata.EXT}"
            r._store(file, data)
            r._write_probe(file, probe_sample(np.stack([here, sea])).astype(np.float16))
            return LayerFrame(
                t,
                file,
                key,
                "forecast",
                0,
                0,
                {"north": "gfs", "south": "gfs"},
                {"gfs": run},
                file,
                bounds=box.bounds,
                size=[box.width, box.height],
            )

        return go

    times = []
    for fhour in range(1, gfs.LAST_H + 1):
        t = run + fhour * HOUR
        step = STEP_H if fhour <= PRESSURE_FINE_H else CLOUD_LONG_STEP_H
        if t > now and t % (step * HOUR) == 0:
            times.append(t)
    return _parallel([job(t) for t in times])


def at_sea_level(
    r: Renderer, region: Region, model: str, layer: str, run: Run, t: int
) -> np.ndarray | None:
    """A Canadian model's 2 m temperature (°C) at time t, taken from its ground to sea
    level; None without the temperature or the model's ground."""
    below = model_ground(r, region, model)
    if below is None:
        return None
    c = grid(r, layer, run, t, region, TEMP_RANGE_C)
    if c is None:
        return None
    out: np.ndarray = c + below * LAPSE_C_PER_M
    return out


def model_ground(r: Renderer, region: Region, model: str) -> np.ndarray | None:
    """A model's ground (m) on the region, as it interpolates its temperature: from GeoMet
    once per job, and kept on disk for when GeoMet doesn't answer."""
    layer = GROUND[model]
    path = r.grids_dir / f"ground-{model}-{hashlib.sha1(region.key.encode()).hexdigest()[:16]}.npy"

    def fetch() -> np.ndarray:
        run = run_of(r, layer)
        got = grid(r, layer, run, run.times[0], region, GROUND_RANGE) if run else None
        if got is not None and np.isfinite(got).any():
            save_npy(path, got.astype(np.float32))
            return got
        try:
            kept = np.load(path)
        except (OSError, ValueError):
            return np.empty((0, 0), np.float32)
        return kept if kept.shape == (region.height, region.width) else np.empty((0, 0))

    got = r._once(f"ground-{model}", region, fetch)
    return got if got.size else None


# ---- Pressure ---------------------------------------------------------------------------
#
# The sea-level pressure, as weather maps draw it: blue lows, red highs, the isobars every
# 4 hPa (close together: windy) and each high and low marked with its central pressure.
# Highs and lows are ~1000 km across and come from far away, so the layer has a box of
# its own (config map.pressure_region: the whole world to 80°), at a few pixels a GFS
# cell: the field is smooth and the map blends the pixels. One model over the whole box,
# so nothing to blend: GFS's 0.5° grid (its newest run of any cycle), then past its 16
# days GEFS's ensemble average to ~35 days and CFS's average of four runs to ~60, from the
# file the worker keeps (snowwatch/outlook.py), which smooth the pattern out more the
# further ahead. Each frame is a picture (the colours), its lines and labels for the map
# to draw (isobars.py), and a probe of the pressure (less PRESSURE_REF, which float16
# holds to ~0.01 hPa) and, past GFS, the members' spread; the map works out the pressure
# at any height from it.

PRESSURE_DRAWING = 3  # in each pressure frame's key: change it to draw them again
PRESSURE_WIDTH = 1440  # pixels across the pressure box (0.25° round the world)
PRESSURE_FINE_H = 84  # every 3 h this far ahead, every 6 h after
PRESSURE_RANGE = (850.0, 1100.0)  # plausible sea-level pressures (hPa)
GFS_CYCLES = (0, 6, 12, 18)


def pressure_region(r: Renderer, region: Region) -> Region:
    """The pressure layer's box (the world), or the region's without one."""
    if r.pressure_box is None:
        return region
    return box_region(*r.pressure_box, PRESSURE_WIDTH)


def pressure(r: Renderer, region: Region, old: list[LayerFrame]) -> list[LayerFrame] | None:
    """Every 3 h to 84 h, every 6 h to GFS's end (384 h), then GEFS every 12 h to 840 h
    and CFS daily to 1440 h. Without a GFS run, the pictures it has are kept."""
    from snowwatch import outlook
    from snowwatch.maps.render import LayerFrame

    now = int(r.now())
    run = gfs.latest_run(r.net, now, GFS_CYCLES, res="0p50")
    if run is None:
        return None
    grid = outlook.load(r.outlook_dir) if r.outlook_dir is not None else None
    box = pressure_region(r, region)
    prev = _reuse(r, old)

    def plausible(hpa: np.ndarray) -> np.ndarray:
        lo, hi = PRESSURE_RANGE
        out: np.ndarray = np.where((hpa >= lo) & (hpa <= hi), hpa, np.nan)
        return out

    def frame(
        t: int, key: str, hpa: np.ndarray, probe: np.ndarray, model: str, ran: int
    ) -> LayerFrame:
        name, lines = r._save_pressure(hpa, box, f"p{t}", probe)
        return LayerFrame(
            t,
            name,
            key,
            "forecast",
            0,
            0,
            {"north": model, "south": model},
            {model: ran},
            lines=lines,
            bounds=box.bounds,
            size=[box.width, box.height],
        )

    def from_gfs(t: int, fhour: int) -> Callable[[], LayerFrame | None]:
        def go() -> LayerFrame | None:
            key = f"pressure@{PRESSURE_DRAWING}|{t}|gfs:{run}|{box.key}"
            had = prev.get(key)
            if had is not None:
                return had
            hpa = gfs.msl_hpa(r.net, run, fhour, box, r.grib_dir)
            if hpa is None:
                return None
            hpa = plausible(hpa)
            return frame(t, key, hpa, (hpa - PRESSURE_REF)[None], "gfs", run)

        return go

    def from_outlook(g: outlook.Grid, i: int, t: int) -> Callable[[], LayerFrame | None]:
        model = g.model(i)

        def go() -> LayerFrame | None:
            key = f"pressure@{PRESSURE_DRAWING}|{t}|{model}:{g.run}|{box.key}"
            had = prev.get(key)
            if had is not None:
                return had
            mean, sd = g.on_region(i, box)
            mean = plausible(mean)
            if not np.isfinite(mean).any():
                return None
            return frame(t, key, mean, np.stack([mean - PRESSURE_REF, sd]), model, g.run)

        return go

    jobs: list[Callable[[], LayerFrame | None]] = []
    last = now
    for fhour in range(1, gfs.LAST_H + 1):
        t = run + fhour * HOUR
        step = STEP_H if fhour <= PRESSURE_FINE_H else CLOUD_LONG_STEP_H
        if t > now and t % (step * HOUR) == 0:
            jobs.append(from_gfs(t, fhour))
            last = t
    if grid is not None:
        jobs += [from_outlook(grid, i, int(t)) for i, t in enumerate(grid.times) if t > last]
    return _parallel(jobs)


# ---- The long range ---------------------------------------------------------------------
#
# ECMWF's extended-range ensemble (EC46), a week a picture for its six weeks, then its
# seasonal one (SEAS5), a month a picture for the months after them (longrange.months_shown),
# from the files the worker keeps (snowwatch/longrange.py): 0.5° over a wider box from a
# self-hosted server, 2° over the map's from the public API. The pictures have a box of
# their own (the region's, taking in a self-hosted server's grid, at LONG_WIDTH pixels
# across the region, at most LONG_MAX_WIDTH: the field is smooth and the map blends them), as
# WebP with their own transparency. Each frame is stamped with its period's start (00 UTC:
# a Monday, or the 1st) and spans the period. A tap reads the numbers from the files, not
# the pictures (longrange.point).

LONG_LAYERS = {  # view → the index's layer
    "snow": "longsnow",
    "pattern": "longpattern",
    "temp": "longtemp",
    "precip": "longprecip",
    "pressure": "longpressure",
    "sst": "longsst",
}
LONG_PREFIX = {
    "snow": "ls",
    "pattern": "lp",
    "temp": "lt",
    "precip": "lw",
    "pressure": "lm",
    "sst": "lo",
}
LONG_DRAWING = 2  # in each long range frame's key: change it to draw them again
LONG_WIDTH = 720  # pixels across the region's box
LONG_MAX_WIDTH = 2048  # and at most across a wider one


def long_range_region(region: Region, *grids: longrange.Outlook | None) -> Region:
    """The region's box taking in a self-hosted server's grids (wider, with
    map.long_range_local_region; the public API's stay the region's), at LONG_WIDTH
    pixels across the region's width (at most LONG_MAX_WIDTH)."""
    x0, y0, x1, y1 = region.x0, region.y0, region.x1, region.y1
    for g in grids:
        if g is None or not g.local or g.lats.size < 2 or g.lons.size < 2:
            continue
        x0 = min(x0, merc_x(float(g.lons.min())))
        x1 = max(x1, merc_x(float(g.lons.max())))
        y0 = min(y0, merc_y(float(g.lats.min())))
        y1 = max(y1, merc_y(float(g.lats.max())))
    width = round(LONG_WIDTH * (x1 - x0) / (region.x1 - region.x0))
    width = min(LONG_MAX_WIDTH, max(LONG_WIDTH, width))
    height = min(MAX_HEIGHT, max(1, round(width * (y1 - y0) / (x1 - x0))))
    return Region(x0, y0, x1, y1, width, height)


# The views a month draws from several systems (SEAS5 and NMME's): NMME has the
# temperature and precipitation, not snowfall or pressure.
CONSENSUS_VIEWS = {"pattern", "temp", "precip"}
# The views drawn over the ocean too (map.long_range_ocean_region) when NMME's run is
# there: beyond ECMWF's grid its models show alone. The sea's temperature is NMME's only.
OCEAN_VIEWS = CONSENSUS_VIEWS | {"sst"}
OCEAN_PX_PER_DEG = 10  # NMME is 1°: ~10 pixels a degree is smooth, and light on a phone


def long_ocean_region(box: Region, ocean: tuple[float, float, float, float]) -> Region:
    """The layer's box taking in the ocean's (south, west, north, east), at
    OCEAN_PX_PER_DEG (at most LONG_MAX_WIDTH across)."""
    south, west, north, east = ocean
    x0, x1 = min(box.x0, merc_x(west)), max(box.x1, merc_x(east))
    y0, y1 = min(box.y0, merc_y(south)), max(box.y1, merc_y(north))
    degrees = (x1 - x0) / merc_x(1.0)
    width = min(LONG_MAX_WIDTH, max(1, round(degrees * OCEAN_PX_PER_DEG)))
    height = min(MAX_HEIGHT, max(1, round(width * (y1 - y0) / (x1 - x0))))
    return Region(x0, y0, x1, y1, width, height)


def long_sea(nm: nmme.Nmme, j: int, box: Region, land_share: np.ndarray | None) -> np.ndarray:
    """NMME's month j of the sea's temperature against the usual on the box: their
    average, as strong as they agree; the sea only (not ice, nor land)."""
    lon, lat = box.lonlats()
    assert nm.sst_anom is not None
    each = np.stack(
        [
            longrange._regrid(nm.sst_anom[s, j].astype(np.float32), nm.lats, nm.lons, lat, lon)
            for s in range(len(nm.systems))
        ]
    )
    mean, sure, _ = agreement(each, LONG_NEAR_T_C)
    return paint_long_sea(mean, sure, land_share)


def long_sea_frames(
    r: Renderer, region: Region, nm: nmme.Nmme | None, old: list[LayerFrame]
) -> list[LayerFrame] | None:
    """The sea's temperature a month a frame from NMME's run, its months not yet over:
    None without a run that has it (the pictures there are kept)."""
    from snowwatch.maps.render import LayerFrame

    if nm is None or nm.sst_anom is None or not np.isfinite(nm.sst_anom).any():
        return None
    box = region if r.ocean_box is None else long_ocean_region(region, r.ocean_box)
    now = int(r.now())
    prev = _reuse(r, old)
    land_share = land.cover(r.land, box)
    names = list(nm.systems)
    src = {"north": "nmme", "south": "nmme", "with": "nmme"}
    runs = {nmme.key(n): nm.run for n in names}
    out: list[LayerFrame] = []
    for j, (start, end) in enumerate(zip(nm.starts.tolist(), nm.ends.tolist(), strict=True)):
        if end <= now:
            continue
        key = f"longsst@{LONG_DRAWING}|{start}|nmme:{nm.run}:{'+'.join(names)}|{box.key}"
        had = prev.get(key)
        if had is not None:
            out.append(had)
            continue
        rgba = long_sea(nm, j, box, land_share)
        out.append(
            LayerFrame(
                int(start),
                r._save_overlay(rgba, f"{LONG_PREFIX['sst']}{start}"),
                key,
                "forecast",
                (int(end) - int(start)) // HOUR,
                0,
                dict(src),
                dict(runs),
                bounds=box.bounds,
                size=[box.width, box.height],
            )
        )
    return out


@dataclass
class MonthSystems:
    """A month's systems on the box: SEAS5 first, then NMME's (`names`)."""

    t: np.ndarray  # (systems, rows, cols): °C against the usual
    wet: np.ndarray  # log2 of the precipitation's share of the usual; NaN where little falls
    names: list[str]  # NMME's systems, by file name
    run: int  # NMME's run
    # SEAS5's share in the blend (0..1): 1 well inside its grid, fading to 0 over its last
    # SEAS5_FADE_DEG, so where NMME's go on alone (over the ocean) there's no seam.
    edge: np.ndarray

    def together(self, values: np.ndarray, near: float) -> tuple[np.ndarray, np.ndarray]:
        """Their average and how sure (palette.agreement), SEAS5 fading out at its
        grid's edge into NMME's alone."""
        with_s5, sure1, _ = agreement(values, near)
        alone, sure0, _ = agreement(values[1:], near)
        w = np.where(np.isfinite(alone), self.edge, 1.0)
        mean = np.where(w >= 1, with_s5, np.where(w <= 0, alone, w * with_s5 + (1 - w) * alone))
        return mean.astype(np.float32), w * sure1 + (1 - w) * sure0


SEAS5_FADE_DEG = 3.0


def _edge(lats: np.ndarray, lons: np.ndarray, box: Region) -> np.ndarray:
    """Each pixel's distance inside a grid's edge, as 0..1 over SEAS5_FADE_DEG (0 off it)."""
    lon, lat = box.lonlats()
    if lats.size < 2 or lons.size < 2:
        return np.zeros((lat.size, lon.size), np.float32)
    dx = np.minimum(lon - lons.min(), lons.max() - lon)[None, :]
    dy = np.minimum(lat - lats.min(), lats.max() - lat)[:, None]
    out: np.ndarray = np.clip(np.minimum(dx, dy) / SEAS5_FADE_DEG, 0, 1).astype(np.float32)
    return out


def month_systems(
    w: longrange.Outlook, i: int, nm: nmme.Nmme | None, box: Region
) -> MonthSystems | None:
    """SEAS5's month i beside NMME's systems for the same month, on the box; None when
    NMME has no such month."""
    j = nm.month(int(w.starts[i])) if nm is not None else None
    if nm is None or j is None:
        return None
    lon, lat = box.lonlats()

    def log_share(mean: np.ndarray, anom: np.ndarray) -> np.ndarray:
        pct = longrange.percent_of_usual(mean, anom, longrange.MIN_USUAL_PRECIP_MM)
        with np.errstate(invalid="ignore", divide="ignore"):
            out: np.ndarray = np.log2(np.clip(pct, 20, 500) / 100).astype(np.float32)
        return out

    def on_box(a: np.ndarray, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
        return longrange._regrid(a.astype(np.float32), lats, lons, lat, lon)

    t = [w.on_region("t_anom", i, box)]
    wet = [on_box(log_share(w.get("precip")[i], w.get("precip_anom")[i]), w.lats, w.lons)]
    for s in range(len(nm.systems)):
        t.append(on_box(nm.t_anom[s, j], nm.lats, nm.lons))
        wet.append(on_box(log_share(nm.precip[s, j], nm.precip_anom[s, j]), nm.lats, nm.lons))
    return MonthSystems(
        np.stack(t), np.stack(wet), list(nm.systems), nm.run, _edge(w.lats, w.lons, box)
    )


def _sure(w: longrange.Outlook, name: str, i: int, box: Region) -> np.ndarray | None:
    """How sure the members are of above-usual (palette.sureness) from a chance field;
    None for a system without it (SEAS5's months)."""
    if name not in w.fields:
        return None
    return sureness(w.on_region(name, i, box))


def long_snow(
    w: longrange.Outlook, i: int, box: Region, land_share: np.ndarray | None
) -> np.ndarray:
    """Period i's snowfall as % of the usual, on the box: land only, and blank where
    little snow usually falls (longrange.MIN_USUAL_SNOW_MM)."""
    pct = longrange.percent_of_usual(
        w.get("snow")[i], w.get("snow_anom")[i], longrange.MIN_USUAL_SNOW_MM
    )
    ok = np.isfinite(pct).astype(np.float32)
    lon, lat = box.lonlats()
    valid = longrange._regrid(ok, w.lats, w.lons, lat, lon)
    on_box = longrange._regrid(pct, w.lats, w.lons, lat, lon)
    return paint_long_snow(on_box, valid, land_share)


def _precip_ratio(w: longrange.Outlook, i: int) -> np.ndarray:
    """Period i's rain and snow as a share of the usual (1 = usual) on the grid; where
    little usually falls, usual."""
    mean, anom = w.get("precip")[i], w.get("precip_anom")[i]
    pct = longrange.percent_of_usual(mean, anom, longrange.MIN_USUAL_PRECIP_MM)
    out: np.ndarray = np.where(
        np.isfinite(pct), pct / 100, np.where(np.isfinite(mean), 1.0, np.nan)
    )
    return out


def long_pattern(
    w: longrange.Outlook, i: int, box: Region, systems: MonthSystems | None = None
) -> np.ndarray:
    """Period i's storm pattern on the box (palette.PATTERN); a month with `systems` from
    their average, as strong as they agree."""
    if systems is not None:
        t, sure_t = systems.together(systems.t, LONG_NEAR_T_C)
        # Where little usually falls, usual (as _precip_ratio).
        wet = np.where(np.isnan(systems.wet) & np.isfinite(systems.t), 0.0, systems.wet)
        lr, sure_p = systems.together(wet, LONG_NEAR_PRECIP)
        return paint_pattern(t, None, np.exp2(lr), None, sure=(sure_t, sure_p))
    lon, lat = box.lonlats()
    ratio = longrange._regrid(_precip_ratio(w, i).astype(np.float32), w.lats, w.lons, lat, lon)
    return paint_pattern(
        w.on_region("t_anom", i, box),
        w.on_region("t_gt0", i, box) if "t_gt0" in w.fields else None,
        ratio,
        w.on_region("precip_gt0", i, box) if "precip_gt0" in w.fields else None,
    )


def long_temp(
    w: longrange.Outlook, i: int, box: Region, systems: MonthSystems | None = None
) -> np.ndarray:
    """Period i's temperature against the usual on the box; a month with `systems` their
    average, as strong as they agree."""
    if systems is not None:
        t, sure = systems.together(systems.t, LONG_NEAR_T_C)
        return paint_long_temp(t, sure)
    return paint_long_temp(w.on_region("t_anom", i, box), _sure(w, "t_gt0", i, box))


def long_precip(
    w: longrange.Outlook, i: int, box: Region, systems: MonthSystems | None = None
) -> np.ndarray:
    """Period i's rain and snow as % of the usual on the box; clear where little usually
    falls (longrange.MIN_USUAL_PRECIP_MM). A month with `systems`: their average (on the
    log of the share, so 50 % and 200 % balance), as strong as they agree, clear where
    SEAS5 says little usually falls (past its grid, where NMME's do)."""
    pct = longrange.percent_of_usual(
        w.get("precip")[i], w.get("precip_anom")[i], longrange.MIN_USUAL_PRECIP_MM
    )
    lon, lat = box.lonlats()
    on_box = longrange._regrid(pct, w.lats, w.lons, lat, lon)
    if systems is not None:
        lr, sure = systems.together(systems.wet, LONG_NEAR_PRECIP)
        # Clear where SEAS5 says little usually falls; past its grid, where NMME's do.
        keep = np.isfinite(on_box) | (systems.edge <= 0)
        return paint_long_precip(np.where(keep, 100 * np.exp2(lr), np.nan), sure)
    return paint_long_precip(on_box, _sure(w, "precip_gt0", i, box))


def long_pressure_lines(anom: np.ndarray, box: Region) -> bytes:
    """The pressure's lines against the usual every LONG_LINES_HPA hPa (isobars.encode),
    without the usual's own line (0) or highs and lows: the map dashes those below."""
    iso = isobars.draw(anom, box, every=LONG_LINES_HPA)
    iso.lines = [(hpa, pts) for hpa, pts in iso.lines if hpa != 0]
    iso.centres = []
    return isobars.encode(iso)


def long_wind(w: longrange.Outlook, i: int) -> dict[str, object] | None:
    """Period i's 10 m wind against the usual as vectors on the grid itself (km/h to
    tenths: the differences are small), for the map's arrows; None without it."""
    u, v = w.get("u_anom")[i], w.get("v_anom")[i]
    if not np.isfinite(u).any() or w.lats.size < 2 or w.lons.size < 2:
        return None
    step = w.step
    return vectors_doc(u, v, float(w.lats[0]), float(w.lons[0]), -step, step, digits=1)


def long_range(
    r: Renderer, region: Region, view: str, old: list[LayerFrame]
) -> list[LayerFrame] | None:
    """A view's weeks and months not yet over, from the newest runs kept: [] with the
    layer off, None without a file (the pictures it has are kept)."""
    from snowwatch.maps.render import LayerFrame

    if r.longrange_dir is None:
        return []
    if view == "sst":
        return long_sea_frames(r, region, nmme.load(r.longrange_dir), old)
    weeks = longrange.load(r.longrange_dir, longrange.EC46)
    months = longrange.load(r.longrange_dir, longrange.SEAS5)
    if weeks is None and months is None:
        return None
    now = int(r.now())
    periods: list[tuple[longrange.Outlook, int]] = []
    if weeks is not None:
        periods += [(weeks, i) for i, end in enumerate(weeks.ends.tolist()) if end > now]
    periods += [(months, i) for i in longrange.months_shown(weeks, months, now) if months]
    box = long_range_region(region, weeks, months)
    prev = _reuse(r, old)
    land_share = land.cover(r.land, box) if view == "snow" else None
    nm = nmme.load(r.longrange_dir) if view in CONSENSUS_VIEWS and months is not None else None
    ocean = nm is not None and r.ocean_box is not None
    if ocean and r.ocean_box is not None:
        # The weeks too, so the layer's frames share one box (the map draws them on one
        # canvas): clear beyond EC46's grid, the months NOAA's models alone there.
        box = long_ocean_region(box, r.ocean_box)
    name = LONG_LAYERS[view]
    out: list[LayerFrame] = []
    for w, i in periods:
        start, end = int(w.starts[i]), int(w.ends[i])
        where = "local" if w.local else "public"
        key = f"{name}@{LONG_DRAWING}|{start}|{w.system}:{w.run}:{where}|{box.key}"
        # Whether NOAA's systems join this month: known from the run alone, so a frame
        # already drawn is reused before the costly regrids (month_systems).
        with_nmme = nm is not None and w is months and nm.month(start) is not None
        src = {"north": w.system, "south": w.system}
        runs = {w.system: w.run}
        if with_nmme and nm is not None:
            key += f"|nmme:{nm.run}:{'+'.join(nm.systems)}"
            src["with"] = "nmme"
            if ocean:
                src["beyond"] = "nmme"  # past ECMWF's grid, NOAA's models alone
            runs |= {nmme.key(n): nm.run for n in nm.systems}
        had = prev.get(key)
        if had is not None:
            out.append(had)
            continue
        systems = month_systems(w, i, nm, box) if with_nmme else None
        prefix = f"{LONG_PREFIX[view]}{start}"
        lines = vectors = ""
        if view == "snow":
            rgba = long_snow(w, i, box, land_share)
        elif view == "pattern":
            rgba = long_pattern(w, i, box, systems)
        elif view == "temp":
            rgba = long_temp(w, i, box, systems)
        elif view == "precip":
            rgba = long_precip(w, i, box, systems)
        else:
            anom = w.on_region("msl_anom", i, box)
            rgba = paint_long_pressure(anom)
            data = long_pressure_lines(anom, box)
            lines = f"{prefix}l-{hashlib.sha1(data).hexdigest()[:12]}.json"
            r._store(lines, data)
            doc = long_wind(w, i)
            vectors = r._save_vectors(doc, f"lv{start}") if doc is not None else ""
        out.append(
            LayerFrame(
                start,
                r._save_overlay(rgba, prefix),
                key,
                "forecast",
                (end - start) // HOUR,
                0,
                src,
                runs,
                lines=lines,
                bounds=box.bounds,
                size=[box.width, box.height],
                vectors=vectors,
            )
        )
    return out
