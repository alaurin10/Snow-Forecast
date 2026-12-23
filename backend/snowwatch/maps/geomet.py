"""Fetching for the map: a polite GET, and Environment Canada's MSC GeoMet.

GeoMet (geo.weather.gc.ca/geomet) styles WMS pictures in our colours from an SLD we
send, and answers WCS with the raw numbers. Free, no key, Open Government Licence – Canada.
"""

from __future__ import annotations

import contextlib
import hashlib
import io
import logging
import os
import re
import time
import urllib.parse
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import numpy as np
from PIL import Image, TiffImagePlugin

from snowwatch.maps.files import write_atomic
from snowwatch.maps.region import Region

log = logging.getLogger("snowwatch.precip")

GEOMET = "https://geo.weather.gc.ca/geomet"


# Requests to one host that fail in a row (no answer, or busy after every try) before the
# rest of a job stops asking it: a host that's down would otherwise hold the job about
# 73 s per request (3 tries of 20 s, and the waits between).
BREAK_AFTER = 3


def _host(url: str) -> str:
    return urllib.parse.urlsplit(url).netloc


class Net:
    """GETs with a retry for busy servers (GeoMet answers 429 when pressed). One is made per
    job: after BREAK_AFTER requests in a row to a host fail, the rest of the job skips it."""

    def __init__(self, client: httpx.Client, sleep: Callable[[float], None] = time.sleep) -> None:
        self.client = client
        self.sleep = sleep
        self._failed: dict[str, int] = {}  # failures in a row, by host

    def _down(self, url: str) -> bool:
        failed = getattr(self, "_failed", None)  # test doubles may skip __init__
        return failed is not None and failed.get(_host(url), 0) >= BREAK_AFTER

    def _answered(self, url: str, ok: bool) -> None:
        """Note whether a request got an answer (any but busy), or failed every try."""
        failed = getattr(self, "_failed", None)
        if failed is None:
            return
        host = _host(url)
        if ok:
            failed.pop(host, None)
            return
        failed[host] = failed.get(host, 0) + 1
        if failed[host] == BREAK_AFTER:
            log.warning("%s isn't answering: skipped for the rest of this job", host)

    def get(
        self,
        url: str,
        params: dict[str, str] | None = None,
        tries: int = 3,
        timeout: float = 20,
    ) -> httpx.Response | None:
        if self._down(url):
            return None
        for attempt in range(tries):
            if attempt:
                self.sleep(2 + 3 * attempt)
            try:
                r = self.client.get(url, params=params, timeout=timeout)
            except httpx.HTTPError as e:
                log.debug("GET %s failed: %s", url, e)
                r = None
            if r is not None and r.status_code == 200:
                self._answered(url, True)
                return r
            if r is not None and r.status_code != 429 and r.status_code < 500:
                self._answered(url, True)
                return None
        self._answered(url, False)
        return None

    def found(self, url: str, tries: int = 3) -> tuple[bytes | None, bool]:
        """A file's bytes, or None and whether the server said there is no such file (a
        404, as tile servers answer where they have nothing) rather than failing."""
        if self._down(url):
            return None, False
        for attempt in range(tries):
            if attempt:
                self.sleep(2 + 3 * attempt)
            try:
                r = self.client.get(url, timeout=20)
            except httpx.HTTPError as e:
                log.debug("GET %s failed: %s", url, e)
                continue
            if r.status_code == 200:
                self._answered(url, True)
                return r.content, False
            if r.status_code == 404:
                self._answered(url, True)
                return None, True
            if r.status_code != 429 and r.status_code < 500:
                self._answered(url, True)
                return None, False
        self._answered(url, False)
        return None, False

    def range(self, url: str, start: int, end: int | None, tries: int = 3) -> bytes | None:
        """Bytes `start`..`end` (inclusive; None for the rest) of a file, or None.

        Only a 206 answer counts: a server that ignores Range would send the whole
        file, which for a GRIB2 forecast is hundreds of MB."""
        if self._down(url):
            return None
        want = f"bytes={start}-{'' if end is None else end}"
        for attempt in range(tries):
            if attempt:
                self.sleep(2 + 3 * attempt)
            try:
                with self.client.stream("GET", url, headers={"Range": want}, timeout=30) as r:
                    if r.status_code == 206:
                        data = r.read()
                        self._answered(url, True)
                        return data
                    status = r.status_code
            except httpx.HTTPError as e:
                log.debug("range GET %s failed: %s", url, e)
                continue
            if status != 429 and status < 500:
                self._answered(url, True)
                return None
        self._answered(url, False)
        return None

    def json(self, url: str, params: dict[str, str] | None = None) -> Any:
        r = self.get(url, params)
        try:
            return r.json() if r is not None else None
        except ValueError:
            return None

    def image(
        self, url: str, params: dict[str, str] | None = None, tries: int = 3
    ) -> np.ndarray | None:
        """RGBA pixels, or None."""
        r = self.get(url, params, tries)
        if r is None or not r.headers.get("content-type", "").startswith("image/"):
            return None
        try:
            return np.asarray(Image.open(io.BytesIO(r.content)).convert("RGBA"))
        except (OSError, ValueError, Image.DecompressionBombError) as e:
            log.warning("unreadable image from %s: %s", url.split("?")[0], e)
            return None


