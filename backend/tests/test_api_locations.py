from __future__ import annotations

import gzip
import json
import sqlite3
import time
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from snowwatch.analysis.build import DailyRecord
from snowwatch.api import public, respcache
from snowwatch.api.app import create_app
from snowwatch.api.models import OverviewPeriod
from snowwatch.http import Fetcher
from snowwatch.inputs import load_responses
from snowwatch.locations import service
from snowwatch.pipeline import run_location
from snowwatch.settings import Settings
from snowwatch.store import repo
from snowwatch.store.db import connect, migrate
from tests.helpers import FIXTURES, SEED, captured_at, config, synthetic_clouds


@pytest.fixture(scope="module")
def two_runs(tmp_path_factory: pytest.TempPathFactory) -> Iterator[sqlite3.Connection]:
    """A database with two runs of every location, built once and copied for each test."""
    conn = connect(tmp_path_factory.mktemp("two_runs") / "snowwatch.db")
    migrate(conn)
    service.import_yaml(conn, SEED, max_locations=25)
    fetcher = Fetcher(user_agent="t")
    for i in range(2):  # two runs, so the trend has history
        run_id = repo.start_run(conn, "test")
        for loc in service.list_locations(conn):
            if loc.id == "sunshine":
                continue  # never pulled
            res = run_location(
                conn,
                loc,
                fetcher,
                config(),
                run_id=run_id,
                now=captured_at() + timedelta(hours=6 * i),
                ensembles=False,
                responses=load_responses(FIXTURES / loc.id),
            )
            assert res.ok
        repo.finish_run(conn, run_id, "ok", [], 0)
    conn.commit()
    yield conn
    conn.close()


@pytest.fixture
def client(
    settings: Settings, conn: sqlite3.Connection, two_runs: sqlite3.Connection
) -> TestClient:
    two_runs.backup(conn)
    return TestClient(
        create_app(settings.model_copy(update={"static_dir": settings.data_dir / "none"}))
    )


def test_location_list(client: TestClient) -> None:
    r = client.get("/api/locations")
    assert r.status_code == 200 and "max-age=60" in r.headers["cache-control"] and r.headers["etag"]
    items = r.json()
    assert [i["id"] for i in items] == [
        "crystal",
        "snoqualmie",
        "rainy",
        "whistler",
        "revelstoke",
        "sunshine",
    ]
    whistler = items[3]
    assert whistler["run_id"] == 2 and whistler["next5_cm"] > 10
    assert [b["band"] for b in whistler["bands"]] == ["base", "mid", "summit"]
    assert items[5]["run_id"] is None and items[5]["next5_cm"] is None


