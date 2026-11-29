"""NRCS SNOTEL via the AWDB REST API. Values arrive in inches and °F."""

from __future__ import annotations

from collections.abc import Mapping
from datetime import UTC, date, datetime, timedelta
from typing import Any

from snowwatch.doc import Snotel, SnotelDay
from snowwatch.sources.base import Request

BASE = "https://wcc.sc.egov.usda.gov/awdbRestApi/services/v1"
SOURCE = "snotel"


def stations_request(state: str) -> Request:
    return Request(
        f"snotel_stations_{state}",
        SOURCE,
        f"{BASE}/stations",
        {
            "stationTriplets": f"*:{state}:SNTL",
            "returnForecastPointMetadata": "false",
            "returnReservoirMetadata": "false",
            "returnStationElements": "false",
        },
    )


def daily_request(triplet: str, begin: date, end: date) -> Request:
    return Request(
        "snotel_daily",
        SOURCE,
        f"{BASE}/data",
        {
            "stationTriplets": triplet,
            "elements": "SNWD,WTEQ,TOBS,PREC,TMIN,TMAX",
            "duration": "DAILY",
            "beginDate": begin.isoformat(),
            "endDate": end.isoformat(),
        },
    )


# Depth and temperature for the station card; snow water and the gauge's running total
# for the past days behind the chart (docs/PAST-DAY-PLAN.md), in the same request.
HOURLY_ELEMENTS = "SNWD,WTEQ,PREC,TOBS"


def hourly_request(triplet: str, begin: date, end: date) -> Request:
    return Request(
        "snotel_hourly",
        SOURCE,
        f"{BASE}/data",
        {
            "stationTriplets": triplet,
            "elements": HOURLY_ELEMENTS,
            "duration": "HOURLY",
            "beginDate": f"{begin.isoformat()} 00:00",
            "endDate": f"{end.isoformat()} 23:59",
        },
    )


IN_TO_CM = 2.54
IN_TO_MM = 25.4
FT_TO_M = 0.3048


def _f_to_c(f: float | None) -> float | None:
    return None if f is None else (f - 32) * 5 / 9


def start_of_day(reading_date: str) -> str:
    """The day a SNOTEL daily depth, snow water or precipitation total opens.

    AWDB dates each daily value by the day it closes: the value for 14 Nov is the
    midnight reading that ends it (the hourly reading at 15 Nov 00:00, local standard
    time). Snow Watch's days hold the reading at the start of the day, as the BC
    network's do, so the value moves to the next date. Without this, each day's new
    snow (tomorrow's depth − today's) was the next day's.
    """
    return (date.fromisoformat(reading_date[:10]) + timedelta(days=1)).isoformat()


def _series(blob: list[dict[str, Any]], element: str) -> list[tuple[str, float | None]]:
    for station in blob or []:
        for d in station.get("data", []):
            if d.get("stationElement", {}).get("elementCode") == element:
                return [(v["date"], v.get("value")) for v in d.get("values", [])]
    return []


def _scale(v: float | None, k: float) -> float | None:
    return None if v is None else v * k


def parse_snotel(
    triplet: str,
    daily: list[dict[str, Any]],
    hourly: list[dict[str, Any]],
    station: Mapping[str, Any] | None = None,
) -> Snotel:
    """Observed depth and SWE (ported from `pull_snotel`), converted to metric.

    Depth, snow water, the season's precipitation and TOBS are midnight readings, moved
    to the day they open (`start_of_day`); the low and high are the day's own.
    """
    depth = dict(_series(daily, "SNWD"))
    swe = dict(_series(daily, "WTEQ"))
    tobs = dict(_series(daily, "TOBS"))
    prec = dict(_series(daily, "PREC"))
    tmin = {d[:10]: v for d, v in _series(daily, "TMIN")}
    tmax = {d[:10]: v for d, v in _series(daily, "TMAX")}
    dates = sorted(set(depth) | set(swe))
    rows = []
    for d in dates:
        day = start_of_day(d)
        rows.append(
            SnotelDay(
                date=day,
                depth_cm=_scale(depth.get(d), IN_TO_CM),
                swe_mm=_scale(swe.get(d), IN_TO_MM),
                temp_c=_f_to_c(tobs.get(d)),
                precip_mm=_scale(prec.get(d), IN_TO_MM),
                tmin_c=_f_to_c(tmin.get(day)),
                tmax_c=_f_to_c(tmax.get(day)),
            )
        )
    hv = [(t, v) for t, v in _series(hourly, "SNWD") if v is not None]

    def change(hours: int) -> float | None:
        if not hv:
            return None
        last = datetime.fromisoformat(hv[-1][0])
        prior = [v for t, v in hv if datetime.fromisoformat(t) <= last - timedelta(hours=hours)]
        return None if not prior else (hv[-1][1] - prior[-1]) * IN_TO_CM

    depth_now = (
        hv[-1][1] * IN_TO_CM
        if hv
        else next((r.depth_cm for r in reversed(rows) if r.depth_cm is not None), None)
    )
    meta: Mapping[str, Any] = station or {}
    elev_ft = meta.get("elevation")
    return Snotel(
        triplet=triplet,
        name=meta.get("name"),
        elev_m=None if elev_ft is None else float(elev_ft) * FT_TO_M,
        obs_time=hv[-1][0] if hv else None,
        depth_cm=depth_now,
        swe_mm=next((r.swe_mm for r in reversed(rows) if r.swe_mm is not None), None),
        change24_cm=change(24),
        change72_cm=change(72),
        daily=rows,
    )


def all_stations_request() -> Request:
    """Every SNOTEL station in every state (about 900), with location and elevation."""
    return Request(
        "snotel_stations_all",
        SOURCE,
        f"{BASE}/stations",
        {
            "stationTriplets": "*:*:SNTL",
            "returnForecastPointMetadata": "false",
            "returnReservoirMetadata": "false",
            "returnStationElements": "false",
        },
    )


def hourly_readings(blob: list[dict[str, Any]], utc_offset_h: float) -> dict[str, dict[int, float]]:
    """AWDB's hourly values as {element: {Unix time: value}}, metric: depth cm (SNWD),
    snow water mm (WTEQ), the gauge's running total mm (PREC), temperature °C (TOBS).

    AWDB stamps hourly values in the station's local *standard* time all year
    (`dataTimeZone`, e.g. -8 in the Pacific states), so `utc_offset_h` is that, not the
    location's offset on the day."""
    scale = {"SNWD": IN_TO_CM, "WTEQ": IN_TO_MM, "PREC": IN_TO_MM}
    out: dict[str, dict[int, float]] = {el: {} for el in ("SNWD", "WTEQ", "PREC", "TOBS")}
    for el, into in out.items():
        for stamp, v in _series(blob, el):
            if v is None:
                continue
            t = datetime.fromisoformat(stamp).replace(tzinfo=UTC) - timedelta(hours=utc_offset_h)
            into[int(t.timestamp())] = _f_to_c(v) if el == "TOBS" else v * scale[el]  # type: ignore[assignment]
    return out
