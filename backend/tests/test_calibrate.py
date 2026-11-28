"""Learning from history (docs/OPEN-METEO-PLAN.md, milestone 5): station and model
history, skill, and the worker's calibration jobs."""

from __future__ import annotations

import math
import sqlite3
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest

from snowwatch import calibrate as cal
from snowwatch.config import ForecastConfig
from snowwatch.http import Fetcher
from snowwatch.store import repo, retention
from tests.conftest import make_location

LOCAL = "http://om.test:8080"
TRIPLET = "999:WA:SNTL"


def test_day_start_hour() -> None:
    assert cal.day_start_hour(TRIPLET, "America/Los_Angeles") == 8  # PST midnight
    assert cal.day_start_hour("1:MT:SNTL", "America/Denver") == 7
    assert cal.day_start_hour("3A20P:BC:ASWS", "America/Vancouver") == 16  # the archive's


def test_seasons_stop_two_days_back() -> None:
    s = cal.seasons(date(2026, 11, 28))
    assert s[0] == (date(2021, 11, 1), date(2022, 4, 30))
    assert s[-1] == (date(2026, 11, 1), date(2026, 11, 26))
    assert len(s) == 6
    assert cal.seasons(date(2026, 6, 1))[-1] == (date(2025, 11, 1), date(2026, 4, 30))
    assert cal.seasons(date(2026, 11, 1))[-1] == (date(2025, 11, 1), date(2026, 4, 30))


def test_history_models_add_the_global_ones(cfg: ForecastConfig) -> None:
    us = cal.history_models(cfg, "US")
    assert us[:2] == ["gfs_seamless", "gfs_global"]
    assert {"gem_global", "icon_global", "ncep_hrrr_conus", "ncep_nbm_conus"} <= set(us)
    assert len(us) == len(set(us))
    assert "gem_hrdps_continental" in cal.history_models(cfg, "CA")


def test_run_for_is_the_last_6_hourly_run_12_h_before() -> None:
    # A Pacific day starts at 08Z: the 18Z run the evening before (lead 14–38 h).
    assert cal.run_for(date(2026, 11, 20), 8) == datetime(2026, 11, 19, 18, tzinfo=UTC)
    # BC's day starts at 16Z: that day's 00Z run.
    assert cal.run_for(date(2026, 11, 20), 16) == datetime(2026, 11, 20, 0, tzinfo=UTC)


def hourly(start: datetime, hours: int, precip: Any, snow: Any = None) -> dict[str, Any]:
    times = [int((start + timedelta(hours=i)).timestamp()) for i in range(hours)]
    p = [precip(t) for t in times]
    snow = snow or precip  # snowfall is snow water × 0.7
    s = [None if v is None else v * 0.7 for v in (snow(t) for t in times)]
    return {"hourly": {"time": times, "precipitation": p, "snowfall": s}}


def test_day_sums_whole_days_from_the_start_hour() -> None:
    start = datetime(2026, 1, 1, 0, tzinfo=UTC)
    data = hourly(start, 72, lambda t: 1.0, lambda t: 0.5)
    sums = cal.day_sums(data, 8)
    # The hour stamped 09Z is 08–09Z: 1 Jan's day runs 09Z 1 Jan … 08Z 2 Jan.
    assert sums["2026-01-01"] == (24.0, 12.0)
    assert sums["2026-01-02"] == (24.0, 12.0)
    assert "2025-12-31" not in sums  # only 8 hours of it
    assert "2026-01-03" not in sums
    gappy = hourly(start, 72, lambda t: None if t == start.timestamp() + 20 * 3600 else 1.0)
    assert "2026-01-01" not in cal.day_sums(gappy, 8)  # an hour missing: not whole


