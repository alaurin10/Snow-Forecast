"""The snow stations with all they measure (snowwatch/wx/snow.py)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from snowwatch.http import Fetcher
from snowwatch.wx import madis, model, snow, store

NOW = datetime(2026, 12, 20, 22, 20, tzinfo=UTC)
TOP = NOW.replace(minute=0)
BOX = (31.0, -134.0, 57.0, -102.0)
T0 = datetime(2026, 12, 20, tzinfo=UTC)


def at(*vals: float) -> dict[datetime, float]:
    return {T0 + timedelta(hours=i): v for i, v in enumerate(vals)}


def test_the_gauge_says_what_fell_each_hour() -> None:
    # It wavers by a mm with the temperature; it rises 2.5 and then 5.
    got = snow.per_hour(at(100, 100, 101, 100, 100, 102.5, 102.5, 107.5, 107.5, 106.5, 107.5))
    assert list(got.values()) == [0, 0, 0, 0, 2.5, 0, 5, 0, 0, 0]
    # A blip isn't rain, a reset starts again, and nothing is said over a gap.
    assert sum(snow.per_hour(at(100, 100, 180, 100, 100)).values()) == 0
    assert sum(snow.per_hour(at(900, 900, 900, 0, 0, 2.5, 2.5)).values()) == 2.5
    gap = {T0: 100.0, T0 + timedelta(hours=5): 110.0, T0 + timedelta(hours=6): 110.0}
    assert T0 + timedelta(hours=5) not in snow.per_hour(gap)
    assert snow.per_hour({}) == {}


def test_a_depth_far_from_its_neighbours_is_the_sensors() -> None:
    got = snow.without_spikes(at(100, 101, 250, 103, 104, 0, 106))
    assert list(got.values()) == [100, 101, 103, 104, 106]


def station(trip: str, name: str = "Paradise", lat: float = 46.78) -> dict[str, Any]:
    return {
        "stationTriplet": trip,
        "stationId": trip.split(":")[0],
        "name": name,
        "stateCode": trip.split(":")[1],
        "latitude": lat,
        "longitude": -121.75,
        "elevation": 5130,
        "dataTimeZone": -8,
    }


class Nrcs:
    """A stand-in for AWDB and BC's files."""

    def __init__(self) -> None:
        self.asked: list[dict[str, str]] = []
        self.down: set[str] = set()
        self.values: dict[str, float] = {
            "SNWD": 50,
            "WTEQ": 10,
            "PREC": 20,
            "TOBS": 23,
            "WSPDV": 10,
            "RHUM": -99,
        }

    def __call__(self, req: httpx.Request) -> httpx.Response:
        host, path = req.url.host, req.url.path
        if "mesonet" in host:
            if "alberta" in self.down:
                return httpx.Response(500)
            hours = (TOP + timedelta(hours=1) - timedelta(minutes=15 * i) for i in range(800))
            rows = [
                f"SUNQ1,{t:%Y-%m-%d %H:%M:%S},10,0.0,{32 if not t.minute else 99},6,,,14"
                for t in hours
                if t <= TOP + timedelta(hours=1)
            ]
            head = "station,utc_valid,PCIRGZZ,PPHRGZZ,SDIRGZZ,SWIRGZZ,TAIRGNZ,TAIRGXZ,TAIRGZZ"
            return httpx.Response(200, text="\n".join([head, *rows, "OTHER,2026,1,1,1,1,1,1,1"]))
        if "openmaps" in host:
            if "bc" in self.down:
                return httpx.Response(500)
            p = {
                "STATUS": "Active",
                "LATITUDE": 51.04,
                "LONGITUDE": -118.14,
                "ELEVATION": 1850,
                "LOCATION_ID": "2A06P",
                "LOCATION_NAME": "Mount Revelstoke",
            }
            return httpx.Response(200, json={"features": [{"properties": p}]})
        if path.endswith(".csv"):
            file = path.split("/")[-1].removesuffix(".csv")
            if file == "SD":
                return httpx.Response(200, text="DATE(UTC),2B08P Other\n2026-12-20 22:00,4\n")
            v = {"SW": 700, "TA": -8.5, "PC": 900}[file]
            rows = [f"{TOP - timedelta(hours=i):%Y-%m-%d %H:%M},{v}" for i in range(200)]
            return httpx.Response(200, text="DATE(UTC),2A06P Mount Revelstoke\n" + "\n".join(rows))
        if "all" in self.down:
            return httpx.Response(500)
        if path.endswith("/stations"):
            return httpx.Response(
                200, json=[station("679:WA:SNTL"), station("1:MT:SNTLT", "Lite"), {"x": 1}]
            )
        q = dict(req.url.params)
        self.asked.append(q)
        if q["elements"] in self.down:
            return httpx.Response(500)
        trip = "679:WA:SNTL" if q["stationTriplets"] == "*:*:SNTL" else "1:MT:SNTLT"
        local = TOP - timedelta(hours=8)
        begin = datetime.fromisoformat(q["beginDate"]).replace(tzinfo=UTC)
        hours = [local - timedelta(hours=i) for i in range(200)]
        data = [
            {
                "stationElement": {"elementCode": e},
                "values": [
                    {"date": f"{t:%Y-%m-%d %H:%M}", "value": self.values.get(e)}
                    for t in reversed(hours)
                    if t >= begin
                ],
            }
            for e in q["elements"].split(",")
            if e in self.values
        ]
        return httpx.Response(200, json=[{"stationTriplet": trip, "data": data}])


