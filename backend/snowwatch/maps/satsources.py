"""Where the map's recent satellite passes come from (docs/MAP-PLAN.md, B6).

Two sources, both surface reflectance from Microsoft Planetary Computer, read and drawn
the same way by `sat` and `satrender`; this module holds what differs between them:

- **Sentinel-2** L2A (`sentinel-2-l2a`): 10 m, a pass every 2-5 days here (three
  satellites). On Planetary Computer within a day.
- **Landsat 8 and 9** Collection 2 Level-2 (`landsat-c2-l2`): 30 m, a pass every few days
  more (each satellite every 16 days, adjacent paths overlapping at these latitudes).
  Only Tier 1 (geolocated well enough to stitch beside Sentinel-2). Level-2 reaches
  Planetary Computer about 10 days after the pass (the newest at Whistler on 29 Nov 2026
  was 18 Nov), so Landsat seldom gives the newest view; it fills cloud gaps and adds
  clear days within the windows.

Landsat bands are scaled differently (reflectance = value x 0.0000275 - 0.2), and its
clouds come from the QA_PIXEL bits rather than a scene classification. `sat` turns its
grid values into Sentinel-2's (reflectance x 10,000 + 1,000), so judging, haze and
stitching don't care which satellite a pass came from; the pictures' rescales here are
the same reflectances in each source's own values, so they look alike.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import quote

# Natural colour: reflectance 0 to 1.1 with gamma 2.5, about as a camera would show it.
# Dark forest in low winter sun (reflectance 0.02-0.05) comes out 20-29% grey,
# snow-laden forest (0.35-0.6) 63-78%, open sunlit snow (0.9) 92%, so the trees stand
# out from the open snow round them. The S-curve before it (gamma 2.4, then sigmoidal
# 4 at 0.3) lifted bare forest a little more (22-34%) but drew snowy forest at 78-90%,
# all but white (Whistler, 28 Nov 2026).
NATURAL_CURVE = "Gamma+RGB+2.5"
# Snow vs cloud (shortwave infrared, near infrared, red), reflectance 0 to 0.8.
SNOW_CURVE = "Gamma+RGB+1.3"
NATURAL_TOP = 1.1
SNOW_TOP = 0.8
# Cloud SCL and QA_PIXEL miss is bright in blue and in shortwave infrared (see
# sat.BRIGHT_BLUE): these reflectances.
BRIGHT_BLUE_R = 0.30
BRIGHT_SWIR_R = 0.25

MODES = ("natural", "snow")


def s2_value(refl: float) -> int:
    """Sentinel-2 L2A's value for a reflectance."""
    return round(refl * 10_000 + 1_000)


def landsat_value(refl: float) -> int:
    """Landsat Collection 2 Level-2's value for a reflectance."""
    return round((refl + 0.2) / 0.0000275)


@dataclass(frozen=True)
class Source:
    name: str
    collection: str
    item_id: re.Pattern[str]
    # The datatake an item belongs to, and its tile within it (MGRS tile, path/row).
    pass_of: Callable[[str], str]
    tile_of: Callable[[str], str]
    platform_of: Callable[[str, dict[str, Any]], str]
    # The grid's bands, in this order: what says cloud or snow, blue, green, SWIR.
    grid_assets: tuple[str, str, str, str]
    pictures: dict[str, str]  # mode -> the tiler's query for its picture
    clear_mask: str  # the tiler's query for the cloud mask (0 cloud, 255 seen)
    metres: int  # its pictures' ground resolution
    stac_query: dict[str, Any] = field(default_factory=dict)


def _s2_platform(item_id: str, props: dict[str, Any]) -> str:
    return str(props.get("platform") or f"Sentinel-2{item_id[2]}")


