"""Snow on the ground at each elevation, by day (docs/OBSERVED-REDESIGN-PLAN.md, B3).

The analyses the map's depth layer draws: NOAA NOHRSC's SNODAS in the US (1 km, daily at
06 UTC, maps/sources/snodas.py) and Environment Canada's CaLDAS in Canada (2.5 km, through
GeoMet). The worker keeps each day's grid cropped to the map's box (`data/ground/`, a
compressed int16 in cm, KEEP_DAYS of them), and each round reads every location's
elevations from them into `loc-<id>.json`.

Every seeded location puts its three elevations at one point, so a band's depth can't be
the cell under that point. It is the median depth of the ground within RADIUS_KM of the
point (3 km for SNODAS, 6 km for CaLDAS's coarser cells) whose height is within BAND_M of
the band's, read from a fine terrain patch (~100 m pixels, Mapterhorn's tiles, kept on
disk), each pixel taking the depth of the cell it lies in. Where no ground is that close
in height, the nearest NEAR_SHARE of it in height is used.
"""

from __future__ import annotations

import contextlib
import json
import logging
import math
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from snowwatch.maps.geomet import Grid, Net

log = logging.getLogger("snowwatch.ground")

KEEP_DAYS = 10  # grids kept (8 mornings are shown)
SHOWN_DAYS = 8
RADIUS_KM = {"snodas": 3.0, "caldas": 6.0}  # CaLDAS's cells are 2.5 km
BAND_M = 150.0
NEAR_SHARE = 0.1
PATCH_KM = 7.0  # half the terrain patch's side
PATCH_PX = 140  # its pixels a side (~100 m)
PATCH_ZOOM = 11  # Mapterhorn zoom read for it (~75 m a pixel at 47°N)
MISSING = -1
CALDAS = "CaLDAS-NSRPS_2.5km_SnowDepth"  # metres
Box = tuple[float, float, float, float]  # south, west, north, east
Source = str  # "snodas" | "caldas"


@dataclass(frozen=True)
class DepthGrid:
    """Depth (cm, int16; MISSING where none) on a lat/lon grid; row 0 the north edge."""

    data: np.ndarray
    lon0: float
    lat0: float
    dlon: float
    dlat: float

    def sample(self, lats: np.ndarray, lons: np.ndarray) -> np.ndarray:
        """Each point's cell (NaN off the grid or where it has no value)."""
        h, w = self.data.shape
        c = np.floor((lons - self.lon0) / self.dlon).astype(int)
        r = np.floor((self.lat0 - lats) / self.dlat).astype(int)
        ok = (c >= 0) & (c < w) & (r >= 0) & (r < h)
        out = np.full(lats.shape, np.nan, np.float32)
        v = self.data[r[ok], c[ok]].astype(np.float32)
        v[v == MISSING] = np.nan
        out[ok] = v
        return out


def crop(g: Grid, box: Box, scale: float) -> DepthGrid:
    """The box's part of a grid, its values times `scale` as whole cm (negatives and
    no-data as MISSING)."""
    s, w, n, e = box
    h, wd = g.data.shape
    r0 = max(0, int((g.lat0 - n) / g.dlat))
    r1 = min(h, int((g.lat0 - s) / g.dlat) + 1)
    c0 = max(0, int((w - g.lon0) / g.dlon))
    c1 = min(wd, int((e - g.lon0) / g.dlon) + 1)
    part = g.data[r0:r1, c0:c1].astype(np.float32)
    cm = np.where(np.isfinite(part) & (part >= 0) & (part < 1e5), np.round(part * scale), MISSING)
    return DepthGrid(
        cm.clip(MISSING, 32000).astype(np.int16),
        g.lon0 + c0 * g.dlon,
        g.lat0 - r0 * g.dlat,
        g.dlon,
        g.dlat,
    )


def path_for(folder: Path, src: Source, day: date) -> Path:
    return folder / f"{src}-{day:%Y%m%d}.npz"


def save(path: Path, g: DepthGrid) -> None:
    tmp = path.with_suffix(".tmp.npz")
    np.savez_compressed(tmp, data=g.data, geo=np.array([g.lon0, g.lat0, g.dlon, g.dlat]))
    tmp.replace(path)


