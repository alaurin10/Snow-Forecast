"""The daily check of the past days behind the chart (docs/PAST-DAY-PLAN.md, milestone 6).

Each run records, per band, every finished day or night half of the past it served: the
water it showed, what the model alone said, and the half's least certain source. Once a
day the worker checks the halves at least CHECK_AFTER_H old against a nearby SNOTEL
station that didn't make them (never the location's own): the nearest within
CHECK_KM of the band and CHECK_M of its height. The Status page shows the last two weeks
by source. A station isn't the band's spot, so both errors carry some of that distance;
what matters is whether the served past is closer than the model's.
"""

from __future__ import annotations

import logging
import sqlite3
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping
from datetime import datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from snowwatch.analysis.past import halves, lowest_source, station_water
from snowwatch.doc import Snapshot
from snowwatch.geo import haversine_km
from snowwatch.models import Location
from snowwatch.sources import snotel
from snowwatch.stations import MapStation
from snowwatch.store import repo

log = logging.getLogger("snowwatch.pastcheck")

CHECK_KM = 30.0
CHECK_M = 500.0
CHECK_AFTER_H = 3  # a half is checked once its station hours are surely in
SUMMARY_DAYS = 14
WET_MM = 2.0  # a half counts in the summary when any of the three has this much


def halves_for(loc: Location, snap: Snapshot) -> list[dict[str, Any]]:
    """A snapshot's finished past halves, per band, as rows for `past_check`."""
    tz = ZoneInfo(snap.location.tz)
    rows = []
    for band_meta, band in zip(loc.bands, snap.bands, strict=False):
        past, src = band.past, band.past_src
        alone = src.model_mm if src is not None else []
        if past is None or src is None or len(alone) != len(past.t):
            continue
        idx = {int(datetime.fromisoformat(t).timestamp()): k for k, t in enumerate(past.t)}
        if not idx:
            continue
        first, last = min(idx), max(idx)
        for s, e in halves(first - 86400, last + 86400, tz):
            hours = list(range(s + 3600, e + 1, 3600))
            if not all(h in idx for h in hours):
                continue
            ks = [idx[h] for h in hours]
            served = [past.water_mm[k] for k in ks]
            model = [alone[k] for k in ks]
            rows.append(
                {
                    "band": band.band,
                    "half_end": e,
                    "hours": len(hours),
                    "served_mm": None
                    if any(v is None for v in served)
                    else round(sum(v or 0.0 for v in served), 2),
                    "model_mm": None
                    if any(v is None for v in model)
                    else round(sum(v or 0.0 for v in model), 2),
                    "source": lowest_source([src.water[k] for k in ks]),
                    "lat": band_meta.lat,
                    "lon": band_meta.lon,
                    "elev_m": band_meta.elev_m,
                }
            )
    return rows


def check_station(
    stations: Iterable[MapStation], own: str | None, lat: float, lon: float, elev_m: float
) -> MapStation | None:
    """The nearest SNOTEL station close enough to check a band, never its own."""
    near = [
        (d, s)
        for s in stations
        if s.network == "snotel"
        and s.id != own
        and s.elev_m is not None
        and abs(s.elev_m - elev_m) <= CHECK_M
        and (d := haversine_km(lat, lon, s.lat, s.lon)) <= CHECK_KM
    ]
    return min(near, key=lambda x: x[0])[1] if near else None


def check(
    conn: sqlite3.Connection,
    locations: Mapping[str, Location],
    stations: list[MapStation],
    hours_of: Callable[[str, int, int], Any],
    now: datetime,
) -> int:
    """Check the halves due. `hours_of(triplet, start, end)` gives AWDB's hourly answer.
    Returns how many halves got a measurement."""
    due = repo.pending_past_checks(conn, int(now.timestamp()) - CHECK_AFTER_H * 3600)
    groups: dict[tuple[str, float, float, float], list[sqlite3.Row]] = defaultdict(list)
    for r in due:
        groups[(r["location_id"], r["lat"], r["lon"], r["elev_m"])].append(r)
    answers: dict[str, dict[str, dict[int, float]] | None] = {}
    done: list[dict[str, Any]] = []
    measured = 0
    for (loc_id, lat, lon, elev), rows in groups.items():
        loc = locations.get(loc_id)
        st = check_station(stations, loc.snotel if loc else None, lat, lon, elev)
        if st is None or loc is None or loc.country != "US":
            done += [_row(r, "", None) for r in rows]
            continue
        if st.id not in answers:
            start = min(r["half_end"] - r["hours"] * 3600 for r in rows) - 2 * 3600
            end = max(r["half_end"] for r in rows) + 2 * 3600
            try:
                blob = hours_of(st.id, start, end)
                january = ZoneInfo(loc.tz or "America/Los_Angeles").utcoffset(datetime(2026, 1, 15))
                offset = january.total_seconds() / 3600 if january is not None else -8.0
                answers[st.id] = snotel.hourly_readings(blob, offset) if blob else None
            except Exception as err:  # tried again tomorrow
                log.warning("past check: %s unavailable: %s", st.id, err)
                continue
        got = answers[st.id]
        if got is None:
            continue
        for r in rows:
            a, b = r["half_end"] - r["hours"] * 3600, r["half_end"]
            mm = station_water(got["PREC"], got["WTEQ"], a, b, got["SNWD"], got["TOBS"])
            measured += mm is not None
            done.append(_row(r, st.id, mm))
    if done:
        repo.set_past_checks(conn, done)
    return measured


def _row(r: sqlite3.Row, station: str, mm: float | None) -> dict[str, Any]:
    return {
        "location_id": r["location_id"],
        "band": r["band"],
        "half_end": r["half_end"],
        "station": station,
        "measured_mm": None if mm is None else round(mm, 2),
    }


def summary(
    conn: sqlite3.Connection, now: datetime, days: int = SUMMARY_DAYS
) -> list[dict[str, Any]]:
    """By source: halves checked, and the served past's and the model's bias and mean error
    against the checking stations, over the last `days`."""
    since = int((now - timedelta(days=days)).timestamp())
    try:
        rows = repo.past_check_rows(conn, since)
    except sqlite3.OperationalError:  # not migrated yet
        return []
    by: dict[str, list[tuple[float, float, float]]] = defaultdict(list)
    for r in rows:
        served, model, obs = r["served_mm"], r["model_mm"], r["measured_mm"]
        if served is None or model is None or obs is None:
            continue
        if max(served, model, obs) >= WET_MM:
            by[r["source"] or "mdl"].append((served, model, obs))
    out = []
    for source in ("stn", "obs", "mdl"):
        got = by.get(source)
        if not got:
            continue
        obs_total = sum(o for _, _, o in got)

        def bias(
            k: int, g: list[tuple[float, float, float]] = got, t: float = obs_total
        ) -> float | None:
            return None if t <= 0 else round((sum(x[k] for x in g) - t) / t * 100)

        out.append(
            {
                "source": source,
                "halves": len(got),
                "served_mae_mm": round(sum(abs(s - o) for s, _, o in got) / len(got), 1),
                "model_mae_mm": round(sum(abs(m - o) for _, m, o in got) / len(got), 1),
                "served_bias_pct": bias(0),
                "model_bias_pct": bias(1),
            }
        )
    return out
