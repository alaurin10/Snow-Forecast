"""A small caching proxy for the Map page's base map and ski-run tiles.

OpenTopoMap answers in ~0.5–1 s a tile and OpenSnowMap in ~0.5 s; from here a cached
tile comes back at once, and the long Cache-Control lets the browser (and Cloudflare)
keep it too. Esri's topo tiles have a lighter last row and column that would draw a
faint grid on the map; they're repaired once, as they enter the cache.

Tiles live under data/tiles/<layer>/<z>/<x>/<y>. The cache has a size cap
(TILES_MAX_MB): once full it still serves tiles but stops storing new ones, and the
nightly job drops tiles nobody has asked for in a while, then the least recently
used ones until it is back under the cap. At most a few upstream fetches run at
once. Elevation tiles go straight from the browser to Mapterhorn (fast, and large),
so they aren't proxied; the server keeps its own copies (data/tiles/dem/) only to draw the
terrain-adjusted snow totals (maps/tiles_render.py). NASA GIBS's daily satellite mosaic is
proxied the same way, under data/tiles/gibs/.

With `upstream` set (TILES_UPSTREAM), every tile is fetched from that one server instead,
at {upstream}/{layer}/{z}/{x}/{y} (e2e/tiles_fixture.py answers so, for the e2e tests).
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
from PIL import Image

VECTOR = "application/x-protobuf"


@dataclass(frozen=True)
class Upstream:
    urls: tuple[str, ...]
    max_zoom: int
    media_type: str
    fix_edges: bool = False
    # Where the tile URL comes from when it changes (OpenFreeMap names each data
    # release): a TileJSON whose first `tiles` URL is used, `urls[0]` until it answers.
    tilejson: str | None = None


UPSTREAMS: dict[str, Upstream] = {
    "otm": Upstream(
        tuple(f"https://{s}.tile.opentopomap.org/{{z}}/{{x}}/{{y}}.png" for s in "abc"),
        17,
        "image/png",
    ),
    "pistes": Upstream(("https://tiles.opensnowmap.org/pistes/{z}/{x}/{y}.png",), 18, "image/png"),
    # Satellite imagery for the Satellite style; `labels` draws place names and borders
    # over it.
    "sat": Upstream(
        (
            "https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/"
            "tile/{z}/{y}/{x}",
        ),
        18,
        "image/jpeg",
    ),
    # Vector tiles of OpenStreetMap (OpenMapTiles' layers) for the names and borders over
    # imagery, drawn in the browser, so county lines can be left out (Esri's label
    # pictures had them baked in).
    "labels": Upstream(
        ("https://tiles.openfreemap.org/planet/20261115_080022_pt/{z}/{x}/{y}.pbf",),
        14,
        VECTOR,
        tilejson="https://tiles.openfreemap.org/planet",
    ),
    "esri": Upstream(
        (
            "https://server.arcgisonline.com/ArcGIS/rest/services/World_Topo_Map/MapServer/"
            "tile/{z}/{y}/{x}",
        ),
        19,
        "image/jpeg",
        fix_edges=True,
    ),
}

KEEP_DAYS = 45
TILEJSON_HOURS = 24  # how long a TileJSON's tile URL is used before asking again
MAX_TILE_BYTES = 2_000_000  # a real 256 px tile is well under this
UPSTREAM_AT_ONCE = 6


def repair_edges(data: bytes) -> bytes:
    """Copy the second-last row and column over Esri's lighter last ones."""
    im = Image.open(io.BytesIO(data)).convert("RGB")
    w, h = im.size
    im.paste(im.crop((0, h - 2, w, h - 1)), (0, h - 1))
    im.paste(im.crop((w - 2, 0, w - 1, h)), (w - 1, 0))
    out = io.BytesIO()
    im.save(out, "JPEG", quality=88)
    return out.getvalue()


def _write_atomic(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{threading.get_ident()}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def cache_bytes(root: Path) -> int:
    return sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) if root.exists() else 0


