"""SNOTEL's median snow water by day (swemedian.py) and the snow station's season."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

from snowwatch import swemedian


class FakeGet:
    def __init__(self, fail: str | None = None) -> None:
        self.fail = fail
        self.urls: list[str] = []

    def json(self, url: str) -> Any:
        self.urls.append(url)
        if self.fail and self.fail in url:
            raise OSError("down")
        md = url.rsplit("_", 1)[1].removesuffix(".json")
        month = int(md[:2])
        # 2 in a month into winter, rising to 20 in March; none in summer.
        v = {10: 0.0, 11: 2.0, 12: 6.0, 1: 12.0, 2: 16.0, 3: 20.0, 4: 18.0}.get(month)
        return {"642:WA:SNTL": [v] if v is not None else [], "1:XX:SNTL": [1.0]}


def test_the_days_of_the_year_include_29_february() -> None:
    days = swemedian.days_of_year()
    assert len(days) == 366 and days[0] == "01-01" and "02-29" in days and days[-1] == "12-31"


def test_refresh_gathers_every_day_once_a_month(tmp_path: Path) -> None:
    get = FakeGet()
    assert swemedian.refresh(tmp_path, get, now=1_000_000_000)
    assert len(get.urls) == 366 and get.urls[0].endswith("WTEQ_DAILY_MED_01-01.json")
    row = swemedian.read_station(tmp_path, "642:WA:SNTL")
    assert row is not None and row["12-10"] == 152.4 and "07-01" not in row
    # Under a month old: kept.
    again = FakeGet()
    mtime = (tmp_path / swemedian.FILE).stat().st_mtime
    assert not swemedian.refresh(tmp_path, again, now=mtime + 86400)
    assert again.urls == []


def test_a_failed_day_keeps_the_old_file(tmp_path: Path) -> None:
    (tmp_path / swemedian.FILE).write_text(json.dumps({"642:WA:SNTL": {"12-10": 1.0}}))
    old = (tmp_path / swemedian.FILE).stat().st_mtime
    assert not swemedian.refresh(tmp_path, FakeGet(fail="06-15"), now=old + 40 * 86400)
    assert swemedian.read_station(tmp_path, "642:WA:SNTL") == {"12-10": 1.0}
    assert swemedian.read_station(tmp_path, "9:XX:SNTL") is None


def test_the_season_is_this_years_snow_water_beside_the_median() -> None:
    assert swemedian.season_start(date(2026, 12, 10)) == date(2026, 10, 1)
    assert swemedian.season_start(date(2027, 3, 1)) == date(2026, 10, 1)
    median = {"10-01": 0.0, "12-10": 150.0, "07-31": 0.0}
    daily = [("2026-12-09", 140.0), ("2026-12-10", 160.0)]
    s = swemedian.season(date(2026, 12, 10), daily, median)
    assert s is not None and s.start == "2026-10-01"
    assert len(s.median_mm) == swemedian.SEASON_DAYS and s.median_mm[0] == 0.0
    # 1 Oct to 10 Dec: 71 days, today's last.
    assert len(s.swe_mm) == 71 and s.swe_mm[-1] == 160.0 and s.swe_mm[0] is None
    assert s.median_mm[70] == 150.0 and s.median_mm[-1] == 0.0
    assert swemedian.season(date(2026, 12, 10), daily, None) is None
    assert swemedian.season(date(2026, 12, 10), [], median) is None


def test_the_snapshot_carries_the_season_and_keeps_its_last_days() -> None:
    from snowwatch.analysis.build import SNOTEL_DAYS, build_snapshot
    from tests.helpers import captured_at, config, fixture_inputs, seed

    inputs = replace(fixture_inputs("crystal"))  # the fixture's own is shared
    assert inputs.snotel is not None
    inputs.swe_median = {f"{m:02d}-{d:02d}": 25.0 * m for m in (10, 11) for d in range(1, 31)}
    snap = build_snapshot(seed()["crystal"], inputs, config(), captured_at())[0]
    assert snap.snotel is not None and snap.snotel.season is not None
    assert snap.snotel.season.start == "2026-10-01"
    assert any(v is not None for v in snap.snotel.season.swe_mm)
    assert len(snap.snotel.daily) <= SNOTEL_DAYS
    plain = build_snapshot(seed()["crystal"], fixture_inputs("crystal"), config(), captured_at())[0]
    assert plain.snotel is not None and plain.snotel.season is None
