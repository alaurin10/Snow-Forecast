"""Shared helpers for tests that use the captured live fixtures."""

from __future__ import annotations

import json
from datetime import datetime
from functools import cache
from pathlib import Path
from typing import Any

from snowwatch.analysis.build import ForecastInputs, build_snapshot
from snowwatch.config import ForecastConfig, load_forecast_config
from snowwatch.doc import Snapshot
from snowwatch.inputs import inputs_from_responses, load_responses, load_stations
from snowwatch.locations.service import load_yaml
from snowwatch.models import Location
from snowwatch.settings import REPO_ROOT

FIXTURES = Path(__file__).parent / "fixtures" / "live-20261104"
SEED = REPO_ROOT / "config" / "seed-locations.yaml"


@cache
def config() -> ForecastConfig:
    return load_forecast_config(REPO_ROOT / "config" / "forecast.yaml")


@cache
def seed() -> dict[str, Location]:
    return {loc.id: loc for loc in load_yaml(SEED)}


def captured_at() -> datetime:
    return datetime.fromisoformat(json.loads((FIXTURES / "meta.json").read_text())["captured_at"])


def bc_stations() -> dict[str, dict[str, Any]]:
    """BC snow-pillow stations from the saved WFS sample, shaped like `repo.station_meta`."""
    from snowwatch.sources.bc_asws import station_rows

    rows = station_rows(json.loads((FIXTURES.parent / "bc" / "stations.json").read_text()))
    return {
        r["triplet"]: {
            "stationTriplet": r["triplet"],
            "name": r["name"],
            "elevation": None if r["elev_m"] is None else r["elev_m"] / 0.3048,
            "latitude": r["lat"],
            "longitude": r["lon"],
        }
        for r in rows
    }


@cache
def lookup_rows() -> list[dict[str, Any]]:
    """The SNOTEL and BC station lists a running server's lookups keep (`snotel_stations`
    rows), for finding stations on the mountain. The captures ran without them."""
    from snowwatch.capture import load_fixture
    from snowwatch.sources.bc_asws import station_rows

    wfs = json.loads((FIXTURES.parent / "bc" / "stations.json").read_text())
    return station_rows(wfs) + [
        {
            "triplet": s["stationTriplet"],
            "name": s["name"],
            "lat": s["latitude"],
            "lon": s["longitude"],
            "elev_m": s["elevation"] * 0.3048,
        }
        for s in load_fixture(FIXTURES / "shared" / "snotel_stations_WA.json.gz")
    ]


@cache
def fixture_inputs(loc_id: str) -> ForecastInputs:
    return inputs_from_responses(
        seed()[loc_id],
        load_responses(FIXTURES / loc_id),
        config(),
        stations={**load_stations(FIXTURES / "shared"), **bc_stations()},
    )


@cache
def fixture_snapshot(loc_id: str) -> Snapshot:
    snap, _ = build_snapshot(seed()[loc_id], fixture_inputs(loc_id), config(), captured_at())
    return snap


BC_DATA = "https://www.env.gov.bc.ca/wsd/data_searches/snow/asws/data/"
ECCC_DAILY = "https://api.weather.gc.ca/collections/climate-daily/items"
ECCC_STATIONS = "https://api.weather.gc.ca/collections/climate-stations/items"
ACIS = "https://data.rcc-acis.org/"


