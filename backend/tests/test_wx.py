"""Weather stations from NOAA's public API, and what every source shares (snowwatch/wx/)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from snowwatch.api.app import create_app
from snowwatch.http import Fetcher
from snowwatch.settings import Settings
from snowwatch.wx import model, store
from snowwatch.wx import noaa as rs
from snowwatch.wx.model import StationDaysOut, WeatherStation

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


def run(
    noaa: Noaa, tmp: Path, now: datetime = NOW, around: rs.Around | None = None
) -> model.StationsNowOut:
    with Fetcher(
        user_agent="t", transport=httpx.MockTransport(noaa), tries=1, host_spacing={}
    ) as f:
        return rs.refresh(tmp, f, BOX, around, now)


def days(tmp: Path, sid: str) -> StationDaysOut:
    got = store.read_station(tmp, sid)
    assert got is not None
    return got


def temps(tmp: Path, sid: str) -> list[float | None]:
    return days(tmp, sid).station.hourly.temp_c or []


# --- the list -------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("raw", "mountain", "shown"),
    [
        ("Crystal - Green Valley", "", "Crystal - Green Valley"),
        ("DV - BALD EAGLE", "Deer Valley", "Deer Valley - Bald Eagle"),
        ("PC - 9990", "Park City", "Park City - 9990"),
        ("PC - Jupiter Wind", "Park City", "Park City - Jupiter Wind"),
        ("BRECKENRIDGE SKI AREA PEAK 8", "", "Breckenridge Peak 8"),
        ("ARAPAHOE BASIN SKI AREA - SUMMIT", "", "Arapahoe Basin Summit"),
        ("FW9179 Horseshoe Bend", "", "Horseshoe Bend"),
        ("SR97 INTERCHANGE", "", "SR97 Interchange"),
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
    assert s.kind == "mountain"
    assert (s.lat, s.lon, s.elev_m) == (46.93, -121.47, 1384)
    assert rs.parse_sites(None) == []


def test_others_are_found_near_a_ski_area_or_a_location() -> None:
    page = {
        "features": [
            site("KSMP", "Stampede Pass", "ASOS", 47.28, -121.34),
            site("TROAD", "I-90 Summit", "WA DOT", 47.42, -121.41),
            site("F1234", "Someone's", "APRSWXNET", 47.43, -121.42),
            site("SNO", "Olallie Meadows", "SNOTEL", 47.42, -121.42),
            site("COOPSNQW1", "Snoqualmie Pass", "HADS", 47.42, -121.42),
            site("KDEN", "Denver", "ASOS", 39.8, -104.7),
            site("ODD", "No network we know", "NEW", 46.85, -121.6),
            site("SOLSM", "SOLITUDE SUMMIT", "NEW", 46.86, -121.6),
        ]
    }
    page["features"][0]["properties"]["dataProviders"] = ["ASOS"]
    page["features"][2]["properties"]["dataProviders"] = ["APRSWXNET"]
    around = rs.Around(ski=[(47.42, -121.41)], spots=[(46.93, -121.47)])
    got = {s.id: (s.network, s.kind) for s in rs.parse_sites(page, around)}
    # Stampede Pass is 16 km from the ski area: too far, as Denver is; SNOTEL's are read
    # elsewhere, and cooperative observers send a reading a day.
    assert got == {
        "TROAD": ("Washington State DOT", "road"),
        "F1234": ("Personal station", "home"),
        "ODD": ("NOAA", "weather"),
        "SOLSM": ("Solitude", "mountain"),
    }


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
    got = days(tmp_path, "CMT69")
    assert got.hours_from == "2026-12-15T22:00+00:00"
    hourly = got.station.hourly.model_dump(exclude_none=True)
    assert sorted(hourly) == ["gust_kmh", "humidity", "temp_c", "wind_dir", "wind_kmh"]
    assert all(len(v) == model.HOURS + 1 for v in hourly.values())
    assert hourly["temp_c"][-4:] == [-6, -5.6, None, None]
    assert hourly["gust_kmh"][-3:] == [60, None, 73]
    assert got.station.url == "https://www.weather.gov/wrh/timeseries?site=CMT69"
    # Six hours old: on the map, with nothing said about now.
    assert by["CMT46"].temp_c is None and temps(tmp_path, "CMT46")[-7] == 1.0
    # States without a station here gave none, and no errors.
    assert out.errors == []
    again = store.read_now(tmp_path)
    assert again is not None and again.stations == out.stations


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
    hours = model.by_hour(at)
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
    got = temps(tmp_path, "CMT46")
    assert out.stations[0].temp_c == -1
    assert got[-4:] == [-3, -2, -3, -1] and got[-41:-4] == [-3] * 37 and got[0] is None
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
    assert temps(tmp_path, "CMT69")[-3:] == [-8, -8, None] and kept.temp_c == -8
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
    noaa.sites["WA"] = [site(f"ST{i}", f"Station {i}", "NWAVAL", 46 + i / 20) for i in range(60)]
    noaa.down = {"all"}
    out = run(noaa, tmp_path)
    assert out.stations == [] and out.errors == ["60 stations not read"]
    assert sum(u.path.endswith("/observations") for u in noaa.asked) == rs.BATCH


def test_a_silent_station_is_asked_once_a_day(tmp_path: Path) -> None:
    noaa = Noaa()
    noaa.obs["CMT46"] = hours_back(3, temperature=-3)
    asked = []
    for h in (0, 1, 20, 25):
        noaa.obs["CMT46"] = [obs(NOW + timedelta(hours=h), temperature=-3)]
        out = run(noaa, tmp_path, NOW + timedelta(hours=h))
        assert out.errors == [] and [s.id for s in out.stations] == ["CMT46"]
        asked.append(len(noaa.starts("CMT69")))
    assert asked == [1, 1, 1, 2] and len(noaa.starts("CMT46")) == 4


def test_a_new_location_brings_its_stations(tmp_path: Path) -> None:
    noaa = Noaa()
    noaa.sites["WA"].append(site("KSMP", "Stampede Pass", "NEW", 47.28, -121.34))
    noaa.obs = {"CMT46": hours_back(3, temperature=-3), "KSMP": hours_back(3, temperature=-6)}
    assert [s.id for s in run(noaa, tmp_path).stations] == ["CMT46"]
    out = run(noaa, tmp_path, NOW, rs.Around(spots=[(47.3, -121.3)]))
    assert [s.id for s in out.stations] == ["CMT46", "KSMP"]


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
            rs.refresh(tmp_path / folder, f, BOX, now=NOW)
        return sum(v is not None for v in temps(tmp_path / folder, "CMT46"))

    broken = -1
    assert hours("whole") == model.HOURS + 1
    # The pages after the first are a bonus: without them, the newest readings stand.
    broken = 500
    assert hours("half") == 43


def place(sid: str, m: float, north_km: float, kind: model.Kind = "mountain") -> WeatherStation:
    return WeatherStation(
        id=sid,
        name=sid,
        network="n",
        kind=kind,
        lat=47 + north_km / 111.2,
        lon=-121,
        elev_m=m,
        tz="America/Los_Angeles",
        obs_time="2026-12-20T22:00+00:00",
        temp_c=0,
        hourly=model.StationSeries(temp_c=[None]),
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
    got = model.near(pass_, 47, -121)
    assert [s.id for s, _ in got] == ["ALP55", "ALP44", "SNO38", "SNO30"]
    assert [d for _, d in got] == [3.2, 2.4, 1.3, 0.6]
    # Crystal's four are enough; a pass farther off doesn't join them.
    crystal = [place(f"C{i}", 1400 + 200 * i, 1 + i / 10) for i in range(4)]
    assert len(model.near([*crystal, place("CHINOOK", 1676, 7)], 47, -121)) == 4
    assert "CHINOOK" not in {
        s.id for s, _ in model.near([*crystal, place("CHINOOK", 1, 7)], 47, -121)
    }
    # With none close, those within 10 km, then 25; none beyond.
    far = [place("A", 1, 6), place("B", 200, 11), place("C", 400, 26)]
    assert [s.id for s, _ in model.near(far, 47, -121)] == ["B", "A"]


def test_other_stations_fill_in_where_a_mountain_has_few_of_its_own() -> None:
    around = [
        place("PILLOW", 1850, 4, "snow"),
        place("PARK", 1561, 3, "weather"),
        place("AIRPORT", 444, 5, "weather"),
        place("TOWN", 450, 4.5, "home"),
        place("ROAD", 700, 2, "road"),
        place("FAR", 1200, 20, "mountain"),
    ]
    got = [s.id for s, _ in model.near(around, 47, -121)]
    assert got == ["PILLOW", "PARK", "ROAD", "AIRPORT"]
    own = [place(f"C{i}", 1400 + 150 * i, 1) for i in range(3)]
    got = [s.id for s, _ in model.near([*around, *own], 47, -121)]
    assert got == ["PILLOW", "C2", "C1", "C0"]


def test_an_iced_up_anemometer_is_no_reading() -> None:
    def wind(v: list[float | None], now: float | None) -> WeatherStation:
        s = place("ALP55", 1667, 1)
        h = s.hourly.model_copy(update={"wind_kmh": v, "gust_kmh": v})
        return s.model_copy(update={"hourly": h, "wind_kmh": now, "gust_kmh": now})

    # Blowing, then nothing but zeros (and gaps) for over a day, up to now.
    stuck = model.without_stuck_wind(wind([30, 27, 0, None, *[0.0] * 24, None], 0))
    assert stuck.hourly.wind_kmh == [30, 27, *[None] * 27] == stuck.hourly.gust_kmh
    assert stuck.wind_kmh is None and stuck.gust_kmh is None
    # Freed again: the zeros still go; what it reads now stands.
    freed = model.without_stuck_wind(wind([*[0.0] * 30, 12], 12))
    assert freed.hourly.wind_kmh == [*[None] * 30, 12] and freed.wind_kmh == 12
    # A calm night is a calm night.
    calm = wind([8, *[0.0] * 14, 3], 3)
    assert model.without_stuck_wind(calm) == calm


def test_the_api_serves_them(settings: Settings, conn: sqlite3.Connection) -> None:
    s = settings.model_copy(update={"static_dir": settings.data_dir / "none"})
    client = TestClient(create_app(s))
    assert client.get("/api/map/weather-stations").status_code == 503
    noaa = Noaa()
    noaa.obs["CMT46"] = hours_back(2, temperature=-3)
    run(noaa, settings.weather_stations_dir)
    r = client.get("/api/map/weather-stations", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    assert [x["id"] for x in r.json()["stations"]] == ["CMT46"]
    tag = {"If-None-Match": r.headers["etag"]}
    assert client.get("/api/map/weather-stations", headers=tag).status_code == 304
    one = client.get("/api/map/weather-stations/CMT46").json()
    assert one["hours_from"] == "2026-12-15T22:00+00:00"
    assert one["station"]["hourly"]["temp_c"][-2:] == [-3, -3]
    assert client.get("/api/map/weather-stations/NOPE").status_code == 404
    # And the Observed tab, around a location, with five days.
    body = client.get("/api/spot/nearby", params={"lat": 46.93, "lon": -121.47}).json()
    (n,) = body["resort"]
    assert n["station"]["id"] == "CMT46" and n["distance_km"] == 0
    assert body["resort_from"] == "2026-12-15T22:00+00:00"
    assert len(n["station"]["hourly"]["temp_c"]) == model.HOURS + 1
