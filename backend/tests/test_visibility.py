"""How well you'll see at each band (analysis/visibility.py)."""

from __future__ import annotations

from snowwatch.analysis.series import PointData
from snowwatch.analysis.visibility import (
    BandWeather,
    VisibilityConfig,
    section_heights,
    tenths,
    visibility,
    word,
)
from snowwatch.maps.cloudpoint import CloudAt

CFG = VisibilityConfig()
T0 = 1_765_000_800 // 3600 * 3600
HOURS = [T0 + k * 3600 for k in range(6)]
# Standard heights of the pressure levels (m), as the synthetic fixture uses.
STD = {1000: 110, 950: 540, 900: 990, 850: 1460, 800: 1950, 750: 2470, 700: 3010, 600: 4210}
LEVELS = tuple(STD)


def _point(decks: dict[str, dict[int, float]]) -> PointData:
    """A clouds response with each model's cover by level (the same every hour)."""
    pt = PointData(tz="UTC", utc_offset_s=0)
    for model, cover in decks.items():
        for p, z in STD.items():
            pt.hourly[f"geopotential_height_{p}hPa_{model}"] = dict.fromkeys(HOURS, float(z))
            pt.hourly[f"cloud_cover_{p}hPa_{model}"] = dict.fromkeys(HOURS, cover.get(p, 0.0))
    return pt


def _band(elev: float, snow: float = 0.0, gust: float = 10.0, temp: float = -5.0) -> BandWeather:
    return BandWeather(
        elev_m=elev,
        snow_cm=dict.fromkeys(HOURS, snow),
        rain_mm=dict.fromkeys(HOURS, 0.0),
        gust_kmh=dict.fromkeys(HOURS, gust),
        temp_c=dict.fromkeys(HOURS, temp),
    )


BANDS = [_band(900), _band(1500), _band(2600)]
# A deck from about 1,200 m to 2,200 m (850 and 800 hPa cloudy).
DECK = {850: 95.0, 800: 90.0}


def test_a_deck_puts_mid_in_cloud_the_base_under_it_and_the_summit_above() -> None:
    got = visibility(
        BANDS,
        HOURS,
        _point({"gfs_seamless": DECK}),
        ["gfs_seamless"],
        LEVELS,
        None,
        CFG,
        max_hours=240,
    )
    assert got is not None
    base, mid, top = (b.code[T0] for b in got.bands)
    assert (base, mid, top) == ("grey", "flat", "above")
    assert got.bands[1].in_cloud[T0] == 100 and got.bands[0].in_cloud[T0] == 0
    assert got.sources == ["gfs_seamless"]
    # The cross-section: cloud in the middle of the heights, clear at both ends.
    row = got.cloud[0]
    assert len(row) == len(got.z_m) and row[0] == 0 and row[-1] == 0
    assert 90 <= max(row) <= 95  # the cover itself, not the chance: how dense it is


def test_snow_in_the_cloud_is_a_whiteout_and_heavy_snow_is_one_anywhere() -> None:
    snowy = [_band(900, snow=0.5), _band(1500, snow=0.5), _band(2600, snow=0.0)]
    got = visibility(
        snowy,
        HOURS,
        _point({"gfs_seamless": DECK}),
        ["gfs_seamless"],
        LEVELS,
        None,
        CFG,
        max_hours=240,
    )
    assert got is not None
    assert [b.code[T0] for b in got.bands] == ["grey", "whiteout", "above"]
    assert word(0.0, 0.0, 0.0, 2.5, 0.0, False, CFG) == "whiteout"
    assert word(0.0, 90.0, 0.0, 1.0, 0.0, False, CFG) == "flat"  # moderate snow, under it


def test_blowing_snow_needs_new_cold_snow_and_strong_gusts() -> None:
    assert word(0.0, 10.0, 0.0, 0.3, 0.0, True, CFG) == "whiteout"
    assert word(0.0, 10.0, 0.0, 0.0, 0.0, True, CFG) == "flat"  # a ground blizzard, sky clear
    hours = [T0 + k * 3600 for k in range(60)]
    windy = BandWeather(
        elev_m=2600,
        snow_cm={h: (0.5 if k < 30 else 0.0) for k, h in enumerate(hours)},  # 15 cm fell
        rain_mm={},
        gust_kmh=dict.fromkeys(hours, 70.0),
        temp_c=dict.fromkeys(hours, -8.0),
    )
    pt = PointData(tz="UTC", utc_offset_s=0)
    for p, z in STD.items():
        pt.hourly[f"geopotential_height_{p}hPa"] = dict.fromkeys(hours, float(z))
        pt.hourly[f"cloud_cover_{p}hPa"] = dict.fromkeys(hours, 0.0)
    got = visibility([windy], hours, pt, ["gfs_seamless"], LEVELS, None, CFG, max_hours=240)
    assert got is not None
    assert got.bands[0].code[hours[40]] == "flat"
    warm = BandWeather(windy.elev_m, windy.snow_cm, {}, windy.gust_kmh, dict.fromkeys(hours, 1.0))
    got = visibility([warm], hours, pt, ["gfs_seamless"], LEVELS, None, CFG, max_hours=240)
    assert got is not None and got.bands[0].code[hours[40]] == "clear"