def load(path: Path) -> DepthGrid | None:
    try:
        with np.load(path) as z:
            lon0, lat0, dlon, dlat = (float(v) for v in z["geo"])
            return DepthGrid(z["data"], lon0, lat0, dlon, dlat)
    except (OSError, ValueError, KeyError):
        return None


def kept(folder: Path, src: Source) -> dict[date, Path]:
    out: dict[date, Path] = {}
    for p in folder.glob(f"{src}-*.npz"):
        try:
            out[datetime.strptime(p.stem.split("-", 1)[1], "%Y%m%d").date()] = p
        except ValueError:
            continue
    return out


# ---- Fetching -------------------------------------------------------------------------


def refresh_snodas(folder: Path, box: Box, net: Net, today: date) -> int:
    """SNODAS's days not kept yet, back KEEP_DAYS. Returns how many were added."""
    from snowwatch.maps.sources import snodas

    folder.mkdir(parents=True, exist_ok=True)
    have = kept(folder, "snodas")
    added = 0
    for k in range(KEEP_DAYS):
        day = today - timedelta(days=k)
        if day in have:
            continue
        tar = snodas.fetch(net, f"{day:%Y%m%d}")
        g = snodas.depth_grid(tar) if tar else None
        if g is None:
            continue
        save(path_for(folder, "snodas", day), crop(g, box, 0.1))  # mm -> cm
        added += 1
    return added


def caldas_times(dims: dict[str, str]) -> list[int]:
    """The analyses GeoMet offers: CaLDAS is one analysis at a time ("t/t/PT0H"), the earlier
    ones kept as reference times (3-hourly, about a day and a half back), each valid at its
    reference time."""
    from snowwatch.maps.geomet import iso_ts, parse_times

    times = set(parse_times(dims.get("reference_time", "")))
    times |= set(parse_times(dims.get("time", "")))
    for key in ("time.default", "reference_time.default"):
        if dims.get(key):
            with contextlib.suppress(ValueError):
                times.add(iso_ts(dims[key]))
    return sorted(times)


def refresh_caldas(folder: Path, box: Box, net: Net) -> int:
    """CaLDAS's analyses GeoMet still offers, one a UTC day (its latest), not kept yet."""
    from snowwatch.maps.geomet import capabilities_dims, ts_iso, wcs_grid
    from snowwatch.maps.region import box_region

    folder.mkdir(parents=True, exist_ok=True)
    by_day: dict[date, int] = {}
    for t in caldas_times(capabilities_dims(net, CALDAS)):
        by_day[datetime.fromtimestamp(t, UTC).date()] = t
    have = kept(folder, "caldas")
    s, w, n, e = box
    region = box_region(s, w, n, e, 64)  # only its bounds are used
    added = 0
    for day, t in sorted(by_day.items())[-KEEP_DAYS:]:
        if day in have:
            continue
        g = wcs_grid(net, CALDAS, ts_iso(t), region, margin=0.1, ref=ts_iso(t))
        if g is None:
            continue
        save(path_for(folder, "caldas", day), crop(g, box, 100.0))  # m -> cm
        added += 1
    return added


def prune(folder: Path, today: date) -> None:
    for src in ("snodas", "caldas"):
        for day, p in kept(folder, src).items():
            if day < today - timedelta(days=KEEP_DAYS):
                p.unlink(missing_ok=True)


# ---- Terrain around a point -------------------------------------------------------------


@dataclass(frozen=True)
class Patch:
    lats: np.ndarray  # per pixel
    lons: np.ndarray
    elev: np.ndarray
    km: np.ndarray  # distance from the point


