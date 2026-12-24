"""Tap anywhere for numbers (docs/MAP-PLAN.md A6): what the map's pictures say at a point.

Read straight from what the worker already wrote, nothing fetched: the index
(`data/precip/index.json`), each picture's probe (every 4th pixel each way, ~6 km, see
render.py) and the snow totals as numbers (`data/maps/totals/<window>h.npy`, every pixel).

- the precipitation timeline as a typed rate band per frame (palette index → type and the
  band's bounds in mm of water an hour), from radar through the forecast; outside the box,
  radar and the nowcast from the wide loop (`data/precip/wide/`, docs/RADAR-PLAN.md M6),
  and beyond that radar from the world's (`data/precip/world/`, M8);
- snow totals per window, and per elevation from the terrain-adjusted grids
  (`data/maps/totals/bins-<id>.npy`, see bins.py), snow level, gusts and the ridge-level
  wind with its direction through the forecast, the wind aloft at three heights (fine
  over the box, coarse over the world beyond it and past its 3½ days), the temperature
  (at the ground the picture is drawn for, and at sea level, to take to any height; beyond
  the box GFS's round the world), snow on the ground, and observed snowfall;
- loading roses for the next 24 and 72 hours, as a location's snapshot has them: the
  ridge wind's direction weighted by the snow falling at the time and that wind's speed,
  for the map's wind-effect layer where no saved location is near.
"""

from __future__ import annotations

import contextlib
import functools
import json
import math
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

import numpy as np
from pydantic import BaseModel

from snowwatch.analysis.backcountry import BackcountryConfig, loading_rose
from snowwatch.cpc import CpcPoint
from snowwatch.doc import RoseOut
from snowwatch.longrange import LongRangePoint
from snowwatch.maps import bins, mmaps, seatemp
from snowwatch.maps.palette import (
    FINE,
    FINE_KIND,
    FINE_VALUE,
    NONE,
    PRESSURE_REF,
    RATE_BANDS,
    rate_band,
)
from snowwatch.maps.region import merc_x, merc_y

HOUR = 3600
# Every 4th pixel each way (~4 km over the West box) by default; render.py writes them. A
# probe's own step is read from its shape (the wide loop keeps every pixel).
PROBE_STEP = 4
KIND_NAMES: dict[int, Literal["snow", "mix", "rain"]] = {1: "snow", 2: "mix", 3: "rain"}
ROSE_WINDOWS = (("next24", 24), ("next72", 72))
RIDGE_NEAR_S = 3 * HOUR  # a precipitation frame takes the ridge wind this close in time


class PointRate(BaseModel):
    """One frame of the precipitation timeline at the point."""

    t: int
    kind: str  # radar | nowcast | forecast
    span_h: int
    type: Literal["snow", "mix", "rain"] | None  # None: dry
    low: float | None  # the colour band's bounds, mm of water an hour (≈ cm of snow)
    high: float | None  # None for the top band
    # No radar sees the spot well (a blind valley, beyond range): the forecast fills in
    # (render.py, `fill_gaps`).
    filled: bool = False


class PointValue(BaseModel):
    t: int
    value: float | None


class PointWind(BaseModel):
    t: int
    kmh: float | None
    dir: float | None  # where the wind blows from, degrees


class PointTemp(BaseModel):
    t: int
    # °C at the mean ground under the picture's pixel, and taken to sea level along
    # PointOut.temp_lapse_c_per_km (so at a height z m: sea_c - lapse * z / 1000).
    c: float | None
    sea_c: float | None


class PointSea(BaseModel):
    """The sea's temperature at or near the point (layers `sst` and `widesst`), and how far
    it is from usual (`sstanom` and `widesstanom`), each by its own newest analysis."""

    t: int  # the analysis's time
    c: float
    # The point is water by the land's outline (~3 km); nearer than that the elevation says.
    water: bool
    anom_t: int | None = None
    anom_c: float | None = None  # None under ice, or before it's drawn


class PointAloft(BaseModel):
    """The wind at one height through the forecast: from the fine pictures over the box
    while they last, then (and beyond the box) from the coarse ones over the world."""

    hpa: int  # 850 (about 1,500 m), 700 (about 3,000 m) or 250 (about 10,000 m)
    winds: list[PointWind]


class PointPressure(BaseModel):
    t: int
    # Sea-level pressure (hPa), and past GFS's 16 days (GEFS's ensemble average) the
    # members' standard deviation about it.
    msl: float | None
    sd: float | None = None


