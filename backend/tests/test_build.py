"""The full snapshot built from the captured responses of all six locations."""

from __future__ import annotations

import gzip
from datetime import date
from typing import Any

import pytest

from snowwatch.analysis.build import build_snapshot
from snowwatch.doc import Snapshot
from tests.helpers import (
    FIXTURES,
    captured_at,
    config,
    fixture_inputs,
    fixture_snapshot,
    inputs_from_responses,
    load_responses,
    seed,
)

LOCS = ["crystal", "snoqualmie", "rainy", "whistler", "revelstoke", "sunshine"]


@pytest.mark.parametrize("loc_id", LOCS)
def test_hourly_adds_up_to_the_bars(loc_id: str) -> None:
    snap = fixture_snapshot(loc_id)
    for band in snap.bands:
        h = band.hourly
        for p in band.periods:
            if p.start not in h.t or p.swe_mm is None:
                continue
            i0 = h.t.index(p.start)
            idx = list(range(i0, i0 + p.hours))
            if idx[-1] >= len(h.t):
                continue  # period runs past the shown hours
            swe = sum(h.swe_mm[i] or 0 for i in idx)
            assert swe == pytest.approx(p.swe_mm, abs=0.05 + 0.005 * p.hours), (band.band, p.key)
            snow = sum(h.snow_cm[i] or 0 for i in idx)  # each hour rounded to 0.1
            assert snow == pytest.approx(p.snow_cm or 0, abs=0.1 + 0.005 * p.hours)


@pytest.mark.parametrize("loc_id", LOCS)
def test_every_likely_range_takes_in_its_forecast(loc_id: str) -> None:
    for band in fixture_snapshot(loc_id).bands:
        for x in [*band.windows.values(), *band.periods]:
            if x.ens is None or x.snow_cm is None:
                continue
            assert x.ens.p10 is not None and x.ens.p90 is not None
            assert x.ens.p10 <= x.snow_cm <= x.ens.p90, (band.band, x)


def test_an_ensemble_that_misses_the_mountain_leaves_the_range_not_the_forecast() -> None:
    def next5(gem_scale: float) -> tuple[Any, Any]:
        responses = dict(load_responses(FIXTURES / "whistler"))
        got = responses["ens_gem_global"]
        hourly = {
            key: vals if key == "time" else [None if v is None else v * gem_scale for v in vals]
            for key, vals in got["hourly"].items()
        }
        responses["ens_gem_global"] = {**got, "hourly": hourly}
        loc = seed()["whistler"]
        inputs = inputs_from_responses(loc, responses, config())
        snap, _ = build_snapshot(loc, inputs, config(), captured_at())
        return snap, snap.bands[1].windows["next5"]

    whole, a = next5(1.0)
    none, b = next5(0.0)
    assert "gem_global" in whole.ensembles and "gem_global" not in none.ensembles
    assert b.snow_cm == a.snow_cm and b.ens.n == a.ens.n - 21
    assert b.ens.p10 > 0


@pytest.mark.parametrize("loc_id", LOCS)
def test_document_shape_and_size(loc_id: str) -> None:
    snap = fixture_snapshot(loc_id)
    assert [b.band for b in snap.bands] == ["base", "mid", "summit"]
    for band in snap.bands:
        # 16 days (milestone 4B): these captures' blend stops at day 11, and the global
        # models carry the hours on to GFS's end (~15.4 days).
        assert len(band.periods) == 32 and 360 <= len(band.hourly.t) <= 384
        assert band.windows["next5"].snow_cm is not None
    assert snap.bands[1].windows["next5"].members_cm  # mid carries the member totals
    others = [b.windows["next5"].ens for b in (snap.bands[0], snap.bands[2])]
    assert all(e is None or e.estimated for e in others)
    assert set(snap.ensembles) == {"gfs_seamless", "ecmwf_ifs025", "gem_global"}
    assert snap.warnings == []
    blob = gzip.compress(snap.model_dump_json().encode())
    assert len(blob) < 60 * 1024
    assert Snapshot.model_validate_json(snap.model_dump_json()) == snap


