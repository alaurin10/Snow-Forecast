"""The pressure layer's lines and labels, which the map draws itself over the coloured
picture (so they stay sharp at any zoom and the labels upright): the isobars, lines of
equal sea-level pressure every 4 hPa, and the highs and lows with their central pressure.

Isobars by marching squares on a coarse copy of the frame (no SciPy or matplotlib here),
the pieces joined into whole lines so a label fits along them. A centre is a point lower
(a low) or higher (a high) than everything within CENTRE_RADIUS cells and clearly below
or above the average further round; one near the edge is only the edge of a slope, so it's
left out. The file is small JSON: coordinates in hundredths of a degree, each line's
after its first as steps from the one before.
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

import numpy as np

from snowwatch.maps.palette import ISOBAR_HPA
from snowwatch.maps.region import WORLD, Region

# Contour every STEP-th pixel of the frame each way: the field is smooth (GFS's 0.5°
# grid, smoothed), so this loses nothing and keeps the file small.
STEP = 2
# A centre is the lowest (highest) point within CENTRE_RADIUS_DEG degrees of longitude
# (~650 km mid-latitude; CENTRE_RADIUS coarse cells without a region), and at least
# CENTRE_DEPTH hPa below (above) the average of twice as far round (a broad high stands
# out from that, not from its own top). Not within CENTRE_EDGE cells of the edge, but
# round the world's seam (180°) on a map of the whole world.
CENTRE_RADIUS = 20
CENTRE_RADIUS_DEG = 8.0
CENTRE_DEPTH = 4.5
CENTRE_EDGE = 3
# Lines are thinned (Douglas-Peucker) to within this many coarse cells; shorter ones than
# MIN_POINTS (after thinning) are dropped: a scrap at the edge or a tiny closed loop.
THIN = 0.12
MIN_POINTS = 4


@dataclass
class Isobars:
    every: float
    # (hPa, points as [[lon, lat], ...] in degrees)
    lines: list[tuple[int, np.ndarray]] = field(default_factory=list)
    # ("H" or "L", hPa, lon, lat)
    centres: list[tuple[str, int, float, float]] = field(default_factory=list)


# Marching squares. A cell's corners: a (top left), b (top right), c (bottom right),
# d (bottom left); its case is 8a + 4b + 2c + d, each 1 where above the level. Its edges:
# T (a-b), R (b-c), B (d-c), L (a-d). The pieces of line in each case, as edge pairs
# (5 and 10, saddles, depend on the cell's middle: below).
_PIECES: dict[int, tuple[tuple[str, str], ...]] = {
    1: (("L", "B"),),
    2: (("B", "R"),),
    3: (("L", "R"),),
    4: (("T", "R"),),
    6: (("T", "B"),),
    7: (("T", "L"),),
    8: (("T", "L"),),
    9: (("T", "B"),),
    11: (("T", "R"),),
    12: (("L", "R"),),
    13: (("R", "B"),),
    14: (("L", "B"),),
}
# Saddles: with the middle above the level, the two corners below are cut off;
# with it below, the two above are.
_SADDLE: dict[tuple[int, bool], tuple[tuple[str, str], ...]] = {
    (5, True): (("T", "L"), ("R", "B")),
    (5, False): (("T", "R"), ("L", "B")),
    (10, True): (("T", "R"), ("L", "B")),
    (10, False): (("T", "L"), ("R", "B")),
}


def _edge_ids(i: np.ndarray, j: np.ndarray, nx: int, edge: str) -> np.ndarray:
    """Each edge's number: horizontal edges (from (i, j) to (i, j+1)) even, vertical
    ones (from (i, j) to (i+1, j)) odd."""
    if edge == "T":
        out: np.ndarray = (i * nx + j) * 2
    elif edge == "B":
        out = ((i + 1) * nx + j) * 2
    elif edge == "L":
        out = (i * nx + j) * 2 + 1
    else:  # R
        out = (i * nx + j + 1) * 2 + 1
    return out


def segments(z: np.ndarray, level: float) -> np.ndarray:
    """The pieces of the line `level` through the grid, as pairs of edge numbers
    (n, 2). Cells with a missing corner have none."""
    a, b = z[:-1, :-1], z[:-1, 1:]
    c, d = z[1:, 1:], z[1:, :-1]
    ok = np.isfinite(a) & np.isfinite(b) & np.isfinite(c) & np.isfinite(d)
    case = (a > level) * 8 + (b > level) * 4 + (c > level) * 2 + (d > level) * 1
    case = np.where(ok, case, 0)
    nx = z.shape[1]
    out: list[np.ndarray] = []

    def add(mask: np.ndarray, pieces: tuple[tuple[str, str], ...]) -> None:
        i, j = np.nonzero(mask)
        if not i.size:
            return
        for e1, e2 in pieces:
            out.append(np.stack([_edge_ids(i, j, nx, e1), _edge_ids(i, j, nx, e2)], axis=1))

    for k, pieces in _PIECES.items():
        add(case == k, pieces)
    middle_up = (a + b + c + d) / 4 > level
    for (k, up), pieces in _SADDLE.items():
        add((case == k) & (middle_up == up), pieces)
    if not out:
        return np.zeros((0, 2), np.int64)
    return np.concatenate(out)


def _position(z: np.ndarray, level: float, edge: int) -> tuple[float, float]:
    """Where the level crosses an edge, as (column, row) in the grid."""
    nx = z.shape[1]
    cell, vertical = divmod(edge, 2)
    i, j = divmod(cell, nx)
    p = float(z[i, j])
    q = float(z[i + 1, j] if vertical else z[i, j + 1])
    t = 0.5 if q == p else min(1.0, max(0.0, (level - p) / (q - p)))
    return (j, i + t) if vertical else (j + t, i)


def join(pairs: np.ndarray) -> list[list[int]]:
    """Pieces into whole lines (lists of edge numbers): open lines from end to end
    first, then closed loops (which end where they start). Each edge has at most two
    pieces through it: the cells either side."""
    nbr: dict[int, list[int]] = {}
    for p, q in pairs.tolist():
        nbr.setdefault(p, []).append(q)
        nbr.setdefault(q, []).append(p)
    seen: set[int] = set()

    def walk(start: int) -> list[int]:
        line = [start]
        seen.add(start)
        cur = start
        while True:
            nxt = next((n for n in nbr[cur] if n not in seen), None)
            if nxt is None:
                if len(line) > 2 and start in nbr[cur]:
                    line.append(start)  # round to the start: a closed loop
                return line
            seen.add(nxt)
            line.append(nxt)
            cur = nxt

    lines = [walk(e) for e, ns in nbr.items() if len(ns) == 1 and e not in seen]
    lines += [walk(e) for e in nbr if e not in seen]
    return lines


def thin(points: np.ndarray, tolerance: float = THIN) -> np.ndarray:
    """The line with points dropped where it runs within `tolerance` of straight
    (Douglas-Peucker), its ends kept."""
    n = len(points)
    if n < 3:
        return points
    keep = np.zeros(n, bool)
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        s, e = stack.pop()
        if e - s < 2:
            continue
        seg = points[e] - points[s]
        rel = points[s + 1 : e] - points[s]
        length = math.hypot(*seg)
        if length == 0:
            dist = np.hypot(rel[:, 0], rel[:, 1])
        else:
            dist = np.abs(seg[0] * rel[:, 1] - seg[1] * rel[:, 0]) / length
        k = int(np.argmax(dist))
        if dist[k] > tolerance:
            m = s + 1 + k
            keep[m] = True
            stack += [(s, m), (m, e)]
    out: np.ndarray = points[keep]
    return out


def _sliding(z: np.ndarray, r: int, fn: str) -> np.ndarray:
    """The max (or min) over the square of side 2r+1 round each cell (one axis at a time;
    cells beyond the edge don't count)."""
    fill = -np.inf if fn == "max" else np.inf
    op = np.max if fn == "max" else np.min
    out = z
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r, r)
        padded = np.pad(out, pad, constant_values=fill)
        win = np.lib.stride_tricks.sliding_window_view(padded, 2 * r + 1, axis=axis)
        out = op(win, axis=-1)
    return out


