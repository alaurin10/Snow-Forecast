"""Weather stations on the mountain, found for every location (docs/OBSERVED-PLAN.md).

The Observed tab leads with what was measured on the mountain itself, at its own
elevations. Rather than a hand-made list, each run looks for stations in the networks
Snow Watch reads without a key:

- NRCS SNOTEL and BC River Forecast Centre snow pillows (the `snotel_stations` table the
  lookups keep): hourly depth sensors; new snow is how much deeper the snow got.
- Environment Canada's daily climate records (Canada): an observer's snowfall, rain and
  snow on the ground, or an automatic station's precipitation and temperatures.
- NOAA's cooperative observers via ACIS (US): snowfall on a board, depth, precipitation.

A station counts as on the mountain when it's within `NEAR_KM` of the resort and between
`BEYOND_M` below its base and `BEYOND_M` above its summit; a station that can't be placed
(no elevation) never counts. Up to `MAX_STATIONS` are kept, one nearest each of the
location's elevations first. `config/resort-stations.yaml` adds stations by hand; those
are always kept.
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from datetime import date, timedelta
from itertools import pairwise
from typing import TYPE_CHECKING, Any, Literal

from snowwatch.doc import MountainDay, SnotelDay
from snowwatch.geo import haversine_km
from snowwatch.models import Location
from snowwatch.sources import bc_asws
from snowwatch.sources.base import Request
from snowwatch.sources.eccc import nice_name

if TYPE_CHECKING:
    from snowwatch.config import MountainRef

NEAR_KM = 10.0  # a station farther than this from every band point isn't on the mountain
BEYOND_M = 200.0  # nor one this far below the base or above the summit
BAND_M = 250.0  # within this of a band's elevation, a station is named after it
MAX_STATIONS = 4
SEARCH_DEG = 0.15  # half the side of the box candidates are listed in (wider than NEAR_KM)
SAME_KM, SAME_M = 1.5, 50.0  # closer than both: the same spot, one station kept
ACTIVE_DAYS = 45  # a station with no record this recent is left out

Network = Literal["snotel", "bc", "eccc", "acis"]
NETWORK_NAMES: dict[str, str] = {
    "snotel": "NRCS SNOTEL",
    "bc": bc_asws.NETWORK,
    "eccc": "Environment Canada",
    "acis": "NOAA cooperative observers",
}
ECCC_STATIONS = "https://api.weather.gc.ca/collections/climate-stations/items"
SNOTEL_SITE = "https://wcc.sc.egov.usda.gov/nwcc/site?sitenum={id}"


@dataclass(frozen=True)
class Candidate:
    network: Network
    id: str
    name: str
    lat: float
    lon: float
    elev_m: float | None
    distance_km: float | None = None
    band: str | None = None
    listed: bool = False  # from config/resort-stations.yaml: always kept

    def key(self) -> str:
        """The response name its records are kept under."""
        return f"mtn_{self.network}_{self.id.replace(':', '_')}"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, Any]) -> Candidate:
        return cls(**{k: d[k] for k in cls.__dataclass_fields__ if k in d})


def box(loc: Location) -> tuple[float, float, float, float]:
    """South, west, north, east around the location's band points."""
    lats = [b.lat for b in loc.bands]
    lons = [b.lon for b in loc.bands]
    return (
        min(lats) - SEARCH_DEG,
        min(lons) - SEARCH_DEG,
        max(lats) + SEARCH_DEG,
        max(lons) + SEARCH_DEG,
    )


def place(loc: Location, c: Candidate) -> Candidate | None:
    """The candidate with its distance and nearest band, if it's on the mountain."""
    if c.elev_m is None:
        return None
    km = min(haversine_km(b.lat, b.lon, c.lat, c.lon) for b in loc.bands)
    elevs = [b.elev_m for b in loc.bands]
    if km > NEAR_KM or not (min(elevs) - BEYOND_M <= c.elev_m <= max(elevs) + BEYOND_M):
        return None
    near = min(loc.bands, key=lambda b: abs(b.elev_m - (c.elev_m or 0)))
    band = near.band if abs(near.elev_m - c.elev_m) <= BAND_M else None
    return replace(c, distance_km=round(km, 1), band=band)


def choose(loc: Location, candidates: Iterable[Candidate]) -> list[Candidate]:
    """The stations to show, highest first: every listed one, then the closest in height
    to each band, then the nearest, up to MAX_STATIONS."""
    seen: set[tuple[str, str]] = set()
    listed: list[Candidate] = []
    placed: list[Candidate] = []
    for c in candidates:
        if (c.network, c.id) in seen:
            continue
        if c.listed:
            seen.add((c.network, c.id))
            listed.append(c)
            continue
        p = place(loc, c)
        if p is not None:
            seen.add((c.network, c.id))
            placed.append(p)
    picks = list(listed)

    def same_spot(c: Candidate) -> bool:
        """One of two stations at the same spot (an airport's manual and automatic)."""
        return any(
            haversine_km(c.lat, c.lon, p.lat, p.lon) <= SAME_KM
            and abs((c.elev_m or 0) - (p.elev_m or 0)) <= SAME_M
            for p in picks
        )

    def fits() -> bool:
        return len(picks) < MAX_STATIONS

    for b in sorted(loc.bands, key=lambda b: -b.elev_m):
        if not fits() or any(p.band == b.band for p in picks):
            continue
        here = [c for c in placed if c.band == b.band and c not in picks and not same_spot(c)]
        if here:
            picks.append(min(here, key=lambda c: (abs(c.elev_m - b.elev_m), c.distance_km)))  # type: ignore[operator]
    for c in sorted(placed, key=lambda c: c.distance_km or 0):
        if fits() and c not in picks and not same_spot(c):
            picks.append(c)
    return sorted(picks, key=lambda c: -(c.elev_m or 0))


