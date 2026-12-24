"""The map's Ocean temperature layer: the sea's temperature, and how far it is from usual.

Two daily analyses (sources/geopolar.py), each drawn twice, as the wind aloft: fine over the
region (half its pixels, ~3 km), and coarse round the world (0.2°), which the map shows
beyond the region. The temperature is `sst` and `widesst`; against the usual, `sstanom` and
`widesstanom`. Their newest days differ, and either may be missing without the other.

Each is a file of numbers for the map (totaldata.encode_sea): the temperature, carried on
over the coast a little way (`fill`), and how near the sea each pixel is (`shore`), from the
land's outline (config/land.geojson). The map cuts one against the other: along that
outline zoomed out, and zoomed in where the ground stands at sea level, so the water ends at
the real shore. Far from any water with a value (the heads of long inlets, lakes) nothing is
drawn.

The Temperature layer is the land's alone, cut at the same shore: `coast` and `widecoast`
(`draw_coast`) are such files with only the outline in them, so it needs no satellite.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import TYPE_CHECKING

import numpy as np

from snowwatch.maps import land, totaldata
from snowwatch.maps.region import Region, box_region
from snowwatch.maps.sources import geopolar, gfs

if TYPE_CHECKING:
    from snowwatch.maps.render import LayerFrame, Renderer


@dataclass(frozen=True)
class View:
    """One of the layer's two views: its grid, its layers in the index, its files'
    prefixes, and how its numbers are coded."""

    data: geopolar.Dataset
    fine: str
    wide: str
    prefixes: tuple[str, str]
    codes: Callable[[np.ndarray], np.ndarray]


VIEWS = (
    View(geopolar.SST, "sst", "widesst", ("ss", "sw"), totaldata.temp_codes),
    View(geopolar.ANOMALY, "sstanom", "widesstanom", ("sa", "sx"), totaldata.anomaly_codes),
)
DRAWING = 1  # in each frame's key: change it to draw them again
WIDE_BOX = (-80.0, -180.0, 85.0, 180.0)
WIDE_WIDTH = 1800  # 0.2° a pixel
WIDE_EVERY = 4  # of the analysis's 0.05° cells
MARGIN_DEG = 0.5  # asked for round the region, so its edges have neighbours
MAX_AGE_S = 10 * 86400  # an analysis older than this says little about today's sea
# How far past its own cells a temperature is carried, in the analysis's cells: past the
# farthest `shore` reaches, and over the differences between the two outlines.
FILL_FINE, FILL_WIDE = 6, 2


def fill(c: np.ndarray, passes: int, around: bool = False) -> np.ndarray:
    """NaN cells beside the sea take their neighbours' mean, a cell further each pass.
    `around`: the columns go round the world."""
    out = c.astype(np.float32)
    for _ in range(passes):
        hole = ~np.isfinite(out)
        if not hole.any():
            break
        pad = np.pad(out, 1, constant_values=np.nan)
        if around:
            pad[1:-1, 0], pad[1:-1, -1] = out[:, -1], out[:, 0]
        near = np.stack(
            [
                pad[1 + dy : pad.shape[0] - 1 + dy, 1 + dx : pad.shape[1] - 1 + dx]
                for dy in (-1, 0, 1)
                for dx in (-1, 0, 1)
                if dy or dx
            ]
        )
        have = np.isfinite(near)
        n = have.sum(axis=0)
        total = np.where(have, near, 0).sum(axis=0)
        take = hole & (n > 0)
        out[take] = total[take] / n[take]
    return out


def shore(sea: np.ndarray, reach: int = totaldata.SHORE_REACH) -> np.ndarray:
    """How far each pixel's middle lies inland of the coast, in pixels (negative at sea,
    held to -0.5 … `reach`), from each pixel's share of sea (0 … 1)."""
    d = np.where(sea > 0, 0.5 - sea, np.inf).astype(np.float32)
    for _ in range(reach + 1):
        pad = np.pad(d, 1, constant_values=np.inf)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                if dy or dx:
                    by = pad[1 + dy : pad.shape[0] - 1 + dy, 1 + dx : pad.shape[1] - 1 + dx]
                    # Only inland pixels are measured from their neighbours.
                    d = np.where(sea > 0, d, np.minimum(d, by + float(np.hypot(dy, dx))))
    out: np.ndarray = np.clip(d, -0.5, reach)
    return out


def planes(
    c: np.ndarray,
    lats: np.ndarray,
    lons: np.ndarray,
    box: Region,
    cover: np.ndarray | None,
    passes: int,
    around: bool,
) -> tuple[np.ndarray, np.ndarray]:
    """The analysis on `box`: its temperature (°C, NaN far from the sea) and each pixel's
    share of sea, by the land's outline (`cover`), or its own cells without one."""
    temp = gfs.regrid(fill(c, passes, around), lats, lons, box)
    if cover is None:
        sea = gfs.regrid(np.isfinite(c).astype(np.float32), lats, lons, box)
    else:
        sea = 1 - cover
    return temp, np.where(np.isfinite(temp), sea, 0).astype(np.float32)


