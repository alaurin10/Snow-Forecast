"""RainViewer's free mosaic of the world's radars (to zoom 7, a frame every 10 minutes,
about 2 h of history): the radar beyond North America (maps/world.py), and the fallback
when Environment Canada's returns nothing.

Its published "Universal Blue" table (rainviewer.com/api/color-schemes.html) gives each
colour's dBZ and whether it's rain or snow; we turn that into a rate on our ramps.

A third run of colours, pinks the table doesn't list, is wintry mix (probed 24 Dec 2026:
along the rain/snow line over Ontario and Quebec). The same pixels asked for without the
snow option carry the rain table's colour, which gives each pink's dBZ: green 163 at
15 dBZ, 3.7 less for each dBZ more (`MIX_GREEN`). Echoes under 15 dBZ (under 0.3 mm/h, the
table's faint browns) aren't drawn: worldwide they are mostly clutter.

Free for personal and educational use, with credit and a link. 500 requests a minute.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from functools import lru_cache

from snowwatch.maps.geomet import Net
from snowwatch.maps.palette import (
    MIX,
    MIX_T,
    RAIN,
    RAIN_T,
    RGB,
    SNOW,
    SNOW_T,
    hex_rgb,
    ramp_color,
)

RAINVIEWER_INDEX = "https://api.rainviewer.com/public/weather-maps.json"
# Where a radar reaches: clear there, black elsewhere.
COVERAGE = "https://tilecache.rainviewer.com/v2/coverage/0/512/{z}/{x}/{y}/0/0_0.png"

RV_RAIN_FROM = 15
RV_RAIN = [
    "88ddee",
    "6cd1eb",
    "51c5e8",
    "36bae5",
    "1baee2",
    "00a3e0",
    "009ad5",
    "0091ca",
    "0088bf",
    "007fb4",
    "0077aa",
    "0070a3",
    "00699c",
    "006295",
    "005b8e",
    "005588",
    "005180",
    "004e78",
    "004a70",
    "004768",
    "ffee00",
    "ffe000",
    "ffd200",
    "ffc500",
    "ffb700",
    "ffaa00",
    "ff9f00",
    "ff9500",
    "ff8b00",
    "ff8100",
    "ff4400",
    "f23600",
    "e62800",
    "d91b00",
    "cd0d00",
    "c10000",
    "a80000",
    "8f0000",
    "760000",
    "5d0000",
    "ffaaff",
    "ff9fff",
    "ff95ff",
    "ff8bff",
    "ff81ff",
    "ff77ff",
    "ff6cff",
    "ff62ff",
    "ff58ff",
    "ff4eff",
]
RV_SNOW_FROM = 0
RV_SNOW = [
    "c7ffff",
    "c6ffff",
    "c5ffff",
    "c4ffff",
    "c3ffff",
    "c3ffff",
    "c2ffff",
    "c1ffff",
    "c0ffff",
    "bfffff",
    "bfffff",
    "b8f8ff",
    "b2f2ff",
    "abebff",
    "a5e5ff",
    "9fdfff",
    "98d8ff",
    "92d2ff",
    "8bcbff",
    "85c5ff",
    "7fbfff",
    "78b8ff",
    "72b2ff",
    "6babff",
    "65a5ff",
    "5f9fff",
    "5b9bff",
    "5898ff",
    "5595ff",
    "5292ff",
    "4f8fff",
    "4b8bff",
    "4888ff",
    "4585ff",
    "4282ff",
    "3f7fff",
    "3b7bff",
    "3878ff",
    "3575ff",
    "3272ff",
    "2f6fff",
    "2b6bff",
    "2868ff",
    "2565ff",
    "2262ff",
    "1f5fff",
    "1b5bff",
    "1858ff",
    "1555ff",
    "1252ff",
    "0f4fff",
    "0c4bff",
    "0948ff",
    "0645ff",
    "0242ff",
    "003fff",
    "003bff",
    "0038ff",
    "0035ff",
    "0032ff",
]
_RV = [(hex_rgb("#" + h), False, RV_RAIN_FROM + i) for i, h in enumerate(RV_RAIN)] + [
    (hex_rgb("#" + h), True, RV_SNOW_FROM + i) for i, h in enumerate(RV_SNOW)
]


def rain_rate(dbz: float) -> float:
    """Marshall–Palmer, Z = 200 R^1.6, mm/h."""
    return float((10 ** (dbz / 10) / 200) ** (1 / 1.6))


def snow_rate(dbz: float) -> float:
    """Z = 180 S^2 (NEXRAD's cautious snow setting), mm of water/h ≈ cm of snow/h."""
    return math.sqrt(10 ** (dbz / 10) / 180)


# The wintry mix's pinks: green at RV_RAIN_FROM dBZ, and how much less for each dBZ more.
MIX_GREEN = (163.0, 3.7)


@lru_cache(maxsize=4096)
def decode(r: int, g: int, b: int) -> tuple[float, int] | None:
    """A colour's rate (mm of water an hour) and type code, or None if it isn't an echo
    to draw."""
    if r == 255 and g < b < 255:
        dbz = round(RV_RAIN_FROM + (MIX_GREEN[0] - g) / MIX_GREEN[1])
        return (rain_rate(dbz), MIX_T) if dbz >= RV_RAIN_FROM else None
    best, dist = _RV[0], math.inf
    for e in _RV:
        d = (e[0][0] - r) ** 2 + (e[0][1] - g) ** 2 + (e[0][2] - b) ** 2
        if d < dist:
            best, dist = e, d
    if dist > 40 * 40 * 3:
        return None
    _, is_snow, dbz = best
    return (snow_rate(dbz), SNOW_T) if is_snow else (rain_rate(dbz), RAIN_T)


def radar_recolor(r: int, g: int, b: int) -> RGB | None:
    got = decode(r, g, b)
    if got is None:
        return None
    rate, kind = got
    return ramp_color({SNOW_T: SNOW, MIX_T: MIX}.get(kind, RAIN), rate)


@dataclass
class RadarFrame:
    t: int
    path: str
    template: str
    # The whole world's tiles: 512 px (a quarter of the requests for the same pixels), and
    # not smoothed, so every colour is one of the table's.
    world: str = ""


def radar_frames(net: Net) -> list[RadarFrame]:
    ix = net.json(RAINVIEWER_INDEX)
    if not ix or not ix.get("host"):
        return []
    out = []
    for f in (ix.get("radar") or {}).get("past") or []:
        if isinstance(f.get("time"), int) and isinstance(f.get("path"), str):
            base = f"{ix['host']}{f['path']}"
            out.append(
                RadarFrame(
                    f["time"],
                    f["path"],
                    f"{base}/256/{{z}}/{{x}}/{{y}}/2/1_1.png",
                    f"{base}/512/{{z}}/{{x}}/{{y}}/2/0_1.png",
                )
            )
    return sorted(out, key=lambda f: f.t)
