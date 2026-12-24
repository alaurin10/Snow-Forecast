from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from snowwatch.locations import service
from snowwatch.models import Band, Location
from snowwatch.store.db import connect, migrate, table_names
from tests.helpers import seed

EXPECTED = {
    "locations",
    "jobs",
    "runs",
    "snapshots",
    "ensemble_cache",
    "ensemble_shadow",
    "ensemble_state",
    "spot_ensembles",
    "forecast_daily",
    "obs_daily",
    "owner_sessions",
    "push_subs",
    "source_status",
    "avalanche",
    "flag_log",
    "api_usage",
    "catalog_ski_areas",
    "snotel_stations",
    "avy_zones",
    "push_told",
    "webcams_applied",
    "model_runs",
    "schema_migrations",
}


def test_migrate_creates_every_table_once(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite")
    assert migrate(conn) == [
        "001_init",
        "002_avalanche_doc",
        "003_m6",
        "004_owner_sessions",
        "005_cleanup",
        "006_push_log",
        "007_snotel_start_of_day",
        "008_webcams_applied",
        "009_api_usage",
        "010_ensemble_shadow",
        "011_spot_ensembles",
        "012_model_runs",
        "013_job_arg",
        "014_calibration",
        "015_past_check",
        "016_push_briefing",
        "017_revelstoke_point",
        "018_drop_past_check",
        "019_snow_ratio",
    ]
    assert table_names(conn) >= EXPECTED
    assert not table_names(conn) & {"alerts", "obs_hourly", "push_log", "past_check"}
    assert migrate(conn) == []


def test_revelstoke_moves_to_the_resort_unless_it_was_edited(tmp_path: Path) -> None:
    new = seed()["revelstoke"]
    old = [b.model_copy(update={"lat": 51.0, "lon": -118.16}) for b in new.bands]
    edited = [*old[:2], old[2].model_copy(update={"lat": 50.95})]

    def after(bands: list[Band] | None, name: str) -> tuple[Location | None, int]:
        """The location once a database from before the migration has it."""
        conn = connect(tmp_path / f"{name}.sqlite")
        migrate(conn)
        if bands is not None:
            loc = new.model_copy(update={"bands": bands})
            service.upsert_location(conn, loc, max_locations=25, by="owner")
        with conn:
            conn.execute("DELETE FROM schema_migrations WHERE version = '017_revelstoke_point'")
            if bands is not None:
                conn.execute("INSERT INTO ensemble_cache VALUES ('revelstoke', 'gefs', 'x', 'x')")
        assert migrate(conn) == ["017_revelstoke_point"]
        left = conn.execute("SELECT count(*) FROM ensemble_cache").fetchone()[0]
        return service.get_location(conn, "revelstoke"), left

    moved, ensembles = after(old, "old")
    assert moved is not None and moved.bands == new.bands and ensembles == 0
    kept, ensembles = after(edited, "edited")
    assert kept is not None and kept.bands == edited and ensembles == 1
    assert after(None, "gone") == (None, 0)


def test_saved_forecasts_are_restated_at_the_new_snow_ratios(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite")
    migrate(conn)
    service.upsert_location(conn, seed()["crystal"], max_locations=25, by="owner")
    # 10 mm of snow water a day (7 cm at 7:1) at 17:1, half 8:1 and half 14:1, then none.
    old = {"2026-12-20": (7.0, 17.0), "2026-12-21": (7.0, 11.0), "2026-12-22": (0.0, 0.0)}
    with conn:
        conn.execute("DELETE FROM schema_migrations WHERE version = '019_snow_ratio'")
        conn.execute(
            "INSERT INTO runs (id, kind, status, started_at) VALUES (1, 'full', 'ok', 'x')"
        )
        for day, (cons, slr) in old.items():
            for source, cm in (("cons", cons), ("cons_slr", slr), ("cons_cal", 2 * slr)):
                conn.execute(
                    "INSERT INTO forecast_daily VALUES ('crystal', 1, 'x', ?, ?, ?, 10)",
                    (day, source, cm),
                )
    assert migrate(conn) == ["019_snow_ratio"]
    got = {
        (r["target_date"][-2:], r["source"]): r["snow_cm"]
        for r in conn.execute("SELECT * FROM forecast_daily")
    }
    assert [got[d, "cons"] for d in ("20", "21", "22")] == [7.0, 7.0, 0.0]
    assert [got[d, "cons_slr"] for d in ("20", "21", "22")] == [12.0, 8.0, 0.0]
    assert [got[d, "cons_cal"] for d in ("20", "21", "22")] == [24.0, 16.0, 0.0]


def test_wal_mode_and_foreign_keys(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite")
    assert conn.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1


def test_readonly_connection_does_not_create_file(tmp_path: Path) -> None:
    path = tmp_path / "missing.sqlite"
    with pytest.raises(sqlite3.OperationalError):
        connect(path, readonly=True)
    assert not path.exists()


def test_avalanche_doc_column(tmp_path: Path) -> None:
    conn = connect(tmp_path / "db.sqlite")
    migrate(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(avalanche)")}
    assert "doc_json" in cols
