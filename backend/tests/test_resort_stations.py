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
        return rs.refresh(
            tmp / "resort.json", tmp / "resort-days.json", tmp / "sites.json", f, BOX, now
        )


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
    assert out.hours_from == "2026-12-15T22:00+00:00"
    assert all(len(v) == rs.HOURS + 1 for v in s.hourly.model_dump().values())
    assert s.hourly.temp_c[-4:] == [-6, -5.6, None, None]
    assert s.hourly.gust_kmh[-3:] == [60, None, 73]
    assert s.url == "https://www.weather.gov/wrh/timeseries?site=CMT69"
    # Six hours old: on the map, with nothing said about now.
    assert by["CMT46"].temp_c is None and by["CMT46"].hourly.temp_c[-7] == 1.0
    # States without a station here gave none, and no errors.
    assert out.errors == [] and rs.read(tmp_path / "resort-days.json") == out
    # The map's file: the same, with the last 48 hours.
    small = rs.read(tmp_path / "resort.json")
    assert small is not None and small.hours_from == "2026-12-18T22:00+00:00"
    m = next(x for x in small.stations if x.id == "CMT69")
    assert m.temp_c == s.temp_c and m.hourly.temp_c == s.hourly.temp_c[-49:]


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
    assert noaa.starts("CMT46") == ["2026-12-15T22:00:00Z"]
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


def test_a_five_minute_station_is_read_page_by_page(tmp_path: Path) -> None:
    """NOAA answers with 500 readings at most: under two days of them."""
    noaa = Noaa()
    top = NOW.replace(minute=0)
    every5 = [obs(top - timedelta(minutes=5 * i), temperature=-i / 100) for i in range(1500)]
    noaa.sites["WA"] = [BASE_SITE]

    def serve(req: httpx.Request) -> httpx.Response:
        if req.url.path != "/stations/CMT46/observations":
            return noaa(req)
        noaa.asked.append(req.url)
        i = int(req.url.params.get("cursor", 0))
        if i == broken:
            return httpx.Response(500)
        nxt = f"https://api.weather.gov/stations/CMT46/observations?cursor={i + 500}"
        return httpx.Response(
            200, json={"features": every5[i : i + 500], "pagination": {"next": nxt}}
        )

    def hours(folder: str) -> int:
        with Fetcher(
            user_agent="t", transport=httpx.MockTransport(serve), tries=1, host_spacing={}
        ) as f:
            d = tmp_path / folder
            out = rs.refresh(d / "r.json", d / "d.json", d / "s.json", f, BOX, NOW)
        return sum(v is not None for v in out.stations[0].hourly.temp_c)

    broken = -1
    assert hours("whole") == rs.HOURS + 1
    # The pages after the first are a bonus: without them, the newest readings stand.
    broken = 500
    assert hours("half") == 43


def place(sid: str, m: float, north_km: float) -> rs.ResortStation:
    none: list[float | None] = [None]
    return rs.ResortStation(
        id=sid,
        name=sid,
        network="n",
        lat=47 + north_km / 111.2,
        lon=-121,
        elev_m=m,
        tz="America/Los_Angeles",
        obs_time="2026-12-20T22:00+00:00",
        temp_c=0,
        humidity=None,
        wind_kmh=None,
        gust_kmh=None,
        wind_dir=None,
        hourly=rs.ResortHours(
            temp_c=none, humidity=none, wind_kmh=none, gust_kmh=none, wind_dir=none
        ),
        url="https://x.test",
    )


def test_a_mountains_stations_cover_it_from_bottom_to_top() -> None:
    # Snoqualmie's: two pairs at about the same height.
    pass_ = [
        place("SNO30", 917, 0.6),
        place("SNO38", 1146, 1.3),
        place("ALP44", 1326, 2.4),
        place("ALP31", 945, 2.9),
        place("ALP55", 1667, 3.2),
        place("ESS38", 1149, 7.9),
    ]
    got = rs.near(pass_, 47, -121)
    assert [s.id for s, _ in got] == ["ALP55", "ALP44", "SNO38", "SNO30"]
    assert [d for _, d in got] == [3.2, 2.4, 1.3, 0.6]
    # Crystal's four are enough; a pass farther off doesn't join them.
    crystal = [place(f"C{i}", 1400 + 200 * i, 1 + i / 10) for i in range(4)]
    assert len(rs.near([*crystal, place("CHINOOK", 1676, 7)], 47, -121)) == 4
    assert "CHINOOK" not in {s.id for s, _ in rs.near([*crystal, place("CHINOOK", 1, 7)], 47, -121)}
    # With none close, those within 10 km; none beyond.
    assert [s.id for s, _ in rs.near([place("A", 1, 6), place("B", 2, 11)], 47, -121)] == ["A"]


def test_an_iced_up_anemometer_is_no_reading() -> None:
    def wind(v: list[float | None], now: float | None) -> rs.ResortStation:
        s = place("ALP55", 1667, 1)
        h = s.hourly.model_copy(update={"wind_kmh": v, "gust_kmh": v})
        return s.model_copy(update={"hourly": h, "wind_kmh": now, "gust_kmh": now})

    # Blowing, then nothing but zeros (and gaps) for over a day, up to now.
    stuck = rs.without_stuck_wind(wind([30, 27, 0, None, *[0.0] * 24, None], 0))
    assert stuck.hourly.wind_kmh == [30, 27, *[None] * 27] == stuck.hourly.gust_kmh
    assert stuck.wind_kmh is None and stuck.gust_kmh is None
    # Freed again: the zeros still go; what it reads now stands.
    freed = rs.without_stuck_wind(wind([*[0.0] * 30, 12], 12))
    assert freed.hourly.wind_kmh == [*[None] * 30, 12] and freed.wind_kmh == 12
    # A calm night is a calm night.
    calm = wind([8, *[0.0] * 14, 3], 3)
    assert rs.without_stuck_wind(calm) == calm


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
    # And the Observed tab, around a location, with five days.
    body = client.get("/api/spot/nearby", params={"lat": 46.93, "lon": -121.47}).json()
    (n,) = body["resort"]
    assert n["station"]["id"] == "CMT46" and n["distance_km"] == 0
    assert body["resort_from"] == "2026-12-15T22:00+00:00"
    assert len(n["station"]["hourly"]["temp_c"]) == rs.HOURS + 1
