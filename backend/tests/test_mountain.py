"""Weather stations on the mountain, found for every location (snowwatch/mountain.py)."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path

import httpx

from snowwatch import mountain
from snowwatch.config import MountainRef
from snowwatch.doc import SnotelDay
from snowwatch.http import Fetcher
from snowwatch.inputs import mountain_stations
from snowwatch.mountain import Candidate
from snowwatch.pipeline import RunMemo, _fetch_mountain, _Known
from snowwatch.sources import acis
from tests.helpers import config, seed

FIXTURES = Path(__file__).parent / "fixtures"
SINCE = date(2026, 10, 20)


def load(name: str) -> dict:  # type: ignore[type-arg]
    return json.loads((FIXTURES / f"{name}.json").read_text())


def cand(id: str, elev: float | None, lat: float = 50.06, lon: float = -122.95) -> Candidate:
    return Candidate(network="eccc", id=id, name=id, lat=lat, lon=lon, elev_m=elev)


def test_whistler_finds_its_own_stations() -> None:
    loc = seed()["whistler"]
    found = mountain.eccc_candidates(load("eccc/stations"), SINCE)
    # Only stations with a recent daily record: not Blackcomb's or the old village ones.
    assert {c.id for c in found} == {"1108906", "1100875"}
    picks = mountain.choose(loc, found)
    assert [(c.band, c.name, c.elev_m) for c in picks] == [  # highest first
        ("mid", "Whistler Roundhouse", 1835),
        ("base", "Whistler - Nesters", 659),
    ]
    assert all(c.distance_km is not None and c.distance_km < 10 for c in picks)
    # Nothing near Sunshine: its list is empty, not stretched from Whistler.
    assert mountain.choose(seed()["sunshine"], found) == []


def test_a_station_counts_only_on_the_mountain() -> None:
    loc = seed()["whistler"]  # 675 / 1850 / 2182 m
    assert mountain.place(loc, cand("a", None)) is None  # can't be placed: never counts
    assert mountain.place(loc, cand("a", 400)) is None  # far below the base
    assert mountain.place(loc, cand("a", 2500)) is None  # far above the summit
    assert mountain.place(loc, cand("a", 1800, lat=50.2)) is None  # 15 km away
    near = mountain.place(loc, cand("a", 1700))
    assert near is not None and near.band == "mid"
    # Between bands, far from each: on the mountain but named by its elevation only.
    between = mountain.place(loc, cand("a", 1250))
    assert between is not None and between.band is None


def test_choose_spreads_over_the_elevations_and_caps() -> None:
    loc = seed()["whistler"]
    cands = [cand(str(i), e) for i, e in enumerate([700, 720, 1300, 1840, 1860, 2150, 2190])]
    picks = mountain.choose(loc, cands)
    assert len(picks) == mountain.MAX_STATIONS
    assert {p.band for p in picks} >= {"base", "mid", "summit"}
    # The closest in height to each band.
    assert {p.elev_m for p in picks if p.band} >= {2190, 1840, 700}


def test_two_stations_at_one_spot_count_once() -> None:
    loc = seed()["revelstoke"]  # 512 / 1500 / 2225 m
    a = Candidate(network="eccc", id="A", name="Revelstoke A", lat=51.0, lon=-118.2, elev_m=445)
    auto = replace(a, id="B", name="Revelstoke Airport Auto", lat=51.009)  # 1 km
    assert [c.name for c in mountain.choose(loc, [a, auto])] == ["Revelstoke A"]


def test_a_listed_station_is_always_kept_and_not_repeated() -> None:
    loc = seed()["whistler"]
    ref = MountainRef(band="summit", network="eccc", id="1108906", elev_m=1835)
    found = mountain.eccc_candidates(load("eccc/stations"), SINCE)
    picks = mountain.choose(loc, [mountain.listed(loc, ref), *found])
    assert [(c.id, c.band) for c in picks] == [("1108906", "summit"), ("1100875", "base")]


def test_acis_lists_observers_not_snotel() -> None:
    blob = {
        "meta": [
            {
                "ll": [-121.39257, 47.38721],
                "sids": ["453859 2", "USC00453859 6", "HYAW1 7"],
                "elev": 2549.0,
                "valid_daterange": [["2018-12-18", "2026-12-03"]],
                "name": "HYAK",
            },
            {  # SNOTEL: read from NRCS itself
                "ll": [-121.44, 47.37],
                "sids": ["USS0021B55S 6"],
                "elev": 4030.0,
                "valid_daterange": [["2003-09-09", "2026-11-29"]],
                "name": "OLALLIE MEADOWS",
            },
            {  # gone quiet
                "ll": [-121.4, 47.4],
                "sids": ["450000 2", "USC00450000 6"],
                "elev": 3000.0,
                "valid_daterange": [["1990-01-01", "2019-04-30"]],
                "name": "OLD STATION",
            },
            {  # CoCoRaHS
                "ll": [-121.68, 47.47],
                "sids": ["US1WAKG0143 6", "WAKG0143 10"],
                "elev": 808.0,
                "valid_daterange": [["2010-11-20", "2026-12-02"]],
                "name": "NORTH BEND 5.4 ESE",
            },
        ]
    }
    got = acis.parse_meta(blob, SINCE)
    assert [(s["id"], s["elev_m"]) for s in got] == [("USC00453859", 777), ("US1WAKG0143", 246)]
    # At Snoqualmie, Hyak is at the base; North Bend is far below it.
    picks = mountain.choose(seed()["snoqualmie"], mountain.acis_candidates(got))
    assert [(c.name, c.band) for c in picks] == [("Hyak", "base")]


def test_acis_days_in_metric() -> None:
    days = acis.parse_daily(
        {
            "data": [
                ["2026-12-01", "4.0", "10", "0.79", "28", "35"],
                ["2026-12-02", "T", "M", "M", "M", "M"],
                ["2026-12-03", "3.0A", "M", "1.20A", "M", "M"],  # several days' total
                ["2026-12-04", "M", "M", "M", "M", "M"],
            ]
        }
    )
    assert [d.date for d in days] == ["2026-12-01", "2026-12-02"]
    assert days[0].new_snow_cm == 10.2 and days[0].depth_cm == 25.4
    assert days[0].precip_mm == 20.1 and days[0].tmin_c == -2.2 and days[0].tmax_c == 1.7
    assert days[1].new_snow_cm == 0  # a trace


def test_a_sensors_days_are_how_much_deeper_the_snow_got() -> None:
    def row(d: str, depth: float | None, prec: float | None = None) -> SnotelDay:
        return SnotelDay(date=d, depth_cm=depth, swe_mm=None, temp_c=None, precip_mm=prec)

    rows = [
        row("2026-12-01", 50, 100),
        row("2026-12-02", 70, 120),  # 20 cm deeper next morning, 20 mm caught
        row("2026-12-03", 65, 121),  # settled: no new snow, not minus 5
        row("2026-12-04", 66, 20),  # the gauge was reset: no precipitation that day
        row("2026-12-06", 80, 30),  # the 5th's reading is missing
        row("2026-12-07", 81, 31),  # today: not over yet
    ]
    days = mountain.sensor_days(rows, gauge=True)
    by = {d.date: d for d in days}
    assert list(by) == ["2026-12-01", "2026-12-02", "2026-12-03", "2026-12-06"]
    assert by["2026-12-01"].new_snow_cm == 20 and by["2026-12-01"].precip_mm == 20
    assert by["2026-12-02"].new_snow_cm == 0 and by["2026-12-02"].precip_mm == 1
    assert by["2026-12-03"].precip_mm is None
    assert by["2026-12-01"].depth_cm == 50  # the morning's depth
    assert mountain.sensor_days(rows, gauge=False)[0].precip_mm is None  # no snow water


def test_a_pillow_without_a_depth_sensor_gives_the_water_it_gained() -> None:
    # Mount Revelstoke's pillow measures snow water and temperature, not depth.
    rows = [
        SnotelDay(date=f"2026-12-0{i}", depth_cm=None, swe_mm=w, temp_c=None, precip_mm=None)
        for i, w in enumerate([160, 172, 170], start=1)
    ]
    days = mountain.sensor_days(rows, gauge=False)
    assert [(d.new_snow_cm, d.precip_mm) for d in days] == [(None, 12), (None, 0)]


def test_stations_from_responses() -> None:
    loc = seed()["whistler"]
    picks = mountain.choose(loc, mountain.eccc_candidates(load("eccc/stations"), SINCE))
    responses = {
        "mtn_index": [c.as_dict() for c in picks],
        "mtn_eccc_1108906": load("eccc/1108906"),
        "mtn_eccc_1100875": load("eccc/1100875"),
    }
    out = mountain_stations(loc, responses, "America/Vancouver")
    assert [(s.band, s.name) for s in out] == [
        ("mid", "Whistler Roundhouse"),
        ("base", "Whistler - Nesters"),
    ]
    mid, base = out
    assert mid.elev_m == 1835 and mid.network == "Environment Canada"
    assert mid.snow_method == "observer" and base.snow_method is None  # no snow measured
    assert mid.url and "StationID=924" in mid.url
    # A station that didn't answer is left out; no index, no stations.
    del responses["mtn_eccc_1100875"]
    assert [s.name for s in mountain_stations(loc, responses, "America/Vancouver")] == [
        "Whistler Roundhouse"
    ]
    assert mountain_stations(loc, {}, "America/Vancouver") == []


def test_hyak_from_responses() -> None:
    loc = seed()["snoqualmie"]
    picks = mountain.choose(
        loc, mountain.acis_candidates(acis.parse_meta(load("acis/meta"), SINCE))
    )
    responses = {"mtn_index": [c.as_dict() for c in picks]}
    responses[picks[0].key()] = load("acis/USC00453859")
    (hyak,) = mountain_stations(loc, responses, "America/Los_Angeles")
    assert hyak.network == "NOAA cooperative observers" and hyak.snow_method == "observer"
    assert hyak.band == "base" and hyak.elev_m == 777


def test_fetch_is_kept_between_runs_and_fails_on_its_own() -> None:
    calls: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("climate-stations/items"):
            calls.append("stations")
            return httpx.Response(200, json=load("eccc/stations"))
        sid = req.url.params["CLIMATE_IDENTIFIER"]
        calls.append(sid)
        if sid == "1100875":
            return httpx.Response(500)
        return httpx.Response(200, json=load("eccc/1108906"))

    fetcher = Fetcher(
        user_agent="test", transport=httpx.MockTransport(handler), sleep=lambda s: None, tries=1
    )
    memo = RunMemo()
    now = datetime(2026, 12, 3, 20, tzinfo=UTC)
    loc = seed()["whistler"]
    known = _Known(cached={}, station=None)
    for _ in range(2):
        out: dict = {}  # type: ignore[type-arg]
        errors: list[str] = []
        _fetch_mountain(
            loc, fetcher, config(), known, now, out, errors, lambda n: f"whistler/{n}", memo, None
        )
        assert sorted(out) == ["mtn_eccc_1108906", "mtn_index"]
        assert len(out["mtn_index"]) == 2
        assert len(errors) == 1 and "Nesters" in errors[0]
    # The list and Roundhouse once (kept), Nesters each run (a failure isn't kept).
    assert calls.count("stations") == 1
    assert calls.count("1108906") == 1 and calls.count("1100875") == 2
