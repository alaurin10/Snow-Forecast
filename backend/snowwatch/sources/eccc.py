"""Environment and Climate Change Canada's daily climate records, from MSC GeoMet's OGC
API (api.weather.gc.ca, collection `climate-daily`). Licence: Open Government Licence –
Canada.

Used for weather stations on the mountain itself (docs/OBSERVED-PLAN.md), such as the
climate station at Whistler's Roundhouse: each day's snowfall and rain as the observer
recorded them, the snow on the ground and the day's low and high. ECCC publishes a day's
record a day or two after it ends, so the newest days are often missing; a missing value
stays missing (never zero).
"""

from __future__ import annotations

from datetime import date
from typing import Any

from snowwatch.doc import MountainDay
from snowwatch.sources.base import Request

BASE = "https://api.weather.gc.ca/collections/climate-daily/items"
SOURCE = "eccc"
NETWORK = "Environment Canada"
STATION_PAGE = "https://climate.weather.gc.ca/climate_data/daily_data_e.html?StationID={id}"
# A flag that means the value isn't there ("M" missing). "T" (a trace) keeps its value,
# which ECCC gives as 0; "E" (estimated) keeps its value too.
_MISSING = {"M"}


def daily_request(climate_id: str, begin: date, end: date) -> Request:
    return Request(
        f"eccc_daily_{climate_id}",
        SOURCE,
        BASE,
        {
            "f": "json",
            "CLIMATE_IDENTIFIER": climate_id,
            "datetime": f"{begin.isoformat()}/{end.isoformat()}",
            "sortby": "LOCAL_DATE",
            "limit": "100",
        },
    )


def _value(p: dict[str, Any], name: str) -> float | None:
    v = p.get(name)
    if v is None or p.get(f"{name}_FLAG") in _MISSING:
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def parse_daily(blob: Any) -> tuple[list[MountainDay], dict[str, Any]]:
    """The station's days, oldest first, and what the records say about the station (its
    name, where it is and its ECCC station number). Days with nothing recorded at all
    are dropped: ECCC lists the days it hasn't published yet as empty records."""
    feats = blob.get("features") if isinstance(blob, dict) else None
    days: dict[str, MountainDay] = {}
    meta: dict[str, Any] = {}
    for f in feats if isinstance(feats, list) else []:
        p = f.get("properties") if isinstance(f, dict) else None
        if not isinstance(p, dict) or not isinstance(p.get("LOCAL_DATE"), str):
            continue
        day = MountainDay(
            date=p["LOCAL_DATE"][:10],
            new_snow_cm=_value(p, "TOTAL_SNOW"),
            rain_mm=_value(p, "TOTAL_RAIN"),
            precip_mm=_value(p, "TOTAL_PRECIPITATION"),
            depth_cm=_value(p, "SNOW_ON_GROUND"),
            tmin_c=_value(p, "MIN_TEMPERATURE"),
            tmax_c=_value(p, "MAX_TEMPERATURE"),
        )
        if all(v is None for k, v in day.model_dump().items() if k != "date"):
            continue
        days[day.date] = day
        if not meta:
            coords = (f.get("geometry") or {}).get("coordinates") or []
            meta = {
                "name": p.get("STATION_NAME"),
                "stn_id": p.get("STN_ID"),
                "lon": coords[0] if len(coords) == 2 else None,
                "lat": coords[1] if len(coords) == 2 else None,
            }
    return [days[d] for d in sorted(days)], meta


def station_url(stn_id: Any) -> str | None:
    """The station's daily data on ECCC's climate site, when its number is known."""
    return STATION_PAGE.format(id=int(stn_id)) if isinstance(stn_id, int) else None


def nice_name(name: str | None) -> str | None:
    """'WHISTLER - NESTERS' → 'Whistler - Nesters' (ECCC names are in capitals)."""
    if not name:
        return None
    return " ".join(w.capitalize() if w.isupper() else w for w in name.split())
