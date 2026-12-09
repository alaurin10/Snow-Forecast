from __future__ import annotations

import sqlite3
from datetime import timedelta
from pathlib import Path

import pytest

from snowwatch import jobs, mountain
from snowwatch.http import Fetcher
from snowwatch.locations import service
from snowwatch.pipeline import run_all
from snowwatch.store import repo
from snowwatch.store.backup import backup
from tests.helpers import SEED, captured_at, config, fixture_transport, lookup_rows


def fetcher(**kw) -> Fetcher:  # type: ignore[no-untyped-def]
    return Fetcher(user_agent="test", transport=fixture_transport(**kw), sleep=lambda s: None)


@pytest.fixture
def seeded(conn: sqlite3.Connection) -> sqlite3.Connection:
    service.import_yaml(conn, SEED, max_locations=25)
    return conn


def run(conn: sqlite3.Connection, f: Fetcher, **kw):  # type: ignore[no-untyped-def]
    return run_all(conn, f, config(), now=captured_at(), spacing_s=0, sleep=lambda s: None, **kw)


def test_full_run_stores_every_location(
    seeded: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The station lists the lookups keep on a running server (helpers.lookup_rows).
    monkeypatch.setattr(mountain, "nearby_rows", lambda conn, loc: lookup_rows())
    calls: list[str] = []
    run_id, results = run(seeded, fetcher(log=calls), ensembles=True)
    assert [r.ok for r in results] == [True] * 6
    assert not [c for c in calls if c.startswith("unmatched")]
    status = seeded.execute(
        "SELECT status, api_weight FROM runs WHERE id = ?", (run_id,)
    ).fetchone()
    assert status["status"] == "ok" and status["api_weight"] > 100
    snap = repo.latest_snapshot(seeded, "crystal")
    assert snap is not None and snap.run_id == run_id
    assert snap.snotel is not None and snap.snotel.name == "Morse Lake"
    n_daily = seeded.execute("SELECT COUNT(*) FROM forecast_daily").fetchone()[0]
    assert n_daily > 500
    assert seeded.execute("SELECT COUNT(*) FROM obs_daily").fetchone()[0] >= 90
    assert seeded.execute("SELECT COUNT(*) FROM ensemble_cache").fetchone()[0] == 18
    # A forecast at each SNOTEL station's own spot and elevation, for the scorecard: the
    # days its models cover in full (the first day is partial, the third runs out).
    stn = seeded.execute(
        "SELECT location_id, COUNT(*) n FROM forecast_daily WHERE source = 'stn_cons' "
        "GROUP BY location_id ORDER BY location_id"
    ).fetchall()
    assert [r["location_id"] for r in stn] == ["crystal", "rainy", "snoqualmie"]
    assert all(r["n"] >= 1 for r in stn)
    assert "crystal/station" in calls
    # Each location's cloud layers, for the map's 3D clouds.
    assert calls.count("synthetic clouds") == 6
    assert snap.clouds is not None and snap.clouds.model == "gfs_seamless"
    # The same clouds give the visibility at each band, ten days of it.
    # Up to ten days, stopping where the clouds answer (from the capture's midnight) ends.
    assert snap.sky is not None and len(snap.sky.vis) == 3 and 200 < len(snap.sky.cloud) <= 240
    assert all(len(v) == len(snap.sky.cloud) for v in snap.sky.vis)
    assert snap.sky.start == snap.bands[0].hourly.t[0]
    # The chart's low, mid and high cloud come from the same models as the cross-section
    # (the made-up clouds' own layers), as far as they reach.
    hr = snap.bands[1].hourly
    k = hr.t.index(snap.sky.start)
    assert set(hr.cloud_low[k : k + 200]) == {40, 90}
    assert set(hr.cloud_mid[k : k + 200]) == {0} and set(hr.cloud_high[k : k + 200]) == {10}
    ca = repo.latest_snapshot(seeded, "whistler")
    assert ca is not None and ca.clouds is not None and ca.clouds.model == "gem_seamless"
    # Weather stations on the mountain, found in each network's list (mountain.py).
    assert [(s.band, s.name) for s in ca.on_mountain] == [
        ("mid", "Whistler Roundhouse"),
        ("base", "Whistler - Nesters"),
    ]
    assert {"eccc/stations", "eccc/1108906", "eccc/1100875"} <= set(calls)
    # Crystal's snow station, Morse Lake, is on the mountain: its own records, not asked
    # for again. Snoqualmie also has Hyak's cooperative observer at its base.
    assert [(s.name, s.snow_method) for s in snap.on_mountain] == [("Morse Lake", "sensor")]
    assert not [c for c in calls if "SNTL" in c and "21C17S" in c]
    snoq = repo.latest_snapshot(seeded, "snoqualmie")
    assert snoq is not None and "Hyak" in [s.name for s in snoq.on_mountain]
    assert "acis/USC00453859" in calls


def test_clouds_failing_is_only_a_warning(seeded: sqlite3.Connection) -> None:
    _, results = run(seeded, fetcher(fail=("clouds",)), ensembles=True)
    assert all(r.ok for r in results)
    assert any("clouds" in e for r in results for e in r.errors)
    snap = repo.latest_snapshot(seeded, "crystal")
    assert snap is not None and snap.clouds is None


def test_ensembles_are_reused_between_ensemble_runs(seeded: sqlite3.Connection) -> None:
    run(seeded, fetcher(), ensembles=True)
    calls: list[str] = []
    run(seeded, fetcher(log=calls), ensembles=False)
    assert not [c for c in calls if "/ens_" in c]
    snap = repo.latest_snapshot(seeded, "whistler")
    assert snap is not None and len(snap.ensembles) == 3


def test_stale_cache_is_refetched(seeded: sqlite3.Connection) -> None:
    run(seeded, fetcher(), ensembles=True)
    calls: list[str] = []
    later = captured_at() + timedelta(hours=14)
    run_all(
        seeded,
        fetcher(log=calls),
        config(),
        now=later,
        spacing_s=0,
        ensembles=False,
        sleep=lambda s: None,
    )
    assert len([c for c in calls if "/ens_" in c]) == 18


def test_optional_failures_are_warnings(seeded: sqlite3.Connection) -> None:
    _, results = run(
        seeded, fetcher(fail=("ens_", "upper", "nws_alerts", "snotel")), ensembles=True
    )
    assert all(r.ok for r in results)
    assert any("ens_ecmwf_ifs025" in e for r in results for e in r.errors)
    snap = repo.latest_snapshot(seeded, "crystal")
    assert snap is not None and snap.ensembles == {} and snap.snotel is None
    status = seeded.execute("SELECT status FROM runs ORDER BY id DESC LIMIT 1").fetchone()[0]
    assert status == "partial"


def test_failed_location_keeps_last_snapshot(seeded: sqlite3.Connection) -> None:
    first, _ = run(seeded, fetcher(), ensembles=True)
    second, results = run(seeded, fetcher(fail=("crystal/multi",)), ensembles=False)
    by_id = {r.location_id: r for r in results}
    assert not by_id["crystal"].ok and by_id["whistler"].ok
    snap = repo.latest_snapshot(seeded, "crystal")
    assert snap is not None and snap.run_id == first
    whistler = repo.latest_snapshot(seeded, "whistler")
    assert whistler is not None and whistler.run_id == second


def test_snapshots_are_pruned(seeded: sqlite3.Connection, monkeypatch: pytest.MonkeyPatch) -> None:
    assert repo.SNAPSHOTS_KEPT == 24  # a day of hourly runs (milestone 4)
    monkeypatch.setattr(repo, "SNAPSHOTS_KEPT", 3)
    for _ in range(5):
        run(seeded, fetcher(), only=["sunshine"], ensembles=False)
    n = seeded.execute("SELECT COUNT(*) FROM snapshots WHERE location_id='sunshine'").fetchone()[0]
    assert n == repo.SNAPSHOTS_KEPT


def test_job_queue(seeded: sqlite3.Connection) -> None:
    a = jobs.enqueue(seeded, "pull", "crystal", "me@example.com")
    b = jobs.enqueue(seeded, "pull", "rainy")
    assert jobs.pending(seeded) == 2
    first = jobs.claim_next(seeded)
    assert first is not None and first["id"] == a and first["status"] == "running"
    jobs.finish(seeded, a)
    second = jobs.claim_next(seeded)
    assert second is not None and second["id"] == b
    jobs.finish(seeded, b, error="boom")
    assert jobs.claim_next(seeded) is None
    rows = {r["id"]: r["status"] for r in seeded.execute("SELECT id, status FROM jobs")}
    assert rows == {a: "done", b: "failed"}


def test_backup_keeps_newest(seeded: sqlite3.Connection, tmp_path: Path) -> None:
    from datetime import date

    for day in range(1, 18):
        backup(seeded, tmp_path, today=date(2026, 11, day))
    dbs = sorted(p.name for p in tmp_path.glob("snowwatch-*.db"))
    assert len(dbs) == 14 and dbs[-1] == "snowwatch-20261117.db"
    restored = sqlite3.connect(tmp_path / dbs[-1])
    assert restored.execute("SELECT COUNT(*) FROM locations").fetchone()[0] == 6
    assert (tmp_path / "locations-20261117.yaml").read_text().startswith("- id: crystal")
