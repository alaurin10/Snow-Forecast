"""The radar round the world (docs/RADAR-PLAN.md, M8): the past 3 hours from RainViewer's
mosaic of the world's radars, GFS where none reaches, then GFS's forecast to 16 days.

The map draws it beneath the wide loop over North America and the box's own frames, which
are finer. Its index and files are the same as theirs, in a folder of its own
(`data/precip/world/`), but the frames are numbers alone (dataframe.py): no pictures, as
only the graphics chip draws them.

  frames, radar     every 20 minutes and the newest scan, ~10 km a pixel at the equator,
                    what the radars saw and nothing else. At that size a storm moves about
                    two pixels in 20 minutes. RainViewer lists 2 hours; older frames are
                    kept here until they're 3 hours old, like the box's.
  frames, forecast  hourly for a day, 3-hourly to 84 h, 6-hourly to 384 h, near GFS's own
                    0.25°. The first stands at least half an hour past the newest scan, so
                    the radar fades into it.
  layers.fill       GFS hour by hour under the radar frames, up to the first forecast one
                    (`t`: the middle of the hour), for what no radar sees.
  layers.seen       where the radars see: a frame whose rate plane is 0 (blind) to 126.

The map puts radar and fill together itself. A radar frame with GFS's smooth field drawn
into its gaps took 1.3 MB; apart, the 3 hours take a quarter of that. The probes (for taps,
point.py) are filled here.

Each source fails on its own: without GFS the radar is drawn with its blind spots empty;
without RainViewer the radar there is stays until it's 3 hours old, then GFS alone.
"""

from __future__ import annotations

import hashlib
import logging
import os
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from snowwatch.maps import dataframe
from snowwatch.maps.files import save_npy
from snowwatch.maps.geomet import Net
from snowwatch.maps.gfsrain import Field, GfsRain
from snowwatch.maps.palette import FINE, NONE, fine_index
from snowwatch.maps.region import Region, box_region, stitch
from snowwatch.maps.smooth import blur
from snowwatch.maps.sources import gfs, rainviewer

if TYPE_CHECKING:
    from snowwatch.maps.render import FrameOut, LayerFrame, Renderer

log = logging.getLogger("snowwatch.precip")

HOUR = 3600
DRAWING = 1  # part of every frame's key: change it when how they're drawn changes
RADAR_FOR = 3 * HOUR
RADAR_EVERY = 20 * 60
TILE_PX = 512
TILE_Z = 3  # 4096 pixels round the world
# RainViewer allows 500 requests a minute; a frame is ~40. A first build is spread out.
FRAME_S = 6.0
PROBE_STEP = 2

FADE_S = HOUR // 2  # the forecast's first frame stands at least this long past the radar
STEPS = ((1, 24), (3, 84), (6, gfs.LAST_H))  # hours a frame covers, and how far ahead
DS, TYPE_DS = 4, 8  # a forecast frame's planes, in the box's pixels: near GFS's own 0.25°

COVERAGE_Z = 2
COVERAGE_EVERY_S = 24 * HOUR
COVERAGE_SOFTEN = 3.0  # pixels: the seam between radar and forecast


def world_region() -> Region:
    """The box: right round the world, from the Southern Ocean to the Arctic, on
    RainViewer's own pixels."""
    return box_region(-60.0, -180.0, 78.0, 180.0, TILE_PX * 2**TILE_Z)


def draw(r: Renderer, region: Region) -> dict[str, Any]:
    """Redraw what changed and list it in the index."""
    from snowwatch.maps.render import RADAR_KINDS

    now = int(r.now())
    index = r._read()
    old = r._frames_of(index, region)
    rain = GfsRain.latest(r.net, now, r.grib_dir)
    seen = coverage(r.net, region, r.grids_dir, now)
    scans = _radar(r, region, [f for f in old if f.kind == "radar"], rain, seen, now)
    layers = {} if seen is None else {"seen": [_seen_frame(r, seen, now)]}
    r._commit(region, RADAR_KINDS, scans, layers=layers)
    if rain is None:
        log.warning("world radar: no GFS run answered; keeping its last frames")
    else:
        was = [f for f in old if f.kind == "forecast"]
        was += [_from_layer(f) for f in r._layers_of(index, region).get("fill", [])]
        _gfs(r, region, was, rain, now, max((f.t for f in scans), default=None))
    r._prune_work()
    return r._read()


def _kept(r: Renderer, f: FrameOut | None) -> FrameOut | None:
    return f if f is not None and (r.dir / f.file).exists() else None


def _save(r: Renderer, data: bytes, prefix: str) -> str:
    name = f"{prefix}-{hashlib.sha1(data).hexdigest()[:12]}.{dataframe.EXT}"
    r._store(name, data)
    return name


# ---- Radar -------------------------------------------------------------------------------


