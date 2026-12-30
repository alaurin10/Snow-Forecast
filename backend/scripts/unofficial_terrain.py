"""Where a chute is, by the ground: for make_unofficial.py.

Many chutes were drawn from the ridge to the valley floor, though they are only chutes at the
top: below, they open onto the same smooth slope as their neighbours, and a dozen lines ran
down it side by side. On lidar terrain the difference is plain. In a chute the ground is
steeper than loose snow and scree lie at (about 38°), or has walls either side; on the slope
below it is even, 33 to 36°, and flat across.

Heights are Mapterhorn's (USGS 3DEP lidar here), 1.6 m a pixel, fetched as needed.
"""

from __future__ import annotations

import io
import math
import urllib.error
import urllib.request
from collections.abc import Callable
from functools import cache

import numpy as np
from PIL import Image

Array = np.ndarray
Pt = tuple[float, float]
# Heights (m) at points in metres, east and north.
Height = Callable[[Array, Array], Array]

STEP = 5.0  # metres along a line
WALL = 14.0  # how far either side the walls are looked for
WALLED = 1.3  # metres higher there, on average: a gully
STEEP = 38.0  # degrees: more than the slopes below lie at
SLOPE = 33.0  # a gully less steep than this is a stream bed on the way out
FLAT = 28.0  # the pitch is over
FAN = 45.0  # metres shown past the chute, where it opens out
SHORTEST = 110.0
ASIDE = 8.0  # how far a line is moved into its gully at most


def along(line: list[Pt], step: float = STEP) -> tuple[Array, Array, Array]:
    """Distances and points every `step` metres, the end included."""
    p = np.array(line, float)
    d = np.r_[0.0, np.cumsum(np.hypot(*np.diff(p, axis=0).T))]
    t = np.linspace(0, d[-1], max(2, round(d[-1] / step) + 1))
    return t, np.interp(t, d, p[:, 0]), np.interp(t, d, p[:, 1])


def ground(height: Height, x: Array, y: Array) -> tuple[Array, Array, Array]:
    """The slope in degrees, and the unit vector across it, at each point."""
    r = 6.0
    gx = (height(x + r, y) - height(x - r, y)) / (2 * r)
    gy = (height(x, y + r) - height(x, y - r)) / (2 * r)
    g = np.hypot(gx, gy) + 1e-9
    return np.degrees(np.arctan(g)), -gy / g, gx / g


def walls(height: Height, x: Array, y: Array, ax: Array, ay: Array) -> Array:
    """How much higher the ground is either side, on average, across the slope."""
    w = WALL
    sides = height(x + ax * w, y + ay * w) + height(x - ax * w, y - ay * w)
    return sides / 2 - height(x, y)


def smoothed(values: Array, weights: Array, reach: float) -> Array:
    """A weighted running mean, `reach` metres (one standard deviation) along the line."""
    i = np.arange(len(values))[:, None] * STEP
    k = np.exp(-(((i - i.T) / reach) ** 2) / 2) * weights
    return (k @ values) / (k.sum(axis=1) + 1e-9)


def into_gully(height: Height, line: list[Pt], aside: float = ASIDE) -> list[Pt]:
    """The line moved sideways, by `aside` metres at most, to where the ground has its walls
    either side; unmoved where there's no gully."""
    _, x, y = along(line)
    _, ax, ay = ground(height, x, y)
    offsets = np.arange(-aside, aside + 1, 2.0)
    depth = np.array([walls(height, x + ax * o, y + ay * o, ax, ay) for o in offsets])
    depth -= 0.03 * np.abs(offsets)[:, None]  # no further than it has to
    best = depth.argmax(axis=0)
    deep = depth[best, np.arange(len(x))]
    weight = np.clip(deep - WALLED, 0, 2)
    # Points with no gully hold the line where it is, lightly.
    move = smoothed(np.where(weight > 0, offsets[best], 0.0), weight + 0.3, 25.0)
    # The way across turns with every bump: as smooth as the move itself.
    even = np.ones(len(x))
    dx, dy = (smoothed(v * move, even, 15.0) for v in (ax, ay))
    return [(float(a), float(b)) for a, b in zip(x + dx, y + dy, strict=True)]