SENTINEL2 = Source(
    name="sentinel-2",
    collection="sentinel-2-l2a",
    item_id=re.compile(r"S2[A-D]_MSIL2A_\d{8}T\d{6}_R\d{3}_T\d{2}[A-Z]{3}_\d{8}T\d{6}"),
    pass_of=lambda i: "_".join(i.split("_")[:4]),
    tile_of=lambda i: i.split("_")[4],
    platform_of=_s2_platform,
    grid_assets=("SCL", "B02", "B03", "B11"),
    pictures={
        # L2A values are 0 off the swath, which the band files don't mark themselves:
        # `nodata=0` makes it transparent rather than black.
        "natural": (
            f"assets=B04&assets=B03&assets=B02&rescale={s2_value(0)},{s2_value(NATURAL_TOP)}"
            f"&color_formula={NATURAL_CURVE}&nodata=0"
        ),
        "snow": (
            f"assets=B11&assets=B8A&assets=B04&rescale={s2_value(0)},{s2_value(SNOW_TOP)}"
            f"&color_formula={SNOW_CURVE}&nodata=0"
        ),
    },
    # Cloud and cloud shadow (SCL 3, 8, 9, 10), and the bright cloud SCL misses, as 0.
    clear_mask="expression="
    + quote(
        "where((SCL_b1==3)|(SCL_b1==8)|(SCL_b1==9)|(SCL_b1==10)"
        f"|((B02_b1>{s2_value(BRIGHT_BLUE_R)})&(B11_b1>{s2_value(BRIGHT_SWIR_R)})),0,255)"
    )
    + "&rescale=0,255",
    metres=10,
)

# QA_PIXEL bits: fill; dilated cloud, cirrus, cloud, cloud shadow; snow.
QA_FILL = 1 << 0
QA_CLOUDY = (1 << 1) | (1 << 2) | (1 << 3) | (1 << 4)
QA_SNOW = 1 << 5

LANDSAT_PLATFORMS = ("landsat-8", "landsat-9")


def _landsat_pass(item_id: str) -> str:
    # LC09_L2SP_048025_20261118_02_T1: one pass is one satellite, path and day.
    sat, level, pathrow, day = item_id.split("_")[:4]
    return f"{sat}_{level}_{pathrow[:3]}_{day}"


def _landsat_platform(item_id: str, props: dict[str, Any]) -> str:
    return f"Landsat {int(item_id[2:4])}"


LANDSAT = Source(
    name="landsat",
    collection="landsat-c2-l2",
    item_id=re.compile(r"LC0[89]_L2SP_\d{6}_\d{8}_02_T1"),
    pass_of=_landsat_pass,
    tile_of=lambda i: i.split("_")[2],
    platform_of=_landsat_platform,
    grid_assets=("qa_pixel", "blue", "green", "swir16"),
    pictures={
        # 30 m pixels drawn at 10 m: warped bilinear (`reproject`; `resampling` only picks
        # overviews), not in blocks. Its bands' fill is 0 too.
        "natural": (
            "assets=red&assets=green&assets=blue"
            f"&rescale={landsat_value(0)},{landsat_value(NATURAL_TOP)}"
            f"&color_formula={NATURAL_CURVE}&nodata=0&reproject=bilinear"
        ),
        "snow": (
            "assets=swir16&assets=nir08&assets=red"
            f"&rescale={landsat_value(0)},{landsat_value(SNOW_TOP)}"
            f"&color_formula={SNOW_CURVE}&nodata=0&reproject=bilinear"
        ),
    },
    clear_mask="expression="
    + quote(
        f"where(((qa_pixel_b1&{QA_CLOUDY})>0)"
        f"|((blue_b1>{landsat_value(BRIGHT_BLUE_R)})&(swir16_b1>{landsat_value(BRIGHT_SWIR_R)})),"
        "0,255)"
    )
    + "&rescale=0,255",
    metres=30,
    stac_query={
        "platform": {"in": list(LANDSAT_PLATFORMS)},
        "landsat:collection_category": {"eq": "T1"},
    },
)

SOURCES = (SENTINEL2, LANDSAT)


def source_of(item_or_pass_id: str) -> Source:
    """The source of an item or pass, by its name (Landsat's start "LC0")."""
    return LANDSAT if item_or_pass_id.startswith("LC0") else SENTINEL2
