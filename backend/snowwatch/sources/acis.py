"""NOAA's Applied Climate Information System (ACIS, data.rcc-acis.org): daily records of
the US climate networks, no key. Used for stations on the mountain that SNOTEL doesn't
cover (docs/OBSERVED-PLAN.md): NWS cooperative observers (COOP) and CoCoRaHS volunteers,
who measure each day's snowfall on a board, the snow on the ground and the precipitation.

Values arrive in inches and °F. "M" is missing, "T" a trace (kept as 0), and a value with
an "A" after it is the total of several days (an observer away), which can't be put on
one day, so it's dropped.
"""

from __future__ import annotations

import json
from datetime import date
from typing import Any

from snowwatch.doc import MountainDay
from snowwatch.sources.base import Request

BASE = "https://data.rcc-acis.org"
SOURCE = "acis"
NETWORK = "NOAA cooperative observers"
ELEMS = "snow,snwd,pcpn,mint,maxt"
GHCN = "6"  # ACIS's code for GHCN-Daily ids, which every station here has
SNOTEL_GHCN = "USS0"  # SNOTEL's GHCN ids; Snow Watch reads those from NRCS itself


def meta_request(box: tuple[float, float, float, float], begin: date, end: date) -> Request:
    """Stations in a box (south, west, north, east) that measured snowfall between the dates."""
    s, w, n, e = box
    params = {
        "bbox": f"{w:.3f},{s:.3f},{e:.3f},{n:.3f}",
        "elems": "snow",
        "meta": "name,sids,ll,elev,valid_daterange",
        "sdate": begin.isoformat(),
        "edate": end.isoformat(),
    }
    return Request("acis_meta", SOURCE, f"{BASE}/StnMeta", {"params": json.dumps(params)})


def parse_meta(blob: Any, since: date) -> list[dict[str, Any]]:
    """Stations with a snowfall record up to at least `since`, not SNOTEL: id, name, lat,
    lon, elev_m."""
    out = []
    for m in (blob or {}).get("meta") or [] if isinstance(blob, dict) else []:
        if not isinstance(m, dict):
            continue
        sids = [str(s).rsplit(" ", 1) for s in m.get("sids") or []]
        ghcn = next((s[0] for s in sids if len(s) == 2 and s[1] == GHCN), None)
        ll, elev = m.get("ll"), m.get("elev")
        ranges = m.get("valid_daterange") or []
        last = (
            ranges[0][1] if ranges and isinstance(ranges[0], list) and len(ranges[0]) == 2 else ""
        )
        if not sids or (ghcn or "").startswith(SNOTEL_GHCN):
            continue
        if not isinstance(ll, list) or len(ll) != 2:
            continue
        if not isinstance(last, str) or last < since.isoformat() or elev is None:
            continue
        # Its GHCN id (USC00453859, US1WAKG0143) is unique across the networks.
        sid = ghcn or sids[0][0]
        out.append(
            {
                "id": sid,
                "name": str(m.get("name") or sid),
                "lat": float(ll[1]),
                "lon": float(ll[0]),
                "elev_m": round(float(elev) * 0.3048),
            }
        )
    return out


def daily_request(sid: str, begin: date, end: date) -> Request:
    params = {
        "sid": sid,
        "sdate": begin.isoformat(),
        "edate": end.isoformat(),
        "elems": ELEMS,
        "meta": "name,ll,elev",
    }
    return Request(f"acis_daily_{sid}", SOURCE, f"{BASE}/StnData", {"params": json.dumps(params)})


def _num(v: Any) -> float | None:
    if not isinstance(v, str):
        return None
    v = v.strip()
    if v == "T":
        return 0.0
    if not v or v == "M" or v.endswith("A") or v.endswith("S"):
        return None
    try:
        return float(v)
    except ValueError:
        return None


def _c(f: float | None) -> float | None:
    return None if f is None else round((f - 32) * 5 / 9, 1)


def parse_daily(blob: Any) -> list[MountainDay]:
    """The station's days, oldest first; days with nothing recorded are dropped."""
    rows = blob.get("data") if isinstance(blob, dict) else None
    out = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, list) or len(r) < 6 or not isinstance(r[0], str):
            continue
        snow, depth, pcpn, tmin, tmax = (_num(v) for v in r[1:6])
        day = MountainDay(
            date=r[0][:10],
            new_snow_cm=None if snow is None else round(snow * 2.54, 1),
            rain_mm=None,
            precip_mm=None if pcpn is None else round(pcpn * 25.4, 1),
            depth_cm=None if depth is None else round(depth * 2.54, 1),
            tmin_c=_c(tmin),
            tmax_c=_c(tmax),
        )
        if any(v is not None for k, v in day.model_dump().items() if k != "date"):
            out.append(day)
    return out