class PointTotal(BaseModel):
    window: int
    hours: int
    start: int
    end: int
    cm: float | None
    source: str
    # Snow (cm) at each of PointOut.elevations, from the terrain-adjusted grid (None
    # without one).
    by_elevation: list[float] | None = None


class PointObserved(BaseModel):
    hours: int
    end: int
    cm: float | None


class PointDepth(BaseModel):
    t: int
    cm: float | None
    src: dict[str, str]


class PointOut(BaseModel):
    """What the map's weather says at a point (GET /api/map/point)."""

    lat: float
    lon: float
    inside: bool  # within the box the pictures cover
    # Outside it but within a coarser radar loop (the wide one, or the world's): `rates`
    # holds its radar and nowcast only.
    wide: bool = False
    generated: str | None
    totals: list[PointTotal]
    rates: list[PointRate]
    snow_level: list[PointValue]  # metres above sea level
    gust: list[PointValue]  # km/h
    ridge: list[PointWind]
    depth: PointDepth | None
    # The temperature through the forecast, beyond the box GFS's (empty before the layer is
    # drawn).
    temp: list[PointTemp] = []
    # The cooling with height the temperature layer assumes (°C a km).
    temp_lapse_c_per_km: float = round(bins.LAPSE_C_PER_M * 1000, 2)
    # The sea's temperature; None inland, or before the layer is drawn.
    sea: PointSea | None = None
    # Sea-level pressure through the forecast (empty before the layer is drawn).
    pressure: list[PointPressure] = []
    # The wind aloft at each height, low to high (empty before the layers are drawn).
    aloft: list[PointAloft] = []
    # ECMWF's weeks ahead against the usual, for the area (None without the Long range
    # layer's file, or off its box: snowwatch/longrange.py).
    long_range: LongRangePoint | None = None
    # NOAA's forecasters in the US: their 8–14 day and week 3–4 outlooks and heavy-snow
    # risk (None outside the US, without the files, or with the layer off: snowwatch/cpc.py).
    cpc: CpcPoint | None = None
    observed: list[PointObserved]
    roses: list[RoseOut]
    min_snow_cm: float
    min_wind_kmh: float
    # The elevations (m) PointTotal.by_elevation is given at: every 250 m from 0.
    elevations: list[int] = []


def pixel(index: dict[str, Any], lat: float, lon: float) -> tuple[int, int] | None:
    """The point's row and column in the pictures, or None outside them."""
    try:
        (south, west), (north, east) = index["bounds"]
        width, height = int(index["width"]), int(index["height"])
    except (KeyError, TypeError, ValueError):
        return None
    x0, x1, y0, y1 = merc_x(west), merc_x(east), merc_y(south), merc_y(north)
    col = math.floor((merc_x(lon) - x0) / (x1 - x0) * width)
    row = math.floor((y1 - merc_y(lat)) / (y1 - y0) * height)
    if not (0 <= row < height and 0 <= col < width):
        return None
    return row, col