def _boxes(region: Region) -> tuple[Region, Region]:
    """The region at half its pixels, and the world."""
    fine = Region(
        region.x0,
        region.y0,
        region.x1,
        region.y1,
        max(2, region.width // 2),
        max(2, region.height // 2),
    )
    return fine, box_region(*WIDE_BOX, WIDE_WIDTH)


def draw_coast(
    r: Renderer, region: Region, old: dict[str, list[LayerFrame]]
) -> dict[str, list[LayerFrame]]:
    """Where the sea is on both boxes, by the land's outline: drawn once, then kept.
    Without the outline, none."""
    from snowwatch.maps.render import LayerFrame

    out: dict[str, list[LayerFrame]] = {}
    if r.land is None or not r.land.exists():
        return out
    outline = hashlib.sha1(r.land.read_bytes()).hexdigest()[:12]
    for name, prefix, box in zip(("coast", "widecoast"), ("co", "cw"), _boxes(region), strict=True):
        key = f"{name}@{DRAWING}|{outline}|{box.key}"
        kept = [f for f in old.get(name, []) if f.key == key and (r.dir / f.file).exists()]
        if kept:
            out[name] = kept
            continue
        cover = land.cover(r.land, box)
        if cover is None:
            continue
        data = totaldata.encode_sea(np.zeros_like(cover), shore(1 - cover))
        file = f"{prefix}{DRAWING}-{hashlib.sha1(data).hexdigest()[:12]}.{totaldata.EXT}"
        r._store(file, data)
        frame = LayerFrame(int(r.now()), file, key, "observed", data=file)
        frame.bounds, frame.size = box.bounds, [box.width, box.height]
        out[name] = [frame]
    return out


def draw(
    r: Renderer, region: Region, old: dict[str, list[LayerFrame]]
) -> dict[str, list[LayerFrame]]:
    """Each view's newest analysis on both boxes; one that didn't come is left out, so the
    map keeps what it has until that is too old (then an empty list)."""
    # Side by side: the server can take minutes over each.
    with ThreadPoolExecutor(len(VIEWS)) as pool:
        drawn = list(pool.map(lambda view: _draw_view(r, region, old, view), VIEWS))
    return {name: frames for views in drawn for name, frames in views.items()}


def _draw_view(
    r: Renderer, region: Region, old: dict[str, list[LayerFrame]], view: View
) -> dict[str, list[LayerFrame]]:
    from snowwatch.maps.render import LayerFrame

    now = int(r.now())
    t = geopolar.latest(r.net, view.data)
    fine, world = _boxes(region)
    (south, west), (north, east) = region.bounds
    m = MARGIN_DEG
    jobs: list[tuple[str, Region, tuple[float, float, float, float], int, int]] = [
        (view.fine, fine, (south - m, west - m, north + m, east + m), 1, FILL_FINE),
        (view.wide, world, (-90, -180, 90, 180), WIDE_EVERY, FILL_WIDE),
    ]

    def one(
        name: str, box: Region, ask: tuple[float, float, float, float], every: int, passes: int
    ) -> LayerFrame | None:
        assert t is not None
        key = f"{name}@{DRAWING}|{t}|{box.key}"
        for f in old.get(name, []):
            if f.key == key and (r.dir / f.file).exists():
                return f
        got = geopolar.fetch(r.net, t, ask, every, view.data)
        if got is None or not np.isfinite(got[0]).any():
            return None
        temp, sea = planes(*got, box, land.cover(r.land, box), passes, name == view.wide)
        data = totaldata.encode_sea(temp, shore(sea), view.codes)
        prefix = view.prefixes[name == view.wide]
        file = f"{prefix}{t}-{hashlib.sha1(data).hexdigest()[:12]}.{totaldata.EXT}"
        r._store(file, data)
        r._write_probe(file, np.stack([temp, sea]).astype(np.float16))
        frame = LayerFrame(t, file, key, "observed", src={"north": view.data.source}, data=file)
        frame.runs = {view.data.source: t}
        frame.bounds, frame.size = box.bounds, [box.width, box.height]
        return frame

    out: dict[str, list[LayerFrame]] = {}
    for name, box, ask, every, passes in jobs:
        fresh = t is not None and now - t <= MAX_AGE_S
        f = one(name, box, ask, every, passes) if fresh else None
        if f is not None:
            out[name] = [f]
        elif any(now - x.t > MAX_AGE_S for x in old.get(name, [])):
            out[name] = []
    return out