class TileCache:
    def __init__(
        self,
        root: Path,
        user_agent: str,
        client: httpx.Client | None = None,
        *,
        max_bytes: int | None = None,
        upstream: str = "",
    ) -> None:
        self.root = root
        self.upstream = upstream.rstrip("/")
        self.max_bytes = max_bytes
        self.client = client or httpx.Client(
            headers={"User-Agent": user_agent}, timeout=15, follow_redirects=True
        )
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()
        self._upstream = threading.BoundedSemaphore(UPSTREAM_AT_ONCE)
        self._size: int | None = None  # bytes on disk, counted on the first miss
        self._templates: dict[str, tuple[float, str]] = {}  # layer: (when asked, URL)

    def _path(self, layer: str, z: int, x: int, y: int) -> Path | None:
        up = UPSTREAMS.get(layer)
        if up is None or not (0 <= z <= up.max_zoom) or not (0 <= x < 2**z and 0 <= y < 2**z):
            return None
        return self.root / layer / str(z) / str(x) / str(y)

    def url(self, path: str, real: str) -> str:
        """Where to fetch a tile: `real`, or `path` on the stand-in upstream when one is set."""
        return f"{self.upstream}/{path}" if self.upstream else real

    def cached(self, layer: str, z: int, x: int, y: int) -> bool:
        path = self._path(layer, z, x, y)
        return path is not None and path.exists()

    def _store(self, path: Path, data: bytes) -> None:
        """Keep a fetched file unless the cache is full (the nightly prune makes room)."""
        with self._guard:
            if self._size is None:
                self._size = cache_bytes(self.root)
            if self.max_bytes is not None and self._size + len(data) > self.max_bytes:
                return
            self._size += len(data)
        _write_atomic(path, data)

    def fetch(self, url: str) -> bytes | None:
        """One upstream file, or None. Limits how many run at once and how big they get."""
        with self._upstream:
            try:
                r = self.client.get(url)
            except httpx.HTTPError:
                return None
        if r.status_code != 200 or len(r.content) > MAX_TILE_BYTES:
            return None
        return r.content

    @contextlib.contextmanager
    def _alone(self, key: str) -> Iterator[None]:
        """One at a time per key. The key's lock goes when it's done with, so the locks
        held are those in use, not one for every tile ever asked for."""
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())
        try:
            with lock:
                yield
        finally:
            with self._guard:
                if self._locks.get(key) is lock:
                    del self._locks[key]

    @staticmethod
    def _saved(path: Path) -> bytes | None:
        """A file from the cache, marked as used now (for pruning)."""
        try:
            os.utime(path)
            return path.read_bytes()
        except FileNotFoundError:
            return None

    def get(self, layer: str, z: int, x: int, y: int) -> tuple[bytes, str] | None:
        """The tile's bytes and media type, from the cache or upstream. None if it has none."""
        path = self._path(layer, z, x, y)
        if path is None:
            return None
        up = UPSTREAMS[layer]
        if self.upstream:
            url = f"{self.upstream}/{layer}/{z}/{x}/{y}"
        else:
            template = self._template(layer, up) if up.tilejson else up.urls[(x + y) % len(up.urls)]
            url = template.format(z=z, x=x, y=y)
        data = self.through_status(path, url, up.fix_edges, up.media_type)[0]
        return None if data is None else (data, up.media_type)

    def _template(self, layer: str, up: Upstream) -> str:
        """The tile URL a TileJSON names now, asked for once a day (and not again for an
        hour after a failure); the last one known, or `urls[0]`, meanwhile."""
        now = time.time()
        with self._guard:
            asked, url = self._templates.get(layer, (0.0, up.urls[0]))
        if now - asked < TILEJSON_HOURS * 3600 or up.tilejson is None:
            return url
        with self._alone(f"tilejson:{layer}"):
            with self._guard:
                asked, url = self._templates.get(layer, (0.0, up.urls[0]))
            if now - asked < TILEJSON_HOURS * 3600:
                return url
            fresh = url
            try:
                r = self.client.get(up.tilejson)
                got = r.json().get("tiles") if r.status_code == 200 else None
                if isinstance(got, list) and got and isinstance(got[0], str) and "{z}" in got[0]:
                    fresh = got[0]
                    asked = now
                else:
                    asked = now - (TILEJSON_HOURS - 1) * 3600
            except (httpx.HTTPError, ValueError):
                asked = now - (TILEJSON_HOURS - 1) * 3600
            with self._guard:
                self._templates[layer] = (asked, fresh)
            return fresh

    def through(self, path: Path, url: str, fix_edges: bool = False) -> bytes | None:
        """A file from the cache at `path`, else fetched from `url` (an image) and kept."""
        return self.through_status(path, url, fix_edges)[0]

    def through_status(
        self, path: Path, url: str, fix_edges: bool = False, media_type: str = "image/"
    ) -> tuple[bytes | None, int]:
        """As `through`, with the upstream's HTTP status (200 for a cached file, 0 when
        the upstream couldn't be reached), so "it has no such tile" (404) can be told
        apart from "it didn't answer". Images are checked to be images; vector tiles
        (`media_type` VECTOR) only to have come with a 200."""
        if (saved := self._saved(path)) is not None:
            return saved, 200
        # One upstream fetch per tile even when several requests arrive together.
        with self._alone(str(path.relative_to(self.root))):
            if (saved := self._saved(path)) is not None:
                return saved, 200
            with self._upstream:
                try:
                    r = self.client.get(url)
                except httpx.HTTPError:
                    return None, 0
            kind_ok = media_type == VECTOR or r.headers.get("content-type", "").startswith("image/")
            if r.status_code != 200 or not kind_ok or len(r.content) > MAX_TILE_BYTES:
                return None, r.status_code if r.status_code != 200 else 0
            data = r.content
            if fix_edges:
                with contextlib.suppress(OSError):  # keep the tile as it came
                    data = repair_edges(data)
            self._store(path, data)
        return data, 200