class Probes:
    """Reads one cell from each picture's probe (memory-mapped, so only that cell)."""

    def __init__(self, folder: Path, row: int, col: int, height: int = 0) -> None:
        self.folder = folder / "probe"
        self.row = row
        self.col = col
        self.height = height

    def cell(self, file: str) -> np.ndarray | None:
        """The probe's value(s) at the point: one per channel."""
        try:
            arr = mmaps.load(self.folder / f"{file}.npy")
        except (OSError, ValueError):
            return None
        # The step it was written at, from its size (a picture's rows / the probe's).
        step = max(1, round(self.height / arr.shape[-2])) if self.height else PROBE_STEP
        r = min(self.row // step, arr.shape[-2] - 1)
        c = min(self.col // step, arr.shape[-1] - 1)
        return np.atleast_1d(np.asarray(arr[..., r, c], dtype=np.float32))


def _num(v: float | None, digits: int = 1) -> float | None:
    if v is None or not math.isfinite(v):
        return None
    return round(float(v), digits)


def read_index(path: Path) -> dict[str, Any] | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _rates(index: dict[str, Any], probes: Probes) -> list[PointRate]:
    """Each frame as it is drawn: the nowcast's frames already carry their hand-over to
    the forecast (render.hand_over), so a tap reads what the map shows."""
    out: list[PointRate] = []
    timeline = sorted(index.get("frames", []), key=lambda f: f.get("valid") or f.get("t", 0))
    for f in timeline:
        kind = f.get("kind") or ("radar" if f.get("past") else "forecast")
        span = int(f.get("span_h", 1 if kind == "forecast" else 0))
        cell = probes.cell(str(f.get("file", "")))
        if cell is None:
            continue
        if f.get("palette") == FINE:
            i = int(cell[0])
            code = int(FINE_KIND[i])
            band = rate_band(code, float(FINE_VALUE[i])) if code != NONE else None
        else:
            band = RATE_BANDS.get(int(cell[0]))
        # A second channel: the share of the frame's water the forecast filled in (0..255).
        filled = band is not None and cell.size > 1 and float(cell[1]) >= 128
        if band is None:
            out.append(PointRate(t=f["t"], kind=kind, span_h=span, type=None, low=None, high=None))
        else:
            code, low, high = band
            out.append(
                PointRate(
                    t=f["t"],
                    kind=kind,
                    span_h=span,
                    type=KIND_NAMES[code],
                    low=low,
                    high=_num(high, 2),
                    filled=filled,
                )
            )
    return out


def _beyond(
    loops: Sequence[tuple[dict[str, Any], Path]], lat: float, lon: float
) -> list[PointRate]:
    """Radar and nowcast beyond the box, as the map shows them: the finest loop's that
    reaches the point; or a coarser one's where the forecast filled it in for want of a
    radar (the map draws that beneath the finer loop, whose own frames are empty there)."""
    best: list[PointRate] | None = None
    for loop, folder in loops:
        at = pixel(loop, lat, lon)
        if at is None:
            continue
        probes = Probes(folder, *at, int(loop.get("height", 0)))
        rates = [r for r in _rates(loop, probes) if r.kind != "forecast"]
        last = next((r for r in reversed(rates) if r.kind == "radar"), None)
        if best is None:
            best = rates
        elif last is not None and last.filled:
            return rates
        if last is not None and last.type:
            break
    return best or []


# The wind aloft's heights and their layers in the index: the fine pictures over the box
# and the coarse ones over the world (layers.LEVELS).
ALOFT = ((850, "wind850", "wide850"), (700, "ridge", "wide700"), (250, "wind250", "wide250"))


def _frames_on_box(
    index: dict[str, Any], folder: Path, name: str, lat: float, lon: float
) -> dict[int, np.ndarray | None]:
    """A layer's probe cells at the point by time, each frame read on its own box (the
    index's if it has none); frames whose box doesn't hold the point are left out."""
    layer = (index.get("layers") or {}).get(name)
    got = layer.get("frames", []) if isinstance(layer, dict) else []
    out: dict[int, np.ndarray | None] = {}
    for f in got:
        box = index
        if f.get("bounds") and f.get("size"):
            box = {"bounds": f["bounds"], "width": f["size"][0], "height": f["size"][1]}
        px = pixel(box, lat, lon)
        if px is None:
            continue
        out[int(f["t"])] = Probes(folder, *px, int(box.get("height", 0))).cell(f["file"])
    return out


def _wind(t: int, cell: np.ndarray | None) -> PointWind:
    kmh = _num(cell[0], 0) if cell is not None else None
    d = _num(cell[1], 0) if cell is not None and cell.size > 1 else None
    return PointWind(t=t, kmh=kmh, dir=d)


def _aloft(index: dict[str, Any], folder: Path, lat: float, lon: float) -> list[PointAloft]:
    """The wind at each height: the fine pictures' where they have it, else the coarse."""
    out: list[PointAloft] = []
    for hpa, fine, coarse in ALOFT:
        winds: dict[int, PointWind] = {
            t: _wind(t, c) for t, c in _frames_on_box(index, folder, coarse, lat, lon).items()
        }
        for t, c in _frames_on_box(index, folder, fine, lat, lon).items():
            w = _wind(t, c)
            if w.kmh is not None or t not in winds:
                winds[t] = w
        if winds:
            out.append(PointAloft(hpa=hpa, winds=[winds[t] for t in sorted(winds)]))
    return out


def _temps(
    index: dict[str, Any], folder: Path, name: str, lat: float, lon: float
) -> list[PointTemp]:
    """The temperature at the point through a layer's frames: the box's `temp`, or
    `widetemp` round the world."""
    return [
        PointTemp(
            t=t,
            c=_num(cell[0]) if cell is not None else None,
            sea_c=_num(cell[1]) if cell is not None and cell.size > 1 else None,
        )
        for t, cell in sorted(_frames_on_box(index, folder, name, lat, lon).items())
    ]


def _sea(index: dict[str, Any], folder: Path, lat: float, lon: float) -> PointSea | None:
    """The sea's temperature at the point: the fine grid's over the box, else the world's."""

    def read(view: seatemp.View) -> tuple[int, float, bool] | None:
        for name in (view.fine, view.wide):
            for t, cell in _frames_on_box(index, folder, name, lat, lon).items():
                c = _num(cell[0]) if cell is not None else None
                if cell is not None and c is not None:
                    return t, c, bool(cell[1] >= 0.5)
                if cell is not None:
                    return None  # inland, by the finer of the two
        return None

    actual, usual = (read(v) for v in seatemp.VIEWS)
    if actual is None:
        return None
    t, c, water = actual
    if usual is None:
        return PointSea(t=t, c=c, water=water)
    return PointSea(t=t, c=c, water=water, anom_t=usual[0], anom_c=usual[1])


def _pressure(index: dict[str, Any], folder: Path, lat: float, lon: float) -> list[PointPressure]:
    """The sea-level pressure at the point through the pressure layer's frames, each read
    on its own box (the index's if it has none)."""
    layer = (index.get("layers") or {}).get("pressure")
    got = layer.get("frames", []) if isinstance(layer, dict) else []
    out: list[PointPressure] = []
    for f in sorted(got, key=lambda f: f.get("t", 0)):
        box = index
        if f.get("bounds") and f.get("size"):
            box = {"bounds": f["bounds"], "width": f["size"][0], "height": f["size"][1]}
        px = pixel(box, lat, lon)
        if px is None:
            continue
        cell = Probes(folder, *px, int(box.get("height", 0))).cell(f["file"])
        msl = cell[0] + PRESSURE_REF if cell is not None else None
        sd = cell[1] if cell is not None and cell.size > 1 else None
        out.append(PointPressure(t=f["t"], msl=_num(msl), sd=_num(sd)))
    return out


def probe(
    index: dict[str, Any],
    precip_dir: Path,
    totals_dir: Path,
    lat: float,
    lon: float,
    now: float,
    bc: BackcountryConfig,
    beyond: Sequence[tuple[dict[str, Any], Path]] = (),
) -> PointOut:
    """Everything the map knows at a point. `beyond` is the coarser radar loops' indexes
    and folders, finest first (the wide one, the world's), read for a point outside the
    box."""
    out = PointOut(
        lat=lat,
        lon=lon,
        inside=False,
        generated=index.get("generated"),
        totals=[],
        rates=[],
        snow_level=[],
        gust=[],
        ridge=[],
        depth=None,
        observed=[],
        roses=[],
        min_snow_cm=bc.rose_min_snow_cm,
        min_wind_kmh=bc.rose_min_wind_kmh,
    )
    # The pressure, the wind aloft and the sea have a box of their own (the world), so
    # they're read beyond the region too, and so is the temperature (below).
    out.pressure = _pressure(index, precip_dir, lat, lon)
    out.aloft = _aloft(index, precip_dir, lat, lon)
    out.sea = _sea(index, precip_dir, lat, lon)
    px = pixel(index, lat, lon)
    if px is None:
        out.temp = _temps(index, precip_dir, "widetemp", lat, lon)
        out.rates = _beyond(beyond, lat, lon)
        out.wide = any(pixel(loop, lat, lon) is not None for loop, _ in beyond)
        return out
    out.inside = True
    row, col = px
    probes = Probes(precip_dir, row, col, int(index.get("height", 0)))
    out.rates = _rates(index, probes)

    for t in index.get("totals", []):
        cm = None
        with contextlib.suppress(OSError, ValueError, IndexError, KeyError):
            grid = np.load(totals_dir / f"{int(t.get('window') or t['hours'])}h.npy", mmap_mode="r")
            if grid.shape == (index["height"], index["width"]):
                cm = _num(float(grid[row, col]))
        out.totals.append(
            PointTotal(
                window=int(t.get("window") or t["hours"]),
                hours=int(t["hours"]),
                start=int(t["start"]),
                end=int(t["end"]),
                cm=cm,
                source=str(t.get("source", "")),
                by_elevation=by_elevation(totals_dir, str(t.get("tiles_id") or ""), lat, lon),
            )
        )
    if any(t.by_elevation is not None for t in out.totals):
        out.elevations = [int(z) for z in bins.ELEVS]

    layers = index.get("layers") or {}

    def frames(name: str) -> list[dict[str, Any]]:
        layer = layers.get(name)
        got = layer.get("frames", []) if isinstance(layer, dict) else []
        return sorted(got, key=lambda f: (f.get("hours", 0), f.get("t", 0)))

    for f in frames("snowlevel"):
        cell = probes.cell(f["file"])
        out.snow_level.append(
            PointValue(t=f["t"], value=_num(cell[0], -1) if cell is not None else None)
        )
    for f in frames("gust"):
        cell = probes.cell(f["file"])
        out.gust.append(PointValue(t=f["t"], value=_num(cell[0], 0) if cell is not None else None))
    for f in frames("ridge"):
        out.ridge.append(_wind(f["t"], probes.cell(f["file"])))
    out.temp = _temps(index, precip_dir, "temp", lat, lon)
    for f in frames("depth")[-1:]:
        cell = probes.cell(f["file"])
        out.depth = PointDepth(
            t=f["t"], cm=_num(cell[0], 0) if cell is not None else None, src=f.get("src", {})
        )
    for f in frames("snowfall"):
        cell = probes.cell(f["file"])
        out.observed.append(
            PointObserved(
                hours=int(f.get("hours", 0)),
                end=f["t"],
                cm=_num(cell[0]) if cell is not None else None,
            )
        )
    out.roses = roses(out, now, bc)
    return out


def _json(path: Path) -> Any:
    """A small JSON file, read again only when it changes."""
    st = path.stat()
    return _json_at(str(path), st.st_ino, st.st_mtime_ns)


@functools.lru_cache(maxsize=64)
def _json_at(path: str, ino: int, mtime_ns: int) -> Any:
    return json.loads(Path(path).read_text())


def by_elevation(totals_dir: Path, tiles_id: str, lat: float, lon: float) -> list[float] | None:
    """Snow (cm) at every band's elevation at a point, from a window's grid by elevation."""
    if not tiles_id:
        return None
    grid = bins.load(totals_dir / f"bins-{tiles_id}.npy", kept=True)
    if grid is None:
        return None
    try:
        meta = _json(totals_dir / f"bins-{tiles_id}.json")
        rows, cols = bins.cell_coords(
            meta["bounds"],
            int(meta["width"]),
            int(meta["height"]),
            np.array([merc_x(lon)]),
            np.array([merc_y(lat)]),
        )
    except (OSError, ValueError, KeyError, TypeError):
        return None
    n = len(bins.ELEVS)
    cm = bins.sample(grid, np.repeat(rows, n), np.repeat(cols, n), bins.ELEVS)
    return [round(float(v), 1) for v in cm]


def roses(p: PointOut, now: float, bc: BackcountryConfig) -> list[RoseOut]:
    """Loading roses for the next 24 and 72 hours from the point's own forecast.

    Each forecast frame's snow (its band's middle, half for mix, over its span) is paired
    with the ridge wind nearest in time; the snow is then scaled to the window's snow
    total where there is one, so the amount (which decides whether there's enough to move)
    is the totals' and only the timing comes from the bands."""
    if not p.ridge:
        return []
    out = []
    for name, hours in ROSE_WINDOWS:
        end = now + hours * HOUR
        snow: dict[int, float | None] = {}
        speed: dict[int, float | None] = {}
        direction: dict[int, float | None] = {}
        for r in p.rates:
            if r.kind != "forecast" or r.type not in ("snow", "mix") or r.low is None:
                continue
            start = r.t - r.span_h * HOUR
            if start < now - HOUR or start >= end:
                continue
            mid = r.low * 1.25 if r.high is None else (r.low + r.high) / 2
            share = 0.5 if r.type == "mix" else 1.0
            near = min(p.ridge, key=lambda w: abs(w.t - r.t))
            snow[r.t] = mid * share * max(1, r.span_h)
            if abs(near.t - r.t) <= RIDGE_NEAR_S:
                speed[r.t], direction[r.t] = near.kmh, near.dir
        total = sum(v or 0.0 for v in snow.values())
        want = next((t.cm for t in p.totals if t.window == hours and t.cm is not None), None)
        if want is not None:
            k = want / total if total > 0 else 0.0
            snow = {t: (v or 0.0) * k for t, v in snow.items()}
        rose = loading_rose(sorted(snow), snow, speed, direction, bc)
        out.append(
            RoseOut(
                window=name,
                sectors=[round(x, 3) for x in rose.sectors],
                snow_cm=rose.snow_cm,
                mean_kmh=None if rose.mean_kmh is None else round(rose.mean_kmh),
                wind_from=rose.wind_from,
                loading=rose.loading,
                label=rose.label,
            )
        )
    return out