@pytest.mark.parametrize("loc_id", LOCS)
def test_backcountry_ridge_and_days(loc_id: str) -> None:
    snap = fixture_snapshot(loc_id)
    assert snap.ridge is not None and len(snap.ridge.kmh) == len(snap.bands[2].hourly.t)
    assert snap.ridge.level_m == snap.bands[2].elev_m
    bc = snap.backcountry
    assert bc is not None
    assert [r.window for r in bc.rose] == ["past72", "next48", "past48", "next24", "next72"]
    for rose in bc.rose:
        assert len(rose.sectors) == 8
        assert sum(rose.sectors) == pytest.approx(1, abs=0.01) or sum(rose.sectors) == 0
    assert len(bc.refreeze) == 9 and {n.band for n in bc.refreeze} == {"base", "mid", "summit"}
    assert len(bc.sky) == 3 and bc.storm.next48_cm is not None
    # The outlook: today and the six days after it, each graded from its own facts.
    today = snap.now[:10]
    assert len(bc.outlook) == 7 and bc.outlook[0].date == today
    assert [d.date for d in bc.outlook] == sorted({d.date for d in bc.outlook})
    for d in bc.outlook:
        lv = d.levels
        assert all(0 <= v <= 3 for v in (lv.snow, lv.wind, lv.rain, lv.warm, d.stress))
        assert d.stress >= max(lv.snow, lv.wind, lv.rain, lv.warm)
        assert d.trend in ("rising", "steady", "easing")
        assert [n.band for n in d.refreeze] == ["base", "mid", "summit"]
        assert d.sky is not None and d.sky.date == d.date
        assert (d.storm_cm or 0) >= (d.new_cm or 0) - 0.11  # 72 h includes the day
        assert bool(d.loading) <= (d.wind_from is not None)
    for a, b in zip(bc.outlook, bc.outlook[1:], strict=False):
        want = "rising" if b.stress > a.stress else "easing" if b.stress < a.stress else "steady"
        assert b.trend == want
    # Its thresholds travel with it, so the page can say what the levels mean.
    assert bc.outlook_steps is not None
    assert bc.outlook_steps.snow_cm == list(config().backcountry.outlook_snow_cm)
    assert len(bc.outlook_steps.thaw_h) == 2
    days = [p for p in snap.bands[1].periods if p.kind == "day"]
    assert [d.date for d in snap.days] == [p.date for p in days]
    resort = snap.location.kind == "resort"
    # Resorts' days are rated for 10 days; days 11–16 aren't (milestone 4B).
    first = date.fromisoformat(snap.now[:10])
    assert len(snap.days) >= 15
    for d in snap.days:
        rated = resort and (date.fromisoformat(d.date) - first).days < 10
        assert (d.rating is not None) == rated, d.date
    assert all(len(d.reasons) <= 3 for d in snap.days)
    # The day's snow is the mid-band day bar.
    assert [d.day_cm for d in snap.days] == [p.snow_cm for p in days]


@pytest.mark.parametrize("loc_id", LOCS)
def test_running_band_never_dips(loc_id: str) -> None:
    daily = fixture_snapshot(loc_id).daily
    assert 15 <= len(daily) <= 16
    p90 = [d.pooled_cum.p90 for d in daily if d.pooled_cum and d.pooled_cum.p90 is not None]
    assert p90 == sorted(p90)
    for system in ("gfs_seamless", "ecmwf_ifs025", "gem_global"):
        vals = [d.ens_cum[system].p90 for d in daily if d.ens_cum.get(system)]
        assert vals == sorted(vals)
    # ECMWF ENS ends first. The pooled band stops there (no splice) and the
    # GEFS band, present every day, carries on.
    tails = [d for d in daily if d.pooled_tail]
    assert all(d.pooled_cum is None and d.pooled_tail == "gfs_seamless" for d in tails)
    assert all(d.ens_cum["gfs_seamless"] for d in daily)


def test_slr_depth_is_at_least_raw_when_cold() -> None:
    w = fixture_snapshot("whistler").bands[2].windows["next5"]
    assert w.snow_cm_slr is not None and w.snow_cm_raw is not None
    assert w.snow_cm_slr > w.snow_cm_raw


def test_us_locations_use_short_range_models() -> None:
    p0 = fixture_snapshot("crystal").bands[1].periods[0]
    assert "ncep_hrrr_conus" in p0.models and p0.basis == "models"


def test_missing_ensembles_and_upper_air_are_tolerated() -> None:
    inputs = fixture_inputs("rainy")
    bare = type(inputs)(blend=inputs.blend, multi=inputs.multi)
    snap, _ = build_snapshot(seed()["rainy"], bare, config(), captured_at())
    mid = snap.bands[1]
    assert mid.windows["next5"].ens is None and mid.periods[0].ens is None
    assert all(p.basis in ("models", None) for p in mid.periods)
    assert snap.ensembles == {}
    # Without free-air data the rose falls back to the summit's own wind.
    assert snap.ridge is None and snap.backcountry is not None
    assert snap.backcountry.rose[1].mean_kmh is not None