def sld(layer: str, ramp: list[tuple[float, str]], scale: float = 1) -> str:
    """A GeoMet style: each entry is the lower bound of a band; below the first is clear.

    `scale` multiplies the bounds (a 3-hour total drawn on an hourly-rate ramp: × 3)."""
    entries = [*((q * scale, c) for q, c in ramp), (9999 * scale, ramp[-1][1])]
    cmap = "".join(f'<ColorMapEntry color="{c}" quantity="{q:g}"/>' for q, c in entries)
    return (
        '<StyledLayerDescriptor version="1.0.0" xmlns="http://www.opengis.net/sld">'
        f"<NamedLayer><Name>{layer}</Name><UserStyle><FeatureTypeStyle><Rule>"
        f'<RasterSymbolizer><ColorMap type="intervals">{cmap}</ColorMap></RasterSymbolizer>'
        "</Rule></FeatureTypeStyle></UserStyle></NamedLayer></StyledLayerDescriptor>"
    )


# A style that codes the rate in the picture rather than colouring it: CODE_STEPS
# intervals, log-spaced from CODE_FROM (mm or cm an hour), each drawn in its own colour
# (#<code>0000), so the rate comes back to within ~10% (`code_rates`).
CODE_STEPS = 100
CODE_FROM = 0.02
CODE_TO = 100.0
_CODE_EDGES = np.geomspace(CODE_FROM, CODE_TO, CODE_STEPS)
# Code → rate: the middle (geometric) of its interval; 0 for no echo.
CODE_RATE = np.zeros(256, np.float32)
CODE_RATE[1:CODE_STEPS] = np.sqrt(_CODE_EDGES[:-1] * _CODE_EDGES[1:])
CODE_RATE[CODE_STEPS] = CODE_TO


def code_sld(layer: str) -> str:
    """A GeoMet style drawing `layer`'s rate as a code in the red channel."""
    entries = [*((q, i + 1) for i, q in enumerate(_CODE_EDGES)), (99999.0, CODE_STEPS)]
    cmap = "".join(f'<ColorMapEntry color="#{c:02x}0000" quantity="{q:g}"/>' for q, c in entries)
    return (
        '<StyledLayerDescriptor version="1.0.0" xmlns="http://www.opengis.net/sld">'
        f"<NamedLayer><Name>{layer}</Name><UserStyle><FeatureTypeStyle><Rule>"
        f'<RasterSymbolizer><ColorMap type="intervals">{cmap}</ColorMap></RasterSymbolizer>'
        "</Rule></FeatureTypeStyle></UserStyle></NamedLayer></StyledLayerDescriptor>"
    )