def synthetic_clouds(params: dict[str, str]) -> dict[str, Any]:
    """A made-up answer to a location's clouds request (the captured fixtures predate it):
    hourly from the capture's day for `forecast_days`, a deck from about 1,500 m to
    2,500 m, thickest in the afternoon, and each level at a standard height."""
    from snowwatch.sources.openmeteo import CLOUD_LEVELS

    start = int(captured_at().timestamp()) // 86400 * 86400
    hours = int(params.get("forecast_days", "10")) * 24
    times = [start + h * 3600 for h in range(hours)]
    # Heights of the standard atmosphere's pressure levels (m).
    std = {1000: 110, 950: 540, 925: 760, 900: 990, 850: 1460, 800: 1950, 750: 2470, 700: 3010}
    std |= {650: 3590, 600: 4210, 500: 5570, 400: 7190, 300: 9160}
    hourly: dict[str, list[float | int]] = {"time": times}
    for p in CLOUD_LEVELS:
        deck = 800 >= p >= 750
        hourly[f"geopotential_height_{p}hPa"] = [std[p]] * hours
        hourly[f"cloud_cover_{p}hPa"] = [
            (40 + 50 * ((t // 3600) % 24 >= 12)) if deck else 0 for t in times
        ]
    # The model's own layers: the deck is low cloud, and a thin high veil above it.
    hourly["cloud_cover_low"] = list(hourly["cloud_cover_800hPa"])
    hourly["cloud_cover_mid"] = [0] * hours
    hourly["cloud_cover_high"] = [10] * hours
    return {"timezone": "UTC", "utc_offset_seconds": 0, "hourly": hourly}


def empty_point(params: dict[str, str]) -> dict[str, Any]:
    """A valid Open-Meteo answer for one point with no hours."""
    hourly = params.get("hourly", "").split(",")
    return {
        "latitude": float(params.get("latitude", 0)),
        "longitude": float(params.get("longitude", 0)),
        "elevation": float(params.get("elevation", 0)),
        "utc_offset_seconds": 0,
        "timezone": "GMT",
        "hourly": {"time": [], **{v: [] for v in hourly if v}},
    }


def lean_params(params: Any) -> dict[str, str]:
    """A request with milestone 3's richer variable lists (a self-hosted server) as the
    lean one the fixtures were captured with, so the same fixture answers both; the blend
    without the air pressure it has asked for since."""
    from snowwatch.sources import openmeteo as om

    out = dict(params)
    # The blend has asked for air pressure since these captures: they answer without it.
    blend = [v for v in om.BLEND_HOURLY if v not in om.PRESSURE_HOURLY]
    rich = {
        ",".join(om.BLEND_HOURLY_RICH): blend,
        ",".join(om.BLEND_HOURLY): blend,
        ",".join(om.MULTI_HOURLY_RICH): om.MULTI_HOURLY,
        ",".join(om.UPPER_HOURLY_RICH): om.UPPER_HOURLY,
    }
    if out.get("hourly") in rich:
        out["hourly"] = ",".join(rich[out["hourly"]])
    return out


def captured_coords(params: dict[str, str], captured: list[dict[str, Any]]) -> dict[str, str]:
    """A request's points where its location was when the answers were captured: one that has
    moved since (Revelstoke, to the resort) keeps its answers."""
    if "latitude" not in params or "longitude" not in params:
        return params
    was = {loc["id"]: loc["bands"] for loc in captured}
    moved = {
        (f"{b.lat:g}", f"{b.lon:g}"): (f"{o['lat']:g}", f"{o['lon']:g}")
        for loc in seed().values()
        for b, o in zip(loc.bands, was.get(loc.id, []), strict=False)
    }
    points = zip(params["latitude"].split(","), params["longitude"].split(","), strict=True)
    lats, lons = zip(*(moved.get(p, p) for p in points), strict=True)
    return params | {"latitude": ",".join(lats), "longitude": ",".join(lons)}


def fixture_transport(*, fail: tuple[str, ...] = (), log: list[str] | None = None) -> Any:
    """An httpx transport that answers with the captured responses.

    Requests are matched on URL and exact parameters, as recorded in meta.json.
    `fail` lists request-name substrings to answer with HTTP 500.
    """
    import httpx

    from snowwatch.capture import load_fixture

    meta = json.loads((FIXTURES / "meta.json").read_text())
    index = {
        (entry["url"], frozenset(entry["params"].items())): key
        for key, entry in meta["requests"].items()
    }

    def handler(req: httpx.Request) -> httpx.Response:
        url = str(req.url.copy_with(query=None))
        if url.startswith(BC_DATA):  # BC snow pillows: small saved CSVs
            name = url.rsplit("/", 1)[-1]
            if log is not None:
                log.append(f"bc/{name}")
            if any(f in "bc_asws" for f in fail):
                return httpx.Response(500)
            return httpx.Response(200, text=(FIXTURES.parent / "bc" / name).read_text())
        if url == ECCC_DAILY:  # stations on the mountain: saved daily records
            sid = req.url.params.get("CLIMATE_IDENTIFIER", "")
            if log is not None:
                log.append(f"eccc/{sid}")
            path = FIXTURES.parent / "eccc" / f"{sid}.json"
            if any(f in "eccc" for f in fail) or not path.exists():
                return httpx.Response(500 if path.exists() else 404)
            return httpx.Response(200, text=path.read_text())
        if url == ECCC_STATIONS or url.startswith(ACIS):  # finding stations on the mountain
            if url == ECCC_STATIONS:
                name = "eccc/stations"
            elif url.endswith("/StnMeta"):
                name = "acis/meta"
            else:
                name = f"acis/{json.loads(req.url.params['params'])['sid']}"
            if log is not None:
                log.append(name)
            path = FIXTURES.parent / f"{name}.json"
            if any(f in name for f in fail) or not path.exists():
                return httpx.Response(500 if path.exists() else 404)
            return httpx.Response(200, text=path.read_text())
        params = captured_coords(dict(lean_params(req.url.params)), meta["locations"])
        if "cloud_cover_850hPa" in params.get("hourly", "").split(","):
            if log is not None:
                log.append("synthetic clouds")
            if any(f in "clouds" for f in fail):
                return httpx.Response(500)
            return httpx.Response(200, json=synthetic_clouds(params))
        if params.get("past_days") == "3" and params.get("forecast_days") == "1":
            # The blend at the snow station, for the past days (docs/PAST-DAY-PLAN.md):
            # newer than these captures, so an empty answer (the past stays the model's).
            if log is not None:
                log.append("synthetic station_past")
            if any(f in "station_past" for f in fail):
                return httpx.Response(500)
            return httpx.Response(200, json=empty_point(params))
        key = index.get((url, frozenset(params.items())))
        if key is None and "daily" in params and params.get("forecast_days") == "16":
            # The blend asks for 16 days since milestone 4B; these captures asked for 11,
            # so the answer stops at day 11 and the models carry the hours on.
            key = index.get((url, frozenset((params | {"forecast_days": "11"}).items())))
        if key is None and "daily" in params and params.get("past_days") == "4":
            # Four past days since the Observed tab's 5-day range; these captures asked for
            # three, so the past starts a day later.
            for fd in ("16", "11"):
                key = key or index.get(
                    (url, frozenset((params | {"past_days": "3", "forecast_days": fd}).items()))
                )
        if key is None and params.get("elements") == "SNWD,WTEQ,PREC,TOBS":
            # SNOTEL's hourly request asks for snow water and the gauge too since the past
            # days (docs/PAST-DAY-PLAN.md); these captures asked for depth and temperature.
            key = index.get((url, frozenset((params | {"elements": "SNWD,TOBS"}).items())))
        if key is None and params.get("duration") == "DAILY" and "stationTriplets" in params:
            # A SNOTEL station on the mountain other than the location's own: not captured,
            # so an empty answer (the station is left out).
            if log is not None:
                log.append(f"synthetic snotel daily {params['stationTriplets']}")
            return httpx.Response(200, json=[])
        if key is None and "ensemble" in url and "," in params.get("latitude", ""):
            # Ensembles at all three bands (milestone 4): the captures asked at mid only,
            # so every band gets mid's members (each band's own ensemble, unscaled).
            mid = {k: params[k].split(",")[1] for k in ("latitude", "longitude", "elevation")}
            key = index.get((url, frozenset((params | mid).items())))
            if key is not None:
                if log is not None:
                    log.append(key)
                if any(f in key for f in fail):
                    return httpx.Response(500)
                one = load_fixture(FIXTURES / f"{key}.json.gz")
                return httpx.Response(200, json=[one, one, one])
        if log is not None:
            log.append(key or f"unmatched {url}")
        if key is None:
            return httpx.Response(404, json={"reason": "no fixture"})
        if any(f in key for f in fail):
            return httpx.Response(500)
        return httpx.Response(200, json=load_fixture(FIXTURES / f"{key}.json.gz"))

    return httpx.MockTransport(handler)
