"""Using calibration (docs/OPEN-METEO-PLAN.md, milestone 5): the weighted, bias-scaled
consensus (`cons_cal`), `calibration: off | score | apply`, the scorecard, the report
and spots."""

from __future__ import annotations

import sqlite3
from dataclasses import replace
from datetime import date, timedelta

import pytest

from snowwatch import calibrate as cal
from snowwatch.analysis.build import build_snapshot
from snowwatch.analysis.consensus import (
    Calibration,
    history_key,
    months_key,
    period_consensus,
    weighted_median,
)
from snowwatch.analysis.series import median
from snowwatch.config import ForecastConfig
from snowwatch.locations import service
from snowwatch.store import repo
from snowwatch.verify import headline_source, verification
from tests.conftest import make_location
from tests.helpers import captured_at, config, fixture_inputs, seed


def test_weighted_median_matches_the_median_with_equal_weights() -> None:
    for vals in ([3.0], [1.0, 5.0], [4.0, 1.0, 9.0], [2.0, 8.0, 3.0, 7.0]):
        assert weighted_median([(v, 1.0) for v in vals]) == median(vals)
    # Each value at the middle of its weight; read halfway along the total.
    assert weighted_median([(1.0, 1.0), (5.0, 1.0), (9.0, 3.0)]) == pytest.approx(7.0)
    assert weighted_median([(1.0, 2.0), (5.0, 1.0), (9.0, 1.0)]) == pytest.approx(11 / 3)
    # An even count with nearly equal weights stays near halfway between the middle two
    # (Snoqualmie, 30 Nov 2026: a weighted pick of one had jumped from 7.75 to 3.2).
    got = weighted_median([(26.2, 1.036), (3.2, 0.951), (1.5, 1.138), (16.7, 1.004)])
    assert got == pytest.approx(9.5, abs=1.0)
    assert weighted_median([(9.0, 5.0)]) == 9.0
    assert weighted_median([]) is None
    assert weighted_median([(4.0, 0.0)]) is None


def test_lookups_by_lead_and_month() -> None:
    assert months_key(12) == "nov_dec" and months_key(3) == "mar_apr" and months_key(7) == "all"
    assert history_key("gfs_seamless", True) == "gfs_seamless"
    assert history_key("gfs_seamless", False) == "gfs_global"
    assert history_key("ecmwf_ifs025", False) == "ecmwf_ifs025"
    c = Calibration(
        skill={
            ("gfs_seamless", "all"): (1.4, 0.8),
            ("gfs_global", "all"): (1.1, 1.2),
            ("gfs_global", "jan_feb"): (1.2, 1.1),
        }
    )
    assert c.get("gfs_seamless", True, 1) == (1.4, 0.8)  # no part of the winter: the whole
    assert c.get("gfs_seamless", False, 1) == (1.2, 1.1)  # past 48 h: GFS global's January
    assert c.get("gfs_seamless", False, 12) == (1.1, 1.2)
    assert c.get("icon_seamless", True, 1) == (1.0, 1.0)  # not calibrated
    factors, weights = c.period(["gfs_seamless", "x"], False, 2)
    assert factors == {"gfs_seamless": 1.2, "x": 1.0} and weights["gfs_seamless"] == 1.1


def test_period_consensus_scales_and_weighs_but_keeps_each_models_own() -> None:
    hours = [0, 3600]
    models = {"a": {0: 1.0, 3600: 1.0}, "b": {0: 2.0, 3600: 2.0}, "c": {0: 5.0, 3600: 5.0}}
    plain = period_consensus(hours, models)
    assert plain.value == 4.0
    got = period_consensus(
        hours, models, factors={"a": 2.0, "b": 1.0, "c": 0.5}, weights={"a": 1, "b": 1, "c": 1}
    )
    assert got.value == 4.0  # 2×2, 4×1, 10×0.5: 4, 4, 5
    assert got.models == plain.models == {"a": 2.0, "b": 4.0, "c": 10.0}
    heavy = period_consensus(hours, models, weights={"a": 0.2, "b": 0.2, "c": 3.0})
    assert heavy.value == pytest.approx(9.25)  # pulled most of the way to c


def calibration(factor: float, weight: float = 1.0) -> Calibration:
    models = [*config().models_for("US"), "gfs_global", "gem_global", "icon_global"]
    return Calibration(
        skill={(m, "all"): (factor, weight) for m in models},
        station="642:WA:SNTL",
        station_name="Corral Pass",
    )


