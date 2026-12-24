from __future__ import annotations

import socket
import sqlite3
from pathlib import Path
from typing import Any

import pytest

from snowwatch.config import ForecastConfig, load_forecast_config
from snowwatch.models import Location
from snowwatch.settings import REPO_ROOT, Settings
from snowwatch.store.db import connect, migrate

SEED = REPO_ROOT / "config" / "seed-locations.yaml"


APP_ENV_VARS = (
    "ENV",
    "DATA_DIR",
    "DB_PATH",
    "STATIC_DIR",
    "CONFIG_DIR",
    "NWS_CONTACT",
    "OWNER_PASSWORD",
    "PUBLIC_URL",
    "TRUSTED_PROXY",
    "CONTACT_EMAIL",
    "MAX_LOCATIONS",
    "SITE_SPACING_S",
    "OPEN_METEO_URL",
    "OPEN_METEO_FALLBACK",
    "OPEN_METEO_DAILY_BUDGET",
    "HEALTHCHECKS_RUN_URL",
    "HEALTHCHECKS_BACKUP_URL",
    "HAZARD_INDEX",
)


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must not see the real app settings of the machine they run on."""
    for name in APP_ENV_VARS:
        monkeypatch.delenv(name, raising=False)


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """A test that forgets a stand-in fails at once, rather than downloading for a minute."""
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):  # a proxy looks hosts up itself
        monkeypatch.delenv(name, raising=False)
        monkeypatch.delenv(name.lower(), raising=False)
    real = socket.getaddrinfo

    def local_only(host: Any, *args: Any, **kwargs: Any) -> Any:
        if host in (None, "localhost", "127.0.0.1", "::1"):
            return real(host, *args, **kwargs)
        raise AssertionError(f"a test asked the network for {host}")

    monkeypatch.setattr(socket, "getaddrinfo", local_only)


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data", site_spacing_s=0, max_locations=25)


@pytest.fixture
def conn(settings: Settings) -> sqlite3.Connection:
    c = connect(settings.database)
    migrate(c)
    return c


@pytest.fixture(scope="session")
def cfg() -> ForecastConfig:
    return load_forecast_config(REPO_ROOT / "config" / "forecast.yaml")


def make_location(**over: Any) -> Location:
    data: dict[str, Any] = {
        "id": "testhill",
        "name": "Test Hill",
        "kind": "resort",
        "country": "US",
        "tz": "America/Los_Angeles",
        "bands": [
            {"band": "base", "label": "Base", "lat": 47.0, "lon": -121.0, "elev_m": 1000},
            {"band": "mid", "label": "Mid", "lat": 47.0, "lon": -121.0, "elev_m": 1500},
            {"band": "summit", "label": "Top", "lat": 47.01, "lon": -121.01, "elev_m": 2000},
        ],
    }
    data.update(over)
    return Location.model_validate(data)
