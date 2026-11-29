"""MRMS for the past days (docs/PAST-DAY-PLAN.md, milestone 3): kept, read, used."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import numpy as np
import pytest

from snowwatch import pastgrids
from snowwatch.analysis.build import build_snapshot
from snowwatch.inputs import inputs_from_responses, load_responses, load_stations
from tests.helpers import config, seed
from tests.test_sixteen_days import SERVER, captured

MORSE = (46.9059, -121.483)
BOX = (31.0, -134.0, 57.0, -102.0)  # the map's western box


def full_grid(value_at: dict[tuple[float, float], float]) -> np.ndarray:
    grid = np.zeros((3500, 7000), dtype=np.float32)
    grid[:, 6000:] = -3.0  # no coverage far east
    for (lat, lon), v in value_at.items():
        grid[round((pastgrids.LAT0 - lat) / 0.01), round((lon - pastgrids.LON0) / 0.01)] = v
    return grid


def test_hours_are_kept_cropped_and_read_back(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    now = datetime(2026, 11, 26, 12, 30, tzinfo=UTC)
    monkeypatch.setattr(pastgrids, "decode", lambda body: full_grid({MORSE: 5.3}))
    asked: list[str] = []

    def get(url: str) -> bytes | None:
        asked.append(url)
        return None if "20261126-12" in url else b"grib"  # the newest hour isn't out yet

    added = pastgrids.refresh(tmp_path, BOX, get, now=now, hours=4)
    assert added == 3 and len(asked) == 4
    assert "MRMS_MultiSensor_QPE_01H_Pass2_00.00_20261126-110000.grib2.gz" in asked[1]
    # A second pass asks only for what's missing.
    asked.clear()
    pastgrids.refresh(tmp_path, BOX, get, now=now, hours=4)
    assert len(asked) == 1
    h = int(datetime(2026, 11, 26, 11, tzinfo=UTC).timestamp())
    got = pastgrids.read_points(
        tmp_path, {"morse": MORSE, "dry": (47.5, -121.0), "far": (40.0, -60.0)}, [h, h - 3600]
    )
    assert got["morse"] == {h: 5.3, h - 3600: 5.3}
    assert got["dry"] == {h: 0.0, h - 3600: 0.0}
    assert got["far"] == {}  # outside the box


def test_old_hours_are_dropped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pastgrids, "decode", lambda body: full_grid({}))
    then = datetime(2026, 11, 20, 0, tzinfo=UTC)
    pastgrids.refresh(tmp_path, BOX, lambda url: b"grib", now=then, hours=1)
    assert len(list(tmp_path.glob("mrms-*.npz"))) == 1
    pastgrids.refresh(tmp_path, BOX, lambda url: None, now=datetime(2026, 11, 26, tzinfo=UTC))
    assert not list(tmp_path.glob("mrms-*.npz"))


def crystal_inputs(past_station: bool = True):
    cfg = config().model_copy(update={"past_station": past_station})
    inputs = inputs_from_responses(
        seed()["crystal"],
        load_responses(SERVER / "crystal"),
        cfg,
        stations=load_stations(SERVER / "shared"),
    )
    return cfg, inputs


def mrms_everywhere(mm: float) -> dict[str, dict[int, float]]:
    now_h = int(captured(SERVER).timestamp()) // 3600 * 3600
    hours = range(now_h - 72 * 3600, now_h + 1, 3600)
    return {k: dict.fromkeys(hours, mm) for k in ("base", "mid", "summit", "station")}


def test_mrms_scaled_by_the_station_is_the_past_with_a_station() -> None:
    cfg, inputs = crystal_inputs()
    inputs.past_obs = mrms_everywhere(1.0)
    snap = build_snapshot(seed()["crystal"], inputs, cfg, captured(SERVER))[0]
    assert snap.past_info is not None and snap.past_info.sources == ["mrms"]
    cfg, plain = crystal_inputs()
    before = build_snapshot(seed()["crystal"], plain, cfg, captured(SERVER))[0]
    mid, mid0 = snap.bands[1].past, before.bands[1].past
    assert mid is not None and mid0 is not None
    assert mid.water_mm != mid0.water_mm  # MRMS's hours, not the model's


def test_without_a_station_mrms_is_not_used() -> None:
    # The backtest: MRMS alone didn't beat the model alone.
    cfg, inputs = crystal_inputs(past_station=False)
    inputs.past_obs = mrms_everywhere(1.0)
    snap = build_snapshot(seed()["crystal"], inputs, cfg, captured(SERVER))[0]
    assert snap.past_info is not None and snap.past_info.sources == []
