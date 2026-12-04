"""Environment Canada's daily climate records: weather stations on the mountain."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from snowwatch.http import Fetcher
from snowwatch.inputs import mountain_stations
from snowwatch.pipeline import RunMemo, _fetch_mountain
from snowwatch.sources import eccc
from tests.helpers import config, seed

ECCC = Path(__file__).parent / "fixtures" / "eccc"


def roundhouse() -> dict:  # type: ignore[type-arg]
    return json.loads((ECCC / "1108906.json").read_text())


def test_days_as_the_observer_recorded_them() -> None:
    days, meta = eccc.parse_daily(roundhouse())
    by = {d.date: d for d in days}
    # Whistler's Roundhouse, 24 Nov 2026: 41 cm of snow, no rain, 52 cm on the ground.
    assert by["2026-11-24"].new_snow_cm == 41
    assert by["2026-11-24"].rain_mm == 0
    assert by["2026-11-24"].depth_cm == 52
    assert by["2026-11-25"].tmax_c == 1.5
    assert meta["name"] == "WHISTLER ROUNDHOUSE" and meta["stn_id"] == 924
    assert round(meta["lat"], 2) == 50.07
    # Days not yet published (empty records) are left out, not read as zero.
    assert [d.date for d in days] == sorted(by)
    assert all(any(v is not None for k, v in d.model_dump().items() if k != "date") for d in days)


def test_missing_flags_and_junk_are_none() -> None:
    blob = {
        "features": [
            {
                "properties": {
                    "LOCAL_DATE": "2026-12-01 00:00:00",
                    "TOTAL_SNOW": 0,
                    "TOTAL_SNOW_FLAG": "M",
                    "MAX_TEMPERATURE": "x",
                    "SNOW_ON_GROUND": 90,
                }
            },
            {
                "properties": {
                    "LOCAL_DATE": "2026-12-02 00:00:00",
                    "TOTAL_SNOW": 0,
                    "TOTAL_SNOW_FLAG": "T",
                }
            },
            {"properties": {"LOCAL_DATE": None}},
            "nonsense",
        ]
    }
    days, _ = eccc.parse_daily(blob)
    assert [(d.date, d.new_snow_cm, d.tmax_c, d.depth_cm) for d in days] == [
        ("2026-12-01", None, None, 90),
        ("2026-12-02", 0, None, None),  # a trace is a recorded zero
    ]
    assert eccc.parse_daily(None) == ([], {})
    assert eccc.parse_daily({"features": "no"}) == ([], {})


def test_names_and_links() -> None:
    assert eccc.nice_name("WHISTLER - NESTERS") == "Whistler - Nesters"
    assert eccc.nice_name(None) is None
    assert eccc.station_url(924) == (
        "https://climate.weather.gc.ca/climate_data/daily_data_e.html?StationID=924"
    )
    assert eccc.station_url("924") is None


def test_request_asks_for_one_station_oldest_first() -> None:
    req = eccc.daily_request("1108906", date(2026, 11, 12), date(2026, 12, 3))
    assert req.url == eccc.BASE
    assert req.params["CLIMATE_IDENTIFIER"] == "1108906"
    assert req.params["datetime"] == "2026-11-12/2026-12-03"
    assert req.params["sortby"] == "LOCAL_DATE"


def test_whistler_lists_its_stations_by_band() -> None:
    refs = config().mountain_stations["whistler"]
    assert {(r.band, r.id) for r in refs} == {("mid", "1108906"), ("base", "1100875")}


def test_stations_on_the_mountain_from_responses() -> None:
    loc = seed()["whistler"]
    responses = {
        "mtn_mid": roundhouse(),
        "mtn_base": json.loads((ECCC / "1100875.json").read_text()),
    }
    out = mountain_stations(loc, responses, config())
    assert [s.band for s in out] == ["base", "mid"]  # base first
    mid = out[1]
    assert mid.name == "Whistler Roundhouse" and mid.elev_m == 1835
    assert mid.network == "Environment Canada"
    assert mid.distance_km is not None and mid.distance_km < 2
    assert mid.url and "StationID=924" in mid.url
    # A station that didn't answer is left out; one location without any lists none.
    assert [s.band for s in mountain_stations(loc, {"mtn_mid": roundhouse()}, config())] == ["mid"]
    assert mountain_stations(seed()["crystal"], responses, config()) == []


def test_fetch_is_kept_between_runs_and_fails_on_its_own() -> None:
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        sid = req.url.params["CLIMATE_IDENTIFIER"]
        calls.append(sid)
        if sid == "1100875":
            return httpx.Response(500)
        return httpx.Response(200, json=roundhouse())

    fetcher = Fetcher(
        user_agent="test", transport=httpx.MockTransport(handler), sleep=lambda s: None, tries=1
    )
    memo = RunMemo()
    now = datetime(2026, 12, 3, 20, tzinfo=UTC)
    loc = seed()["whistler"]
    for _ in range(2):
        out: dict = {}  # type: ignore[type-arg]
        errors: list[str] = []
        _fetch_mountain(loc, fetcher, config(), now, out, errors, lambda n: f"whistler/{n}", memo)
        assert list(out) == ["mtn_mid"]
        assert len(errors) == 1 and "mtn_base" in errors[0]
    # Roundhouse once (kept), Nesters each run (a failure isn't kept).
    assert calls.count("1108906") == 1 and calls.count("1100875") == 2