def chute_end(height: Height, line: list[Pt]) -> float | None:
    """How far down the line its chute has opened out; None if it isn't one."""
    t, x, y = along(line)
    slope, ax, ay = ground(height, x, y)
    slope = smoothed(slope, np.ones(len(t)), 5.0)
    depth = np.max(
        [walls(height, x + ax * o, y + ay * o, ax, ay) for o in np.arange(-8, 9, 4.0)], axis=0
    )
    depth = smoothed(depth, np.ones(len(t)), 5.0)
    chute = (slope >= STEEP) | ((depth >= WALLED) & (slope >= SLOPE))
    if chute.sum() * STEP < 15:
        return None
    # A second steep step after a long gap is another feature, further down.
    at = np.flatnonzero(chute)
    breaks = np.flatnonzero(np.diff(at) * STEP > 90)
    last = at[breaks[0]] if len(breaks) else at[-1]
    end = t[last] + FAN
    flat = np.flatnonzero((slope < FLAT) & (np.arange(len(t)) > last))
    if len(flat):
        end = min(end, t[flat[0]])
    return float(max(end, SHORTEST))


# ---- Mapterhorn's tiles ---------------------------------------------------------------

ZOOM = 15
COARSEST = 12
SIZE = 512
TILES = "https://tiles.mapterhorn.com/{z}/{x}/{y}.webp"


def _pixel(lon: Array, lat: Array) -> tuple[Array, Array]:
    n = 2**ZOOM * SIZE
    return (lon + 180) / 360 * n, (1 - np.arcsinh(np.tan(np.radians(lat))) / math.pi) / 2 * n


@cache
def _tile(key: tuple[int, int], zoom: int = ZOOM) -> Array:
    """A tile's heights; where there's no lidar (round Rainier, in part), the next zoom out's."""
    url = TILES.format(z=zoom, x=key[0], y=key[1])
    req = urllib.request.Request(url, headers={"User-Agent": "snowwatch"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            a = np.asarray(Image.open(io.BytesIO(r.read())).convert("RGB")).astype(float)
    except urllib.error.HTTPError as e:
        if e.code != 404 or zoom <= COARSEST:
            raise
        half = SIZE // 2
        x, y = (k % 2 * half for k in key)
        part = _tile((key[0] // 2, key[1] // 2), zoom - 1)[y : y + half, x : x + half]
        image = Image.fromarray(part.astype(np.float32))
        return np.asarray(image.resize((SIZE, SIZE), Image.Resampling.BICUBIC)).astype(float)
    return a[..., 0] * 256 + a[..., 1] + a[..., 2] / 256 - 32768


def _blur(a: Array, r: int) -> Array:
    """A running mean of 2r+1 pixels each way."""
    for axis in (0, 1):
        pad = [(r + 1, r) if i == axis else (0, 0) for i in (0, 1)]
        c = np.cumsum(np.pad(a, pad, mode="edge"), axis=axis)
        n = c.shape[axis]
        hi, lo = np.arange(2 * r + 1, n), np.arange(n - 2 * r - 1)
        a = (np.take(c, hi, axis) - np.take(c, lo, axis)) / (2 * r + 1)
    return a


@cache
def _smooth_tile(key: tuple[int, int]) -> Array:
    """A tile smoothed, with its neighbours' edges."""
    x, y = key
    around = {(i, j): _tile((x + i, y + j)) for i in (-1, 0, 1) for j in (-1, 0, 1)}
    e = 4
    rows = []
    for j, down in ((-1, slice(-e, None)), (0, slice(None)), (1, slice(0, e))):
        across = ((-1, slice(-e, None)), (0, slice(None)), (1, slice(0, e)))
        rows.append(np.hstack([around[i, j][down, side] for i, side in across]))
    return _blur(np.vstack(rows), 2)[e:-e, e:-e]


def lidar(to_lonlat: Callable[..., tuple[Array, Array]]) -> Height:
    """Heights by place, smoothed over about 8 m."""

    def height(x: Array, y: Array) -> Array:
        px, py = _pixel(*to_lonlat(np.asarray(x, float), np.asarray(y, float)))
        px, py = px - 0.5, py - 0.5
        i, j = np.floor(px).astype(int), np.floor(py).astype(int)
        u, v = px - i, py - j

        def at(di: int, dj: int) -> Array:
            a, b = i + di, j + dj
            out = np.empty(a.shape)
            for key in {(int(p), int(q)) for p, q in zip(a // SIZE, b // SIZE, strict=True)}:
                here = (a // SIZE == key[0]) & (b // SIZE == key[1])
                out[here] = _smooth_tile(key)[b[here] % SIZE, a[here] % SIZE]
            return out

        top = at(0, 0) * (1 - u) + at(1, 0) * u
        return top * (1 - v) + (at(0, 1) * (1 - u) + at(1, 1) * u) * v

    return height