def code_rates(img: np.ndarray | None) -> np.ndarray | None:
    """A picture drawn with `code_sld` back to rates (0 where there's no echo)."""
    if img is None:
        return None
    rate: np.ndarray = np.where(img[..., 3] > 0, CODE_RATE[img[..., 0]], 0.0).astype(np.float32)
    return rate


def geomet_map(
    net: Net,
    layer: str,
    style: str | None,
    region: Region,
    time_: str | None,
    extra: dict[str, str] | None = None,
) -> np.ndarray | None:
    """One GetMap over the region. `style` is an SLD, or None for the layer's own style;
    `extra` adds parameters (such as `dim_reference_time`)."""
    params = {
        "service": "WMS",
        "version": "1.3.0",
        "request": "GetMap",
        "crs": "EPSG:3857",
        "bbox": f"{region.x0},{region.y0},{region.x1},{region.y1}",
        "width": str(region.width),
        "height": str(region.height),
        "format": "image/png",
        "transparent": "true",
        "layers": layer,
        "styles": "",
    }
    if style is not None:
        params["sld_body"] = style
    if time_:
        params["time"] = time_
    params.update(extra or {})
    return net.image(GEOMET, params)


def capabilities_dims(net: Net, layer: str) -> dict[str, str]:
    r = net.get(
        GEOMET,
        {"service": "WMS", "version": "1.3.0", "request": "GetCapabilities", "layer": layer},
    )
    if r is None:
        return {}
    out = {}
    for m in re.finditer(r'<Dimension[^>]*name="(\w+)"([^>]*)>([^<]*)<', r.text):
        default = re.search(r'default="([^"]*)"', m.group(2))
        out[m.group(1)] = m.group(3)
        out[m.group(1) + ".default"] = default.group(1) if default else ""
    return out


def parse_times(dim: str) -> list[int]:
    """WMS time dimension ("start/end/PT1H" ranges, comma lists) to Unix seconds."""
    out: set[int] = set()
    for part in (p.strip() for p in dim.split(",")):
        if not part:
            continue
        bits = part.split("/")
        try:
            start = iso_ts(bits[0])
        except ValueError:
            continue
        if len(bits) == 1:
            out.add(start)
            continue
        m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?", bits[2] if len(bits) > 2 else "")
        step = (int(m.group(1) or 0) * 3600 + int(m.group(2) or 0) * 60) if m else 0
        if step <= 0:
            continue
        end = iso_ts(bits[1])
        out.update(range(start, end + 1, step))
    return sorted(out)


def iso_ts(s: str) -> int:
    return int(datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp())


