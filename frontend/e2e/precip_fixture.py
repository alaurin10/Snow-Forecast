"""Precipitation frames for the e2e server (e2e/serve.sh), so the map's timeline has
something to play: radar for the past two hours, a short nowcast, a day of hourly
forecast, then 3-hourly frames to 84 h and 6-hourly ones to 384 h (16 days, marked less
certain 10 days out: milestone 4B), at the real picture size over the real box, with
bands of rain and snow that drift east; snow totals for a few windows to 16 days, more
snow over a wider area the longer the window; and clouds: a satellite picture, then
forecast cloud cover with its heights (a deck over the Cascades, based at 1,500 m with
its top at 2,500 m); the snow level every 3 hours as rain, mix or snow, on a made-up
ground (the real one needs the network); the temperature, cold air over the region and
warm air beyond it; warm water off a made-up coast, cooler than usual; and the sea-level
pressure (a low drifting east, with its isobars and probes) every 6 hours for two days,
then GEFS's average; and the wind at ridge level (700 hPa) under a westerly jet: the
region's fine pictures every 3 hours for 12 hours, under them the world's coarse ones
every 6 hours for two days, each with its vectors for the arrows; gusts at 10 m every 3
hours for 12 hours, blowing the jet's way at a third of its speed, with their vectors
too; the radar round the world (world_radar); and ECMWF's weeks ahead (the Long range
layer): a made-up EC46 run kept where the worker keeps it, so a tap reads it too, and its
Snow and Pattern pictures. Written fresh each run (no binaries in git).

    uv run --frozen python ../frontend/e2e/precip_fixture.py <data>/precip
"""

from __future__ import annotations

import dataclasses
import hashlib
import io
import json
import sys
import time
import zlib
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import numpy as np
from PIL import Image

from snowwatch import longrange, nmme
from snowwatch.maps import bins, cloudheights, dataframe, layers, seatemp, totaldata
from snowwatch.maps.palette import (
    FINE_EXT,
    RAIN_T,
    SNOW_T,
    SNOWLINE,
    TEMP,
    encode,
    encode_fine,
    fine_index,
    index_ramp,
    paint_total,
)
from snowwatch.maps.region import WEST, box_region, merc_x, merc_y
from snowwatch.maps.render import Renderer

WIDTH = 1700  # config/forecast.yaml map.width
RADAR = 10  # every 12 minutes
NOWCAST = 3
FORECAST = 24  # hourly
# Then 3-hourly to 84 h and 6-hourly to 384 h, as the server lists them past 48 h. A few
# pictures are drawn and reused under each frame's own name (drawing all 70 would double
# the time this takes); the map fetches and holds each frame separately all the same.
EXTENDED = [(h, 3) for h in range(27, 85, 3)] + [(h, 6) for h in range(90, 385, 6)]
EXTENDED_PICTURES = 6
_compress = zlib.compress


def quick_compress(data: bytes, level: int = 1, wbits: int = zlib.MAX_WBITS) -> bytes:
    """The server packs its files as small as they go; here only starting soon matters."""
    return _compress(data, 1, wbits)


zlib.compress = quick_compress  # type: ignore[assignment]
LESS_CERTAIN_H = 240  # render.py: the second "Less certain" mark


def picture(region, step: int, ds: int, blind: bool = False) -> tuple[bytes, bytes]:
    """Two bands of precipitation and a cell, moved a little east each step, drawn the way
    the server draws frames: a picture on the fine palette, and the numbers (dataframe.py)
    at 1/ds of the grid. `blind`: radar doesn't see round the cell, so the forecast filled
    it in (the map hatches it, or leaves it out)."""
    h, w = region.height, region.width
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    dx = step * 9.0
    band1 = np.exp(-(((xs - 400 - dx) * 0.8 + (ys - 700) * 0.6) ** 2) / (2 * 90.0**2))
    band1 *= 0.5 + 0.5 * np.sin((ys + dx) / 70.0) ** 2
    band2 = np.exp(-(((xs - 900 - dx) * 0.7 - (ys - 1300) * 0.7) ** 2) / (2 * 60.0**2))
    cell = np.exp(-((xs - 1200 - dx) ** 2 + (ys - 500) ** 2) / (2 * 120.0**2))
    rate = (np.clip(band1 + 0.8 * band2 + cell, 0, 1) ** 2 * 6).astype(np.float32)  # mm/h
    kind = np.where(ys < 900, SNOW_T, RAIN_T).astype(np.uint8)  # north: snow, south: rain
    filled = None
    if blind:
        filled = np.zeros((h, w), np.float32)
        filled[300:700, 1000:1450] = 1.0
    return encode_fine(fine_index(rate, kind)), dataframe.encode(rate, kind, ds, filled)


