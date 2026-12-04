"""Environment Canada's daily climate records: weather stations on the mountain."""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from snowwatch.sources import eccc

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