def _radar(
    r: Renderer,
    region: Region,
    old: list[FrameOut],
    rain: GfsRain | None,
    seen: np.ndarray | None,
    now: int,
) -> list[FrameOut]:
    listed = rainviewer.radar_frames(r.net)
    if not listed:
        log.warning("world radar: RainViewer returned nothing")
    newest = listed[-1].t if listed else 0
    todo = [f for f in listed if f.t % RADAR_EVERY == 0 or f.t == newest]
    prev = {f.key: f for f in old}
    out: dict[int, FrameOut] = {}
    drew = 0.0
    for rf in reversed(todo):  # the newest first: a first build is usable at once
        key = f"world{DRAWING}|{rf.t}|{region.key}"
        had = _kept(r, prev.get(key))
        if had is not None:
            out[rf.t] = had
            continue
        if drew:
            r.net.sleep(max(0.0, FRAME_S - (time.monotonic() - drew)))
        drew = time.monotonic()
        img = stitch(r.net, rf.world, region, TILE_Z, TILE_PX, whole=True)
        if img is not None:
            out[rf.t] = _scan(r, region, rf.t, key, img, rain, seen)
    # Scans RainViewer no longer lists, until they're 3 hours old.
    for f in old:
        if f.t not in out and f.t > now - RADAR_FOR and f.t % RADAR_EVERY == 0 and _kept(r, f):
            out[f.t] = f
    if not listed and old:
        last = max(old, key=lambda f: f.t)
        if last.t > now - RADAR_FOR and _kept(r, last):
            out[last.t] = last
    return [out[t] for t in sorted(out)]


