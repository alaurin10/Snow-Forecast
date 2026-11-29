"""The past days behind the forecast chart (docs/PAST-DAY-PLAN.md, milestone 1)."""

from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from snowwatch.analysis.past import (
    MEASURED,
    MODEL,
    OBSERVED,
    lowest_source,
    past_hours,
    past_start,
)
from snowwatch.analysis.series import PointData
from snowwatch.doc import BandOut, Snapshot
from tests.helpers import fixture_snapshot
from tests.test_sixteen_days import server_snapshot

PACIFIC = ZoneInfo("America/Los_Angeles")


def ts(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp())


def test_past_starts_at_midnight_two_days_back() -> None:
    now = ts("2026-11-28T07:00-08:00")
    assert past_start(now, PACIFIC) == ts("2026-11-26T00:00-08:00")
    # Just before midnight it's still two whole days back: 71 hours.
    late = ts("2026-11-28T23:00-08:00")
    assert (late - past_start(late, PACIFIC)) // 3600 == 71


def test_past_start_across_the_clock_change() -> None:
    # The clocks went back on 1 Nov 2026: midnight on 31 Oct was still daylight time.
    now = ts("2026-11-02T09:00-08:00")
    assert past_start(now, PACIFIC) == ts("2026-10-31T00:00-07:00")


def test_past_hours_skip_hours_without_data() -> None:
    start = ts("2026-11-26T00:00-08:00")
    temps = {start: 1.0, start + 3600: None, start + 7200: 2.0, start + 10800: 3.0}
    blend = PointData("America/Los_Angeles", -28800, {"temperature_2m": temps})
    assert past_hours(blend, start, start + 10800) == [start, start + 7200]


def test_lowest_source_never_claims_more() -> None:
    assert lowest_source([MEASURED, OBSERVED]) == OBSERVED
    assert lowest_source([MEASURED, None, MODEL]) == MODEL
    assert lowest_source([MEASURED, MEASURED]) == MEASURED
    assert lowest_source([None]) is None


def _aligned(band: BandOut) -> None:
    past, src = band.past, band.past_src
    assert past is not None and src is not None
    n = len(past.t)
    for name, values in past:
        if isinstance(values, list) and values:
            assert len(values) == n, name
    for group in (src.water, src.temp, src.wind, src.cloud):
        assert len(group) == n


def test_crystal_has_two_days_of_past_before_now() -> None:
    snap = server_snapshot("crystal")
    assert snap.past_info is not None
    assert snap.past_info.start == "2026-11-26T00:00-08:00"
    for band in snap.bands:
        _aligned(band)
        past = band.past
        assert past is not None and band.past_src is not None
        assert len(past.t) == 48
        assert past.t[0] == "2026-11-26T00:00-08:00"
        # It ends the hour before the forecast starts: one unbroken series.
        gap = datetime.fromisoformat(band.hourly.t[0]) - datetime.fromisoformat(past.t[-1])
        assert gap.total_seconds() == 3600
        # Milestone 1: every value is the model's estimate, and says so.
        assert set(band.past_src.water) == {MODEL}
        # The past has no model spread and no chance of snow.
        assert all(v is None for v in past.temp_lo + past.temp_hi + past.pop)
        assert all(v is not None for v in past.temp_c)


def test_the_storm_of_26_november_is_in_the_past() -> None:
    mid = server_snapshot("crystal").bands[1].past
    assert mid is not None
    night_and_morning = slice(0, 12)  # 26 Nov, midnight to noon
    water = sum(v or 0.0 for v in mid.water_mm[night_and_morning])
    snow = sum(v or 0.0 for v in mid.snow_cm[night_and_morning])
    assert water > 20 and snow > 20
    assert {"snow"} <= set(mid.ptype[night_and_morning])


def test_lean_data_splits_snow_from_rain_too() -> None:
    # The public API's lean answer has no wet-bulb: the model's own split is used.
    snap = fixture_snapshot("crystal")
    for band in snap.bands:
        _aligned(band)
        assert band.past is not None
        assert all(v is not None for v in band.past.swe_mm)


def test_snapshots_built_before_have_no_past() -> None:
    doc = server_snapshot("crystal").model_dump()
    doc.pop("past_info")
    for b in doc["bands"]:
        b.pop("past")
        b.pop("past_src")
    old = Snapshot.model_validate(doc)
    assert old.past_info is None
    assert all(b.past is None for b in old.bands)
