from __future__ import annotations

from pathlib import Path

import pytest

from snowwatch import cli
from snowwatch.scheduler import Worker, build_scheduler
from snowwatch.settings import Settings
from snowwatch.store import repo
from snowwatch.store.db import connect
from tests.helpers import FIXTURES, config


@pytest.fixture
def env(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Settings:
    s = Settings(data_dir=tmp_path / "data", site_spacing_s=0)
    monkeypatch.setattr(cli, "get_settings", lambda: s)
    return s


def test_init_rebuild_and_show(env: Settings, capsys: pytest.CaptureFixture[str]) -> None:
    assert cli.main(["init"]) == 0
    assert cli.main(["init"]) == 0  # second time: seed skipped
    assert cli.main(["rebuild", "--from", str(FIXTURES)]) == 0
    capsys.readouterr()
    assert cli.main(["show", "whistler"]) == 0
    out = capsys.readouterr().out
    assert "Whistler" in out and "Next 5 days" in out and "GEPS 21" in out
    assert out.count("\n") > 25
    assert cli.main(["show", "nowhere"]) == 1


def test_budget_and_locations(
    env: Settings, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    cli.main(["init"])
    capsys.readouterr()
    cli.main(["budget"])
    assert "6 active locations" in capsys.readouterr().out
    out = tmp_path / "export.yaml"
    assert cli.main(["locations", "export", str(out)]) == 0
    assert "crystal" in out.read_text()
    assert cli.main(["backup"]) == 0
    assert list(env.backup_dir.glob("snowwatch-*.db"))


def test_webcams_from_a_file_change_nothing_else(env: Settings, tmp_path: Path) -> None:
    from snowwatch.locations import service
    from snowwatch.store.db import connect

    cli.main(["init"])
    conn = connect(env.database)
    before = service.get_location(conn, "crystal")
    f = tmp_path / "webcams.yaml"
    f.write_text(
        "crystal:\n"
        "  - name: Summit 360\n"
        "    url: https://crystalmountainresort.roundshot.com/summit/\n"
        "    video_url: https://crystalmountainresort.roundshot.com/summit/\n"
        "  - name: Paradise\n"
        "    url: https://www.nps.gov/mora/learn/photosmultimedia/webcams.htm\n"
        "    image_url: https://www.nps.gov/webcams-mora/mountain.jpg\n"
        "whistler:\n"
        "  - name: Peak\n"
        "    url: https://www.whistlerblackcomb.com/\n"
        "    video_url: https://live9.brownrice.com/?sn=whistlerpeak\n"
    )
    assert cli.main(["locations", "webcams", str(f)]) == 0
    after = service.get_location(conn, "crystal")
    assert before is not None and after is not None
    assert [w.name for w in after.webcams] == ["Summit 360", "Paradise"]
    assert after.model_copy(update={"webcams": before.webcams}) == before
    whistler = service.get_location(conn, "whistler")
    assert whistler is not None
    assert whistler.webcams[0].video_url == "https://player.brownrice.com/embed/whistlerpeak"
    queued = {r["location_id"] for r in conn.execute("SELECT location_id FROM jobs")}
    assert queued == {"crystal", "whistler"}

    # One bad entry (or an unknown location) and nothing is saved.
    f.write_text("crystal: []\nnowhere: []\n")
    with pytest.raises(ValueError, match="nowhere"):
        cli.main(["locations", "webcams", str(f)])
    f.write_text("crystal: []\nwhistler:\n  - {name: X, url: 'javascript:alert(1)'}\n")
    with pytest.raises(ValueError, match="whistler"):
        cli.main(["locations", "webcams", str(f)])
    after = service.get_location(conn, "crystal")
    assert after is not None and len(after.webcams) == 2


def test_scheduler_jobs(env: Settings) -> None:
    sched = build_scheduler(Worker(env, config()))
    ids = {j.id for j in sched.get_jobs()}
    runs = [f"run-{h:02d}:30" for h in range(0, 24, 3)]
    assert {*runs, "jobs", "nightly", "weekly"} <= ids
    ens = {j.id: j.kwargs.get("ensembles") for j in sched.get_jobs() if j.id.startswith("run-")}
    # Each ensemble system follows its own schedule.ensemble_runs (milestone 4).
    assert ens == dict.fromkeys(runs)


def test_healthcheck_pings(env: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from snowwatch import scheduler

    pings: list[str] = []
    s = env.model_copy(
        update={
            "healthchecks_run_url": "https://hc.test/run",
            "healthchecks_backup_url": "https://hc.test/bk",
        }
    )
    w = Worker(s, config(), ping=pings.append)
    cli.main(["init"])

    class Res:
        def __init__(self, ok: bool) -> None:
            self.ok = ok
            self.location_id = "crystal"

    # After the forecasts, a run fetches the avalanche forecasts: not what's tested here,
    # and from the network (minutes of retries without one).
    monkeypatch.setattr(Worker, "_avalanche", lambda self, conn, fetcher: {})
    monkeypatch.setattr(scheduler, "run_all", lambda *a, **k: (1, [Res(False)]))
    w.full_run(ensembles=False)
    assert pings == []  # nothing succeeded
    monkeypatch.setattr(scheduler, "run_all", lambda *a, **k: (2, [Res(True)]))
    w.full_run(ensembles=False)
    w.nightly()
    assert pings == ["https://hc.test/run", "https://hc.test/bk"]

    def boom(url: str) -> None:
        raise OSError("offline")

    Worker(s, config(), ping=boom).nightly()  # a failed ping never breaks the job


def test_no_ping_without_url(env: Settings) -> None:
    pings: list[str] = []
    w = Worker(env, config(), ping=pings.append)
    cli.main(["init"])
    w.nightly()
    assert pings == []


def test_worker_healthcheck(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    import os
    import time

    from snowwatch import cli

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["healthcheck", "worker"]) == 1  # no heartbeat yet
    settings.heartbeat_path.parent.mkdir(parents=True, exist_ok=True)
    settings.heartbeat_path.touch()
    assert cli.main(["healthcheck", "worker"]) == 0
    old = time.time() - 600
    os.utime(settings.heartbeat_path, (old, old))
    assert cli.main(["healthcheck", "worker"]) == 1


def test_briefings_job(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    """Push briefings are their own job, not part of a run, and never raise."""
    from snowwatch import briefing

    calls: list[object] = []
    monkeypatch.setattr(briefing, "run", lambda *a, **k: calls.append(a) or 0)
    cli.main(["init"])
    w = Worker(env, config())
    assert "briefings" in {j.id for j in build_scheduler(w).get_jobs()}
    w.briefings()
    assert calls == []  # push is off without keys
    w.settings = env.model_copy(update={"vapid_public_key": "pub", "vapid_private_key": "priv"})
    w.briefings()
    assert len(calls) == 1

    def boom(*a: object, **k: object) -> int:
        raise RuntimeError("boom")

    monkeypatch.setattr(briefing, "run", boom)
    w.briefings()  # only logged
    assert "push briefings failed" in capfd.readouterr().err


def test_nwac_observations_job(
    env: Settings, monkeypatch: pytest.MonkeyPatch, capfd: pytest.CaptureFixture[str]
) -> None:
    from snowwatch import nwac_obs

    calls: list[Path] = []

    def fake_refresh(path: Path, box: object) -> object:
        calls.append(path)
        raise RuntimeError("boom")  # only logged

    monkeypatch.setattr(nwac_obs, "refresh", fake_refresh)
    cfg = config()
    w = Worker(env, cfg)
    cli.main(["init"])  # the seed has Crystal and Snoqualmie, in NWAC's area
    monkeypatch.setattr(nwac_obs, "available", lambda: False)
    w.nwac_observations()
    w.nwac_observations()
    assert calls == [] and capfd.readouterr().err.count("need Playwright") == 1
    monkeypatch.setattr(nwac_obs, "available", lambda: True)
    assert cli.main(["map", "nwac"]) == 0
    assert calls == [env.nwac_obs_path] and "NWAC observations failed" in capfd.readouterr().err
    # Not while a forecast run holds the worker's lock.
    with w.lock:
        w.nwac_observations()
    assert len(calls) == 1 and "wait for the forecast run" in capfd.readouterr().err
    off = cfg.model_copy(update={"map": cfg.map.model_copy(update={"nwac_obs": False})})
    Worker(env, off).nwac_observations()
    monkeypatch.setattr(nwac_obs, "in_area", lambda lat, lon: False)
    w.nwac_observations()
    assert len(calls) == 1
    assert "nwac_observations" in {j.id for j in build_scheduler(w).get_jobs()}


def test_memory_is_trimmed_after_every_job(env: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from snowwatch import scheduler

    calls: list[int] = []

    class FakeLibc:
        def malloc_trim(self, pad: int) -> int:
            calls.append(pad)
            return 1

    sched = build_scheduler(Worker(env, config()))
    listeners = [cb for cb, _mask in sched._listeners]
    assert scheduler.trim_memory in listeners
    monkeypatch.setattr(scheduler, "_LIBC", FakeLibc())
    scheduler.trim_memory()
    assert calls == [0]
    monkeypatch.setattr(scheduler, "_LIBC", None)
    scheduler.trim_memory()  # not glibc: nothing to do
    assert calls == [0]
    assert scheduler._libc() is not None  # this test runs on Linux


def test_heavy_jobs_share_a_small_pool(env: Settings) -> None:
    from snowwatch import scheduler

    sched = build_scheduler(Worker(env, config()))
    jobs = {j.id: j.executor for j in sched.get_jobs()}
    heavy = {i for i, ex in jobs.items() if ex == "heavy"}
    assert heavy == scheduler.HEAVY_JOBS & jobs.keys()
    assert {"radar", "forecast_frames", "weather_layers", "long_range"} <= heavy
    assert jobs["heartbeat"] == jobs["jobs"] == jobs["watch_models"] == "default"
    assert sched._executors["heavy"]._pool._max_workers == scheduler.HEAVY_THREADS


def test_heavy_jobs_keep_how_long_they_waited_and_ran(
    env: Settings, caplog: pytest.LogCaptureFixture
) -> None:
    import logging
    from datetime import UTC, datetime, timedelta
    from types import SimpleNamespace

    from snowwatch.scheduler import HeavyTimes

    worker = Worker(env, config())
    times = HeavyTimes(worker.save_map_job)
    ran: list[int] = []
    job = times.wrap("radar", lambda: ran.append(1))
    job()  # it starts now; it was due 90 s ago (both threads were busy)
    due = datetime.now(UTC) - timedelta(seconds=90)
    with caplog.at_level(logging.INFO, logger="snowwatch.worker"):
        times.finished(SimpleNamespace(job_id="radar", scheduled_run_time=due))  # type: ignore[arg-type]
    waited, took = times.last["radar"]
    assert ran == [1] and 89 <= waited <= 92 and 0 <= took < 5
    assert "radar waited 90 s for a heavy thread" in caplog.text
    # A light job (not wrapped) is left alone.
    times.finished(SimpleNamespace(job_id="heartbeat", scheduled_run_time=due))  # type: ignore[arg-type]
    assert "heartbeat" not in times.last
    # Kept for the Status page: how many runs, and the longest wait of them.
    conn = connect(env.database)
    repo.save_map_job(conn, "radar", 12, 34)
    since = datetime.now(UTC) - timedelta(hours=1)
    [row] = repo.map_jobs(conn, since)
    assert (row["job"], row["runs"], row["ran_max_s"]) == ("radar", 2, 34)
    assert 89 <= row["waited_max_s"] <= 92
    assert repo.map_jobs(conn, since + timedelta(hours=2)) == []


def test_layers_asked_for_while_drawing_draw_once_more(
    env: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    worker = Worker(env, config())
    drawn: list[str] = []
    asks = [1]  # one request, during the first draw

    def draw(name: str) -> None:
        drawn.append(name)
        if asks:
            asks.pop()
            # New long-range data lands while the layers draw: its redraw can't start
            # (the lock is held), so it asks for one and returns at once.
            worker.weather_layers()
            assert drawn == ["layers"]

    monkeypatch.setattr(worker, "_draw_map", draw)
    worker.weather_layers()
    assert drawn == ["layers", "layers"]  # once more, after the first
    drawn.clear()
    worker.weather_layers()
    assert drawn == ["layers"]  # nothing asked meanwhile: once
