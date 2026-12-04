from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from snowwatch.store.db import connect, migrate, table_names

EXPECTED = {
    "locations",
    "jobs",
    "runs",
    "snapshots",
    "ensemble_cache",
    "ensemble_shadow",
    "ensemble_state",
    "spot_ensembles",
    "past_check",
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
    ]
    assert table_names(conn) >= EXPECTED
    assert not table_names(conn) & {"alerts", "obs_hourly", "push_log"}
    assert migrate(conn) == []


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