def test_observed_uses_the_larger_of_catch_and_gain(conn: sqlite3.Connection) -> None:
    cal.save_obs(
        conn,
        TRIPLET,
        [
            ("2026-01-01", 100.0, 500.0, 120.0),
            ("2026-01-02", 110.0, 520.0, 130.0),  # gain 10, catch 20 → 20
            ("2026-01-03", 130.0, 525.0, 150.0),  # gain 20, catch 5 → 20 (under-catch)
            ("2026-01-04", 125.0, 400.0, 140.0),  # melt, gauge reset → 0, no gauge
        ],
    )
    obs = cal.observed(conn, TRIPLET)
    assert obs["2026-01-01"] == cal.ObsDay(20.0, True)
    assert obs["2026-01-02"] == cal.ObsDay(20.0, True)
    assert obs["2026-01-03"] == cal.ObsDay(0.0, False)
    assert "2026-01-04" not in obs


def test_bc_rows_from_the_archive_and_current_csv() -> None:
    archive = (
        "DATE(UTC),3A20P Callaghan Creek,1A01P Yellowhead Lake\n"
        "1987-01-01 16:00,250,10\n"
        "2025-01-01 16:00,300,10\n"
        "2025-01-02 16:00,320,10\n"
    )
    current = (
        "DATE(UTC),3A20P Callaghan Creek\n"
        "2026-11-27 15:00,50\n"
        "2026-11-27 16:00,55\n"
        "2026-11-27 17:00,56\n"
    )
    rows = cal.bc_rows([archive, current], "3A20P:BC:ASWS")
    assert rows == [
        ("2025-01-01", 300.0, None, None),
        ("2025-01-02", 320.0, None, None),
        ("2026-11-27", 55.0, None, None),
    ]


def obs_days(n: int, water: float, gauge: bool = True) -> dict[str, cal.ObsDay]:
    first = date(2025, 12, 1)
    return {(first + timedelta(days=i)).isoformat(): cal.ObsDay(water, gauge) for i in range(n)}


def model(n: int, precip: float, snow: float | None = None, kind: str = "archive") -> Any:
    first = date(2025, 12, 1)
    return {
        (first + timedelta(days=i)).isoformat(): (precip, precip if snow is None else snow, kind)
        for i in range(n)
    }


def test_skill_bias_factor_and_shrinking() -> None:
    obs = obs_days(60, 10.0)
    sk = cal.skill_of("m", cal.ALL, cal.pairs(obs, model(60, 15.0)))
    assert sk.n_days == sk.n_wet == 60
    assert sk.bias == pytest.approx(1.5)
    assert sk.mae_mm == pytest.approx(5.0)
    # 1/1.5 pulled a quarter of the way back to 1 (60 wet days, halfway at 20).
    assert sk.factor == pytest.approx(math.exp(math.log(1 / 1.5) * 60 / 80))
    assert sk.mae_cal_mm == pytest.approx(abs(15 * sk.factor - 10))
    assert sk.hit_rate is None  # no day reached 12.7 mm
    few = cal.skill_of("m", cal.ALL, cal.pairs(obs_days(5, 10.0), model(5, 15.0)))
    assert 1 / 1.5 < sk.factor < few.factor < 1  # few days: closer to 1


def test_factor_is_clamped() -> None:
    sk = cal.skill_of("m", cal.ALL, cal.pairs(obs_days(400, 10.0), model(400, 40.0)))
    assert sk.factor == cal.FACTOR_MIN
    assert cal.clamp_factor(3.0) == cal.FACTOR_MAX


def test_dry_days_and_summer_are_left_out() -> None:
    obs = {**obs_days(10, 0.0), "2025-07-01": cal.ObsDay(30.0, True)}
    days = {**model(10, 0.0), "2025-07-01": (10.0, 0.0, "archive")}
    sk = cal.skill_of("m", cal.ALL, cal.pairs(obs, days))
    assert sk.n_days == 10 and sk.n_wet == 0
    assert sk.bias is None and sk.factor == 1.0