def test_snapshot_is_sent_gzipped_with_etag(client: TestClient) -> None:
    r = client.get("/api/locations/whistler", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["etag"] == '"2"'
    assert r.headers["content-encoding"] == "gzip"
    doc = r.json()  # httpx decodes gzip
    assert doc["location"]["id"] == "whistler" and len(doc["bands"]) == 3
    assert (
        client.get("/api/locations/whistler", headers={"If-None-Match": '"2"'}).status_code == 304
    )


def test_snapshot_without_gzip(client: TestClient) -> None:
    r = client.get("/api/locations/crystal", headers={"Accept-Encoding": "identity"})
    assert "content-encoding" not in r.headers
    assert json.loads(r.content)["run_id"] == 2
    assert len(gzip.compress(r.content)) < 60 * 1024


def test_missing_snapshot_and_unknown_location(client: TestClient) -> None:
    assert client.get("/api/locations/sunshine").status_code == 404
    assert client.get("/api/locations/nowhere").status_code == 404
    assert client.get("/api/locations/nowhere/trend").status_code == 404


def test_trend(client: TestClient) -> None:
    t = client.get("/api/locations/rainy/trend").json()
    assert [r["run_id"] for r in t["runs"]] == [1, 2]
    first = t["runs"][0]
    assert first["daily"] and first["next5_cm"] is not None
    assert first["next5_cm"] == pytest.approx(
        sum(v for d, v in sorted(first["daily"].items())[:5]), abs=0.2
    )


def test_trend_takes_one_run_per_6_hours(client: TestClient, conn: sqlite3.Connection) -> None:
    """Runs come every 3 hours; the trend skips those under 6 hours from the last one
    taken, with slack for a run that started a few minutes late."""
    day = captured_at().date().isoformat()
    ids = {}
    # The fixture's runs 1 and 2 are at +0 h and +6 h.
    for hours in (9, 12.12, 15, 18):  # +12 h started 7 minutes late
        run_id = repo.start_run(conn, "test")
        issued = (captured_at() + timedelta(hours=hours)).isoformat()
        repo.save_daily(conn, "rainy", run_id, issued, [DailyRecord(day, "cons_slr", 1.0, 1.0)])
        ids[hours] = run_id
    t = client.get("/api/locations/rainy/trend").json()
    assert [r["run_id"] for r in t["runs"]] == [1, 2, ids[12.12], ids[18]]
    t = client.get("/api/locations/rainy/trend?runs=2").json()
    assert [r["run_id"] for r in t["runs"]] == [ids[12.12], ids[18]]


def test_trend_follows_the_headline_depth(client: TestClient, conn: sqlite3.Connection) -> None:
    """depth_method: slr, so the trend reads the temperature-based consensus records."""
    t = client.get("/api/locations/whistler/trend").json()
    last = t["runs"][-1]
    stored = dict(
        conn.execute(
            "SELECT target_date, snow_cm FROM forecast_daily "
            "WHERE location_id = 'whistler' AND run_id = ? AND source = 'cons_slr'",
            (last["run_id"],),
        ).fetchall()
    )
    assert stored and last["daily"] == stored


def test_totals_agree_across_views(client: TestClient) -> None:
    """One location's next-5-day total is the sum of its periods on the overview,
    the calendar's rows and the location page."""
    rows = client.get("/api/overview").json()
    for loc_id in ("whistler", "crystal", "revelstoke"):
        row = next(r for r in rows if r["id"] == loc_id)
        snap = json.loads(client.get(f"/api/locations/{loc_id}").content)
        assert snap["depth_method"] == "slr"
        mid = snap["bands"][1]
        total = sum(p["snow_cm"] or 0 for p in mid["periods"][:10])
        assert row["next5_cm"] == mid["windows"]["next5"]["snow_cm"]
        assert row["next5_cm"] == pytest.approx(total, abs=0.5)
        assert [p["snow_cm"] for p in row["periods"]] == [p["snow_cm"] for p in mid["periods"]]
        ens = mid["windows"]["next5"]["ens"]
        if ens:
            assert row["next5_p10_cm"] == ens["p10"] and row["next5_p90_cm"] == ens["p90"]


def test_runs(client: TestClient) -> None:
    runs = client.get("/api/runs?limit=5").json()
    assert [r["id"] for r in runs] == [2, 1] and runs[0]["status"] == "ok"


def test_no_database_is_503(settings: Settings) -> None:
    c = TestClient(
        create_app(settings.model_copy(update={"static_dir": settings.data_dir / "none"}))
    )
    assert c.get("/api/locations").status_code == 503


def test_schema_command(tmp_path) -> None:  # type: ignore[no-untyped-def]
    from snowwatch.cli import main

    out = tmp_path / "schema.json"
    assert main(["schema", "--out", str(out)]) == 0
    schema = json.loads(out.read_text())
    assert {"Snapshot", "LocationSummary", "TrendOut", "PeriodOut"} <= set(schema["$defs"])


def test_overview_rows(client: TestClient) -> None:
    rows = client.get("/api/overview").json()
    assert [r["id"] for r in rows][:2] == ["crystal", "snoqualmie"]
    whistler = next(r for r in rows if r["id"] == "whistler")
    assert 30 <= len(whistler["periods"]) <= 32 and whistler["periods"][0]["key"]
    assert whistler["next5_cm"] > 10 and whistler["run_id"] == 2
    crystal = next(r for r in rows if r["id"] == "crystal")
    assert crystal["snow_depth_cm"] is not None  # SNOTEL Morse Lake
    sunshine = next(r for r in rows if r["id"] == "sunshine")
    assert sunshine["run_id"] is None and sunshine["periods"] == []


def test_overview_has_every_elevation(client: TestClient) -> None:
    """The row's own totals and periods are the location's at mid-mountain, and its bands'
    those at the base and the summit."""
    rows = client.get("/api/overview").json()
    for row in (r for r in rows if r["run_id"]):
        snap = client.get(f"/api/locations/{row['id']}").json()
        base, summit = row["bands"]
        amounts = ("snow_cm", "rain_mm", "ptype")
        mid = row | {k: [p[k] for p in row["periods"]] for k in amounts}
        for got, want in zip((base, mid, summit), snap["bands"], strict=True):
            assert got.get("band", "mid") == want["band"]
            assert got["next5_cm"] == want["windows"]["next5"]["snow_cm"]
            assert got["d11_16_cm"] == want["windows"]["d11_16"]["snow_cm"]
            assert got["last24_cm"] == want["stats"]["last24_cm"]
            when = [(p["date"], p["kind"]) for p in want["periods"]]
            assert when == [(p["date"], p["kind"]) for p in row["periods"]]
            assert all(got[k] == [p[k] for p in want["periods"]] for k in amounts)
    whistler = next(r for r in rows if r["id"] == "whistler")
    assert whistler["bands"][0]["next5_cm"] < whistler["next5_cm"]


def test_overview_carries_the_sky(client: TestClient) -> None:
    """The first location with a forecast has the hours the sky is drawn from."""
    rows = client.get("/api/overview").json()
    assert [r["id"] for r in rows if r["sky"]] == ["crystal"]
    sky, snap = rows[0]["sky"], client.get("/api/locations/crystal").json()
    hours = snap["bands"][1]["hourly"]
    assert len(sky["hours"]["t"]) == public.SKY_HOURS and sky["now"] == snap["now"]
    assert all(v == hours[k][: public.SKY_HOURS] for k, v in sky["hours"].items())
    assert sky["sun"][0] == snap["sun"][0] and sky["sun"][-1]["date"] > sky["hours"]["t"][-1][:10]


def test_map_wind_has_every_window(client: TestClient) -> None:
    out = client.get("/api/map/wind").json()
    assert out["min_snow_cm"] == 2 and out["min_wind_kmh"] == 15
    assert out["locations"]
    for loc in out["locations"]:
        assert {"past48", "next24", "next72"} <= {r["window"] for r in loc["roses"]}
        assert -90 < loc["lat"] < 90 and loc["generated_at"]
        assert all(len(r["sectors"]) == 8 for r in loc["roses"])
        assert {f["type"] for f in loc["flags"]} <= {"rapid_warming", "rain_on_snow"}


def test_overview_cache_follows_new_runs(
    client: TestClient, settings: Settings, conn: sqlite3.Connection
) -> None:
    from snowwatch.api import public

    client.get("/api/overview")
    assert public._snapshots["rainy"][0] == 2
    run_id = repo.start_run(conn, "test")
    loc = service.get_location(conn, "rainy")
    assert loc is not None
    run_location(
        conn,
        loc,
        Fetcher(user_agent="t"),
        config(),
        run_id=run_id,
        now=captured_at(),
        ensembles=False,
        responses=load_responses(FIXTURES / "rainy"),
    )
    repo.finish_run(conn, run_id, "ok", [], 0)
    rainy = next(r for r in client.get("/api/overview").json() if r["id"] == "rainy")
    assert rainy["run_id"] == 3 and public._snapshots["rainy"][0] == 3


def test_health_reports_run_details(client: TestClient) -> None:
    body = client.get("/api/health").json()
    assert body["last_run"]["errors"] == 0 and "api_weight" in body["last_run"]


def test_avalanche_endpoint_applies_expiry(client: TestClient, conn: sqlite3.Connection) -> None:
    from snowwatch.avalanche import AvalancheDoc, AvyDay, save

    now = datetime.now(UTC)
    today = now.astimezone(ZoneInfo("America/Los_Angeles")).date()
    current = AvalancheDoc(
        provider="nac",
        center="Northwest Avalanche Center",
        center_id="NWAC",
        zone="West Slopes South",
        link="https://nwac.us",
        issued_at=(now - timedelta(hours=2)).isoformat(timespec="minutes"),
        expires_at=(now + timedelta(hours=10)).isoformat(timespec="minutes"),
        days=[
            AvyDay(date=today.isoformat(), alpine=3, treeline=2, below=1),
            AvyDay(date=(today + timedelta(days=1)).isoformat(), alpine=2, treeline=2, below=1),
        ],
    )
    save(conn, "crystal", current)
    # Just expired, the next bulletin not in yet: held, marked as such.
    late = current.model_copy(
        update={"expires_at": (now - timedelta(minutes=1)).isoformat(timespec="minutes")}
    )
    save(conn, "snoqualmie", late)
    # Expired more than a day ago: Expired.
    expired = current.model_copy(
        update={"expires_at": (now - timedelta(hours=25)).isoformat(timespec="minutes")}
    )
    save(conn, "rainy", expired)
    r = client.get("/api/avalanche")
    assert r.status_code == 200
    body = r.json()
    assert body["crystal"]["status"] == "current" and body["crystal"]["today_max"] == 3
    assert not body["crystal"]["held"]
    assert body["snoqualmie"]["status"] == "current" and body["snoqualmie"]["held"]
    assert body["snoqualmie"]["today_max"] == 3
    assert body["rainy"]["status"] == "expired" and body["rainy"]["doc"]["days"] == []
    assert body["whistler"]["status"] == "none"

    rows = {row["id"]: row for row in client.get("/api/overview").json()}
    assert rows["crystal"]["danger"] == {"level": 3, "status": "current"}
    assert rows["rainy"]["danger"] == {"level": None, "status": "expired"}

    plan = client.get("/api/plan").json()
    by_id = {row["id"]: row for row in plan["rows"]}
    if plan["date"] == today.isoformat():
        assert by_id["crystal"]["danger"] == {"level": 3, "status": "current"}
    else:
        assert by_id["crystal"]["danger"]["status"] in ("current", "not_issued")


def test_plan_a_day(client: TestClient) -> None:
    r = client.get("/api/plan")
    assert r.status_code == 200
    plan = r.json()
    assert len(plan["dates"]) == 10 and plan["date"] == plan["dates"][0]["date"]
    rows = {row["id"]: row for row in plan["rows"]}
    assert rows["sunshine"]["day"] is None  # never pulled
    assert rows["crystal"]["day"]["rating"] in ("Powder", "Great", "Good", "Fair", "Poor")
    assert rows["rainy"]["day"]["rating"] is None  # tours are never rated
    second = plan["dates"][1]["date"]
    assert client.get(f"/api/plan?date={second}").json()["date"] == second
    assert client.get("/api/plan?date=1999-01-01").status_code == 400


def test_an_answer_that_fails_leaves_nothing_behind() -> None:
    cache = respcache.ResponseCache()

    def fail() -> list[OverviewPeriod]:
        raise HTTPException(400, "no forecast for that date")

    for name in ("plan:1999-01-01", "plan:1999-01-02"):
        with pytest.raises(HTTPException):
            cache.get(name, 1, fail)
    assert cache._locks == {} and cache._entries == {}
    cache.get("plan:2026-12-11", 1, list)
    cache.get("plan:2026-12-12", 2, list)  # newer data: the date before it goes, lock and all
    assert cache._locks.keys() == cache._entries.keys() == {"plan:2026-12-12"}


def test_overview_best_day(client: TestClient) -> None:
    rows = {row["id"]: row for row in client.get("/api/overview").json()}
    best = rows["whistler"]["best_day"]
    assert best is not None and best["score"] >= 3
    assert rows["rainy"]["best_day"] is None
    assert all(
        d in [p["date"] for p in rows["whistler"]["periods"]]
        for d in rows["whistler"]["powder_dates"]
    )


def test_overview_has_coordinates_and_flags(client: TestClient, conn: sqlite3.Connection) -> None:
    from snowwatch.avalanche import AvalancheDoc, AvyDay, save

    now = datetime.now(UTC)
    today = now.astimezone(ZoneInfo("America/Los_Angeles")).date().isoformat()
    save(
        conn,
        "rainy",
        AvalancheDoc(
            provider="nac",
            center="NWAC",
            center_id="NWAC",
            zone="East Slopes North",
            link=None,
            issued_at=None,
            expires_at=(now + timedelta(hours=6)).isoformat(timespec="minutes"),
            days=[AvyDay(date=today, alpine=4, treeline=3, below=2)],
        ),
    )
    rows = {r["id"]: r for r in client.get("/api/overview").json()}
    assert rows["crystal"]["lat"] and rows["crystal"]["lon"]
    assert rows["whistler"]["flags"], "the fixture has a powder day at Whistler"
    rainy = rows["rainy"]["flags"]
    assert rainy[0]["type"] == "avalanche_danger" and rainy[0]["value"] == 4


def test_status_page(client: TestClient, conn: sqlite3.Connection) -> None:
    assert client.get("/api/status").json()["map_jobs"] == []
    repo.save_map_job(conn, "radar", 130.04, 41)
    [job] = client.get("/api/status").json()["map_jobs"]
    assert (job["job"], job["runs"], job["waited_max_s"], job["ran_max_s"]) == ("radar", 1, 130, 41)
    body = client.get("/api/status").json()
    assert body["budget"] == 10_000 and len(body["runs"]) >= 2
    ages = {a["id"]: a for a in body["locations"]}
    assert ages["crystal"]["generated_at"] and ages["sunshine"]["generated_at"] is None
    assert isinstance(body["sources"], list)


def test_verification_endpoint(client: TestClient) -> None:
    body = client.get("/api/locations/crystal/verification").json()
    assert body["station"] == "642:WA:SNTL" and body["needs_days"] >= 1
    assert body["headline"] == "cons_slr"
    assert client.get("/api/locations/nope/verification").status_code == 404


def test_map_clouds_lists_locations_with_layers(
    client: TestClient, conn: sqlite3.Connection
) -> None:
    assert client.get("/api/map/clouds").json() == {"locations": []}  # the fixtures predate it
    run_id = repo.start_run(conn, "test")
    loc = service.get_location(conn, "crystal")
    assert loc is not None
    responses = {**load_responses(FIXTURES / "crystal"), "clouds": synthetic_clouds({})}
    res = run_location(
        conn,
        loc,
        Fetcher(user_agent="t"),
        config(),
        run_id=run_id,
        now=captured_at() + timedelta(hours=1),
        ensembles=False,
        responses=responses,
    )
    assert res.ok
    repo.finish_run(conn, run_id, "ok", [], 0)
    r = client.get("/api/map/clouds")
    assert r.status_code == 200 and "max-age=60" in r.headers["cache-control"]
    (got,) = r.json()["locations"]
    assert got["id"] == "crystal" and got["summit_m"] > got["base_m"]
    clouds = got["clouds"]
    assert clouds["model"] == "gfs_seamless" and clouds["step_h"] == 1
    # From 3 h ago to 10 days ahead.
    now_h = int(captured_at().timestamp()) // 3600 * 3600 + 3600
    assert clouds["start"] == now_h - 3 * 3600 and len(clouds["layers"]) == 3 + 240
    assert any(clouds["layers"])


def test_compare_days(client: TestClient) -> None:
    r = client.get("/api/compare")
    assert r.status_code == 200
    rows = {row["id"]: row for row in r.json()["rows"]}
    assert "sunshine" not in rows  # never pulled
    crystal = rows["crystal"]
    assert [b["band"] for b in crystal["bands"]] == ["base", "mid", "summit"]
    mid = crystal["bands"][1]
    assert len(mid["days"]) == 10
    snap = client.get("/api/locations/crystal").json()
    periods = snap["bands"][1]["periods"]
    first = mid["days"][0]["date"]
    want = sum(p["snow_cm"] or 0 for p in periods if p["date"] == first)
    assert abs(mid["days"][0]["snow_cm"] - want) < 0.01
    fl = [
        v
        for t, v in zip(
            snap["bands"][1]["hourly"]["t"], snap["bands"][1]["hourly"]["fl_m"], strict=True
        )
        if t.startswith(first) and v is not None
    ]
    assert mid["days"][0]["fl_min_m"] == min(fl)
    sl = [
        v
        for t, v in zip(
            snap["bands"][1]["hourly"]["t"],
            snap["bands"][1]["hourly"]["snow_level_m"],
            strict=True,
        )
        if t.startswith(first) and v is not None
    ]
    assert mid["days"][0]["sl_min_m"] == min(sl)


CACHED = ["/api/locations", "/api/overview", "/api/compare", "/api/map/clouds", "/api/map/wind"]
# The fixtures have no cloud layers, so /map/clouds is empty whatever changes (its ETag is
# the body's); test_map_clouds_lists_locations_with_layers covers it after a new run.
CHANGING = [p for p in CACHED if p != "/api/map/clouds"]


@pytest.mark.parametrize("path", [*CACHED, "/api/plan"])
def test_multi_location_responses_have_etags(client: TestClient, path: str) -> None:
    """Built once, sent with a content ETag: a match is a 304; gzip and plain agree."""
    plain = client.get(path, headers={"accept-encoding": "identity"})
    assert plain.status_code == 200 and "content-encoding" not in plain.headers
    etag = plain.headers["etag"]
    assert plain.headers["cache-control"] == respcache.CACHE_CONTROL
    zipped = client.get(path, headers={"accept-encoding": "gzip"})
    assert zipped.headers["content-encoding"] == "gzip" and zipped.headers["etag"] == etag
    assert zipped.content == plain.content  # httpx unzips
    again = client.get(path, headers={"if-none-match": etag})
    assert again.status_code == 304 and again.content == b"" and again.headers["etag"] == etag


ONE = "/api/locations/crystal"


@pytest.mark.parametrize(
    "path",
    [
        "/api/overview",
        ONE,
        f"{ONE}/trend",
        f"{ONE}/verification",
        f"{ONE}/nearby",
        "/api/avalanche",
        "/api/map/concern",
        "/api/spot/nearby?lat=47&lon=-121",
    ],
)
def test_an_unchanged_answer_is_not_sent_again(client: TestClient, path: str) -> None:
    """Whichever way the browser sends the tag back: as it was, marked weak by a proxy that
    compressed the answer (Cloudflare), or among others."""
    first = client.get(path)
    tag = first.headers["etag"]
    assert first.status_code == 200 and tag.startswith('"')
    for sent in (tag, f"W/{tag}", f'"other", W/{tag}', "*"):
        again = client.get(path, headers={"if-none-match": sent})
        assert again.status_code == 304 and again.content == b""
        assert again.headers["cache-control"] == first.headers["cache-control"]
    changed = client.get(path, headers={"if-none-match": '"other", W/"another"'})
    assert changed.status_code == 200 and changed.json() == first.json()


def _new_crystal_run(conn: sqlite3.Connection, hours: float) -> None:
    run_id = repo.start_run(conn, "test")
    loc = service.get_location(conn, "crystal")
    assert loc is not None
    res = run_location(
        conn,
        loc,
        Fetcher(user_agent="t"),
        config(),
        run_id=run_id,
        now=captured_at() + timedelta(hours=hours),
        ensembles=False,
        responses=load_responses(FIXTURES / "crystal"),
    )
    assert res.ok
    repo.finish_run(conn, run_id, "ok", [], 0)


@pytest.mark.parametrize("path", CHANGING)
def test_a_new_snapshot_rebuilds(client: TestClient, conn: sqlite3.Connection, path: str) -> None:
    before = client.get(path)
    _new_crystal_run(conn, 9)
    after = client.get(path, headers={"if-none-match": before.headers["etag"]})
    assert after.status_code == 200 and after.headers["etag"] != before.headers["etag"]
    if path in ("/api/locations", "/api/overview"):
        row = next(r for r in after.json() if r["id"] == "crystal")
        assert row["run_id"] == max(r["run_id"] for r in before.json() if r["run_id"]) + 1


@pytest.mark.parametrize("path", CHANGING)
def test_a_location_change_rebuilds(
    client: TestClient, conn: sqlite3.Connection, path: str
) -> None:
    before = client.get(path).headers["etag"]
    ids = [loc.id for loc in service.list_locations(conn)]
    service.set_order(conn, [ids[1], ids[0], *ids[2:]])
    assert client.get(path).headers["etag"] != before
    reordered = client.get(path).headers["etag"]
    service.archive_location(conn, "crystal")
    assert client.get(path).headers["etag"] != reordered


def test_overview_is_rebuilt_each_minute_for_the_clock(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Avalanche expiry and today's date move with the clock, so /overview and /plan are
    rebuilt after CLOCK_TTL_S even when nothing was stored."""
    builds = 0
    real = public.avalanche_views

    def counted(conn: sqlite3.Connection) -> Any:
        nonlocal builds
        builds += 1
        return real(conn)

    monkeypatch.setattr(public, "avalanche_views", counted)
    clock = [1000.0]
    monkeypatch.setattr(respcache.time, "monotonic", lambda: clock[0])
    first = client.get("/api/overview")
    client.get("/api/overview")
    assert builds == 1
    clock[0] += public.CLOCK_TTL_S + 1
    again = client.get("/api/overview", headers={"if-none-match": first.headers["etag"]})
    assert builds == 2 and again.status_code == 304  # rebuilt, nothing changed


def test_cache_builds_once_and_drops_stale_dates() -> None:
    cache = respcache.ResponseCache()
    calls = 0

    def build() -> OverviewPeriod:
        nonlocal calls
        calls += 1
        time.sleep(0.05)
        return OverviewPeriod(key="d1", label="Mon", kind="day", date="2026-12-10", snow_cm=None)

    with ThreadPoolExecutor(8) as pool:
        etags = {e.etag for e in pool.map(lambda _: cache.get("x", 1, build), range(8))}
    assert calls == 1 and len(etags) == 1
    cache.get("plan:a", 1, build)
    cache.get("plan:b", 1, build)
    cache.get("plan:c", 2, build)  # a new key: a and b are out of date
    assert set(cache._entries) == {"x", "plan:c"}


def test_widget_is_small_and_matches_the_snapshot(client: TestClient) -> None:
    r = client.get("/api/widget/crystal")
    assert r.status_code == 200 and r.headers["etag"]
    assert len(r.content) < 8_000
    w = r.json()
    snap = json.loads(client.get("/api/locations/crystal").content)
    mid = snap["bands"][1]
    assert w["name"] == snap["location"]["name"]
    assert w["next5_cm"] == mid["windows"]["next5"]["snow_cm"]
    assert w["next24_cm"] == mid["stats"]["next24_cm"]
    assert [b["band"] for b in w["bands"]] == ["base", "mid", "summit"]
    assert w["bands"][2]["temp_c"] == snap["bands"][2]["stats"]["temp_now_c"]
    assert w["bands"][2]["gust_kmh"] == snap["bands"][2]["hourly"]["gust_kmh"][0]
    assert [p["key"] for p in mid["periods"][:14]] == [
        f"{p['date']}-{p['kind']}" for p in w["periods"]
    ]
    assert 0 < len(w["days"]) <= 7


def test_widget_unknown_or_never_pulled(client: TestClient) -> None:
    assert client.get("/api/widget/nowhere").status_code == 404
    assert client.get("/api/widget/sunshine").status_code == 404