def _mean(z: np.ndarray, r: int) -> np.ndarray:
    """The average over the square of side 2r+1 round each cell (the edge cells held)."""
    out = z.astype(np.float64)
    for axis in (0, 1):
        pad = [(0, 0), (0, 0)]
        pad[axis] = (r + 1, r)
        c = np.cumsum(np.pad(out, pad, mode="edge"), axis=axis)
        n = 2 * r + 1
        hi = np.take(c, np.arange(n, c.shape[axis]), axis=axis)
        lo = np.take(c, np.arange(0, c.shape[axis] - n), axis=axis)
        out = (hi - lo) / n
    return out


def centres(
    z: np.ndarray,
    radius: int = CENTRE_RADIUS,
    depth: float = CENTRE_DEPTH,
    edge: int = CENTRE_EDGE,
    wrap: bool = False,
) -> list[tuple[str, float, int, int]]:
    """The highs and lows: ("H" or "L", hPa, row, column), the deepest first. With `wrap`
    the columns go round the globe, so one near the east edge sees the west's."""
    if z.shape[0] <= 2 * edge or z.shape[1] <= 2 * edge or not np.isfinite(z).any():
        return []
    if wrap and z.shape[1] > 4 * radius:
        pad = 2 * radius
        n = z.shape[1]
        got = centres(np.concatenate([z[:, -pad:], z, z[:, :pad]], axis=1), radius, depth, edge)
        return [(k, v, i, j - pad) for k, v, i, j in got if pad <= j < pad + n]
    filled = np.where(np.isfinite(z), z, np.nanmean(z))
    hi = _sliding(np.where(np.isfinite(z), z, -np.inf), radius, "max")
    lo = _sliding(np.where(np.isfinite(z), z, np.inf), radius, "min")
    around = _mean(filled, 2 * radius)
    inner = np.zeros(z.shape, bool)
    inner[edge:-edge, edge:-edge] = True
    inner &= np.isfinite(z)
    found: list[tuple[float, str, float, int, int]] = []
    for kind, mask, how in (
        ("H", inner & (z >= hi) & (z - around >= depth), 1.0),
        ("L", inner & (z <= lo) & (around - z >= depth), -1.0),
    ):
        for i, j in zip(*np.nonzero(mask), strict=True):
            found.append((-how * float(z[i, j] - around[i, j]), kind, float(z[i, j]), i, j))
    # A flat top can hold two equal cells: the first only.
    out: list[tuple[str, float, int, int]] = []
    for _, kind, v, i, j in sorted(found):
        if all(k != kind or max(abs(i - a), abs(j - b)) > radius for k, _, a, b in out):
            out.append((kind, v, int(i), int(j)))
    return out


