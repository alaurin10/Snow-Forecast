"""Make config/coastline.geojson and config/land.geojson: the world's coasts, which the
map draws over the pressure layer's colours (frontend map/layers/isobars.ts), and its
land, where the pressure's pictures let the map show through more (maps/land.py), so
land and sea can be told apart under them.

From Natural Earth's coastline and land at 1:50m (public domain), simplified
(Douglas-Peucker, ~0.03°, about 3 km: the pressure layer fades out before that shows)
and rounded to 2 decimals (~1 km): the coasts as one MultiLineString, the land as one
MultiPolygon of outer rings. Run once, when Natural Earth changes:

    base=https://raw.githubusercontent.com/nvkelso/natural-earth-vector/v5.1.2/geojson
    curl -sSLo ne50c.geojson $base/ne_50m_coastline.geojson
    curl -sSLo ne50land.geojson $base/ne_50m_land.geojson
    uv run python scripts/make_coastline.py coast ne50c.geojson ../config/coastline.geojson
    uv run python scripts/make_coastline.py land ne50land.geojson ../config/land.geojson
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from make_borders import _dp

TOLERANCE = 0.03  # degrees
DIGITS = 2


def _line(points: list[list[float]]) -> list[list[float]] | None:
    """A coast simplified and rounded; None if it collapses to a dot."""
    if len(points) > 3 and points[0] == points[-1]:  # an island: simplify as two halves
        half = len(points) // 2
        pts = _dp(points[: half + 1], TOLERANCE)[:-1] + _dp(points[half:], TOLERANCE)
    else:
        pts = _dp(points, TOLERANCE)
    out: list[list[float]] = []
    for x, y in ((round(p[0], DIGITS), round(p[1], DIGITS)) for p in pts):
        if not out or out[-1] != [x, y]:
            out.append([x, y])
    return out if len(out) >= 3 else None


def land(src: Path, dst: Path) -> None:
    rings: list[list[list[list[float]]]] = []
    for f in json.loads(src.read_text())["features"]:
        g = f["geometry"]
        polys = g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]
        for poly in polys:
            ring = _line(poly[0])
            if ring and len(ring) >= 3:
                if ring[0] != ring[-1]:
                    ring.append(ring[0])
                rings.append([ring])
    doc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"source": "Natural Earth 1:50m land (public domain)"},
                "geometry": {"type": "MultiPolygon", "coordinates": rings},
            }
        ],
    }
    dst.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    print(f"{len(rings)} land polygons, {dst.stat().st_size // 1024} KB")


def coast(src: Path, dst: Path) -> None:
    lines: list[list[list[float]]] = []
    for f in json.loads(src.read_text())["features"]:
        g = f["geometry"]
        parts = g["coordinates"] if g["type"] == "MultiLineString" else [g["coordinates"]]
        lines += [got for got in (_line(p) for p in parts) if got]
    doc = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"source": "Natural Earth 1:50m coastline (public domain)"},
                "geometry": {"type": "MultiLineString", "coordinates": lines},
            }
        ],
    }
    dst.write_text(json.dumps(doc, separators=(",", ":")) + "\n")
    print(f"{len(lines)} coasts, {dst.stat().st_size // 1024} KB")


if __name__ == "__main__":
    {"coast": coast, "land": land}[sys.argv[1]](Path(sys.argv[2]), Path(sys.argv[3]))