def rates(img: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """RainViewer's colours as rates (mm of water an hour) and type codes."""
    rgb = img.astype(np.uint32)
    key = (rgb[..., 0] << 16) | (rgb[..., 1] << 8) | rgb[..., 2]
    wet = img[..., 3] > 0
    amount = np.zeros(wet.shape, np.float32)
    kind = np.full(wet.shape, NONE, np.uint8)
    colours, at = np.unique(key[wet], return_inverse=True)
    got = [rainviewer.decode(int(c) >> 16, int(c) >> 8 & 255, int(c) & 255) for c in colours]
    if got:
        amount[wet] = np.array([g[0] if g else 0.0 for g in got], np.float32)[at]
        kind[wet] = np.array([g[1] if g else NONE for g in got], np.uint8)[at]
    return amount, kind


def _scan(
    r: Renderer,
    region: Region,
    t: int,
    key: str,
    img: np.ndarray,
    rain: GfsRain | None,
    seen: np.ndarray | None,
) -> FrameOut:
    from snowwatch.maps.render import FrameOut, fill_gaps

    amount, kind = rates(img)
    name = _save(r, dataframe.encode(amount, kind), f"r{t}")
    # The probe: every other pixel, with what the map fills in from GFS.
    k = PROBE_STEP // 2
    cells = np.s_[k::PROBE_STEP, k::PROBE_STEP]
    amount, kind = amount[cells], kind[cells]
    ahead = None
    if rain is not None and seen is not None:
        h, w = amount.shape
        ahead = rain.at(t, replace(region, width=w, height=h))
    if ahead is not None and seen is not None:
        amount, kind, share = fill_gaps(amount, kind, ahead, seen[cells])
        part = np.clip(np.rint(share * 255), 0, 255).astype(np.uint8)
        r._write_probe(name, np.stack([fine_index(amount, kind), part]))
    else:
        r._write_probe(name, fine_index(amount, kind))
    src = {"north": "rainviewer", "south": "rainviewer"}
    return FrameOut(t, True, name, key, "", "radar", 0, src, FINE, name, 1, t)


def coverage(net: Net, region: Region, folder: Path, now: float) -> np.ndarray | None:
    """Where the world's radars see: 1 within their range, 0 beyond, easing between over a
    few pixels. Worked out daily and kept; the one kept if RainViewer doesn't answer."""
    path = folder / f"world-coverage-{hashlib.sha1(region.key.encode()).hexdigest()[:16]}.npy"
    kept: np.ndarray | None = None
    try:
        kept = np.load(path)
        if kept is not None and kept.shape != (region.height, region.width):
            kept = None
        if kept is not None and now - path.stat().st_mtime < COVERAGE_EVERY_S:
            return kept
    except (OSError, ValueError):
        pass
    img = stitch(net, rainviewer.COVERAGE, region, COVERAGE_Z, TILE_PX, whole=True)
    if img is None:
        log.warning("world radar: no coverage picture")
        return kept
    seen = np.clip(blur((img[..., 3] < 128).astype(np.float32), COVERAGE_SOFTEN), 0, 1)
    seen = seen.astype(np.float32)
    save_npy(path, seen)
    os.utime(path, (now, now))
    return seen


def _seen_frame(r: Renderer, seen: np.ndarray, now: int) -> LayerFrame:
    from snowwatch.maps.render import LayerFrame

    codes = np.rint(dataframe.downsample(seen, DS) * dataframe.RATE_STEPS).astype(np.uint8)
    none = np.zeros((1, 1), np.uint8)
    name = _save(r, dataframe.pack(codes, [none, none], DS), f"c{now // COVERAGE_EVERY_S}")
    return LayerFrame(now, name, name, src={"north": "rainviewer"}, data=name)


# ---- GFS ------------------------------------------------------------------------------


def coarse(region: Region, f: int) -> Region:
    """The box's grid with f×f pixels in one (reaching past its south and east edges to
    whole ones, as the planes do)."""
    w, h = -(-region.width // f), -(-region.height // f)
    dx = (region.x1 - region.x0) / region.width * f
    dy = (region.y1 - region.y0) / region.height * f
    return Region(region.x0, region.y1 - h * dy, region.x0 + w * dx, region.y1, w, h)


def plan(run: int, now: int) -> list[tuple[int, int]]:
    """GFS's frames from 3 hours back as (end, hours covered), each starting where the last
    ends."""
    first = now - RADAR_FOR
    out: list[tuple[int, int]] = []
    edge = 0
    for span, reach in STEPS:
        for lead in range(span, gfs.LAST_H + 1, span):
            end = run + lead * HOUR
            begin = end - span * HOUR
            if end < first or begin < edge or end % (span * HOUR):
                continue
            if end > now + reach * HOUR and span != STEPS[-1][0]:
                break
            out.append((end, span))
            edge = end
        # The next, longer frames start on their own marks: end this stretch on one.
        nxt = {1: 3, 3: 6}.get(span)
        while nxt and out and out[-1][0] % (nxt * HOUR):
            out.pop()
            edge = out[-1][0] if out else 0
    return out


def encode(field: Field) -> bytes:
    """A forecast frame's file from its rate and types on the coarse grid."""
    rate, snow, mix = field
    f = TYPE_DS // DS
    planes = [
        np.clip(np.rint(dataframe.downsample(p, f) * 255), 0, 255).astype(np.uint8)
        for p in (snow, mix)
    ]
    return dataframe.pack(dataframe.rate_codes(rate), planes, DS, TYPE_DS)


def _gfs(
    r: Renderer,
    region: Region,
    old: list[FrameOut],
    rain: GfsRain,
    now: int,
    newest: int | None,
) -> None:
    """The fill and the forecast, committed as they're drawn: the soonest first."""
    from snowwatch.maps.render import FORECAST_KINDS, FrameOut, valid_time

    prev = {f.key: f for f in old}
    before = {(f.t, f.span_h): f for f in old}
    box = coarse(region, DS)
    # The forecast's first frame stands FADE_S past the newest scan; with no radar, GFS
    # stands in for it from the start.
    first = newest + FADE_S if newest is not None else 0

    def job(item: tuple[int, int]) -> FrameOut | None:
        t, span = item
        key = f"worldf{DRAWING}|{t}|{span}|gfs:{rain.run}|{region.key}"
        had = _kept(r, prev.get(key))
        if had is not None:
            return had
        field = rain.field((t - rain.run) // HOUR, span, box)
        if field is None:
            return _kept(r, before.get((t, span)))  # the last run's, until this one's comes
        name = _save(r, encode(field), f"f{t}")
        src = {"north": "gfs", "south": "gfs"}
        valid = valid_time(t, "forecast", span)
        return FrameOut(t, False, name, key, "", "forecast", span, src, FINE, name, DS, valid)

    def commit(done: list[FrameOut]) -> None:
        # With the last run's frames past them.
        last = max((f.t for f in done), default=0)
        every = done + [f for f in old if f.t - f.span_h * HOUR >= last and _kept(r, f)]
        fill = [_to_layer(f) for f in every if f.valid < first]
        ahead = [f for f in every if f.valid >= first]
        r._commit(region, FORECAST_KINDS, ahead, layers={"fill": fill})

    out: list[FrameOut] = []
    with ThreadPoolExecutor(2) as pool:
        for i, frame in enumerate(pool.map(job, plan(rain.run, now)), 1):
            if frame is not None:
                out.append(frame)
            if i % 12 == 0:
                commit(out)
    commit(out)


def _to_layer(f: FrameOut) -> LayerFrame:
    """An hour of the forecast as a frame of the `fill` layer, by the middle of the hour."""
    from snowwatch.maps.render import LayerFrame

    return LayerFrame(f.valid, f.file, f.key, "forecast", f.span_h, 0, f.src, data=f.data)


def _from_layer(f: LayerFrame) -> FrameOut:
    from snowwatch.maps.render import FrameOut

    end = f.t + f.span_h * HOUR // 2
    return FrameOut(
        end, False, f.file, f.key, "", "forecast", f.span_h, f.src, FINE, f.data, DS, f.t
    )