def build(mode: str, factor: float | None) -> tuple[object, dict[tuple[str, str], tuple]]:
    cfg: ForecastConfig = config().model_copy(update={"calibration": mode})
    inputs = replace(
        fixture_inputs("crystal"), calibration=None if factor is None else calibration(factor)
    )
    snap, records = build_snapshot(seed()["crystal"], inputs, cfg, captured_at())
    return snap, {(r.target_date, r.source): (r.snow_cm, r.water_mm) for r in records}


def test_neutral_calibration_scores_the_same_as_the_headline() -> None:
    _, recs = build("score", 1.0)
    cal_days = [d for d, s in recs if s == "cons_cal"]
    assert cal_days
    for d in cal_days:
        assert recs[(d, "cons_cal")] == recs[(d, "cons_slr")]


def test_score_mode_adds_cons_cal_and_leaves_the_headline() -> None:
    off, off_recs = build("off", 1.5)
    snap, recs = build("score", 1.5)
    assert snap.bands[1].periods[0].snow_cm == off.bands[1].periods[0].snow_cm  # type: ignore[attr-defined]
    assert snap.calibration is None  # type: ignore[attr-defined]
    assert not any(s == "cons_cal" for _, s in off_recs)
    for key, v in off_recs.items():
        assert recs[key] == v  # everything else unchanged
    # While the models carry the consensus (the first week here; the ensemble mean later
    # isn't calibrated), the water is half as much again, snow too.
    first_week = sorted(d for d, s in recs if s == "cons_slr")[:7]
    wet = [d for d in first_week if (recs[(d, "cons_slr")][1] or 0) > 1]
    assert len(wet) >= 4
    for d in wet:
        assert recs[(d, "cons_cal")][1] == pytest.approx(1.5 * recs[(d, "cons_slr")][1], rel=0.1)
    snowy = [d for d in first_week if (recs[(d, "cons_slr")][0] or 0) > 1]
    assert all(recs[(d, "cons_cal")][0] > recs[(d, "cons_slr")][0] for d in snowy)


def test_apply_mode_moves_the_headline_and_still_scores_the_plain_consensus() -> None:
    plain, plain_recs = build("score", 1.5)
    snap, recs = build("apply", 1.5)
    total = lambda s: sum(p.snow_cm or 0 for p in s.bands[1].periods)  # noqa: E731
    assert total(snap) > total(plain)
    assert snap.calibration is not None  # type: ignore[attr-defined]
    assert snap.calibration.station_name == "Corral Pass"  # type: ignore[attr-defined]
    for d, s in plain_recs:
        if s in ("cons", "cons_slr", "cons_wb", "cons_model"):
            assert recs[(d, s)] == plain_recs[(d, s)], (d, s)
        if s == "cons_cal":
            assert recs[(d, s)][0] == pytest.approx(plain_recs[(d, s)][0], abs=0.15)
    # The model bars stay each model's own.
    assert snap.bands[1].periods[2].models == plain.bands[1].periods[2].models  # type: ignore[attr-defined]


def test_without_calibration_cons_cal_is_the_headline_in_apply_mode_only() -> None:
    _, recs = build("score", None)
    assert not any(s == "cons_cal" for _, s in recs)
    _, recs = build("apply", None)  # what the trend and scorecard read in apply mode
    days = [d for d, s in recs if s == "cons_cal"]
    assert days and all(recs[(d, "cons_cal")] == recs[(d, "cons_slr")] for d in days)


def test_headline_source_follows_calibration(cfg: ForecastConfig) -> None:
    assert headline_source(cfg) == "cons_slr"
    assert headline_source(cfg.model_copy(update={"calibration": "apply"})) == "cons_cal"
    assert cfg.calibration == "score"  # shipped in score mode


def save_skill(conn: sqlite3.Connection, loc_id: str, station: str) -> None:
    sk = cal.Skill("ecmwf_ifs025", "all", n_days=300, n_wet=200, n_run=12, bias=0.7)
    sk.mae_mm, sk.hit_rate, sk.factor, sk.weight = 5.5, 0.6, 1.3, 1.1
    sk.first_day, sk.last_day = "2024-02-03", "2026-11-26"
    part = cal.Skill("ecmwf_ifs025", "jan_feb", n_days=100, n_wet=70, factor=1.2, weight=0.9)
    cal.save_skill(conn, loc_id, station, [sk, part])