def clouds(out: Path, region, now: int) -> list[dict]:
    """A satellite picture half an hour ago, then forecast clouds every 3 hours: a deck
    over the Cascades (1,500–2,500 m above sea level) drifting east and thinning; heights
    to 9 h with tops, to 15 h bases only, then the cover alone."""
    h, w = region.height, region.width
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    # Rainier and Crystal Mountain, in the box's pixels.
    cx = (merc_x(-121.6) - region.x0) / (region.x1 - region.x0) * w
    cy = (region.y1 - merc_y(46.9)) / (region.y1 - region.y0) * h
    r = Renderer(out, None)  # type: ignore[arg-type]
    frames: list[dict] = []
    sat = np.full((h, w, 3), 90, np.uint8)
    sat[ys.astype(int) % 200 < 100] = 200
    buf = io.BytesIO()
    Image.fromarray(sat, "RGB").save(buf, "WEBP", quality=40)
    name = f"c{now - 1800}-{hashlib.sha1(buf.getvalue()).hexdigest()[:12]}.webp"
    (out / name).write_bytes(buf.getvalue())
    frames.append(
        {
            "t": now - 1800,
            "file": name,
            "key": name,
            "kind": "observed",
            "span_h": 0,
            "hours": 0,
            "src": {"north": "goes"},
            "runs": {},
            "data": "",
        }
    )
    start = now // (3 * 3600) * (3 * 3600)
    ground = np.zeros((h, w), np.float32)
    for i in range(6):
        t = start + (i + 1) * 3 * 3600
        deck = np.exp(-((xs - cx - i * 25) ** 2 + (ys - cy) ** 2) / (2 * (160.0 - i * 10) ** 2))
        cover = np.clip(100 * deck * 1.4, 0, 100).astype(np.float32)
        heights = None
        if i < 3:
            lay = cloudheights.CloudLayer(
                np.full((h, w), 1500, np.float32),
                np.full((h, w), 2500, np.float32),
                cover,
            )
            none = cloudheights.CloudLayer(
                np.full((h, w), 7620, np.float32),
                np.full((h, w), 13716, np.float32),
                np.zeros((h, w), np.float32),
            )
            heights = cloudheights.from_layers([lay, none, none], cover * 0.3, ground)
        elif i < 5:
            heights = cloudheights.from_base(np.full((h, w), 1500, np.float32), cover, ground)
        picture = r._save_cloud(cover, f"k{t}")
        data = r._save_numbers(cloudheights.encode(cover, heights), f"kh{t}")
        frames.append(
            {
                "t": t,
                "file": picture,
                "key": picture,
                "kind": "forecast",
                "span_h": 0,
                "hours": 0,
                "src": {"north": "hrdps", "south": "nbm"},
                "runs": {"nbm": start},
                "data": data,
            }
        )
    return frames


def snow_level(out: Path, region, now: int) -> list[dict]:
    """The snow level every 3 hours for a day, rising from 1,200 m to 1,800 m, over a
    made-up ground of ridges up to 3,000 m: drawn as the server draws it (layers.py)."""
    h, w = region.height, region.width
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    ground = (1500 + 1500 * np.sin(xs / 60.0) * np.cos(ys / 80.0)).astype(np.float32)
    start = now // 10800 * 10800 + 10800
    frames = []
    for i in range(9):
        t = start + i * 10800
        level = np.full((h, w), 1200 + 75 * i, np.float32)
        above = ground - level
        png = encode(index_ramp(above, SNOWLINE))
        name = f"sl{t}-{hashlib.sha1(png).hexdigest()[:12]}.png"
        (out / name).write_bytes(png)
        data = totaldata.encode_level(above, level)
        numbers = f"sd{t}-{hashlib.sha1(data).hexdigest()[:12]}.{totaldata.EXT}"
        (out / numbers).write_bytes(data)
        frames.append(
            {
                "t": t,
                "file": name,
                "key": name,
                "kind": "forecast",
                "span_h": 0,
                "hours": 0,
                "src": {"north": "hrdps", "south": "nbm"},
                "runs": {},
                "data": numbers,
            }
        )
    return frames