def test_the_sources_agreement_is_the_chance_of_cloud() -> None:
    # Two models say mid is in cloud, two say clear sky: half and half.
    decks = {"a": DECK, "b": DECK, "c": {}, "d": {}}
    got = visibility(BANDS, HOURS, _point(decks), list(decks), LEVELS, None, CFG, max_hours=240)
    assert got is not None and got.bands[1].in_cloud[T0] == 50
    # A heavier model tips it: the high-resolution one counts 1.5.
    cfg = VisibilityConfig(weights={"a": 1.5})
    got = visibility(BANDS, HOURS, _point(decks), list(decks), LEVELS, None, cfg, max_hours=240)
    assert got is not None and got.bands[1].in_cloud[T0] == round(100 * 2.5 / 4.5)


def test_nbm_joins_with_its_base_and_top() -> None:
    nbm = {T0: CloudAt(low=90, base=2400, top=3200, above=0)}
    clear = {"gfs_seamless": {}}
    got = visibility(BANDS, HOURS, _point(clear), ["gfs_seamless"], LEVELS, nbm, CFG, max_hours=240)
    assert got is not None and got.sources == ["gfs_seamless", "nbm"]
    # GFS clear (weight 1), NBM's deck round the summit (weight 2): two in three.
    assert got.bands[2].in_cloud[T0] == 67 and got.bands[2].code[T0] == "flat"
    assert got.bands[1].in_cloud[T0] == 0
    # NBM stands for the hours within 90 minutes of its frame.
    assert got.bands[2].in_cloud[T0 + 3600] == 67 and got.bands[2].in_cloud[T0 + 2 * 3600] == 0
    # The cross-section's cover: NBM's 90% in its deck, two in three with GFS's 0%; above
    # the deck NBM says nothing, so it's GFS's clear sky alone.
    row = dict(zip(got.z_m, got.cloud[0], strict=True))
    deck = [v for z, v in row.items() if 2400 <= z <= 3200]
    assert deck and all(v == 60 for v in deck)
    assert row[600] == 0 and row[10000] == 0


def test_a_lean_answer_is_the_first_models_and_no_source_is_none() -> None:
    pt = _point({"x": DECK})
    plain = PointData(tz="UTC", utc_offset_s=0)
    plain.hourly = {k.removesuffix("_x"): v for k, v in pt.hourly.items()}
    got = visibility(
        BANDS, HOURS, plain, ["gfs_seamless", "gem_seamless"], LEVELS, None, CFG, max_hours=240
    )
    assert got is not None and got.sources == ["gfs_seamless"]
    assert visibility(BANDS, HOURS, None, ["gfs_seamless"], LEVELS, None, CFG, max_hours=9) is None
    # The hours past the data: no word, and the cross-section stops where the data does.
    short = visibility(BANDS, [*HOURS, T0 + 99 * 3600], pt, ["x"], LEVELS, None, CFG, max_hours=240)
    assert short is not None and short.bands[0].code[T0 + 99 * 3600] is None
    assert len(short.cloud) == len(HOURS)


def test_heights_and_tenths() -> None:
    z = section_heights([900, 1500, 2600], CFG)
    # The mountain's heights closely, then every 500 m up to 10 km.
    assert z[0] == 600 and z[CFG.rows - 1] == 3800 and z == sorted(z)
    assert z[CFG.rows :] == [*range(4300, 9301, 500), 10000]
    assert tenths(None) == "-" and tenths(4) == "0" and tenths(5) == "1" and tenths(50) == "5"
    assert tenths(84) == "8" and tenths(85) == "9" and tenths(100) == "9"


def test_the_cloud_layers_are_the_same_models_own_weighted_mean() -> None:
    pt = _point({"gfs_seamless": DECK, "ecmwf_ifs025": {}})
    for model, (low, mid, high) in {
        "gfs_seamless": (100.0, 20.0, 0.0),
        "ecmwf_ifs025": (0.0, 60.0, None),
    }.items():
        for var, v in zip(("low", "mid", "high"), (low, mid, high), strict=True):
            pt.hourly[f"cloud_cover_{var}_{model}"] = dict.fromkeys(HOURS, v)
    got = visibility(
        BANDS, HOURS, pt, ["gfs_seamless", "ecmwf_ifs025"], LEVELS, None, CFG, max_hours=240
    )
    assert got is not None
    # GFS weighs 1, ECMWF 0.75: low 100·1/1.75, mid (20 + 45)/1.75; high GFS's alone.
    assert got.layers[T0] == (57, 37, 0)
    # The cross-section's densest low cloud is the same mean of the models' own covers.
    assert max(got.cloud[0][: CFG.rows]) == 57