def test_verification_shows_the_past_winters(conn: sqlite3.Connection) -> None:
    loc = make_location(snotel="642:WA:SNTL")
    service.upsert_location(conn, loc, max_locations=25)
    out = verification(conn, loc, calibration="score")
    assert out.history == []
    save_skill(conn, loc.id, "642:WA:SNTL")
    out = verification(conn, loc, calibration="score")
    assert [h.model for h in out.history] == ["ecmwf_ifs025"]  # the whole winter only
    h = out.history[0]
    assert (h.bias, h.factor, h.weight, h.n_run) == (0.7, 1.3, 1.1, 12)
    assert out.calibration == "score"


def test_calibration_for_a_location(conn: sqlite3.Connection) -> None:
    assert cal.calibration_for(conn, "testhill") is None
    repo.save_station_rows(
        conn,
        [
            {
                "triplet": "642:WA:SNTL",
                "name": "Corral Pass",
                "lat": 47.0,
                "lon": -121.0,
                "elev_m": 1500,
            }
        ],
    )
    save_skill(conn, "testhill", "642:WA:SNTL")
    c = cal.calibration_for(conn, "testhill")
    assert c is not None and c.station_name == "Corral Pass"
    assert c.get("ecmwf_ifs025", True, 1) == (1.2, 0.9)
    assert c.get("ecmwf_ifs025", True, 12) == (1.3, 1.1)


def test_spots_use_a_close_calibrated_station_only(conn: sqlite3.Connection) -> None:
    loc = make_location(snotel="642:WA:SNTL")
    repo.save_station_rows(
        conn,
        [
            {
                "triplet": "642:WA:SNTL",
                "name": "Corral Pass",
                "lat": 47.0,
                "lon": -121.0,
                "elev_m": 1500,
            }
        ],
    )
    assert cal.spot_calibration(conn, [loc], 47.05, -121.0, 1600) is None  # not calibrated
    save_skill(conn, loc.id, "642:WA:SNTL")
    got = cal.spot_calibration(conn, [loc], 47.05, -121.0, 1600)
    assert (
        got is not None and got.location_id == "testhill" and got.km == pytest.approx(5.6, abs=0.1)
    )
    assert cal.spot_calibration(conn, [loc], 47.2, -121.0, 1600) is None  # 22 km
    assert cal.spot_calibration(conn, [loc], 47.05, -121.0, 1850) is None  # 350 m higher
    assert cal.spot_calibration(conn, [make_location()], 47.0, -121.0, 1500) is None


def fill_history(conn: sqlite3.Connection, station: str, models: list[str]) -> None:
    """Three winters: 10 mm a day on alternate days at the station; every model forecasts
    half of it (one model a third), give or take."""
    obs = []
    swe = 0.0
    for y in (2023, 2024, 2025):
        d = date(y, 11, 1)
        while d <= date(y + 1, 4, 30):
            obs.append((d.isoformat(), swe, swe, None))
            swe += 10.0 if d.toordinal() % 2 else 0.0
            d += timedelta(days=1)
    cal.save_obs(conn, station, obs)
    for i, m in enumerate(models):
        sums: dict[str, tuple[float | None, float | None]] = {}
        for day, _, _, _ in obs:
            wet = date.fromisoformat(day).toordinal() % 2
            share = 1 / 3 if i == 0 else 0.5
            sums[day] = (10.0 * share + 0.2 * i if wet else 0.0, None)
        cal.save_model(conn, station, m, "archive", sums)


def test_report_trains_on_earlier_winters_and_tests_on_the_last(
    conn: sqlite3.Connection, cfg: ForecastConfig
) -> None:
    loc = make_location(snotel="642:WA:SNTL")
    fill_history(conn, "642:WA:SNTL", cfg.models_for("US"))
    rep = cal.report(conn, loc, cfg)
    assert rep.note is None, rep.note
    assert rep.test_season == 2025 and rep.train_seasons == [2023, 2024]
    before, after = rep.scores["all"]
    assert before.n == after.n > 60
    assert before.ratio == pytest.approx(0.55, abs=0.05)
    assert after.mae_mm < before.mae_mm
    assert abs(after.ratio - 1) < abs(before.ratio - 1)
    assert "tested on 2025–26" in cal.format_report(rep)
    assert cal.report(conn, make_location(), cfg).note == "no snow station"


def test_report_needs_a_season_to_test_and_one_to_train(
    conn: sqlite3.Connection, cfg: ForecastConfig
) -> None:
    loc = make_location(snotel="642:WA:SNTL")
    assert "no season" in (cal.report(conn, loc, cfg).note or "")
