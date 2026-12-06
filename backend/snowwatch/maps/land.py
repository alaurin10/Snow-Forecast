"""Where the land is on a map region: the pressure layer's pictures let the map show
through more over land than over the sea, so the two can be told apart under the
colours (render.py `_save_pressure`).

From Natural Earth's land polygons at 1:50m (public domain), simplified to ~3 km
(`backend/scripts/make_coastline.py` writes `config/land.geojson`). Each region's share
of land in each pixel is drawn once (at 3× and averaged, so the coasts are soft) and kept
in memory.
"""

from __future__ import annotations

import json
import logging
import math
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

from snowwatch.maps.region import WORLD, Region

log = logging.getLogger("snowwatch.maps")

SCALE = 3  # drawn this many times finer, then averaged
MAX_LAT = 85.0  # Web Mercator's edge


def _rings(path: Path) -> list[list[tuple[float, float]]]:
    """Every polygon's outer ring (lon, lat) in the file; holes (lakes) are left as land."""
    doc = json.loads(path.read_text())
    out: list[list[tuple[float, float]]] = []
    for f in doc.get("features", []):
        g = f.get("geometry") or {}
        polys = g.get("coordinates", [])
        if g.get("type") == "Polygon":
            polys = [polys]
        elif g.get("type") != "MultiPolygon":
            continue
        for poly in polys:
            if poly and len(poly[0]) >= 3:
                out.append([(float(x), float(y)) for x, y, *_ in poly[0]])
    return out


@lru_cache(maxsize=2)
def _cover(path: str, mtime: float, region: Region) -> np.ndarray:
    rings = _rings(Path(path))
    w, h = region.width * SCALE, region.height * SCALE
    img = Image.new("L", (w, h), 0)
    draw = ImageDraw.Draw(img)
    sx = w / (region.x1 - region.x0)
    sy = h / (region.y1 - region.y0)
    for ring in rings:
        pts = []
        for lon, lat in ring:
            x = lon * WORLD / 180
            lat = max(min(lat, MAX_LAT), -MAX_LAT)
            y = math.log(math.tan(math.pi / 4 + math.radians(lat) / 2)) * WORLD / math.pi
            pts.append(((x - region.x0) * sx, (region.y1 - y) * sy))
        draw.polygon(pts, fill=255)
    a = np.asarray(img, dtype=np.float32) / 255
    out: np.ndarray = a.reshape(region.height, SCALE, region.width, SCALE).mean((1, 3))
    return out


def cover(path: Path | None, region: Region) -> np.ndarray | None:
    """Each pixel's share of land (0 sea … 1 land) on the region; None without the file."""
    if path is None:
        return None
    try:
        mtime = path.stat().st_mtime
        return _cover(str(path), mtime, region)
    except (OSError, ValueError, KeyError) as e:
        log.warning("land %s unreadable: %s", path, e)
        return None