def test_tz_mismatch_is_reported() -> None:
    inputs = fixture_inputs("crystal")
    odd = type(inputs)(blend=inputs.blend, multi=inputs.multi)
    loc = seed()["crystal"].model_copy(update={"tz": "America/Denver"})
    snap, _ = build_snapshot(loc, odd, config(), captured_at())
    assert any("timezone" in w for w in snap.warnings)


def test_forecast_daily_records() -> None:
    _, recs = build_snapshot(seed()["crystal"], fixture_inputs("crystal"), config(), captured_at())
    sources = {r.source for r in recs}
    assert {"cons", "gfs_seamless", "ecmwf_ifs025", "ens_p50"} <= sources
    # Days start today in the location's timezone (captured 4 Nov, early afternoon).
    assert min(r.target_date for r in recs) == "2026-11-04"
    assert all(r.snow_cm is None or r.snow_cm >= 0 for r in recs)


def test_flags_are_in_the_snapshot() -> None:
    whistler = fixture_snapshot("whistler")
    assert any(f.type == "powder_day" for f in whistler.flags)
    order = {"warning": 0, "notice": 1, "info": 2}
    for loc_id in LOCS:
        flags = fixture_snapshot(loc_id).flags
        assert [order[f.severity] for f in flags] == sorted(order[f.severity] for f in flags)


def test_consensus_records_cover_calendar_days() -> None:
    """The scorecard compares calendar days, so the consensus record for a date is
    the hourly consensus from local midnight to midnight, like the models' records."""
    from collections import defaultdict
    from datetime import datetime

    loc = seed()["crystal"]
    snap, records = build_snapshot(loc, fixture_inputs("crystal"), config(), captured_at())
    mid = snap.bands[1].hourly
    by_day: dict[str, float] = defaultdict(float)
    for t, swe in zip(mid.t, mid.swe_mm, strict=True):
        by_day[datetime.fromisoformat(t).date().isoformat()] += swe or 0.0
    cons = {r.target_date: r for r in records if r.source == "cons"}
    full_days = sorted(cons)[1:4]  # skip today, which starts part-way through
    assert full_days
    k = config().snowfall_cm_per_mm
    for d in full_days:
        assert cons[d].snow_cm == pytest.approx(by_day[d] * k, abs=0.15)


def _slr_snapshot(loc_id: str) -> Snapshot:
    assert config().depth_method == "slr"  # the shipped setting
    return fixture_snapshot(loc_id)


@pytest.mark.parametrize("loc_id", LOCS)
def test_every_total_is_the_sum_of_headline_periods(loc_id: str) -> None:
    """With depth_method: slr, every depth the snapshot surfaces is in the
    temperature-based depth, and every total is the sum of its periods' bars."""
    snap = _slr_snapshot(loc_id)
    assert snap.depth_method == "slr"
    for band in snap.bands:
        ps = band.periods
        for p in ps:
            assert p.snow_cm == p.snow_cm_slr, (band.band, p.key)
            if p.swe_mm and p.snow_cm and p.swe_mm >= 2:
                # The bar is the period's snow water at its own ratio.
                f = p.snow_cm / p.swe_mm
                expected = (p.slr / 10) if p.slr else config().snowfall_cm_per_mm
                assert f == pytest.approx(expected, rel=0.06, abs=0.05), (band.band, p.key)
        for name, (a, b) in (("next5", (0, 10)), ("d6_10", (10, 20))):
            w = band.windows[name]
            total = sum(p.snow_cm or 0 for p in ps[a:b])
            assert w.snow_cm == pytest.approx(total, abs=0.05 * (b - a)), (band.band, name)
            assert w.snow_cm == w.snow_cm_slr
            assert w.ens == w.ens_slr
        assert band.stats.next5_cm == band.windows["next5"].snow_cm
        assert band.stats.d6_10_cm == band.windows["d6_10"].snow_cm
    mid = snap.bands[1].windows["next5"]
    if mid.ens is not None:
        assert mid.members_cm == sorted(mid.members_cm)
        assert mid.ens.p50 is not None
        assert min(mid.members_cm) <= mid.ens.p50 <= max(mid.members_cm)
    # Days (ski-day ratings, powder flags) are built from the same bars.
    days = [p for p in snap.bands[1].periods if p.kind == "day"]
    assert [d.day_cm for d in snap.days] == [p.snow_cm for p in days]
    # The Backcountry storm total is the summit's hourly headline depth.
    bc = snap.backcountry
    assert bc is not None and bc.storm.next48_cm is not None
    top = snap.bands[2].hourly
    assert bc.storm.next48_cm == pytest.approx(sum(v or 0 for v in top.snow_cm[:48]), abs=0.3)


