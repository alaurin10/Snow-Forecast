"""NBM's cloud heights at a few points, read back from the map's forecast cloud frames.

The map's clouds job (maps/layers.py) keeps each forecast cloud frame's numbers beside its
picture (cloudheights.py): where NBM reaches, the low cloud's cover, base and top (to 36 h;
the base alone to 84 h) and the cover of the cloud above it, in metres above sea level.
NBM is calibrated against what stations observe, so its cloud base is the best height
there is for the US. The visibility at each band (analysis/visibility.py) reads it here at
each location's middle, a frame every 3 h.

Each frame is decompressed once for all the points asked; a frame without heights is
skipped after its 16-byte header. Nothing here fails a run: a missing or unreadable index
or frame is "no NBM", never an invented value.
"""

from __future__ import annotations

import gzip
import json
import logging
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from snowwatch.maps import cloudheights as ch
from snowwatch.maps.region import Region, merc_x, merc_y

log = logging.getLogger("snowwatch.maps.cloudpoint")

AHEAD_H = 90  # NBM's heights reach 84 h
KNOWN_MIN = 0.5  # the share of a plane pixel the heights apply to


@dataclass(frozen=True)
class CloudAt:
    """NBM's cloud over a point at one time."""

    low: float  # the low cloud's cover (%); 0: none the terrain can reach
    base: float | None  # its base, metres above sea level (None without low cloud)
    top: float | None  # its top (None: unknown past 36 h, or no low cloud)
    above: float  # cover (%) of the cloud above it


def region_of(key: str) -> Region | None:
    """The box an index was drawn over, from its key ("x0,y0,x1,y1,WxH")."""
    try:
        coords, size = key.rsplit(",", 1)
        x0, y0, x1, y1 = (float(v) for v in coords.split(","))
        w, h = (int(v) for v in size.split("x"))
    except (ValueError, AttributeError):
        return None
    return Region(x0, y0, x1, y1, w, h)


def _pixel(region: Region, lat: float, lon: float, ds: int) -> tuple[int, int] | None:
    col = (merc_x(lon) - region.x0) / (region.x1 - region.x0) * region.width
    row = (region.y1 - merc_y(lat)) / (region.y1 - region.y0) * region.height
    r, c = int(row) // ds, int(col) // ds
    if not (0 <= r < region.height // ds and 0 <= c < region.width // ds):
        return None
    return r, c


def _plane_values(raw: bytes, w: int, h: int, at: list[tuple[int, int]]) -> list[np.ndarray]:
    """Each plane's codes at the pixels (rows are stored as differences from the row
    above, so a pixel's code is its column's running sum down to it)."""
    out = []
    n = (len(raw) - ch.HEADER.size) // (w * h)
    rows = np.array([r for r, _ in at])
    cols = np.array([c for _, c in at])
    for k in range(n):
        plane = np.frombuffer(raw, np.uint8, w * h, ch.HEADER.size + k * w * h).reshape(h, w)
        sums = np.cumsum(plane[: rows.max() + 1, cols].astype(np.int32), axis=0)
        out.append((sums[rows, np.arange(len(cols))] & 255).astype(np.float32))
    return out


def _frame(path: Path) -> bytes | None:
    """A frame's decompressed numbers, or None without heights (or unreadable)."""
    try:
        with gzip.open(path, "rb") as fh:
            head = fh.read(ch.HEADER.size)
            if len(head) < ch.HEADER.size:
                return None
            magic, _, _, flags, _, _ = ch.HEADER.unpack(head)
            if magic != ch.MAGIC or not flags & ch.HAS_HEIGHTS:
                return None
            return head + fh.read()
    except (OSError, EOFError, ValueError):
        return None


def read_points(
    folder: Path,
    points: Mapping[str, tuple[float, float]],
    *,
    now: int,
    ahead_h: int = AHEAD_H,
) -> dict[str, dict[int, CloudAt]]:
    """NBM's cloud at each named point (lat, lon), by frame time (Unix seconds), from an
    hour before `now` to `ahead_h` after. A point outside NBM's heights gets no times."""
    out: dict[str, dict[int, CloudAt]] = {name: {} for name in points}
    try:
        index = json.loads((folder / "index.json").read_text())
    except (OSError, ValueError):
        return out
    region = region_of(str(index.get("region", "")))
    layer = (index.get("layers") or {}).get("clouds") or {}
    frames = layer.get("frames", []) if isinstance(layer, dict) else []
    if region is None or not points:
        return out
    for f in frames:
        try:
            t, data, kind = int(f["t"]), str(f.get("data") or ""), f.get("kind", "forecast")
        except (KeyError, TypeError, ValueError):
            continue
        if kind != "forecast" or not data or not now - 3600 <= t <= now + ahead_h * 3600:
            continue
        raw = _frame(folder / data)
        if raw is None:
            continue
        _, w, h, flags, step_dm, ds = ch.HEADER.unpack_from(raw)
        names, at = [], []
        for name, (lat, lon) in points.items():
            px = _pixel(region, lat, lon, ds)
            if px is not None and px[0] < h and px[1] < w:
                names.append(name)
                at.append(px)
        if not at:
            continue
        try:
            planes = _plane_values(raw, w, h, at)
        except (ValueError, IndexError):
            log.warning("cloud frame %s unreadable", data)
            continue
        tops = bool(flags & ch.HAS_TOPS)
        if len(planes) != (6 if tops else 5):
            continue
        known, low, base = planes[1] / 255, planes[2], planes[3]
        top = planes[4] if tops else None
        above = planes[-1]
        step = step_dm * 10.0
        for i, name in enumerate(names):
            if known[i] < KNOWN_MIN:
                continue
            low_pct = float(low[i]) / ch.COVER_SCALE
            has = low_pct >= ch.MIN_COVER
            out[name][t] = CloudAt(
                low=round(low_pct, 1) if has else 0.0,
                base=float(base[i]) * step if has else None,
                top=float(top[i]) * step if has and top is not None else None,
                above=round(float(above[i]) / ch.COVER_SCALE, 1),
            )
    return out