# ---- Recent satellite: NASA GIBS's daily VIIRS mosaic (docs/MAP-PLAN.md, B6) ------------
# (Sentinel-2 views are drawn by the worker and served from data/sat/views/.)


@dataclass(frozen=True)
class GibsLayer:
    matrix: str
    ext: str
    max_zoom: int
    media_type: str


GIBS_URL = "https://gibs.earthdata.nasa.gov/wmts/epsg3857/best"
GIBS_LAYERS = {
    "VIIRS_NOAA20_CorrectedReflectance_TrueColor": GibsLayer(
        "GoogleMapsCompatible_Level9", "jpeg", 9, "image/jpeg"
    ),
    "VIIRS_NOAA20_CorrectedReflectance_BandsM11-I2-I1": GibsLayer(
        "GoogleMapsCompatible_Level9", "jpeg", 9, "image/jpeg"
    ),
}
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _xy_ok(z: int, x: int, y: int) -> bool:
    n: int = 2**z
    return 0 <= x < n and 0 <= y < n


def gibs_path(
    cache: TileCache, layer: str, day: str, z: int, x: int, y: int, today: date | None = None
) -> Path | None:
    """Where a GIBS tile is cached; None unless it's a layer, day and tile the proxy serves."""
    g = GIBS_LAYERS.get(layer)
    if g is None or not DAY.fullmatch(day) or not (0 <= z <= g.max_zoom) or not _xy_ok(z, x, y):
        return None
    try:
        d = date.fromisoformat(day)
    except ValueError:
        return None
    today = today or datetime.now(UTC).date()
    if not (date(2015, 1, 1) <= d <= today + timedelta(days=1)):
        return None
    return cache.root / "gibs" / layer / day / str(z) / str(x) / str(y)


def gibs_tile(
    cache: TileCache, layer: str, day: str, z: int, x: int, y: int, today: date | None = None
) -> tuple[bytes, str] | None:
    """A tile of one of GIBS's daily layers for one day (not in the future)."""
    path = gibs_path(cache, layer, day, z, x, y, today)
    if path is None:
        return None
    g = GIBS_LAYERS[layer]
    real = f"{GIBS_URL}/{layer}/default/{day}/{g.matrix}/{z}/{y}/{x}.{g.ext}"
    data = cache.through(path, cache.url(f"gibs/{layer}/{day}/{z}/{x}/{y}", real))
    return None if data is None else (data, g.media_type)


GLYPHS = "https://demotiles.maplibre.org/font/{stack}/{range}.pbf"
FONTS = {"Open Sans Semibold", "Noto Sans Regular"}
GLYPH_RANGES = frozenset(f"{n}-{n + 255}" for n in range(0, 65536, 256))


def glyph_path(cache: TileCache, stack: str, rng: str) -> Path | None:
    """Where a range of a label font is cached; None unless it's a font the map uses and
    one of the 256 ranges MapLibre asks for ("0-255", "256-511" … "65280-65535")."""
    if stack not in FONTS or rng not in GLYPH_RANGES:
        return None
    return cache.root / "glyphs" / stack.replace(" ", "_") / f"{rng}.pbf"


def glyphs(cache: TileCache, stack: str, rng: str) -> bytes | None:
    """Map label fonts (MapLibre glyph ranges), cached like tiles."""
    path = glyph_path(cache, stack, rng)
    if path is None:
        return None
    if path.exists():
        return path.read_bytes()
    data = cache.fetch(GLYPHS.format(stack=stack.replace(" ", "%20"), range=rng))
    if data is None:
        return None
    cache._store(path, data)
    return data


def prune(
    root: Path,
    keep_days: int = KEEP_DAYS,
    now: float | None = None,
    max_bytes: int | None = None,
) -> int:
    """Remove tiles not asked for in `keep_days`, then the least recently used ones until
    the cache is under 90% of `max_bytes`. Returns how many went."""
    if not root.exists():
        return 0
    cutoff = (now or time.time()) - keep_days * 86400
    removed = 0
    kept: list[tuple[float, int, Path]] = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        st = p.stat()
        if st.st_mtime < cutoff or p.name.endswith(".tmp"):
            p.unlink(missing_ok=True)
            removed += 1
        else:
            kept.append((st.st_mtime, st.st_size, p))
    if max_bytes is not None:
        total = sum(size for _, size, _ in kept)
        for _, size, p in sorted(kept, key=lambda k: k[0]):
            if total <= max_bytes * 0.9:
                break
            p.unlink(missing_ok=True)
            total -= size
            removed += 1
    for d in sorted((d for d in root.rglob("*") if d.is_dir()), reverse=True):
        with contextlib.suppress(OSError):
            d.rmdir()  # only empty ones go
    return removed