def patch(folder: Path, net: Net | None, lat: float, lon: float) -> Patch | None:
    """The ground's height around a point (kept on disk once fetched)."""
    from snowwatch.maps.region import box_region

    dlat = PATCH_KM / 111.32
    dlon = PATCH_KM / (111.32 * max(0.2, math.cos(math.radians(lat))))
    region = box_region(lat - dlat, lon - dlon, lat + dlat, lon + dlon, PATCH_PX)
    path = folder / "terrain" / f"{lat:.4f}_{lon:.4f}_{region.width}x{region.height}.npy"
    elev: np.ndarray | None
    try:
        elev = np.load(path)
    except (OSError, ValueError):
        elev = None
    if elev is None or elev.shape != (region.height, region.width):
        if net is None:
            return None
        from snowwatch.maps.elevation import build
        from snowwatch.maps.files import save_npy_file

        elev = build(net, region, z=PATCH_ZOOM)
        if elev is None:
            return None
        path.parent.mkdir(parents=True, exist_ok=True)
        save_npy_file(path, elev.astype(np.float32))
    lons1, lats1 = region.lonlats()
    lons, lats = np.meshgrid(lons1, lats1)
    km = np.hypot((lats - lat) * 111.32, (lons - lon) * 111.32 * math.cos(math.radians(lat)))
    return Patch(lats, lons, elev.astype(np.float32), km)


def band_depth(p: Patch, depth: np.ndarray, elev_m: float, radius_km: float = 3.0) -> float | None:
    """The median depth (cm) of the ground near the point at about the band's height."""
    near = (p.km <= radius_km) & np.isfinite(depth)
    if near.sum() < 3:
        return None
    dz = np.abs(p.elev - elev_m)
    pick = near & (dz <= BAND_M)
    if pick.sum() < 3:
        cut = np.quantile(dz[near], NEAR_SHARE)
        pick = near & (dz <= cut)
    return float(np.median(depth[pick]))


def series(
    folder: Path,
    src: Source,
    p: Patch,
    bands: Sequence[tuple[str, float]],
    days: Iterable[date],
) -> dict[str, list[dict[str, Any]]]:
    """Each band's depth on each day kept (oldest first): `{band: [{date, depth_cm, src}]}`."""
    have = kept(folder, src)
    out: dict[str, list[dict[str, Any]]] = {b: [] for b, _ in bands}
    for day in sorted(days):
        path = have.get(day)
        g = load(path) if path else None
        if g is None:
            continue
        depth = g.sample(p.lats, p.lons)
        for name, elev in bands:
            d = band_depth(p, depth, elev, RADIUS_KM[src])
            if d is not None:
                out[name].append({"date": day.isoformat(), "depth_cm": round(d, 1), "src": src})
    return out


def source_for(country: str) -> Source:
    return "caldas" if country == "CA" else "snodas"


def for_point(
    folder: Path,
    net: Net | None,
    country: str,
    lat: float,
    lon: float,
    bands: Sequence[tuple[str, float]],
    today: date,
) -> dict[str, list[dict[str, Any]]] | None:
    """A point's bands' depths over the last SHOWN_DAYS mornings, or None without data."""
    if not folder.exists():
        return None
    p = patch(folder, net, lat, lon)
    if p is None:
        return None
    days = [today - timedelta(days=k) for k in range(SHOWN_DAYS)]
    out = series(folder, source_for(country), p, bands, days)
    return out if any(out.values()) else None


# ---- The worker's round and the builds' reading ----------------------------------------


def location_path(folder: Path, loc_id: str) -> Path:
    return folder / f"loc-{loc_id}.json"


def refresh(
    folder: Path,
    box: Box,
    net: Net,
    locations: Iterable[Any],
    now: datetime | None = None,
    countries: Callable[[], set[str]] | None = None,
) -> int:
    """Fetch the days not kept, then write every location's bands. Returns grids added."""
    today = (now or datetime.now(UTC)).date()
    locs = list(locations)
    want = {loc.country for loc in locs} if countries is None else countries()
    added = 0
    if "US" in want:
        added += refresh_snodas(folder, box, net, today)
    if "CA" in want:
        added += refresh_caldas(folder, box, net)
    prune(folder, today)
    for loc in locs:
        mid = loc.band("mid")
        try:
            got = for_point(
                folder,
                net,
                loc.country,
                mid.lat,
                mid.lon,
                [(b.band, b.elev_m) for b in loc.bands],
                today,
            )
        except Exception:  # one location must never stop the rest
            log.exception("ground for %s failed", loc.id)
            continue
        path = location_path(folder, loc.id)
        if got is None:
            path.unlink(missing_ok=True)
            continue
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(got))
        tmp.replace(path)
    return added


def read_location(folder: Path, loc_id: str) -> dict[str, list[dict[str, Any]]] | None:
    try:
        got = json.loads(location_path(folder, loc_id).read_text())
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None
