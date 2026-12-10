from __future__ import annotations

import pytest

from snowwatch.config import ForecastConfig
from snowwatch.locations.service import load_yaml
from snowwatch.sources import openmeteo as om
from tests.conftest import SEED, make_location


def test_blend_asks_for_three_points_in_unixtime() -> None:
    loc = make_location()
    req = om.blend_request(loc)
    assert req.params["latitude"] == "47,47,47.01"
    assert req.params["elevation"] == "1000,1500,2000"
    assert req.params["timeformat"] == "unixtime" and req.params["timezone"] == "auto"
    assert "snowfall" in req.params["hourly"] and "is_day" in req.params["hourly"]


def test_model_sets_by_country(cfg: ForecastConfig) -> None:
    us = cfg.models_for("US")
    ca = cfg.models_for("CA")
    assert us[:4] == ca[:4] == ["gfs_seamless", "ecmwf_ifs025", "gem_seamless", "icon_seamless"]
    assert us[4:] == ["ncep_hrrr_conus", "ncep_nbm_conus"]
    assert ca[4:] == ["gem_hrdps_continental"]
    assert "ncep_nbm_conus" not in cfg.upper_air_models("US")


def test_upper_air_is_one_point_at_the_summit(cfg: ForecastConfig) -> None:
    loc = make_location()
    req = om.upper_air_request(loc, cfg.upper_air_models("US"))
    assert req.params["latitude"] == "47.01"
    assert "elevation" not in req.params
    assert "geopotential_height_500hPa" in req.params["hourly"]
    assert "wind_direction_700hPa" in req.params["hourly"]
    assert req.params["past_days"] == "3"  # the loading rose looks back 72 h


def test_clouds_are_one_model_at_every_level_over_the_middle(cfg: ForecastConfig) -> None:
    loc = make_location()
    assert cfg.cloud_model("US") == "gfs_seamless" and cfg.cloud_model("CA") == "gem_seamless"
    req = om.clouds_request(loc, cfg.cloud_model("US") or "")
    assert req.name == "clouds" and req.params["models"] == "gfs_seamless"
    assert req.params["latitude"] == "47" and "elevation" not in req.params
    hourly = req.params["hourly"].split(",")
    assert "cloud_cover_850hPa" in hourly and "geopotential_height_650hPa" in hourly
    # Each level's cloud and height, and the model's own low, mid and high cloud.
    assert len(hourly) == 2 * len(om.CLOUD_LEVELS) + 3 and "cloud_cover_low" in hourly
    assert "relative_humidity_850hPa" not in hourly  # the public API keeps it lean
    assert req.params["forecast_days"] == "10"
    # One model, 29 variables, 10 days: a little under three calls; no fallback to ask for.
    assert req.weight == 2.9 and req.lean is None
    # A self-hosted server: every model with pressure levels too (not NBM), the map's
    # model first; a fallback asks the public API for that one alone.
    models = om.cloud_models(cfg, "US", rich=True)
    assert models == (
        "gfs_seamless",
        ["ecmwf_ifs025", "gem_seamless", "icon_seamless", "ncep_hrrr_conus"],
    )
    assert om.cloud_models(cfg, "US", rich=False) == ("gfs_seamless", [])
    assert list(om.cloud_requests(loc, cfg, rich=False).values()) == [req]
    # One request per model, asked for at once; the map's model alone falls back.
    reqs = om.cloud_requests(loc, cfg, rich=True)
    assert list(reqs) == ["gfs_seamless", *models[1]]
    assert all(r.params["models"] == m for m, r in reqs.items())
    assert reqs["gfs_seamless"].lean == req and reqs["gfs_seamless"].fallback
    assert all(r.lean is None and not r.fallback for m, r in reqs.items() if m != "gfs_seamless")
    # Each level's humidity and temperature too, for cold cloud: those the upper-air
    # request doesn't already carry.
    got = reqs["ecmwf_ifs025"].params["hourly"].split(",")
    assert "relative_humidity_925hPa" in got and "temperature_300hPa" in got
    assert "relative_humidity_850hPa" not in got and "temperature_500hPa" not in got
    upper = om.upper_air_request(loc, models[1], rich=True).params["hourly"].split(",")
    for p in om.CLOUD_LEVELS:
        for v in om.CLOUD_SHARED_VARS:
            assert (f"{v}_{p}hPa" in got) != (f"{v}_{p}hPa" in upper)
    assert len(got) == 2 * len(om.CLOUD_LEVELS) + 3 + 2 * len(om.CLOUD_OWN_LEVELS) == 41
    # A short-range model only as far as its runs reach (48 h from today's midnight).
    assert reqs["ncep_hrrr_conus"].params["forecast_days"] == "3"
    assert reqs["ecmwf_ifs025"].params["forecast_days"] == "10"


def test_ensemble_at_every_band_or_mid(cfg: ForecastConfig) -> None:
    req = om.ensemble_request(make_location(), "ecmwf_ifs025")
    assert req.url == om.ENSEMBLE_URL
    assert req.params["elevation"] == "1000,1500,2000" and req.params["models"] == "ecmwf_ifs025"
    mid = om.ensemble_request(make_location(), "ecmwf_ifs025", bands=False)
    assert mid.params["elevation"] == "1500" and mid.params["forecast_days"] == "16"
    assert req.weight == pytest.approx(3 * mid.weight) and mid.weight == pytest.approx(5.83)


def test_weights() -> None:
    assert om.estimate_weight(points=1, days=7, variables=5) == 1
    assert om.estimate_weight(points=3, days=14, variables=10) == 3
    assert om.estimate_weight(points=1, days=28, variables=20) == 4
    small = om.estimate_weight(points=1, days=16, variables=21)
    big = om.estimate_weight(points=1, days=16, variables=51)
    assert big > small


def test_full_run_requests_and_daily_budget(cfg: ForecastConfig) -> None:
    locs = load_yaml(SEED)
    reqs = om.location_requests(locs[0], cfg)
    assert [r.name for r in reqs] == [
        "blend",
        "multi",
        "upper",
        "clouds",
        "ens_gfs_seamless",
        "ens_ecmwf_ifs025",
        "ens_gem_global",
    ]
    # 25 locations on 8 runs a day must still fit inside the 10,000-call free tier,
    # with room for retries and manual runs: the budget planner picks the ensembles' tier.
    from snowwatch import budget

    heaviest = max(locs, key=lambda loc: om.daily_weight(loc, cfg))
    many = [heaviest] * 25
    plan = budget.plan(many, cfg, budget=10_000, public=cfg.ensembles, local_forecasts=False)
    forecasts = sum(om.local_daily_weight(loc, cfg) for loc in many)
    assert plan.fits and plan.tier.n > 1 and forecasts + plan.weight < 9000
