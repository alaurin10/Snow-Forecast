"""The Observed tab's board (snowwatch/wx/board.py): whose snow it shows, and the days."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
import yaml
from fastapi.testclient import TestClient

from snowwatch import verify
from snowwatch.api.app import create_app
from snowwatch.config import ForecastConfig
from snowwatch.locations import service
from snowwatch.settings import REPO_ROOT, Settings
from snowwatch.wx import board, model
from tests.conftest import make_location

NOW = datetime(2026, 12, 23, 18, 20, tzinfo=UTC)  # 10:20 in the morning there
START = model.first_hour(NOW)
N = model.HOURS + 1
PLACE = board.Place(47.0, -121.0, 1000, 2000)
STORM = json.loads((Path(__file__).parent / "fixtures/wx-storm-20261223.json").read_text())


def station(
    sid: str, m: float, north_km: float = 1, kind: model.Kind = "mountain", **hourly: Any
) -> model.WeatherStation:
    site = model.Site(
        id=sid,
        name=sid.title(),
        network="n",
        kind=kind,
        lat=47 + north_km / 111.2,
        lon=-121,
        elev_m=m,
        tz="America/Los_Angeles",
    )
    hourly = hourly or {"depth_cm": [100.0] * N}
    rows = [
        (START + timedelta(hours=i), vals)
        for i in range(N)
        if (vals := {k: float(v[i]) for k, v in hourly.items() if v[i] is not None})
    ]
    s = model.station(site, rows, START - timedelta(hours=1), {}, START, NOW)
    assert s is not None
    return s


def write(folder: Path, *stations: model.WeatherStation) -> Path:
    model.write(folder, "noaa", list(stations), NOW, [])
    return folder


def rows(b: board.BoardOut | None) -> list[tuple[str, str]]:
    return [(r.group, r.id) for r in b.rows] if b else []


def test_on_the_mountain_is_close_and_within_its_heights(tmp_path: Path) -> None:
    folder = write(
        tmp_path,
        station("TOP", 1950),
        station("BASE", 920, 2.5),
        station("PILLOW", 1500, 2, "snow"),
        station("ROAD", 1200, 0.5, "road"),
        station("AIRPORT", 1100, 1, "weather"),
        station("ABOVE", 2200, 1),
        station("NEXT", 1500, 6),
        station("PASS", 1300, 9, "snow"),
        station("VALLEY", 200, 5, "snow"),
        station("FAR", 1500, 20),
        station("BEYOND", 1500, 40),
    )
    got = board.build(folder, PLACE)
    # The highest first; then nearby: three, the closest in distance and height.
    assert rows(got) == [
        ("on", "TOP"),
        ("on", "PILLOW"),
        ("on", "BASE"),
        ("near", "ABOVE"),
        ("near", "NEXT"),
        ("near", "AIRPORT"),
    ]
    assert got is not None and [r.km for r in got.rows[:3]] == [1, 2, 2.5]
    # Nobody's yard, and nothing from beyond.
    assert board.build(write(tmp_path / "b", station("YARD", 1500, 1, "home")), PLACE) is None
    assert board.build(write(tmp_path / "c", station("BEYOND", 1500, 40)), PLACE) is None
    assert board.build(tmp_path / "none", PLACE) is None


def test_where_little_is_near_a_farther_one_or_two(tmp_path: Path) -> None:
    folder = write(
        tmp_path,
        station("FAR1", 1500, 15),
        station("FAR2", 1500, 20),
        station("FAR3", 1500, 22),
        station("PATCHY", 1500, 4, depth_cm=[100.0 if i % 3 == 0 else None for i in range(N)]),
        station("TWIN", 1510, 15.5),
    )
    assert rows(board.build(folder, PLACE)) == [("near", "FAR1"), ("near", "FAR2")]
    # A spot has no heights: everything's nearby, whatever its distance.
    folder = write(tmp_path / "b", station("HERE", 1500, 0.2), station("FAR1", 1500, 15))
    assert rows(board.build(folder, board.Place(47, -121))) == [("near", "HERE"), ("near", "FAR1")]


def test_the_wind_is_from_high_up(tmp_path: Path) -> None:
    blow = {"wind_kmh": [20.0] * N, "gust_kmh": [40.0] * N, "wind_dir": [270.0] * N}
    folder = write(
        tmp_path,
        station("RIDGE", 1900, 2, **blow),
        station("LOW", 1100, 1, **blow),
        station("HIGHER", 1990, 7, **blow),
        station("AIRPORT", 1900, 5, "weather", **blow),
    )
    got = board.build(folder, PLACE)
    assert got is not None and got.wind is not None and got.rows == []
    assert (got.wind.id, got.wind.group) == ("RIDGE", "on")
    # Iced up for most of the days: the next of those listed, else the one with the most.
    ice = [20.0 if i > N - 20 else None for i in range(N)]
    folder = write(
        tmp_path / "b", station("ICED", 1900, 2, wind_kmh=ice), station("OTHER", 1500, 5, **blow)
    )
    refs = board.BoardRefs(wind=["NOPE", "ICED", "OTHER"])
    got = board.build(folder, PLACE, refs)
    assert got is not None and got.wind is not None and got.wind.id == "OTHER"
    assert got.wind.group == "near"
    got = board.build(folder, PLACE, board.BoardRefs(wind=["ICED"]))
    assert got is not None and got.wind is not None and got.wind.id == "ICED"


def test_the_listed_stations_are_the_ones_shown(tmp_path: Path) -> None:
    folder = write(tmp_path, station("A", 1500), station("B", 1200, 30), station("C", 1600))
    refs = board.BoardRefs(mountain=["A", "SILENT"], nearby=["B"])
    assert rows(board.build(folder, PLACE, refs)) == [("on", "A"), ("near", "B")]


def test_a_listed_station_without_snow_yet_is_still_a_row(tmp_path: Path) -> None:
    cold = station("COLD", 1500, temp_c=[-4.0] * N)
    folder = write(tmp_path, cold, station("NEAR", 1600, 5, temp_c=[-4.0] * N))
    got = board.build(folder, PLACE, board.BoardRefs(mountain=["COLD"], nearby=["NEAR"]))
    assert rows(got) == [("on", "COLD")] and got is not None
    (r,) = got.rows
    assert set(r.depth_cm) == {None} == set(r.new_cm) and (r.temp_c or [])[90] == -4
    assert (r.layers, r.old_cm) == ([], None)


def test_every_seed_location_lists_its_stations(cfg: ForecastConfig) -> None:
    seeds = yaml.safe_load((REPO_ROOT / "config" / "seed-locations.yaml").read_text())
    assert set(cfg.observed_stations) >= {x["id"] for x in seeds}
    crystal = cfg.observed_stations["crystal"]
    assert crystal.mountain == ["GRN62", "CCB59", "CMT46"] and crystal.wind == ["CMT69"]
    # The home installation's names for three of them.
    for seed, home in (
        ("snoqualmie", "snoqualmie-pass"),
        ("rainy", "maple-pass"),
        ("sunshine", "banff-sunshine-village"),
    ):
        assert cfg.observed_stations[home] == cfg.observed_stations[seed]


def test_five_days_on_the_places_clock(tmp_path: Path) -> None:
    # 10 cm fell in the hour to midnight of the 21st there, and 5 in the hour after.
    midnight = datetime(2026, 12, 21, 8, tzinfo=UTC)
    k = round((midnight - START) / timedelta(hours=1))
    depth = [100.0 if i < k else 110.0 if i == k else 115.0 for i in range(N)]
    rain = [3.0 if i == N - 1 else 0.0 for i in range(N)]
    temp = [2.0 if i == N - 1 else -5.0 for i in range(N)]
    folder = write(tmp_path, station("A", 1500, depth_cm=depth, precip_mm=rain, temp_c=temp))
    got = board.build(folder, PLACE, tz="America/Los_Angeles")
    assert got is not None
    assert got.dates == ["2026-12-19", "2026-12-20", "2026-12-21", "2026-12-22", "2026-12-23"]
    assert got.now == 4 * 24 + 10
    (r,) = got.rows
    assert all(len(v) == 120 for v in (r.depth_cm, r.new_cm, r.temp_c or [], r.rain_mm or []))
    assert (r.new_cm[47], r.new_cm[48]) == (10, 5)
    assert (r.depth_cm[47], r.depth_cm[48], r.depth_cm[49]) == (100, 110, 115)
    # Nothing's known of the hours to come, nor of what falls in this one.
    assert r.depth_cm[106] == 115 and r.depth_cm[107] is None and r.new_cm[106] is None
    assert r.rain_mm is not None and r.rain_mm[105] == 3 and sum(x or 0 for x in r.rain_mm) == 3
    assert [(x.day, x.cm) for x in r.layers] == [(2, 5), (1, 10)] and r.old_cm == 100
    # The same readings an hour ahead, in Montana.
    got = board.build(folder, PLACE, tz="America/Denver")
    assert got is not None and (got.rows[0].new_cm[48], got.now) == (10, 107)
    # Its own clock when it isn't told one.
    got = board.build(folder, board.Place(47, -121))
    assert got is not None and got.now == 106


def test_the_clocks_going_back_lose_no_snow() -> None:
    first = datetime(2026, 10, 28, 18, tzinfo=UTC)
    clock = board._Clock(first, ZoneInfo("America/Los_Angeles"))
    assert clock.dates[-1] == "2026-11-02" and clock.now == 106
    one: list[float | None] = [1.0] * N
    laid = clock.lay(one, clock.before, add=True)
    sunday = laid[72:96]
    assert sum(x or 0 for x in sunday) == 25 and sunday[1] == 2


def test_real_storms_station_by_station(tmp_path: Path) -> None:
    def real(sid: str) -> dict[str, Any]:
        cut = {"depth_cm": STORM["depth_cm"][sid][-N:]}
        if sid in STORM["temp_c"]:
            cut["temp_c"] = STORM["temp_c"][sid][-N:]
        return cut

    folder = write(
        tmp_path,
        station("GRN62", 1899, **real("GRN62")),
        station("CCB59", 1811, 2, **real("CCB59")),
        station("CMT46", 1384, 0.5, **real("CMT46")),
    )
    refs = board.BoardRefs(mountain=["CMT46", "CCB59", "GRN62"])
    got = board.build(folder, PLACE, refs, "America/Los_Angeles")
    assert got is not None and [r.id for r in got.rows] == ["GRN62", "CCB59", "CMT46"]

    def inches(v: list[float | None]) -> Any:
        days = [sum(x or 0 for x in v[d * 24 : d * 24 + 24]) / 2.54 for d in range(5)]
        return pytest.approx(days, abs=0.3)

    assert inches(got.rows[0].new_cm) == [9.4, 13.1, 8.7, 0, 0]
    assert inches(got.rows[1].new_cm) == [10.7, 14.5, 6.8, 0, 0]
    assert inches(got.rows[2].new_cm) == [10.0, 13.3, 4.1, 0, 0]


def test_the_api_has_the_board_and_what_was_forecast(
    settings: Settings, conn: sqlite3.Connection, cfg: ForecastConfig
) -> None:
    loc = make_location()
    service.upsert_location(conn, loc, max_locations=25, by="test")
    source = verify.headline_source(cfg)
    run = conn.execute("INSERT INTO runs (kind, started_at) VALUES ('full', 'x')").lastrowid
    for issued, day, src, cm in (
        ("2026-12-19T23:00:00+00:00", "2026-12-20", source, 12.0),
        ("2026-12-19T23:00:00+00:00", "2026-12-20", "cons", 9.0),
        ("2026-12-19T23:00:00+00:00", "2026-12-21", "cons", 7.0),
        ("2026-12-22T23:00:00+00:00", "2026-12-23", source, 4.0),  # today: not over
    ):
        conn.execute(
            "INSERT INTO forecast_daily (location_id, run_id, issued_at, target_date, source, "
            "snow_cm, water_mm) VALUES (?, ?, ?, ?, ?, ?, 1)",
            (loc.id, run, issued, day, src, cm),
        )
    conn.commit()
    days = [date(2026, 12, d) for d in (19, 20, 21, 22)]
    assert verify.day_ahead(conn, loc, days, source) == [None, 12, 7, None]
    assert verify.day_ahead(conn, loc, [], source) == []

    write(settings.weather_stations_dir, station("A", 1500), station("B", 1500, 8))
    s = settings.model_copy(update={"static_dir": settings.data_dir / "none"})
    client = TestClient(create_app(s))
    got = client.get(f"/api/locations/{loc.id}/nearby").json()["board"]
    assert [(r["id"], r["group"]) for r in got["rows"]] == [("A", "on"), ("B", "near")]
    assert got["forecast"] == {"elev_m": 1500, "snow_cm": [None, 12, 7, None, None]}
    # A spot has the stations, and no forecast to look back on.
    got = client.get("/api/spot/nearby", params={"lat": 47, "lon": -121}).json()["board"]
    assert [r["group"] for r in got["rows"]] == ["near", "near"] and got["forecast"] is None
    away = client.get("/api/spot/nearby", params={"lat": 40, "lon": -110}).json()
    assert away["board"] is None