def test_without_a_gauge_only_the_models_snow_days_count() -> None:
    obs = obs_days(10, 10.0, gauge=False)
    rainy = {"a": model(10, 12.0, snow=2.0), "b": model(10, 10.0, snow=3.0)}
    snowy = {"a": model(10, 12.0, snow=11.0), "b": model(10, 10.0, snow=9.0)}
    assert cal.snow_days(rainy) == set()
    assert len(cal.snow_days(snowy)) == 10
    # A model without snowfall (GFS's history some winters) is scored on the others' call.
    no_snow = {d: (12.0, None, "archive") for d in model(10, 0.0)}
    assert len(cal.pairs(obs, no_snow, cal.snow_days(snowy))) == 10
    assert cal.pairs(obs, no_snow, cal.snow_days(rainy)) == []
    assert cal.pairs(obs, no_snow) == []
    assert cal.snow_days({"a": snowy["a"]}) == set()  # one model isn't enough


def test_hit_rate_on_big_days() -> None:
    obs = obs_days(4, 20.0)
    days = model(4, 20.0)
    days["2025-12-01"] = (5.0, 5.0, "archive")
    sk = cal.skill_of("m", cal.ALL, cal.pairs(obs, days))
    assert sk.hit_rate == pytest.approx(0.75)


def test_weights_favour_the_closer_model_and_shrink_toward_equal() -> None:
    obs = obs_days(200, 10.0)
    first = date(2025, 12, 1)
    noisy = {
        (first + timedelta(days=i)).isoformat(): (5.0 if i % 2 else 15.0, 0.0, "archive")
        for i in range(200)
    }
    close = model(200, 10.5)
    skills = cal.skills_for(obs, {"close": close, "noisy": noisy}, ["close", "noisy"])
    whole = {s.model: s for s in skills if s.months == cal.ALL}
    assert whole["close"].weight > 1 > whole["noisy"].weight
    few = cal.skills_for(
        obs_days(3, 10.0), {"close": model(3, 10.5), "noisy": noisy}, ["close", "noisy"]
    )
    few_w = {s.model: s.weight for s in few if s.months == cal.ALL}
    assert few_w["close"] < whole["close"].weight  # 3 wet days: nearer equal


def test_parts_of_the_winter_lean_on_the_whole() -> None:
    march = [f"2026-03-0{i}" for i in (2, 3, 4)]
    obs = {**obs_days(60, 10.0), **{d: cal.ObsDay(10.0, True) for d in march}}
    days = {**model(60, 15.0), **{d: (30.0, 30.0, "archive") for d in march}}
    skills = {s.months: s for s in cal.skills_for(obs, {"m": days}, ["m"]) if s.model == "m"}
    assert skills["mar_apr"].n_wet == 3
    # Three March days at 3× pull March's factor only a little away from the winter's.
    assert skills["mar_apr"].factor == pytest.approx(skills[cal.ALL].factor, rel=0.1)
    assert skills["mar_apr"].factor < skills[cal.ALL].factor
    assert skills["jan_feb"].n_days == 29  # 1–29 Jan of the 60 days from 1 Dec


def test_runs_win_over_the_archive(conn: sqlite3.Connection) -> None:
    sums: dict[str, tuple[float | None, float | None]] = {"2026-01-05": (10.0, 9.0)}
    cal.save_model(conn, TRIPLET, "m", "archive", sums)
    cal.save_model(conn, TRIPLET, "m", "run", {"2026-01-05": (14.0, 12.0)})
    cal.save_model(conn, TRIPLET, "m", "archive", {"2026-01-06": (3.0, 3.0)})
    days = cal.model_days(conn, TRIPLET)["m"]
    assert days["2026-01-05"] == (14.0, 12.0, "run")
    assert days["2026-01-06"] == (3.0, 3.0, "archive")
    assert cal.save_model(conn, TRIPLET, "m", "run", sums, ("2026-02-01", "2026-02-02")) == 0


def test_retention_leaves_history_alone(conn: sqlite3.Connection) -> None:
    cal.save_obs(conn, TRIPLET, [("2021-12-01", 10.0, 100.0, 50.0)])
    cal.save_model(conn, TRIPLET, "m", "archive", {"2021-12-01": (5.0, 5.0)})
    retention.prune(conn, now=datetime(2026, 11, 28, tzinfo=UTC))
    assert conn.execute("SELECT COUNT(*) FROM obs_history").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM model_history").fetchone()[0] == 1