def draw(hpa: np.ndarray, region: Region, every: float = ISOBAR_HPA) -> Isobars:
    """The isobars and the highs and lows of a frame (sea-level pressure in hPa on the
    region's grid)."""
    k = STEP // 2
    z = np.asarray(hpa, dtype=np.float64)[k::STEP, k::STEP]
    out = Isobars(every=every)
    if not np.isfinite(z).any():
        return out
    span = (region.x1 - region.x0) * 180 / WORLD  # degrees of longitude across
    wrap = abs(span - 360) < 1e-6
    radius = max(4, round(CENTRE_RADIUS_DEG * z.shape[1] / span))
    found = centres(z, radius, wrap=wrap)
    if wrap:
        # The world round: the west edge's column again past the east one, so the lines
        # meet themselves at 180° (the map draws past it seamlessly).
        z = np.concatenate([z, z[:, :1]], axis=1)

    def lonlat(cols: np.ndarray, rows: np.ndarray) -> np.ndarray:
        """Coarse-grid positions to degrees (pixel centres: Web Mercator rows)."""
        px = k + cols * STEP + 0.5
        py = k + rows * STEP + 0.5
        x = region.x0 + px / region.width * (region.x1 - region.x0)
        y = region.y1 - py / region.height * (region.y1 - region.y0)
        lon = x * 180 / WORLD
        lat = np.degrees(2 * np.arctan(np.exp(y * math.pi / WORLD)) - math.pi / 2)
        return np.stack([lon, lat], axis=1)

    lo = math.ceil(float(np.nanmin(z)) / every) * every
    hi = math.floor(float(np.nanmax(z)) / every) * every
    level = lo
    while level <= hi:
        for line in join(segments(z, level)):
            pts = np.array([_position(z, level, e) for e in line], dtype=np.float64)
            pts = thin(pts)
            if len(pts) < MIN_POINTS:
                continue
            out.lines.append((round(level), lonlat(pts[:, 0], pts[:, 1])))
        level += every
    for kind, v, i, j in found:
        ll = lonlat(np.array([float(j)]), np.array([float(i)]))[0]
        out.centres.append((kind, round(v), float(ll[0]), float(ll[1])))
    return out


def encode(iso: Isobars) -> bytes:
    """As the map reads it: {"every", "lines": [[hPa, lon, lat, dlon, dlat, ...]],
    "centres": [["H" or "L", hPa, lon, lat]]}, degrees in hundredths, each line's
    points after the first as steps from the one before (repeats dropped)."""
    lines = []
    for hpa, pts in iso.lines:
        q = np.rint(pts * 100).astype(np.int64)
        keep = np.ones(len(q), bool)
        keep[1:] = np.any(q[1:] != q[:-1], axis=1)
        q = q[keep]
        if len(q) < 2:
            continue
        d = np.vstack([q[:1], np.diff(q, axis=0)])
        lines.append([hpa, *d.ravel().tolist()])
    centres_ = [[k, v, round(lon * 100), round(lat * 100)] for k, v, lon, lat in iso.centres]
    doc = {"every": iso.every, "lines": lines, "centres": centres_}
    return json.dumps(doc, separators=(",", ":")).encode()
