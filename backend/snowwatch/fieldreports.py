"""Which field reports belong to a location: those near it, and those elsewhere in its
avalanche zone.

Read from the files the worker keeps for the map (observations.py, nwac_obs.py and
avalanche_zones.py). The API groups a location's reports this way for its Webcams and
Backcountry tabs; a forecast run asks only whether there are photos, so the location's page
knows from the start whether it has a Webcams tab.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any, Literal

from snowwatch import avalanche_zones as zones
from snowwatch import observations
from snowwatch.geo import bbox, contains, haversine_km
from snowwatch.models import Location
from snowwatch.observations import ObsOut, ObsProps
from snowwatch.settings import Settings

# Reports farther than this aren't looked at, even in the same avalanche zone.
NEARBY_KM = 60.0
# "Near" a location: within this distance and closer to it than to any other location;
# farther ones only if in the same avalanche zone (and NEARBY_KM).
NEAR_KM = 20.0

Group = Literal["near", "zone"]
# A saved location's id and where it is (its middle elevation).
Place = tuple[str, float, float]


def cached[T](
    cache: dict[str, tuple[float, T | None]], path: Path, read: Callable[[Path], T | None]
) -> T | None:
    """A file parsed once per change (its modification time), or None while it is missing."""
    try:
        mtime = path.stat().st_mtime
    except OSError:
        return None
    hit = cache.get(str(path))
    if hit is None or hit[0] != mtime:
        hit = (mtime, read(path))
        cache[str(path)] = hit
    return hit[1]


# Each avalanche zone's id, name, outline and its box, from the map's zones file.
ZoneIndex = list[tuple[str, str, dict[str, Any], tuple[float, float, float, float]]]
_zone_index_cache: dict[str, tuple[float, ZoneIndex | None]] = {}
_obs_cache: dict[str, tuple[float, ObsOut | None]] = {}


def clear_caches() -> None:
    _zone_index_cache.clear()
    _obs_cache.clear()


def read_zone_index(path: Path) -> ZoneIndex | None:
    data = zones.read_zones(path)
    if data is None:
        return None
    out: ZoneIndex = []
    for f in data.get("features") or []:
        geom = f.get("geometry") if isinstance(f, dict) else None
        box = bbox(geom) if isinstance(geom, dict) else None
        if geom is None or box is None:
            continue
        doc = (f.get("properties") or {}).get("doc") or {}
        out.append((str(f.get("id")), str(doc.get("zone") or ""), geom, box))
    return out


def zone_index(settings: Settings) -> ZoneIndex:
    return cached(_zone_index_cache, settings.zones_path, read_zone_index) or []


def zone_at(index: ZoneIndex, lat: float, lon: float) -> str | None:
    """The id of the avalanche zone the point is in ("nac:3023"), or None."""
    for zid, _, geom, (w, s, e, n) in index:
        if w <= lon <= e and s <= lat <= n and contains(geom, lat, lon):
            return zid
    return None


def zone_of(loc: Location) -> str | None:
    """A US location's own avalanche zone; Canadian ones are looked up by point."""
    avy = loc.avy
    return f"nac:{avy.zone_id}" if avy and avy.provider == "nac" and avy.zone_id else None


def place_of(loc: Location) -> Place:
    mid = loc.band("mid")
    return loc.id, mid.lat, mid.lon


def recent(settings: Settings) -> ObsOut | None:
    """Avalanche Canada's reports and NWAC's observations together, newest first."""
    return observations.merge(
        cached(_obs_cache, settings.obs_path, observations.read),
        cached(_obs_cache, settings.nwac_obs_path, observations.read),
    )


def around(obs: ObsOut | None, lat: float, lon: float) -> list[tuple[ObsProps, float, Place]]:
    """The reports within NEARBY_KM of a point: each with its distance and where it is."""
    out = []
    for f in obs.features if obs else []:
        xy = f.geometry.get("coordinates") or []
        if len(xy) < 2:
            continue
        r_lat, r_lon = float(xy[1]), float(xy[0])
        km = round(haversine_km(lat, lon, r_lat, r_lon), 1)
        if km <= NEARBY_KM:
            out.append((f.properties, km, (f.properties.id, r_lat, r_lon)))
    return out


def group_of(
    loc_id: str,
    loc_zone: str | None,
    report: ObsProps,
    km: float,
    at: Place,
    others: Sequence[Place],
    index: ZoneIndex,
) -> Group | None:
    """Whether a report `km` away is near the location, elsewhere in its avalanche zone, or
    neither. `others` is every location, so a report near several goes to the closest."""
    _, lat, lon = at
    if km <= NEAR_KM:
        nearest = min(others, key=lambda o: haversine_km(o[1], o[2], lat, lon), default=None)
        if nearest is None or nearest[0] == loc_id:
            return "near"
    if loc_zone and (report.zone or zone_at(index, lat, lon)) == loc_zone:
        return "zone"
    return None


def has_photos(settings: Settings, loc: Location, others: Sequence[Place]) -> bool:
    """Whether the location's Webcams tab has recent field photos to show."""
    obs = recent(settings)
    if obs is None:
        return False
    here = place_of(loc)
    index = zone_index(settings)
    zone = zone_of(loc) or zone_at(index, here[1], here[2])
    return any(
        report.photos and group_of(loc.id, zone, report, km, at, others, index)
        for report, km, at in around(obs, here[1], here[2])
    )