# --- Against a stand-in server ----------------------------------------------------------

TODAY = date(2026, 1, 20)


def awdb_daily(begin: date, end: date) -> list[dict[str, Any]]:
    """An AWDB daily blob: 10 mm of snow water a day (0.3937 in) and as much in the gauge."""
    days = [begin + timedelta(days=i) for i in range((end - begin).days + 1)]

    def series(code: str, start: float, step: float) -> dict[str, Any]:
        return {
            "stationElement": {"elementCode": code},
            "values": [
                {"date": d.isoformat(), "value": start + i * step} for i, d in enumerate(days)
            ],
        }

    return [
        {
            "data": [
                series("WTEQ", 0.0, 10 / 25.4),
                series("PREC", 0.0, 10 / 25.4),
                series("SNWD", 0.0, 1.0),
            ]
        }
    ]


class Server:
    """SNOTEL and a self-hosted server whose models forecast 12 mm a day (6 for one model),
    ECMWF only from 2024 (empty before), and runs only for the last 60 days (GEM global's
    at 00z and 12z only)."""

    def __init__(self) -> None:
        self.asked: list[dict[str, str]] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        q = {k: v[0] for k, v in parse_qs(req.url.query.decode()).items()}
        if req.url.host == "wcc.sc.egov.usda.gov":
            if req.url.path.endswith("/stations"):
                return httpx.Response(
                    200,
                    json=[
                        {
                            "stationTriplet": TRIPLET,
                            "name": "Test Pillow",
                            "stateCode": "WA",
                            "latitude": 47.0,
                            "longitude": -121.0,
                            "elevation": 4500,
                        }
                    ],
                )
            return httpx.Response(
                200,
                json=awdb_daily(
                    date.fromisoformat(q["beginDate"]), date.fromisoformat(q["endDate"])
                ),
            )
        assert req.url.host == "om.test", req.url
        self.asked.append(q)
        per_hour = 0.25 if q["models"] == "icon_global" else 0.5
        if "run" in q:
            run = datetime.fromisoformat(q["run"]).replace(tzinfo=UTC)
            if run.date() < TODAY - timedelta(days=60) or (
                q["models"] == "gem_global" and run.hour % 12
            ):
                return httpx.Response(400, json={"error": True, "reason": "no such run"})
            return httpx.Response(200, json=hourly(run, 72, lambda t: per_hour * 1.5))
        start = datetime.fromisoformat(q["start_date"]).replace(tzinfo=UTC)
        end = datetime.fromisoformat(q["end_date"]).replace(tzinfo=UTC) + timedelta(days=1)
        hours = int((end - start).total_seconds() // 3600)
        if q["models"] == "ecmwf_ifs025" and start.year < 2024:
            return httpx.Response(200, json=hourly(start, hours, lambda t: None))
        return httpx.Response(200, json=hourly(start, hours, lambda t: per_hour))


@pytest.fixture
def server() -> Server:
    return Server()


def fetcher(server: Server) -> Fetcher:
    return Fetcher(
        user_agent="t",
        transport=httpx.MockTransport(server),
        local_url=LOCAL,
        fallback=False,
        sleep=lambda s: None,
        tries=1,
    )


def test_calibrate_a_location_end_to_end(
    conn: sqlite3.Connection, cfg: ForecastConfig, server: Server
) -> None:
    loc = make_location(snotel=TRIPLET)
    with fetcher(server) as f:
        res = cal.calibrate_location(conn, f, loc, cfg, today=TODAY)
    assert not res.errors, res.errors
    assert res.obs_days > 1500
    whole = {s.model: s for s in res.skills if s.months == cal.ALL}
    assert set(whole) == set(cal.history_models(cfg, "US"))
    # 12 mm forecast, 10 observed: bias 1.2; runs (18 mm) for the last ~2 months.
    assert whole["gfs_global"].bias == pytest.approx(1.2, abs=0.05)
    assert whole["gfs_seamless"].n_run > 0
    assert whole["gem_global"].n_run > 0  # 00z and 12z only: the 12z run instead of 18z
    stored_days = cal.model_days(conn, TRIPLET)["gfs_seamless"]
    assert stored_days[(TODAY - timedelta(days=3)).isoformat()] == (18.0, 18.0, "run")
    assert stored_days["2025-11-15"] == (12.0, 12.0, "archive")  # before the runs
    assert whole["icon_global"].bias == pytest.approx(0.6, abs=0.05)
    assert whole["ecmwf_ifs025"].first_day >= "2024-11-01"
    stored = cal.load_skill(conn, loc.id)
    assert {r["months"] for r in stored} >= {cal.ALL, "nov_dec", "jan_feb"}
    assert not cal.needs_calibration(conn, [loc])

    # A week later only the new days are asked for: no finished season again, and runs
    # only for days not stored.
    server.asked.clear()
    with fetcher(server) as f:
        res2 = cal.calibrate_location(conn, f, loc, cfg, today=TODAY + timedelta(days=7))
    assert not res2.errors
    seasons_asked = {q["start_date"][:4] for q in server.asked if "start_date" in q}
    assert seasons_asked == {"2026"}  # the current season, from its last stored days
    # The first pass stopped at MAX_RUN_REQUESTS; the second filled in the rest.
    assert len([q for q in server.asked if "run" in q]) > 7 * len(whole)
    server.asked.clear()
    with fetcher(server) as f:
        cal.calibrate_location(conn, f, loc, cfg, today=TODAY + timedelta(days=14))
    # A week's new days per model (GEM global's asked twice: 18z, then 12z), plus two
    # refused runs each where the runs end.
    assert len([q for q in server.asked if "run" in q]) == 7 * len(whole) + 7 + 2 * len(whole)


def test_calibrate_needs_a_server(conn: sqlite3.Connection, cfg: ForecastConfig) -> None:
    loc = make_location(snotel=TRIPLET)
    with Fetcher(user_agent="t", transport=httpx.MockTransport(lambda r: httpx.Response(500))) as f:
        res = cal.calibrate_location(conn, f, loc, cfg, today=TODAY)
    assert "self-hosted" in res.errors[0]
    assert res.skills and all(s.n_days == 0 for s in res.skills)


def test_no_station_no_calibration(conn: sqlite3.Connection, cfg: ForecastConfig) -> None:
    loc = make_location()
    res = cal.calibrate_location(conn, fetcher(Server()), loc, cfg)
    assert res.errors == ["no snow station"]
    assert cal.needs_calibration(conn, [loc]) == []


def test_worker_calibrates_new_locations_once(
    conn: sqlite3.Connection, cfg: ForecastConfig, settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from snowwatch import scheduler
    from snowwatch.locations import service

    loc = make_location(snotel=TRIPLET)
    service.upsert_location(conn, loc, max_locations=25)
    calls: list[str] = []

    def fake(conn: Any, fetcher: Any, loc: Any, cfg: Any, **kw: Any) -> cal.Result:
        calls.append(loc.id)
        return cal.Result(loc.id, loc.snotel)

    monkeypatch.setattr(cal, "calibrate_location", fake)
    worker = scheduler.Worker(settings, cfg, ping=lambda url: None)
    worker.calibrate_new()
    assert calls == []  # no server: nothing to learn from
    worker.settings = settings.model_copy(update={"open_meteo_url": LOCAL})
    worker.calibrate_new()
    worker.calibrate_new()  # tried once: not again before a restart
    assert calls == ["testhill"]
    worker.calibrate()  # the weekly pass takes everyone
    assert calls == ["testhill", "testhill"]


def test_station_position_fetched_when_missing(conn: sqlite3.Connection, server: Server) -> None:
    loc = make_location(snotel=TRIPLET)
    st = cal.station_for(conn, fetcher(server), loc)
    assert st is not None
    assert (st.lat, st.lon, st.start_h) == (47.0, -121.0, 8)
    assert st.elev_m == pytest.approx(1371.6)
    assert repo.station_meta(conn, TRIPLET) is not None
