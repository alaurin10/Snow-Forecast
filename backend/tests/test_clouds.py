"""A location's cloud layers (analysis/clouds.py), for the map's 3D clouds."""

from __future__ import annotations

import pytest

from snowwatch.analysis.clouds import (
    cloud_layers,
    corrected,
    layers_at,
    model_profiles,
    rh_cover,
    saturation,
    sky_cover,
)
from snowwatch.analysis.series import PointData, parse_point
from snowwatch.sources.openmeteo import CLOUD_LEVELS
from tests.helpers import synthetic_clouds


def test_a_layer_starts_and_ends_where_the_cover_crosses_the_threshold() -> None:
    # 0% at 1,000 m, 55% at 1,500 m, 95% at 2,000 m, 15% at 2,500 m, 0% at 3,000 m.
    prof = [(1000, 0), (1500, 55), (2000, 95), (2500, 15), (3000, 0)]
    assert layers_at(prof) == [(1140, 2500, 95)]


def test_layers_close_together_are_one_and_far_apart_are_two() -> None:
    near = [(1000, 80), (1400, 10), (1500, 80), (2000, 0)]
    assert len(layers_at(near)) == 1
    far = [(1000, 80), (1500, 0), (2000, 0), (3000, 0), (4000, 60), (5000, 0)]
    lays = layers_at(far)
    assert [c for _, _, c in lays] == [80, 60]
    assert lays[0][0] == 1000  # the lowest level: the base is taken there
    assert lays[1][0] < 4000 < lays[1][1]


def test_clear_skies_and_unsorted_levels() -> None:
    assert layers_at([(2000, 5), (1000, 0), (3000, 10)]) == []
    assert layers_at([(1000, 50)]) == []
    # The highest level cloudy: the layer ends a little above it.
    assert layers_at([(3000, 70), (1000, 0)])[0][1] == 3300
    assert sky_cover([(0, 0, 50), (0, 0, 50)]) == 75


def test_cloud_layers_hour_by_hour_from_a_response() -> None:
    raw = synthetic_clouds({"forecast_days": "2"})
    start = raw["hourly"]["time"][0]
    out = cloud_layers(parse_point(raw), "gfs_seamless", CLOUD_LEVELS, start=start + 600, hours=30)
    assert out is not None and out.start == start and len(out.layers) == 30
    morning, afternoon = out.layers[6], out.layers[14]
    assert morning and morning[0][2] == 40 and afternoon[0][2] == 90
    base, top, _ = afternoon[0]
    assert 1460 < base < 1950 and 2470 < top < 3010
    assert out.cover[14] == 90
    # Past the response's end: no layers, no cover.
    late = cloud_layers(parse_point(raw), "m", CLOUD_LEVELS, start=start + 47 * 3600, hours=3)
    assert late is not None and late.layers[2] == [] and late.cover[2] is None


def test_cloud_layers_read_model_suffixed_names_and_need_some_cover() -> None:
    raw = synthetic_clouds({"forecast_days": "1"})
    named = {k if k == "time" else f"{k}_gem_seamless": v for k, v in raw["hourly"].items()}
    start = raw["hourly"]["time"][0]
    point = parse_point({**raw, "hourly": named})
    assert cloud_layers(point, "gem_seamless", CLOUD_LEVELS, start=start, hours=2) is not None
    empty = parse_point({"hourly": {"time": raw["hourly"]["time"]}})
    assert cloud_layers(empty, "m", CLOUD_LEVELS, start=start, hours=2) is None


def test_humidity_over_ice_below_freezing() -> None:
    # At -5 °C air at 96% over water is already saturated over ice; above freezing, as is.
    assert saturation(96, -5) == pytest.approx(100.8, abs=0.3)
    assert saturation(96, 3) == 96 and saturation(70, None) == 70
    assert rh_cover(80) == 0 and rh_cover(100) == 100 and rh_cover(104) == 100
    assert rh_cover(95) == pytest.approx(50)


# A cold, moist low layer under dry air (GFS over Paradise, 16 Dec 2026, 04Z): Open-Meteo's
# cloud at the levels is 0-10%, though GFS's own low cloud is 100%.
COLD_STRATUS = [
    (633.0, 0.0, saturation(96, -2.1)),
    (1060.0, 0.0, saturation(96, -5.0)),
    (1510.0, 10.0, saturation(95, -6.2)),
    (1984.0, 9.0, saturation(64, -6.4)),
    (2490.0, 0.0, saturation(13, -3.9)),
    (5604.0, 20.0, saturation(51, -19.8)),
    (9193.0, 2.0, saturation(70, -47.5)),
]


def test_cold_stratus_shows_where_the_air_is_saturated_over_ice() -> None:
    got = dict(corrected(COLD_STRATUS, (100, 13, 2)))
    assert got[1060.0] == got[1510.0] == 100
    assert 50 < got[633.0] < 100  # at -2 °C, 96% is only ~98% over ice
    assert got[1984.0] < 10 and got[2490.0] == 0  # the dry air above the deck stays clear
    # Mid and high: the levels scaled so the densest is the model's own cover.
    assert got[5604.0] == 13 and got[9193.0] == 2


def test_levels_follow_the_models_own_layers() -> None:
    # The levels say more than the model's own low cloud: scaled down to it.
    damp = [(500.0, 80.0, 70.0), (1500.0, 40.0, 60.0), (4000.0, 0.0, 10.0)]
    assert dict(corrected(damp, (20, 0, None))) == {500.0: 20, 1500.0: 10, 4000.0: 0}
    # The model's cloud in a layer whose levels show none: at its most humid level.
    dry = [(500.0, 0.0, 60.0), (1500.0, 0.0, 75.0), (2500.0, 0.0, 40.0)]
    assert dict(corrected(dry, (50, None, None))) == {500.0: 0, 1500.0: 50, 2500.0: 0}
    # Without the model's layers, only the ice correction.
    assert dict(corrected(dry, (None, None, None))) == {500.0: 0, 1500.0: 0, 2500.0: 0}


def test_model_profiles_read_humidity_temperature_and_the_models_layers() -> None:
    pt = PointData(tz="UTC", utc_offset_s=0)
    t = 3600
    for p, z, rh, temp in ((900, 1000.0, 97, -6.0), (700, 3000.0, 20, -10.0)):
        pt.hourly[f"cloud_cover_{p}hPa_gfs"] = {t: 0.0}
        pt.hourly[f"geopotential_height_{p}hPa_gfs"] = {t: z}
        pt.hourly[f"relative_humidity_{p}hPa_gfs"] = {t: rh}
        pt.hourly[f"temperature_{p}hPa_gfs"] = {t: temp}
    pt.hourly["cloud_cover_low_gfs"] = {t: 90.0}
    assert model_profiles(pt, "gfs", [900, 700]) == {t: [(1000.0, 90.0), (3000.0, 0.0)]}