@pytest.mark.parametrize("loc_id", ["whistler", "crystal"])
def test_depth_method_switches_every_depth(loc_id: str) -> None:
    """The same inputs built under raw and slr: snow water is identical, and every
    depth follows the method (cold snow piles up deeper than 7:1)."""
    loc, inputs = seed()[loc_id], fixture_inputs(loc_id)
    raw_cfg = config().model_copy(update={"depth_method": "raw"})
    raw, raw_recs = build_snapshot(loc, inputs, raw_cfg, captured_at())
    slr, slr_recs = build_snapshot(loc, inputs, config(), captured_at())
    assert raw.depth_method == "raw"
    for rb, sb in zip(raw.bands, slr.bands, strict=True):
        assert [p.swe_mm for p in rb.periods] == [p.swe_mm for p in sb.periods]
        assert [p.snow_cm for p in rb.periods] == [p.snow_cm_raw for p in sb.periods]
        assert rb.windows["next5"].snow_cm == sb.windows["next5"].snow_cm_raw
        assert rb.windows["next5"].ens == sb.windows["next5"].ens_raw
        assert rb.windows["next5"].ens == rb.windows["next5"].ens_raw
    # The records are the same either way: the scorecard and trend pick a source.
    assert raw_recs == slr_recs
    if loc_id == "whistler":  # a cold storm
        w_raw, w_slr = raw.bands[2].windows["next5"], slr.bands[2].windows["next5"]
        assert w_slr.snow_cm is not None and w_raw.snow_cm is not None
        assert w_slr.snow_cm > w_raw.snow_cm
        assert slr.bands[1].stats.next24_cm is not None
        # Model agreement and the ensemble range grow with it.
        assert slr.daily[4].pooled_cum is not None and raw.daily[4].pooled_cum is not None
        assert (slr.daily[4].pooled_cum.p90 or 0) > (raw.daily[4].pooled_cum.p90 or 0)
        cum = [(slr.daily[4].models_cum.get(m), raw.daily[4].models_cum.get(m)) for m in raw.models]
        assert any(a > b for a, b in cum if a is not None and b is not None)


def test_station_records_take_the_models_median_per_day() -> None:
    from snowwatch.analysis.build import _station_records
    from snowwatch.analysis.series import PointData

    hours = list(range(48))
    day = [hours[:24], hours[24:]]

    def flat(v: float | None, upto: int = 48) -> dict[int, float | None]:
        return {h: v if h < upto else None for h in hours}

    point = PointData(
        tz="America/Los_Angeles",
        utc_offset_s=-28800,
        hourly={
            "snowfall_gfs_seamless": flat(0.1),
            "precipitation_gfs_seamless": flat(0.2),
            "snowfall_ecmwf_ifs025": flat(0.3),
            "precipitation_ecmwf_ifs025": flat(0.4),
            # HRRR ends partway through the second day.
            "snowfall_ncep_hrrr_conus": flat(0.5, upto=30),
            "precipitation_ncep_hrrr_conus": flat(0.6, upto=30),
        },
    )
    models = ["gfs_seamless", "ecmwf_ifs025", "ncep_hrrr_conus"]
    out = _station_records(point, models, ["2026-11-15", "2026-11-16"], day, config())
    # Day 1: median of 2.4 / 7.2 / 12 cm and 4.8 / 9.6 / 14.4 mm. Day 2: only two
    # models cover it all, fewer than the consensus needs.
    assert [(x.target_date, x.source, x.snow_cm, x.water_mm) for x in out] == [
        ("2026-11-15", "stn_cons", 7.2, 9.6)
    ]


@pytest.mark.parametrize("loc_id", LOCS)
def test_freezing_level_is_one_height_for_the_location(loc_id: str) -> None:
    # It's a property of the air over the location, not of the band being read: a model
    # without its own freezing level used to start its column at each band's temperature,
    # which put the summit's freezing level hundreds of metres below the base's.
    bands = fixture_snapshot(loc_id).bands
    assert any(v is not None for v in bands[0].hourly.fl_m)
    for b in bands[1:]:
        assert b.hourly.fl_m == bands[0].hourly.fl_m
        assert b.hourly.fl_lo == bands[0].hourly.fl_lo
        assert b.hourly.fl_hi == bands[0].hourly.fl_hi
        assert b.hourly.snow_level_m == bands[0].hourly.snow_level_m