def ts_iso(t: int) -> str:
    return datetime.fromtimestamp(t, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ---- Raw grids (WCS) -------------------------------------------------------------


@dataclass
class Grid:
    """Raw values on a lat/lon grid: row 0 is the north edge, column 0 the west."""

    data: np.ndarray
    lon0: float
    lat0: float
    dlon: float
    dlat: float


def wcs_grid(
    net: Net,
    layer: str,
    time_: str,
    region: Region,
    margin: float = 0.5,
    ref: str | None = None,
    cache_dir: Path | None = None,
) -> Grid | None:
    """GeoMet WCS: the raw numbers (not a picture) over the region, as a float grid.

    `ref` pins the model run (an ISO time); without it GeoMet answers from its newest.
    With `cache_dir` and a pinned run, the answer is kept on disk: a run's numbers never
    change, and the same grid is wanted again when another input of a frame changes.
    GeoMet deflates the GeoTIFF on request (a quarter of the size, same values)."""
    (south, west), (north, east) = region.bounds
    params = [
        ("service", "WCS"),
        ("version", "2.0.1"),
        ("request", "GetCoverage"),
        ("coverageId", layer),
        ("format", "image/tiff"),
        ("geotiff:compression", "Deflate"),
        ("subsettingCrs", "EPSG:4326"),
        ("subset", f"lat({south - margin},{north + margin})"),
        ("subset", f"long({west - margin},{east + margin})"),
        ("TIME", time_),
    ]
    if ref:
        params.append(("DIM_REFERENCE_TIME", ref))
    q = urllib.parse.urlencode(params)
    path = None
    if cache_dir is not None and ref:
        path = cache_dir / f"{hashlib.sha1(q.encode()).hexdigest()[:20]}.tif"
        try:
            grid = read_grid(path.read_bytes())
        except OSError:
            grid = None
        if grid is not None:
            with contextlib.suppress(OSError):
                os.utime(path)  # still in use: pruning goes by last use
            return grid
    r = net.get(f"{GEOMET}?{q}")
    if r is None or "tiff" not in r.headers.get("content-type", ""):
        return None
    grid = read_grid(r.content)
    if grid is not None and path is not None:
        write_atomic(path, r.content)
    return grid


def read_grid(body: bytes) -> Grid | None:
    try:
        im = Image.open(io.BytesIO(body))
        if not isinstance(im, TiffImagePlugin.TiffImageFile):
            return None
        data = np.asarray(im, dtype=np.float32)
        tie = im.tag_v2[33922]
        scale = im.tag_v2[33550]
    except (OSError, KeyError, ValueError):
        return None
    return Grid(data, float(tie[3]), float(tie[4]), float(scale[0]), float(scale[1]))


def prune_wcs_cache(cache_dir: Path, max_age_s: float = 86400) -> int:
    """Drop cached grids not used for `max_age_s` (their runs have been replaced)."""
    cutoff = time.time() - max_age_s
    removed = 0
    for p in cache_dir.glob("*.tif"):
        with contextlib.suppress(OSError):
            if p.stat().st_mtime < cutoff:
                p.unlink()
                removed += 1
    return removed


def on_region(
    grid: Grid,
    region: Region,
    valid: tuple[float, float] = (0, 5000),
    smooth: bool = False,
) -> np.ndarray:
    """Sample a lat/lon grid onto the region's Web Mercator pixels (NaN where it has none).

    Values outside `valid` are the model's "no data" outside its domain. `smooth`
    interpolates between the four nearest cells instead of taking the nearest one, so a
    coarse model (10–15 km cells against 1.5 km pixels) doesn't come out as blocks."""
    lons, lats = region.lonlats()
    h, w = grid.data.shape
    fx = (lons - grid.lon0) / grid.dlon
    fy = (grid.lat0 - lats) / grid.dlat
    cv = (fx >= 0) & (fx < w)
    rv = (fy >= 0) & (fy < h)
    out = np.full((region.height, region.width), np.nan, np.float32)
    data = grid.data
    if not smooth:
        ci, ri = np.floor(fx[cv]).astype(int), np.floor(fy[rv]).astype(int)
        out[np.ix_(rv, cv)] = data[np.ix_(ri, ci)]
        out[(out < valid[0]) | (out > valid[1])] = np.nan
        return out
    data = np.where((data < valid[0]) | (data > valid[1]), np.nan, data).astype(np.float32)
    # Cell centres sit half a cell in from the grid's edge; clamp there.
    x = np.clip(fx[cv] - 0.5, 0, w - 1)
    y = np.clip(fy[rv] - 0.5, 0, h - 1)
    c0, r0 = np.floor(x).astype(int), np.floor(y).astype(int)
    c1, r1 = np.minimum(c0 + 1, w - 1), np.minimum(r0 + 1, h - 1)
    tx = (x - c0).astype(np.float32)[None, :]
    ty = (y - r0).astype(np.float32)[:, None]
    top = data[np.ix_(r0, c0)] * (1 - tx) + data[np.ix_(r0, c1)] * tx
    bottom = data[np.ix_(r1, c0)] * (1 - tx) + data[np.ix_(r1, c1)] * tx
    out[np.ix_(rv, cv)] = top * (1 - ty) + bottom * ty
    return out
