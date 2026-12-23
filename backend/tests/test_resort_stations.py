"""Ski areas' and avalanche centers' weather stations, from NOAA's public API."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from snowwatch import resort_stations as rs
from snowwatch.api.app import create_app
from snowwatch.http import Fetcher
from snowwatch.settings import Settings

NOW = datetime(2026, 12, 20, 22, 20, tzinfo=UTC)
BOX = (31.0, -134.0, 57.0, -102.0)


def site(
    sid: str, name: str, tag: str, lat: float = 46.93, lon: float = -121.47, m: float = 1383.8
) -> dict[str, Any]:
    return {
        "geometry": {"type": "Point", "coordinates": [lon, lat]},
        "properties": {
            "stationIdentifier": sid,
            "name": name,
            "timeZone": "America/Los_Angeles",
            "elevation": {"unitCode": "wmoUnit:m", "value": m},
            "dataProviders": ["MesoWest", f"MesoWest:{tag}"],
        },
    }


BASE_SITE = site("CMT46", "Crystal Base", "NWAVAL")
SUMMIT = site("CMT69", "Crystal Summit", "NWAVAL", 46.935, -121.5, 2081.8)


def obs(t: datetime, **vals: Any) -> dict[str, Any]:
    """An observation as NOAA sends it: every field there, null where nothing came in."""
    unit = {
        "temperature": "wmoUnit:degC",
        "relativeHumidity": "wmoUnit:percent",
        "windDirection": "wmoUnit:degree_(angle)",
        "windSpeed": "wmoUnit:km_h-1",
        "windGust": "wmoUnit:km_h-1",
    }
    p: dict[str, Any] = {"timestamp": t.isoformat()}
    for k, u in unit.items():
        v = vals.get(k)
        qc = "Z" if v is None else vals.get(f"{k}_qc", "V")
        p[k] = {"unitCode": u, "value": v, "qualityControl": qc}
    return {"properties": p}


def hours_back(n: int, **vals: Any) -> list[dict[str, Any]]:
    top = NOW.replace(minute=0)
    return [obs(top - timedelta(hours=i), **vals) for i in range(n)]


class Noaa:
    """A stand-in for api.weather.gov."""

    def __init__(self) -> None:
        self.sites: dict[str, list[dict[str, Any]]] = {"WA": [BASE_SITE, SUMMIT]}
        self.obs: dict[str, Any] = {}
        self.asked: list[httpx.URL] = []
        self.down: set[str] = set()  # states or stations that answer 500
        self.next: str | None = None

    def __call__(self, req: httpx.Request) -> httpx.Response:
        self.asked.append(req.url)
        parts = req.url.path.strip("/").split("/")
        if parts == ["stations"]:
            if "cursor" in req.url.params:
                return httpx.Response(200, json={"features": []})
            state = req.url.params["state"]
            if state in self.down:
                return httpx.Response(500)
            nxt = self.next or f"https://api.weather.gov/stations?state={state}&cursor=2"
            return httpx.Response(
                200, json={"features": self.sites.get(state, []), "pagination": {"next": nxt}}
            )
        sid = parts[1]
        if sid in self.down or "all" in self.down:
            return httpx.Response(500)
        if sid not in self.obs:
            return httpx.Response(404)
        return httpx.Response(200, json={"features": self.obs[sid]})

    def starts(self, sid: str) -> list[str]:
        return [u.params["start"] for u in self.asked if u.path == f"/stations/{sid}/observations"]


def run(noaa: Noaa, tmp: Path, now: datetime = NOW) -> rs.ResortStationsOut:
    with Fetcher(
        user_agent="t", transport=httpx.MockTransport(noaa), tries=1, host_spacing={}
    ) as f:
        return rs.refresh(tmp / "resort.json", tmp / "sites.json", f, BOX, now)


# --- the list -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "mountain", "shown"),
    [
        ("Crystal - Green Valley", "", "Crystal - Green Valley"),
        ("DV - BALD EAGLE", "Deer Valley", "Deer Valley - Bald Eagle"),
        ("PC - 9990", "Park City", "Park City - 9990"),
        ("Chair 1 Top - 9,875ft", "Mammoth", "Mammoth - Chair 1 Top"),
        ("OV-Base 6200", "", "Palisades - Base"),
        ("AM-Summit 8643' (Ward Mt.)", "", "Alpine Meadows - Summit (Ward Mt.)"),
        ("JACKSON HOLE-MID MT", "", "Jackson Hole - Mid Mt"),
        ("ALTA - TOP OF COLLINS", "", "Alta - Top of Collins"),
        ("Hidden Peak", "Snowbird", "Snowbird - Hidden Peak"),
    ],
)
def test_names_are_spelled_out(raw: str, mountain: str, shown: str) -> None:
    assert rs.station_name(raw, mountain) == shown


def test_stations_are_found_by_their_network() -> None:
    page = {
        "features": [
            BASE_SITE,
            site("KSEA", "Seattle", "ASOS"),
            site("SLCCF", "SLC Airport Wind 3", "SNOWNET"),
            {"properties": {"stationIdentifier": "BAD", "dataProviders": ["MesoWest:NWAVAL"]}},
            site("../X", "Odd id", "NWAVAL"),
        ]
    }
    (s,) = rs.parse_sites(page)
    assert (s.id, s.name, s.network) == ("CMT46", "Crystal Base", "Northwest Avalanche Center")
    assert (s.lat, s.lon, s.elev_m) == (46.93, -121.47, 1384)
    assert rs.parse_sites(None) == []


# --- readings -------------------------------------------------------------------------


def test_now_is_each_values_newest_reading(tmp_path: Path) -> None:
    noaa = Noaa()
    top = NOW.replace(minute=0)
    noaa.obs["CMT69"] = [
        # NWAC's newest hours come in blank but for the gust.
        obs(top, windGust=72.72, windGust_qc="S"),
        obs(top - timedelta(hours=1)),
        obs(
            top - timedelta(hours=2),
            temperature=-5.56,
            relativeHumidity=101.2,
            windSpeed=40.1,
            windDirection=230,
            windGust=60,
        ),
        obs(top - timedelta(hours=3), temperature=-6),
    ]
    noaa.obs["CMT46"] = [obs(top - timedelta(hours=6), temperature=1.0)]
    out = run(noaa, tmp_path)
    by = {s.id: s for s in out.stations}
    s = by["CMT69"]
    assert s.obs_time == "2026-12-20T22:00+00:00"
    assert (s.temp_c, s.humidity, s.wind_kmh, s.gust_kmh, s.wind_dir) == (-5.6, 100, 40, 73, 230)
    assert out.hours_from == "2026-12-18T22:00+00:00"
    assert all(len(v) == rs.HOURS + 1 for v in s.hourly.model_dump().values())
    assert s.hourly.temp_c[-4:] == [-6, -5.6, None, None]
    assert s.hourly.gust_kmh[-3:] == [60, None, 73]
    assert s.url == "https://www.weather.gov/wrh/timeseries?site=CMT69"
    # Six hours old: on the map, with nothing said about now.
    assert by["CMT46"].temp_c is None and by["CMT46"].hourly.temp_c[-7] == 1.0
    # States without a station here gave none, and no errors.
    assert out.errors == [] and rs.read(tmp_path / "resort.json") == out


def test_faults_are_not_readings() -> None:
    t = NOW.replace(minute=0)
    fahrenheit = obs(t, temperature=20)
    fahrenheit["properties"]["temperature"]["unitCode"] = "wmoUnit:degF"
    blob = {
        "features": [
            obs(t, temperature=-5, temperature_qc="X"),
            obs(t, temperature=-99),
            obs(t, windSpeed=900, windGust=-1),
            fahrenheit,
            {"properties": {"timestamp": "soon"}},
        ]
    }
    assert rs.parse_readings(blob) == []
    with pytest.raises(ValueError):
        rs.parse_readings({"title": "Not Found"})


def test_an_hour_takes_the_nearest_reading_and_the_strongest_gust() -> None:
    h = datetime(2026, 12, 20, 12, tzinfo=UTC)
    at = [
        (h - timedelta(minutes=40), {"temp_c": 1.0, "gust_kmh": 80.0}),
        (h - timedelta(minutes=5), {"temp_c": 2.0, "gust_kmh": 30.0}),
        (h + timedelta(minutes=10), {"temp_c": 3.0, "gust_kmh": 50.0}),
    ]
    hours = rs.by_hour(at)
    assert hours[h] == {"temp_c": 2.0, "gust_kmh": 80.0}
    assert hours[h - timedelta(hours=1)] == {"temp_c": 1.0}
    assert hours[h + timedelta(hours=1)] == {"gust_kmh": 50.0}


# --- hour after hour --------------------------------------------------------------------


def test_the_next_hour_asks_for_the_last_few_and_keeps_the_rest(tmp_path: Path) -> None:
    noaa = Noaa()
    noaa.obs["CMT46"] = hours_back(40, temperature=-3)
    run(noaa, tmp_path)
    assert noaa.starts("CMT46") == ["2026-12-18T22:00:00Z"]
    lists = sum(u.path == "/stations" for u in noaa.asked)
    later = NOW + timedelta(hours=1)
    # A late reading comes in for an hour that had one, and a new hour.
    noaa.obs["CMT46"] = [
        obs(later.replace(minute=0), temperature=-1),
        obs(later.replace(minute=0) - timedelta(hours=2), temperature=-2),
    ]
    out = run(noaa, tmp_path, later)
    assert noaa.starts("CMT46")[1] == "2026-12-20T14:00:00Z"
    temps = out.stations[0].hourly.temp_c
    assert temps[-4:] == [-3, -2, -3, -1] and temps[-41:-4] == [-3] * 37 and temps[0] is None
    assert sum(u.path == "/stations" for u in noaa.asked) == lists  # the list is weekly


def test_a_failure_keeps_what_was_there_for_a_day(tmp_path: Path) -> None:
    noaa = Noaa()
    noaa.obs = {"CMT46": hours_back(10, temperature=-3), "CMT69": hours_back(10, temperature=-8)}
    run(noaa, tmp_path)
    noaa.down = {"CMT69"}
    out = run(noaa, tmp_path, NOW + timedelta(hours=1))
    kept = {s.id: s for s in out.stations}["CMT69"]
    assert out.errors == ["1 stations not read"]
    # The same hours, one place earlier; still recent enough to be now.
    assert kept.hourly.temp_c[-3:] == [-8, -8, None] and kept.temp_c == -8
    out = run(noaa, tmp_path, NOW + timedelta(hours=6))
    assert {s.id: s.temp_c for s in out.stations}["CMT69"] is None
    # Back again: asked from its own last reading on, so nothing is missed.
    noaa.down = set()
    run(noaa, tmp_path, NOW + timedelta(hours=7))
    assert noaa.starts("CMT69")[-1] == "2026-12-20T14:00:00Z"
    noaa.down = {"CMT69"}
    out = run(noaa, tmp_path, NOW + timedelta(hours=30))
    assert "CMT69" not in {s.id for s in out.stations}


def test_an_outage_is_not_asked_about_station_by_station(tmp_path: Path) -> None:
    noaa = Noaa()
    noaa.sites["WA"] = [site(f"ST{i}", f"Station {i}", "NWAVAL", 46 + i / 10) for i in range(9)]
    noaa.down = {"all"}
    out = run(noaa, tmp_path)
    assert out.stations == [] and out.errors == ["9 stations not read"]
    assert sum(u.path.endswith("/observations") for u in noaa.asked) == rs.GIVE_UP


def test_a_states_list_that_fails_keeps_the_old_one(tmp_path: Path) -> None:
    noaa = Noaa()
    noaa.obs["CMT46"] = hours_back(3, temperature=-3)
    run(noaa, tmp_path)
    noaa.down = {"WA"}
    later = NOW + timedelta(days=8)
    noaa.obs["CMT46"] = [obs(later, temperature=-4)]
    out = run(noaa, tmp_path, later)
    assert [s.temp_c for s in out.stations] == [-4]
    assert len(out.errors) == 1 and out.errors[0].startswith("station list WA")


def test_a_list_leading_to_another_host_is_not_followed(tmp_path: Path) -> None:
    noaa = Noaa()
    noaa.next = "https://evil.example/stations"
    out = run(noaa, tmp_path)
    assert out.stations == [] and len(out.errors) == 1
    assert {u.host for u in noaa.asked} == {"api.weather.gov"}


def test_only_one_of_two_at_the_same_spot_and_none_outside_the_box(tmp_path: Path) -> None:
    noaa = Noaa()
    noaa.sites["WA"] = [
        site("SVB", "Sun Valley - Bald Mtn.", "AVALANCHE"),
        site("SVB1H", "SUN VALLEY-BALD MTN (1 HOUR)", "AVALANCHE"),
        site("FAR", "Far north", "AVALANCHE", 62.0),
    ]
    noaa.obs = {k: hours_back(2, temperature=0) for k in ("SVB", "SVB1H", "FAR")}
    assert [s.id for s in run(noaa, tmp_path).stations] == ["SVB"]


def test_the_api_serves_them(settings: Settings, conn: sqlite3.Connection) -> None:
    s = settings.model_copy(update={"static_dir": settings.data_dir / "none"})
    client = TestClient(create_app(s))
    assert client.get("/api/map/resort-stations").status_code == 503
    noaa = Noaa()
    noaa.obs["CMT46"] = hours_back(2, temperature=-3)
    run(noaa, settings.resort_stations_path.parent)
    r = client.get("/api/map/resort-stations", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    assert [x["id"] for x in r.json()["stations"]] == ["CMT46"]