# ---- Candidates from each network ------------------------------------------------------


def listed(loc: Location, ref: MountainRef) -> Candidate:
    """A station from config/resort-stations.yaml: kept as its band says, wherever it is
    (its position comes with its records)."""
    b = loc.band(ref.band)
    return Candidate(
        network=ref.network,
        id=ref.id,
        name=ref.id,
        lat=b.lat,
        lon=b.lon,
        elev_m=ref.elev_m,
        band=ref.band,
        listed=True,
    )


def nearby_rows(conn: sqlite3.Connection, loc: Location) -> list[dict[str, Any]]:
    """SNOTEL stations and BC snow pillows in the location's box, from the lookups."""
    s, w, n, e = box(loc)
    rows = conn.execute(
        "SELECT triplet, name, lat, lon, elev_m FROM snotel_stations "
        "WHERE lat BETWEEN ? AND ? AND lon BETWEEN ? AND ?",
        (s, n, w, e),
    ).fetchall()
    return [dict(r) for r in rows]


def table_candidates(rows: Iterable[Mapping[str, Any]]) -> list[Candidate]:
    out = []
    for r in rows:
        t = str(r["triplet"])
        net: Network | None = (
            "snotel" if t.endswith(":SNTL") else "bc" if bc_asws.is_bc(t) else None
        )
        if net is None:
            continue
        out.append(
            Candidate(
                network=net,
                id=t,
                name=str(r["name"]),
                lat=float(r["lat"]),
                lon=float(r["lon"]),
                elev_m=None if r["elev_m"] is None else float(r["elev_m"]),
            )
        )
    return out


def bc_on_mountain(loc: Location, rows: Iterable[Mapping[str, Any]]) -> list[str]:
    """The BC snow pillows on the mountain, so the run's BC download includes them."""
    return [c.id for c in table_candidates(rows) if c.network == "bc" and place(loc, c)]


def eccc_stations_request(loc: Location) -> Request:
    s, w, n, e = box(loc)
    return Request(
        "eccc_stations",
        "eccc",
        ECCC_STATIONS,
        {"f": "json", "bbox": f"{w:.3f},{s:.3f},{e:.3f},{n:.3f}", "limit": "500"},
    )


def eccc_candidates(blob: Any, since: date) -> list[Candidate]:
    """Environment Canada climate stations with a daily record since `since`."""
    feats = blob.get("features") if isinstance(blob, dict) else None
    out = []
    for f in feats if isinstance(feats, list) else []:
        p = f.get("properties") if isinstance(f, dict) else None
        coords = (f.get("geometry") or {}).get("coordinates") if isinstance(f, dict) else None
        if not isinstance(p, dict) or not isinstance(coords, list) or len(coords) < 2:
            continue
        last = p.get("DLY_LAST_DATE")
        cid = p.get("CLIMATE_IDENTIFIER")
        if not isinstance(last, str) or last[:10] < since.isoformat() or not cid:
            continue
        try:
            elev = float(p["ELEVATION"]) if p.get("ELEVATION") is not None else None
        except (TypeError, ValueError):
            elev = None
        out.append(
            Candidate(
                network="eccc",
                id=str(cid),
                name=nice_name(p.get("STATION_NAME")) or str(cid),
                lat=float(coords[1]),
                lon=float(coords[0]),
                elev_m=elev,
            )
        )
    return out


def acis_candidates(stations: Sequence[Mapping[str, Any]]) -> list[Candidate]:
    return [
        Candidate(
            network="acis",
            id=str(s["id"]),
            name=nice_name(str(s["name"])) or str(s["id"]),
            lat=float(s["lat"]),
            lon=float(s["lon"]),
            elev_m=float(s["elev_m"]),
        )
        for s in stations
    ]


# ---- A depth sensor's readings as days -------------------------------------------------

GAUGE_FAULT_MM = -5.0  # a bigger drop in a gauge's season total is a reset, not a day


def sensor_days(rows: Sequence[SnotelDay], gauge: bool) -> list[MountainDay]:
    """Start-of-day readings (SNOTEL's or a BC pillow's) as days: the snow that fell is how
    much deeper it was the next morning (never negative); the water is the gauge's catch,
    or without a gauge (BC pillows, some with no depth sensor) how much water the
    snowpack gained. The last reading starts a day not over yet: no day of its own."""
    out = []
    for d, n in pairwise(rows):
        if date.fromisoformat(n.date) != date.fromisoformat(d.date) + timedelta(days=1):
            continue  # a reading missing between them: no day can be told
        new = (
            None
            if d.depth_cm is None or n.depth_cm is None
            else round(max(0.0, n.depth_cm - d.depth_cm), 1)
        )
        a, b = (d.precip_mm, n.precip_mm) if gauge else (d.swe_mm, n.swe_mm)
        caught = None if a is None or b is None else b - a
        day = MountainDay(
            date=d.date,
            new_snow_cm=new,
            rain_mm=None,
            precip_mm=None
            if caught is None or caught < GAUGE_FAULT_MM
            else round(max(0.0, caught), 1),
            depth_cm=None if d.depth_cm is None else round(d.depth_cm, 1),
            tmin_c=None if d.tmin_c is None else round(d.tmin_c, 1),
            tmax_c=None if d.tmax_c is None else round(d.tmax_c, 1),
        )
        if any(v is not None for k, v in day.model_dump().items() if k != "date"):
            out.append(day)
    return out


def snotel_url(triplet: str) -> str:
    return SNOTEL_SITE.format(id=triplet.split(":")[0])