def run(nrcs: Nrcs, tmp: Path, now: datetime = NOW) -> model.StationsNowOut:
    with Fetcher(
        user_agent="t", transport=httpx.MockTransport(nrcs), tries=1, host_spacing={}
    ) as f:
        return snow.refresh(tmp, f, BOX, now)


def test_everything_a_snow_station_measures_in_metric(tmp_path: Path) -> None:
    nrcs = Nrcs()
    out = run(nrcs, tmp_path)
    assert out.errors == []
    by = {s.id: s for s in out.stations}
    assert sorted(by) == ["1:MT:SNTLT", "2A06P:BC:ASWS", "679:WA:SNTL", "SUNQ1"]
    s = by["679:WA:SNTL"]
    assert (s.name, s.network, s.kind, s.elev_m) == ("Paradise", "SNOTEL", "snow", 1564)
    assert (s.temp_c, s.depth_cm, s.swe_mm, s.wind_kmh) == (-5, 127, 254, 16)
    assert (s.humidity, s.new24_cm, s.precip24_mm) == (None, 0, 0)  # -99 is a fault
    assert s.obs_time == "2026-12-20T22:00+00:00"  # its clock is 8 hours behind UTC
    assert by["1:MT:SNTLT"].network == "SNOTEL Lite"
    # No depth there, but the rest.
    b = by["2A06P:BC:ASWS"]
    assert (b.temp_c, b.swe_mm, b.depth_cm, b.elev_m) == (-8.5, 700, None, 1850)
    got = store.read_station(tmp_path, "2A06P:BC:ASWS")
    assert got is not None and got.station.tz == "America/Vancouver"
    assert got.station.hourly.temp_c == [-8.5] * 121
    # Alberta's on the hour, not between.
    a = by["SUNQ1"]
    assert (a.name, a.elev_m, a.temp_c, a.depth_cm) == ("Sunshine Village", 2213, -10, 81.3)
    assert (a.swe_mm, a.precip24_mm) == (152, 0)
    # Five days at first, with half a day's margin for the clocks; then the last day.
    assert nrcs.asked[0]["beginDate"] == "2026-12-15 00:00"
    nrcs.asked.clear()
    run(nrcs, tmp_path, NOW + timedelta(hours=1))
    assert nrcs.asked[0]["beginDate"] == "2026-12-19 00:00"


def test_one_element_or_network_failing_leaves_the_rest(tmp_path: Path) -> None:
    nrcs = Nrcs()
    run(nrcs, tmp_path)
    nrcs.down = {"TOBS"}
    out = run(nrcs, tmp_path, NOW + timedelta(hours=1))
    s = {x.id: x for x in out.stations}["679:WA:SNTL"]
    assert len(out.errors) == 1 and s.depth_cm == 127
    got = store.read_station(tmp_path, "679:WA:SNTL")
    assert got is not None and (got.station.hourly.temp_c or [])[-3:] == [-5, -5, None]
    nrcs.down = {"all"}
    out = run(nrcs, tmp_path, NOW + timedelta(hours=2))
    assert len(out.stations) == 4 and len(out.errors) == 1
    nrcs.down = {"all", "bc", "alberta"}
    assert run(nrcs, tmp_path, NOW + timedelta(hours=30)).stations == []


def test_alberta_answers_with_something_else(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="not a table"):
        snow.alberta_values("<html>no</html>")
    bad = "station,utc_valid,SDIRGZZ,TAIRGZZ\nSUNQ1,never,1,1\nSUNQ1,2026-12-20 01:00:00,-9,M\n"
    assert snow.alberta_values(bad) == {}


def test_mount_revelstokes_depth_is_noaas(tmp_path: Path) -> None:
    kept = madis.DepthFile(
        hours_from=model.first_hour(NOW), stations={"BHMTR": [130.0] * (model.HOURS + 1)}
    )
    model.write_text(tmp_path / madis.FILE, kept.model_dump_json())
    by = {s.id: s for s in run(Nrcs(), tmp_path).stations}
    assert by["2A06P:BC:ASWS"].depth_cm == 130 and by["2A06P:BC:ASWS"].swe_mm == 700