# Where the made-up coast runs: water west of it.
COAST_LON = -124.0
WIDE_AIR_C = 20.0


def temperature(out: Path, region, now: int) -> dict[str, list[dict]]:
    """The air at -10 °C every 3 hours for a day, blue, and beyond the region (`widetemp`)
    at 20 °C, red (layers.py). The ocean west of a straight coast at COAST_LON, over the
    region and round the world: 16 °C, yellow (`sst`, `widesst`), 3 °C below the usual two
    days before, blue (`sstanom`, `widesstanom`; seatemp.py). And the coast itself, where
    the air's ends (`coast`, `widecoast`)."""
    r = Renderer(out, None)  # type: ignore[arg-type]
    air = np.full((region.height, region.width), -10, np.float32)
    data = totaldata.encode_temp(air, air, 0.0)
    start = now // 10800 * 10800 + 10800
    frames = []
    for i in range(9):
        t = start + i * 10800
        name = r._save_ramp(air, TEMP, f"tt{t}", np.stack([air, air]))
        numbers = r._save_numbers(data, f"td{t}")
        src = {"north": "hrdps", "south": "nbm"}
        frames.append({"t": t, "file": name, "key": name, "src": src, "data": numbers})
    out_ = {"temp": frames}
    fine = dataclasses.replace(region, width=region.width // 2, height=region.height // 2)
    wide = box_region(*seatemp.WIDE_BOX, seatemp.WIDE_WIDTH // 4)
    day = now // 86400 * 86400 - 43200
    anomaly = totaldata.anomaly_codes
    for layer, prefix, box, value, codes, t, src in (
        ("sst", "ss", fine, 16, totaldata.temp_codes, day, "geopolar"),
        ("widesst", "sw", wide, 16, totaldata.temp_codes, day, "geopolar"),
        ("sstanom", "sa", fine, -3, anomaly, day - 172800, "crw"),
        ("widesstanom", "sx", wide, -3, anomaly, day - 172800, "crw"),
        ("coast", "co", fine, 0, totaldata.temp_codes, day, "geopolar"),
        ("widecoast", "cw", wide, 0, totaldata.temp_codes, day, "geopolar"),
    ):
        lons, _ = box.lonlats()
        sea = np.repeat((lons < COAST_LON)[None].astype(np.float32), box.height, axis=0)
        c = np.full(sea.shape, value, np.float32)
        name = r._save_numbers(totaldata.encode_sea(c, seatemp.shore(sea), codes), f"{prefix}{t}")
        r._write_probe(name, np.stack([c, sea]).astype(np.float16))
        frame = {"t": t, "file": name, "key": name, "kind": "observed", "data": name}
        frame |= {"src": {"north": src}, "runs": {src: t}}
        out_[layer] = [frame | {"bounds": box.bounds, "size": [box.width, box.height]}]
    small = box_region(*seatemp.WIDE_BOX, layers.WIDE_TEMP_WIDTH // 4)
    warm = np.full((small.height, small.width), WIDE_AIR_C, np.float32)
    name = r._save_numbers(totaldata.encode_wide_temp(warm, warm), f"tw{start}")
    r._write_probe(name, np.stack([warm, warm]).astype(np.float16))
    frame = {"file": name, "key": name, "data": name, "src": {"north": "gfs", "south": "gfs"}}
    frame |= {"bounds": small.bounds, "size": [small.width, small.height]}
    out_["widetemp"] = [frame | {"t": f["t"]} for f in frames]
    return out_


# The pressure layer's own box (config map.pressure_region: the world), at half the width
# the server draws it (layers.PRESSURE_WIDTH), to start quicker.
PRESSURE_BOX = (-80.0, -180.0, 80.0, 180.0)
PRESSURE_WIDTH = 720


def pressure(out: Path, now: int) -> list[dict]:
    """A 990 hPa low in the Gulf of Alaska drifting east every 6 hours for two days (GFS),
    under a 1030 hPa high over the Great Basin, then GEFS's average, flatter, with its
    spread, and last CFS's: drawn over the world as layers.py draws them (picture,
    isobars and highs and lows, and the probes the map's tap reads)."""
    box = box_region(*PRESSURE_BOX, PRESSURE_WIDTH)
    lons, lats = box.lonlats()
    lon, lat = np.meshgrid(lons, lats)
    start = now // 21600 * 21600 + 21600
    r = Renderer(out, None)  # type: ignore[arg-type]
    frames = []
    for i in range(12):
        t = start + i * 21600
        gefs = i >= 9
        k = 0.5 if gefs else 1.0
        cx = -150 + 3 * i
        hpa = 1014 - k * 24 * np.exp(-(((lon - cx) / 9) ** 2 + ((lat - 54) / 6) ** 2))
        hpa += k * 16 * np.exp(-(((lon + 115) / 10) ** 2 + ((lat - 41) / 7) ** 2))
        probe = (hpa - 1000)[None] if not gefs else np.stack([hpa - 1000, np.full_like(hpa, 6.0)])
        name, lines = r._save_pressure(hpa, box, f"p{t}", probe)
        src = ("cfs" if i == 11 else "gefs") if gefs else "gfs"
        frames.append(
            {
                "t": t,
                "file": name,
                "key": name,
                "kind": "forecast",
                "span_h": 0,
                "hours": 0,
                "src": {"north": src, "south": src},
                "runs": {src: start - 21600},
                "lines": lines,
                "bounds": box.bounds,
                "size": [box.width, box.height],
            }
        )
    return frames


def jet(lon: np.ndarray, lat: np.ndarray, step: int) -> tuple[np.ndarray, np.ndarray]:
    """A westerly jet (km/h, east and north parts) along 45°N, strongest at 160 km/h,
    waving north and south and moving east a little each step."""
    u = 40 + 120 * np.exp(-(((lat - 45) / 7) ** 2))
    v = 50 * np.sin(np.radians((lon + 4 * step) * 4)) * np.exp(-(((lat - 45) / 12) ** 2))
    return u.astype(np.float32), v.astype(np.float32)


def wind_aloft(out: Path, region, now: int) -> dict[str, list[dict]]:
    """The wind at 700 hPa as layers.py draws it: the region's own pictures (`ridge`)
    every 3 hours for 12 hours, and the world's (`wide700`) every 6 hours for two days,
    so past 12 hours the world's stand alone."""
    r = Renderer(out, None)  # type: ignore[arg-type]
    level = layers.LEVELS[1]
    start = now // 21600 * 21600 + 21600
    lons, lats = region.lonlats()
    lon, lat = np.meshgrid(lons, lats)
    local = []
    for i in range(5):
        t = start + i * 10800
        u, v = jet(lon, lat, i)
        kmh, direction = layers.speed_dir(u, v)
        name = r._save_ramp(kmh, level.ramp, f"{level.picture}{t}", np.stack([kmh, direction]))
        doc = layers.region_vectors(kmh, direction, region)
        local.append(
            {
                "t": t,
                "file": name,
                "key": name,
                "kind": "forecast",
                "span_h": 0,
                "hours": 0,
                "src": {"north": "rdps", "south": "rdps"},
                "runs": {"rdps": start - 21600},
                "vectors": r._save_vectors(doc, f"v{level.letter}{t}"),
            }
        )
    box = box_region(*PRESSURE_BOX, layers.WIND_WIDE_WIDTH)
    blons, blats = box.lonlats()
    blon, blat = np.meshgrid(blons, blats)
    # GFS's own 1° grid, for the vectors.
    glats = np.arange(90.0, -90.5, -1.0)
    glons = np.arange(0.0, 360.0, 1.0)
    glon, glat = np.meshgrid(np.where(glons >= 180, glons - 360, glons), glats)
    wide = []
    for i in range(9):
        t = start + i * 21600
        u, v = jet(blon, blat, 2 * i)
        kmh, direction = layers.speed_dir(u, v)
        name = r._save_ramp(
            kmh,
            level.ramp,
            f"g{level.letter}{t}",
            np.stack([kmh, direction]),
            probe_step=layers.WIND_WIDE_PROBE,
        )
        gu, gv = jet(glon, glat, 2 * i)
        doc = layers.world_vectors(gu, gv, glats, glons, box)
        wide.append(
            {
                "t": t,
                "file": name,
                "key": name,
                "kind": "forecast",
                "span_h": 0,
                "hours": 0,
                "src": {"north": "gfs", "south": "gfs"},
                "runs": {"gfs": start - 21600},
                "vectors": r._save_vectors(doc, f"u{level.letter}{t}"),
                "bounds": box.bounds,
                "size": [box.width, box.height],
            }
        )
    return {level.local: local, level.wide: wide}


def gusts(out: Path, region, now: int) -> list[dict]:
    """Gusts at 10 m as layers.py draws them: every 3 hours for 12 hours, the jet's way
    at a third of its speed, each with its vectors for the moving lines."""
    r = Renderer(out, None)  # type: ignore[arg-type]
    start = now // 21600 * 21600 + 21600
    lons, lats = region.lonlats()
    lon, lat = np.meshgrid(lons, lats)
    frames = []
    for i in range(5):
        t = start + i * 10800
        u, v = jet(lon, lat, i)
        kmh, direction = layers.speed_dir(u / 3, v / 3)
        name = r._save_ramp(kmh, layers.GUST.ramp, f"{layers.GUST.prefix}{t}")
        doc = layers.region_vectors(kmh, direction, region)
        frames.append(
            {
                "t": t,
                "file": name,
                "key": name,
                "kind": "forecast",
                "span_h": 0,
                "hours": 0,
                "src": {"north": "rdps", "south": "nbm"},
                "runs": {"rdps": start - 21600},
                "vectors": r._save_vectors(doc, f"vg{t}"),
            }
        )
    return frames


# The months over the North Pacific too (config map.long_range_ocean_region), and the
# world's land for the sea's temperature.
OCEAN = (-15.0, -180.0, 72.0, -75.0)
LAND = Path(__file__).resolve().parents[2] / "config" / "land.geojson"


def long_range_runs(out: Path, now: int) -> None:
    """A made-up EC46 run from yesterday and SEAS5 run from the 1st, kept beside the
    pictures' folder as the worker keeps them (`<data>/longrange`, where a tap reads them):
    six weeks from the next Monday, a cold, snowy trough over the coast that moves inland
    week by week, with the south drier and milder; then five months from the month after
    next, a colder, wetter north fading month by month, and NOAA's five NMME models
    beside it, mostly agreeing, over the North Pacific too, with the sea's temperature."""
    folder = out.parent / "longrange"
    lats, lons = longrange.grid_points(WEST, longrange.PUBLIC_STEP)
    north = np.linspace(1, 0, lats.size)[None, :, None]
    east = np.linspace(0, 1, lons.size)[None, None, :]

    def fields(cold: np.ndarray, trough: np.ndarray, n: int) -> dict[str, np.ndarray]:
        shape = (n, lats.size, lons.size)
        usual_snow = (5 + 25 * north) * np.ones(shape)
        usual_precip = (12 + 30 * north) * np.ones(shape)
        snow = usual_snow * (0.4 + 1.6 * cold)
        precip = usual_precip * (0.7 + 0.7 * cold)
        t_anom = 1.5 - 3.5 * cold
        return {
            "snow": snow,
            "snow_anom": snow - usual_snow,
            "t_anom": t_anom,
            "t_gt0": np.clip(50 + 25 * t_anom, 5, 95),
            "precip": precip,
            "precip_anom": precip - usual_precip,
            "precip_gt0": np.clip(50 + 60 * (precip / usual_precip - 1), 5, 95),
            "msl_anom": -6 * cold + 1,
            # Round the low: from the south ahead of it, from the north behind.
            "u_anom": 4 * cold * np.ones(shape),
            "v_anom": 30 * (east - trough) * cold,
        }

    run = now // 86400 * 86400 - 86400
    weeks = longrange.run_weeks(run, run + 46 * 86400)
    trough = np.linspace(0.15, 0.8, len(weeks))[:, None, None]
    cold = np.exp(-(((east - trough) / 0.22) ** 2)) * (0.3 + 0.7 * north)
    got = fields(cold, trough, len(weeks))
    w = longrange.Outlook(
        "ec46",
        run,
        np.asarray(weeks),
        np.asarray(weeks) + 7 * 86400,
        lats,
        lons,
        {k: v.astype(np.float32) for k, v in got.items() if k in longrange.EC46.fields},
        False,
        now,
    )
    longrange.save(longrange.path_for(folder, run), w)

    day = datetime.fromtimestamp(now, UTC)
    run5 = int(datetime(day.year, day.month, 1, tzinfo=UTC).timestamp())
    months = longrange.run_months(run5, longrange._month(day.year, day.month + 7))
    fade = np.linspace(1, 0.4, len(months))[:, None, None]
    trough5 = np.full((len(months), 1, 1), 0.3)
    cold5 = fade * np.exp(-(((east - 0.3) / 0.35) ** 2)) * north
    got5 = fields(cold5, trough5, len(months))
    m = longrange.Outlook(
        "seas5",
        run5,
        np.asarray([a for a, _ in months]),
        np.asarray([b for _, b in months]),
        lats,
        lons,
        {k: v.astype(np.float32) for k, v in got5.items() if k in longrange.SEAS5.fields},
        False,
        now,
    )
    longrange.save(longrange.path_for(folder, run5, longrange.SEAS5), m)

    # NOAA's NMME, five models from the 8th, nine months from the run's month: each a
    # little colder or milder than SEAS5's north, so they mostly agree.
    day8 = day if day.day >= 8 else datetime.fromtimestamp(run5 - 86400, UTC)
    run8 = int(datetime(day8.year, day8.month, 8, tzinfo=UTC).timestamp())
    starts = [longrange._month(day8.year, day8.month + k) for k in range(9)]
    south, _, north_edge, _ = WEST
    o_south, o_west, o_north, o_east = OCEAN
    nlats = np.arange(o_north + 1, o_south - 2, -1.0)
    nlons = np.arange(o_west, o_east + 2, 1.0)
    nnorth = np.clip((nlats - south) / (north_edge - south), 0, 1)[None, None, :, None]
    names = ["CFSv2", "CanESM5", "GEM5.2_NEMO", "NCAR_CCSM4", "NCAR_CESM1"]
    lean = np.array([-1.2, -0.8, 0.3, -1.0, -0.6])[:, None, None, None]
    shape = (len(names), len(starts), nlats.size, nlons.size)
    usual = (40 + 80 * nnorth) * np.ones(shape)
    wet = usual * (0.15 - 0.2 * lean)
    # The sea: an El Niño along the equator, warmer by 3 °C, cooler water off the coast;
    # frozen north of 66° N.
    tropics = np.exp(-((nlats / 8) ** 2))[None, None, :, None]
    sea = 3 * tropics - 0.8 * nnorth + 0.2 * lean
    sea = np.where((nlats > 66)[None, None, :, None], np.nan, sea * np.ones(shape))
    nmme.save(
        nmme.path_for(folder, run8),
        nmme.Nmme(
            run8,
            np.asarray(starts),
            np.asarray([nmme._month_end(t) for t in starts]),
            nlats,
            nlons,
            names,
            (lean * nnorth * np.ones(shape)).astype(np.float32),
            (usual + wet).astype(np.float32),
            wet.astype(np.float32),
            now,
            sea.astype(np.float32),
        ),
    )


def long_range(out: Path, region, now: int, view: str) -> list[dict]:
    """One view of those runs, drawn as layers.py draws it."""
    r = Renderer(
        out,
        None,  # type: ignore[arg-type]
        now=lambda: now,
        longrange_dir=out.parent / "longrange",
        ocean_box=OCEAN,
        land=LAND,
    )
    return [dataclasses.asdict(f) for f in layers.long_range(r, region, view, []) or []]


def world_radar(out: Path, now: int) -> None:
    """The loop round the world (maps/world.py; `world/`), to e2e/worldradar.spec.ts: snow
    over Europe where its radars see, rain over the ocean where none do (from the forecast),
    and after the hand-over the forecast's rain over both."""
    out.mkdir(exist_ok=True)
    region = box_region(-60.0, -180.0, 78.0, 180.0, 1024)
    lons, lats = region.lonlats()

    def patch(south: float, west: float, north: float, east: float) -> np.ndarray:
        rows = (lats > south) & (lats < north)
        return rows[:, None] & ((lons > west) & (lons < east))[None, :]

    europe, ocean = patch(40, 0, 60, 30), patch(-30, -40, 0, 0)

    def save(prefix: str, t: int, data: bytes) -> str:
        name = f"{prefix}{t}-{hashlib.sha1(data).hexdigest()[:12]}.{dataframe.EXT}"
        (out / name).write_bytes(data)
        return name

    def numbers(where: np.ndarray, kind: int, ds: int = 1) -> bytes:
        rate = np.where(where, 4.0, 0.0).astype(np.float32)
        return dataframe.encode(rate, np.full(rate.shape, kind, np.uint8), ds)

    snow, rain = numbers(europe, SNOW_T), numbers(europe | ocean, RAIN_T, 4)
    codes = np.where(europe, dataframe.RATE_STEPS, 0).astype(np.uint8)
    none = np.zeros((1, 1), np.uint8)
    seen = save("c", now, dataframe.pack(codes, [none, none], 1))
    frames, fill = [], []
    for i in range(6, -1, -1):
        t = now - i * 1200
        frames.append({"kind": "radar", "t": t, "past": True, "span_h": 0, "valid": t, "ds": 1})
        frames[-1]["data"] = save("r", t, snow)
    hour = now // 3600 * 3600
    for h, span in [(h, 1) for h in range(-3, 25)] + [(h, 6) for h in range(30, 385, 6)]:
        t = hour + h * 3600
        valid = t - span * 1800
        data = save("f", t, rain)
        if valid < now + 1800:
            f = {"t": valid, "span_h": span, "kind": "forecast"}
            fill.append({**f, "data": data, "file": data})
        else:
            f = {"kind": "forecast", "t": t, "past": False, "span_h": span, "valid": valid}
            frames.append({**f, "ds": 4, "data": data})
    for f in frames:
        f |= {"file": f["data"], "key": f["data"], "south": "", "src": {}, "palette": "fine"}
    index = {
        "version": 3,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "region": region.key,
        "bounds": region.bounds,
        "width": region.width,
        "height": region.height,
        "now": now,
        "frames": frames,
        "totals": [],
        "layers": {
            "fill": {"frames": fill},
            "seen": {"frames": [{"t": now, "data": seen, "file": seen, "key": seen}]},
        },
        "attribution": [],
    }
    (out / "index.json").write_text(json.dumps(index))


def main(out: Path) -> None:
    """Everything drawn on every core: the tests wait for this before the first one."""
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor() as pool:
        write(out, pool)


def write(out: Path, pool: ProcessPoolExecutor) -> None:
    region = box_region(*WEST, WIDTH)
    now = int(time.time()) // 720 * 720
    long_range_runs(out, now)
    # The slowest first.
    long = {
        name: pool.submit(long_range, out, region, now, view)
        for view, name in layers.LONG_LAYERS.items()
    }
    drawing = [pool.submit(f, out, region, now) for f in (temperature, wind_aloft)]
    clouds_, levels, gusts_ = (
        pool.submit(f, out, region, now) for f in (clouds, snow_level, gusts)
    )
    pressure_ = pool.submit(pressure, out, now)
    frames = []
    times = (
        [("radar", now - (RADAR - 1 - i) * 720, 0) for i in range(RADAR)]
        + [("nowcast", now + (i + 1) * 720, 0) for i in range(NOWCAST)]
        + [("forecast", now // 3600 * 3600 + (i + 1) * 3600, 1) for i in range(FORECAST)]
    )
    pictures = [
        pool.submit(picture, region, step, 2 if kind == "forecast" else 1, kind != "forecast")
        for step, (kind, _, _) in enumerate(times)
    ]
    extended = [
        pool.submit(picture, region, len(times) + i * 3, 4) for i in range(EXTENDED_PICTURES)
    ]
    for step, (kind, t, span) in enumerate(times):
        ds = 2 if kind == "forecast" else 1
        data, numbers = pictures[step].result()
        prefix = {"radar": "r", "nowcast": "n", "forecast": "f"}[kind]
        name = f"{prefix}{t}-{hashlib.sha1(data).hexdigest()[:12]}.{FINE_EXT}"
        (out / name).write_bytes(data)
        data_name = f"{prefix}{t}-{hashlib.sha1(numbers).hexdigest()[:12]}.{dataframe.EXT}"
        (out / data_name).write_bytes(numbers)
        src = {"north": "hrdps", "south": "hrrr"} if kind == "forecast" else {}
        frames.append(
            {
                "t": t,
                "past": kind == "radar",
                "file": name,
                "key": name.split("-")[0],
                "south": "hrrr" if kind == "forecast" else "",
                "kind": kind,
                "span_h": span,
                "src": src,
                "palette": "fine",
                "data": data_name,
                "ds": ds,
                "valid": t - 1800 if kind == "forecast" else t,
            }
        )
    hour = now // 3600 * 3600
    drawn = [p.result() for p in extended]
    for i, (h, span) in enumerate(EXTENDED):
        t = hour + h * 3600
        data, numbers = drawn[i % EXTENDED_PICTURES]
        name = f"f{t}-{hashlib.sha1(data).hexdigest()[:12]}.{FINE_EXT}"
        data_name = f"f{t}-{hashlib.sha1(numbers).hexdigest()[:12]}.{dataframe.EXT}"
        (out / name).write_bytes(data)
        (out / data_name).write_bytes(numbers)
        north = "gfs" if h > 240 else "gdps"
        south = "nbm" if h <= 264 else "gfs"
        frames.append(
            {
                "t": t,
                "past": False,
                "file": name,
                "key": name.split("-")[0],
                "south": south if south == "nbm" else "",
                "kind": "forecast",
                "span_h": span,
                "src": {"north": north, "south": south},
                "palette": "fine",
                "data": data_name,
                "ds": 4,
                "valid": t - span * 1800,
            }
        )
    totals = []
    h, w = region.height, region.width
    ys, xs = np.mgrid[0:h, 0:w].astype(np.float32)
    start = now // 3600 * 3600
    for window in (12, 24, 72, 240, 336, 384):
        reach = 150 + window * 3.0
        cm = (window / 2) * np.exp(-((xs - 700) ** 2 + (ys - 900) ** 2) / (2 * reach**2))
        buf = io.BytesIO()
        Image.fromarray(paint_total(cm.astype(np.float32)), "RGBA").save(buf, "PNG")
        png = buf.getvalue()
        name = f"t{window}-{hashlib.sha1(png).hexdigest()[:12]}.png"
        (out / name).write_bytes(png)
        far = window > 240
        totals.append(
            {
                "hours": window - 4 if far else window,
                "window": window,
                "start": start,
                "end": start + (window - 4 if far else window) * 3600,
                "file": name,
                "key": name,
                "source": "hrdps+nbm+gfs" if far else "hrdps+nbm",
            }
        )
    # The snow total as numbers at each step of its slider: the same patch, and by
    # elevation nothing below 500 m, rising to 1.5 × the area total by 2,000 m and above.
    steps = []
    bh, bw = bins.shape_for(region)
    by, bx = np.mgrid[0:bh, 0:bw].astype(np.float32)
    rise = np.clip((bins.ELEVS - 500) / 1500, 0, 1) * 1.5
    # And on past 10 days (milestone 4B), daily to 16 days.
    far_steps = [h - 4 for h in totaldata.FAR_STEPS]
    for hours in [*totaldata.STEP_WINDOWS, *far_steps]:
        reach = 150 + hours * 3.0
        cm = (hours / 2) * np.exp(-((xs - 700) ** 2 + (ys - 900) ** 2) / (2 * reach**2))
        cell = (hours / 2) * np.exp(-((bx * 2 - 700) ** 2 + (by * 2 - 900) ** 2) / (2 * reach**2))
        grid = cell[..., None] * rise[None, None, :]
        data = totaldata.encode(totaldata.area_plane(cm.astype(np.float32)), grid)
        name = f"s{hours}-{hashlib.sha1(data).hexdigest()[:12]}.{totaldata.EXT}"
        (out / name).write_bytes(data)
        steps.append({"end": start + hours * 3600, "hours": hours, "data": name})
    index = {
        "version": 3,
        "generated": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "region": region.key,
        "bounds": region.bounds,
        "width": region.width,
        "height": region.height,
        "now": frames[RADAR - 1]["t"],
        "frames": frames,
        "totals": totals,
        "steps": {"start": start, "key": "e2e", "steps": steps},
        "less_certain_from": start + LESS_CERTAIN_H * 3600,
        "layers": {
            "clouds": {"frames": clouds_.result()},
            "snowlevel": {"frames": levels.result()},
            "pressure": {"frames": pressure_.result()},
            "gust": {"frames": gusts_.result()},
            **{k: {"frames": v} for d in drawing for k, v in d.result().items()},
            **{k: {"frames": v.result()} for k, v in long.items()},
        },
        "attribution": [],
    }
    (out / "index.json").write_text(json.dumps(index))
    world_radar(out / "world", now)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
