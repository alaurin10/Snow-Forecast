"""The past days behind the forecast chart (docs/PAST-DAY-PLAN.md, milestone 1)."""

from __future__ import annotations

import copy
from datetime import datetime
from functools import cache
from typing import Any
from zoneinfo import ZoneInfo

from snowwatch.analysis.build import build_snapshot
from snowwatch.analysis.past import (
    FAR_KM,
    MEASURED,
    MODEL,
    OBSERVED,
    StationPast,
    correct,
    fade,
    halves,
    lowest_source,
    mean_temp,
    past_hours,
    past_start,
    reading_at,
    station_new_snow,
    station_water,
)
from snowwatch.analysis.series import PointData
from snowwatch.doc import BandOut, HourlyOut, Snapshot
from snowwatch.inputs import inputs_from_responses, load_responses, load_stations
from tests.helpers import config, fixture_snapshot, seed
from tests.test_sixteen_days import SERVER, captured, server_snapshot

PACIFIC = ZoneInfo("America/Los_Angeles")


def ts(text: str) -> int:
    return int(datetime.fromisoformat(text).timestamp())


def test_past_starts_at_midnight_six_days_back() -> None:
    # Six whole days and today: the Observed tab's last 7 days.
    now = ts("2026-11-28T07:00-08:00")
    assert past_start(now, PACIFIC) == ts("2026-11-22T00:00-08:00")
    # Just before midnight it's still six whole days back: 167 hours.
    late = ts("2026-11-28T23:00-08:00")
    assert (late - past_start(late, PACIFIC)) // 3600 == 167


def test_past_start_across_the_clock_change() -> None:
    # The clocks went back on 1 Nov 2026: midnight on 31 Oct was still daylight time.
    now = ts("2026-11-02T09:00-08:00")
    assert past_start(now, PACIFIC) == ts("2026-10-27T00:00-07:00")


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


@cache
def station_snapshot() -> Snapshot:
    """Crystal with the past corrected by Morse Lake: `past_station`, off since the
    Observed tab's redesign (docs/OBSERVED-REDESIGN-PLAN.md), still works when on."""
    cfg = config().model_copy(update={"past_station": True})
    inputs = inputs_from_responses(
        seed()["crystal"],
        load_responses(SERVER / "crystal"),
        cfg,
        stations=load_stations(SERVER / "shared"),
    )
    return build_snapshot(seed()["crystal"], inputs, cfg, captured(SERVER))[0]


def hour(past: HourlyOut, iso: str) -> int:
    return past.t.index(iso)


def test_crystal_has_its_past_before_now() -> None:
    snap = station_snapshot()
    assert snap.past_info is not None
    # The window starts six days back; the saved answers hold the blend's last 3 days.
    assert snap.past_info.start == "2026-11-22T00:00-08:00"
    for band in snap.bands:
        _aligned(band)
        past = band.past
        assert past is not None and band.past_src is not None
        assert len(past.t) == 72
        assert past.t[0] == "2026-11-25T00:00-08:00"
        # It ends the hour before the forecast starts: one unbroken series.
        gap = datetime.fromisoformat(band.hourly.t[0]) - datetime.fromisoformat(past.t[-1])
        assert gap.total_seconds() == 3600
        # Morse Lake corrects every band's water (154 to 449 m from it): measured nearby.
        assert MEASURED in band.past_src.water
        assert set(band.past_src.wind) == {MODEL}
        # The past has no model spread and no chance of snow.
        assert all(v is None for v in past.temp_lo + past.temp_hi + past.pop)
        assert all(v is not None for v in past.temp_c)


def test_the_storm_of_26_november_is_in_the_past() -> None:
    mid = server_snapshot("crystal").bands[1].past
    assert mid is not None
    at = hour(mid, "2026-11-26T00:00-08:00")
    night_and_morning = slice(at, at + 12)  # 26 Nov, midnight to noon
    water = sum(v or 0.0 for v in mid.water_mm[night_and_morning])
    snow = sum(v or 0.0 for v in mid.snow_cm[night_and_morning])
    assert water > 20 and snow > 10
    assert {"snow"} <= set(mid.ptype[night_and_morning])


def test_morse_lake_makes_27_november_light_and_leaves_the_base_alone() -> None:
    # 27 Nov afternoon: Morse Lake's depth rose 3 in on 0.2 in of water (15:1) while its
    # thermometer read +1 °C. Mid and summit get light snow; nothing is warmed.
    snap = station_snapshot()
    assert snap.past_info is not None and snap.past_info.station == "Morse Lake"
    assert snap.bands[1].past is not None
    at = hour(snap.bands[1].past, "2026-11-27T12:00-08:00")
    afternoon = slice(at, at + 12)  # 27 Nov, noon to midnight
    model = model_only_snapshot()
    for band, alone in zip(snap.bands, model.bands, strict=True):
        assert band.past is not None and alone.past is not None
        assert band.past.temp_c[afternoon] == alone.past.temp_c[afternoon]
    mid = snap.bands[1].past
    assert mid is not None
    snow = sum(v or 0.0 for v in mid.snow_cm[afternoon])
    water = sum(v or 0.0 for v in mid.swe_mm[afternoon])
    assert snow / water > 1.4  # light: about 15:1, not the model's 11:1


@cache
def model_only_snapshot() -> Snapshot:
    cfg = config().model_copy(update={"past_station": False})
    inputs = inputs_from_responses(
        seed()["crystal"],
        load_responses(SERVER / "crystal"),
        cfg,
        stations=load_stations(SERVER / "shared"),
    )
    return build_snapshot(seed()["crystal"], inputs, cfg, captured(SERVER))[0]


def test_without_the_station_the_past_is_the_model() -> None:
    snap = model_only_snapshot()
    assert snap.past_info is not None and snap.past_info.station is None
    assert all(set(b.past_src.water) == {MODEL} for b in snap.bands if b.past_src)


def test_a_snow_station_far_away_corrects_nothing() -> None:
    # Sunshine's snow station, Floe Lake, is 26 km away over the Continental Divide.
    loc = seed()["crystal"]
    inputs = inputs_from_responses(
        loc, load_responses(SERVER / "crystal"), config(), stations=load_stations(SERVER / "shared")
    )
    assert inputs.snotel is not None
    inputs.snotel.distance_km = FAR_KM + 1
    snap = build_snapshot(loc, inputs, config(), captured(SERVER))[0]
    assert snap.past_info is not None and snap.past_info.station is None
    assert all(set(b.past_src.water) == {MODEL} for b in snap.bands if b.past_src)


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


# ---- Reading a station's hours ---------------------------------------------------------
# Morse Lake (642:WA:SNTL), every third hour from 24 Nov 2026 00:00 PST: depth (in), snow
# water (in), the gauge's total (in), as AWDB reported them (fetched 28 Nov 2026).
MORSE = [
    (15, 4.0, 8.4),
    (16, 4.0, 8.4),
    (15, 4.0, 8.4),
    (15, 4.0, 8.4),  # 24 Nov 03–12
    (15, 4.0, 8.3),
    (12, 4.0, 8.4),
    (15, 4.0, 8.4),
    (15, 4.0, 8.4),  # 15–24: a 3 in dip
    (16, 4.1, 8.4),
    (15, 4.1, 8.4),
    (16, 4.3, 8.5),
    (16, 4.3, 8.6),  # 25 Nov 03–12
    (15, 4.3, 8.8),
    (15, 4.3, 8.8),
    (15, 4.4, 8.9),
    (16, 4.6, 9.2),  # 15–26 Nov 00
    (17, 5.0, 9.4),
    (19, 5.6, 9.7),
    (20, 5.8, 10.1),
    (20, 5.9, 10.5),  # 26 Nov 03–12
    (20, 6.1, 10.8),
    (20, 6.3, 11.1),
    (19, 6.2, 11.1),
    (19, 6.2, 11.1),  # 15–27 Nov 00
]
T0 = ts("2026-11-24T03:00-08:00")


def morse() -> tuple[dict[int, float], dict[int, float], dict[int, float]]:
    """Hourly readings, filled between the three-hourly samples (the last one held)."""
    depth, swe, prec = {}, {}, {}
    for k, (d, w, p) in enumerate(MORSE):
        for j in range(3):
            h = T0 + (3 * k + j) * 3600
            depth[h], swe[h], prec[h] = d * 2.54, w * 25.4, p * 25.4
    # The 3 in dip lasted the one hour, as in AWDB's hourly data.
    dip = ts("2026-11-24T18:00-08:00")
    depth[dip + 3600] = depth[dip + 7200] = 15 * 2.54
    return depth, swe, prec


def test_one_bad_hour_does_not_move_a_reading() -> None:
    depth, _, _ = morse()
    dip = ts("2026-11-24T18:00-08:00")
    assert depth[dip] == 12 * 2.54
    assert reading_at(depth, dip) == 15 * 2.54  # the median of 17:00, 18:00 and 19:00


def test_the_storm_of_26_november_as_measured() -> None:
    depth, swe, prec = morse()
    s, e = ts("2026-11-25T18:00-08:00"), ts("2026-11-26T18:00-08:00")
    water = station_water(prec, swe, s, e)
    assert water is not None and 55 < water < 60  # the gauge: 8.8 → 11.1 in
    new = station_new_snow(depth, s, e)
    assert new is not None and 12 < new < 14  # 15 → 20 in


def test_a_gappy_period_tells_nothing() -> None:
    _, swe, prec = morse()
    s, e = ts("2026-11-25T18:00-08:00"), ts("2026-11-26T06:00-08:00")
    for h in range(s, s + 4 * 3600, 3600):
        prec.pop(h)
        swe.pop(h)
    assert station_water(prec, swe, s, e) is None


def test_a_broken_gauge_is_not_believed() -> None:
    _, swe, prec = morse()
    s, e = ts("2026-11-25T18:00-08:00"), ts("2026-11-26T06:00-08:00")
    jumped = {h: v + (500 if h >= s + 6 * 3600 else 0) for h, v in prec.items()}
    assert station_water(jumped, swe, s, e) is None


def test_gauge_and_pillow_far_apart_take_the_larger() -> None:
    # Rain through the snowpack, or windy snow past the gauge: both are real.
    _, swe, prec = morse()
    s, e = ts("2026-11-25T18:00-08:00"), ts("2026-11-26T18:00-08:00")
    flat = dict.fromkeys(swe, 100.0)  # the pillow saw nothing
    got = station_water(dict(prec), flat, s, e)
    assert got is not None and 55 < got < 60


def test_rain_past_the_pillow_still_counts() -> None:
    # 26 Nov 2026, 06–18 at Morse Lake: the gauge caught twice what the pillow gained.
    _, swe, prec = morse()
    s, e = ts("2026-11-26T06:00-08:00"), ts("2026-11-26T18:00-08:00")
    got = station_water(prec, swe, s, e)
    assert got is not None and got > 30


def test_temperatures_out_of_range_are_dropped() -> None:
    s = ts("2026-11-26T06:00-08:00")
    temps = {s + k * 3600: 1.0 for k in range(12)}
    temps[s + 3600] = -99.0
    assert mean_temp(temps, s, s + 12 * 3600) == 1.0


def test_halves_follow_the_local_clock() -> None:
    got = halves(ts("2026-11-26T00:00-08:00"), ts("2026-11-27T12:00-08:00"), PACIFIC)
    assert got == [
        (ts("2026-11-26T06:00-08:00"), ts("2026-11-26T18:00-08:00")),
        (ts("2026-11-26T18:00-08:00"), ts("2026-11-27T06:00-08:00")),
    ]
    # The night the clocks went back is 13 hours long.
    night = halves(ts("2026-10-31T18:00-07:00"), ts("2026-11-01T06:00-08:00"), PACIFIC)
    assert len(night) == 1 and (night[0][1] - night[0][0]) == 13 * 3600


# ---- Correcting with a station ----------------------------------------------------------
NIGHT = (ts("2026-11-25T18:00-08:00"), ts("2026-11-26T06:00-08:00"))
NIGHT_HOURS = list(range(NIGHT[0] + 3600, NIGHT[1] + 1, 3600))  # the 12 hours it ends


def station(
    caught_mm: float = 30.0,
    model_mm: float = 15.0,
    *,
    elev_m: float = 1646,
    gauge: bool = True,
    warm_by: float = 0.0,
    gain_cm: float = 0.0,
    model_snow: bool = True,
    model_c: float = -1.0,
    pillow: float = 1.0,
    air_c: float | None = None,
) -> StationPast:
    """A station over that night: the gauge and pillow rising evenly by `caught_mm`, the
    model at its spot giving `model_mm`, and the station `warm_by` warmer than the model."""
    hours = range(NIGHT[0] - 74 * 3600, NIGHT[1] + 2 * 3600 + 1, 3600)  # 3 days before
    frac = {h: min(1.0, max(0.0, (h - NIGHT[0]) / (NIGHT[1] - NIGHT[0]))) for h in hours}
    total = {h: 100 + caught_mm * f for h, f in frac.items()}
    kept = {h: 100 + caught_mm * pillow * f for h, f in frac.items()}
    depth = {h: 40 + gain_cm * f for h, f in frac.items()}
    per_h = model_mm / 12
    return StationPast(
        elev_m=elev_m,
        depth=depth,
        swe=kept,
        prec=dict(total) if gauge else {},
        temp={h: (air_c if air_c is not None else model_c + warm_by) for h in hours},
        model_water={h: per_h if NIGHT[0] < h <= NIGHT[1] else 0.0 for h in hours},
        model_snow_water={
            h: per_h if model_snow and NIGHT[0] < h <= NIGHT[1] else 0.0 for h in hours
        },
        model_temp={h: model_c for h in hours},
        name="Test",
    )


def band(mm_per_h: float = 2.0, temp_c: float = -3.0) -> tuple[dict, dict, dict, dict]:
    sw = {h: mm_per_h for h in NIGHT_HOURS}
    lq = {h: 0.0 for h in NIGHT_HOURS}
    tt = {h: temp_c for h in NIGHT_HOURS}
    rh = {h: 95.0 for h in NIGHT_HOURS}
    return sw, lq, tt, rh


def run(st: StationPast, band_elev: float = 1800, **kw: float):
    sw, lq, tt, rh = band(**kw)
    return correct(
        NIGHT_HOURS, sw, lq, tt, rh, band_elev, st, PACIFIC, cfg().physics, lambda t: 1.0
    )


def cfg():
    from tests.helpers import config

    return config()


def water(got) -> float:
    return sum((got.snow_water[h] or 0) + (got.liquid[h] or 0) for h in NIGHT_HOURS)


def test_fade_with_height() -> None:
    assert fade(150) == 1.0 and fade(-300) == 1.0
    assert fade(600) == 0.5
    assert fade(900) == 0.0 and fade(-1500) == 0.0


def test_the_band_takes_the_ratio_not_the_amount() -> None:
    # The model had half what the station caught: the band's 24 mm becomes 48 mm.
    got = run(station(30.0, 15.0))
    assert abs(water(got) - 48.0) < 0.5
    assert {got.water_src[h] for h in NIGHT_HOURS} == {MEASURED}


def test_the_ratio_is_capped() -> None:
    got = run(station(60.0, 6.0))  # ten times: capped at twice
    assert abs(water(got) - 48.0) < 0.5


def test_a_storm_the_model_missed_is_added() -> None:
    got = run(station(10.0, 0.0), mm_per_h=0.0)
    assert abs(water(got) - 10.0) < 0.5


def test_a_little_where_the_model_had_nothing_changes_nothing() -> None:
    # Found by the backtest: 2.5 mm caught, none modelled, is no ratio and no storm.
    got = run(station(2.5, 0.0), mm_per_h=0.0)
    assert water(got) == 0.0
    assert {got.water_src[h] for h in NIGHT_HOURS} == {MODEL}


def test_a_station_far_above_changes_nothing() -> None:
    got = run(station(30.0, 15.0, elev_m=2900))  # 1,100 m above the band
    assert abs(water(got) - 24.0) < 0.01
    assert {got.water_src[h] for h in NIGHT_HOURS} == {MODEL}


def test_a_station_halfway_counts_halfway() -> None:
    got = run(station(30.0, 15.0, elev_m=2400))  # 600 m above: half weight, k = 2 → 1.5
    assert abs(water(got) - 36.0) < 0.5
    assert {got.water_src[h] for h in NIGHT_HOURS} == {MEASURED}


def test_a_gappy_station_changes_nothing() -> None:
    st = station(30.0, 15.0)
    for h in range(NIGHT[0], NIGHT[0] + 5 * 3600, 3600):
        st.prec.pop(h)
        st.swe.pop(h)
        st.temp.pop(h)
    got = run(st)
    assert abs(water(got) - 24.0) < 0.01
    assert {got.water_src[h] for h in NIGHT_HOURS} == {MODEL}


def test_a_pillow_alone_does_not_count_rain() -> None:
    got = run(station(30.0, 15.0, gauge=False, model_snow=False))
    assert abs(water(got) - 24.0) < 0.01
    got = run(station(30.0, 15.0, gauge=False))
    assert abs(water(got) - 48.0) < 0.5


def test_an_iced_thermometer_does_not_warm_anything() -> None:
    # Morse Lake, 27 Nov 2026: +1 °C on the thermometer while light snow piled up. The
    # snowpack says snow; the model at the station already had it below freezing.
    got = run(station(15.0, 15.0, warm_by=2.5, gain_cm=8.0))
    assert {round(got.temp[h], 1) for h in NIGHT_HOURS} == {-3.0}
    assert {got.temp_src[h] for h in NIGHT_HOURS} == {MODEL}


def test_snow_at_the_station_cools_a_model_too_warm() -> None:
    # The model had +1.5 °C at the station, but its depth rose: it snowed there. The
    # band 154 m above (+1 °C in the model) cools as much, and snows.
    got = run(station(15.0, 15.0, model_c=1.5, gain_cm=8.0), band_elev=1800, temp_c=1.0)
    assert {round(got.temp[h], 1) for h in NIGHT_HOURS} == {-0.5}  # full weight
    assert sum(got.snow_water.values()) > sum(got.liquid.values())
    assert {got.temp_src[h] for h in NIGHT_HOURS} == {MEASURED}


def test_snow_at_the_station_says_nothing_about_a_band_below_it() -> None:
    # Whistler, 3 Dec 2026: Callaghan Creek's snow (1,017 m) cooled the village (675 m)
    # to -0.7 °C and made its rain snow, while Nesters, in the village, read +0.2 °C.
    # 296 m below the station the snow line may be in between: the band keeps the
    # model's temperature and its rain.
    st = station(15.0, 15.0, model_c=1.5, gain_cm=8.0)
    _, rain, tt, rh = band(temp_c=2.0)
    rain = {h: 2.0 for h in NIGHT_HOURS}  # the model's rain at the band
    snow = {h: 0.0 for h in NIGHT_HOURS}
    got = correct(NIGHT_HOURS, snow, rain, tt, rh, 1350, st, PACIFIC, cfg().physics, lambda t: 1.0)
    assert {round(got.temp[h], 1) for h in NIGHT_HOURS} == {2.0}
    assert sum(got.snow_water.values()) == 0 and sum(got.liquid.values()) > 0
    assert {got.temp_src[h] for h in NIGHT_HOURS} == {MODEL}
    # The station's water still scales the band's (the ratio carries; the phase doesn't).
    assert water(got) > 0


def test_rain_at_the_station_warms_a_model_too_cold() -> None:
    # The gauge caught 20 mm, the pillow kept 2 and the depth didn't rise: rain ran
    # through the snowpack. The model's -1 °C at the station goes to +2, and the band at
    # its height with it.
    st = station(20.0, 20.0, pillow=0.1, air_c=1.5)
    got = run(st, band_elev=1646, temp_c=0.0)
    assert {round(got.temp[h], 1) for h in NIGHT_HOURS} == {3.0}
    assert sum(got.liquid.values()) > sum(got.snow_water.values())


def test_rain_at_the_station_says_nothing_about_a_band_above_it() -> None:
    # 154 m up, it may have snowed: the band keeps the model's temperature.
    got = run(station(20.0, 20.0, pillow=0.1, air_c=1.5), band_elev=1800, temp_c=0.0)
    assert {round(got.temp[h], 1) for h in NIGHT_HOURS} == {0.0}


def test_water_the_model_missed_falls_as_its_temperature_says() -> None:
    # Snoqualmie, 1 Dec 2026: the model had nothing at the base, Olallie Meadows caught
    # it, and the added water was booked as snow at +3 to +4 °C (3 in at the base, where
    # Hyak's observer measured 0.8 in of rain and no snow). No humidity from the model.
    st = station(20.0, 0.0)
    sw, lq, tt, _ = band(mm_per_h=0.0, temp_c=3.5)
    got = correct(NIGHT_HOURS, sw, lq, tt, {}, 1400, st, PACIFIC, cfg().physics, lambda t: 1.0)
    assert sum(got.liquid.values()) > 5 and sum(got.snow_water.values()) == 0
    # Cold, the same water is snow.
    sw, lq, tt, _ = band(mm_per_h=0.0, temp_c=-3.0)
    got = correct(NIGHT_HOURS, sw, lq, tt, {}, 1400, st, PACIFIC, cfg().physics, lambda t: 1.0)
    assert sum(got.snow_water.values()) > 5 and sum(got.liquid.values()) == 0


def test_no_rain_when_the_thermometer_reads_clearly_cold() -> None:
    got = run(station(20.0, 20.0, pillow=0.1, air_c=-4.0), temp_c=0.0)
    assert {round(got.temp[h], 1) for h in NIGHT_HOURS} == {0.0}


def test_a_gauge_creeping_on_a_cold_night_is_not_water() -> None:
    # Morse Lake, 27-28 Nov 2026: the gauge rose 0.2 in, pillow and depth stayed put, -4 °C.
    st = station(5.1, 0.0, pillow=0.0, air_c=-4.0)
    got = run(st, mm_per_h=0.0)
    assert water(got) == 0.0
    # The same rise answered by the pillow is snow that fell.
    got = run(station(5.1, 0.0, air_c=-4.0, gain_cm=5.0), mm_per_h=0.0)
    assert water(got) > 4.5


def test_light_snow_measured_is_a_floor_above_the_station_only() -> None:
    # 10 cm on 6 mm: 1.67 cm per mm. A band above (1,800 m) is at least that light; one
    # 250 m below keeps its own ratio (1.0 here).
    above = run(station(6.0, 6.0, gain_cm=10.0))
    assert min(above.cm_per_mm[h] for h in NIGHT_HOURS) > 1.6
    below = run(station(6.0, 6.0, gain_cm=10.0), band_elev=1400)
    assert {below.cm_per_mm[h] for h in NIGHT_HOURS} == {1.0}


# ---- The Observed tab's last 7 days (docs/OBSERVED-REDESIGN-PLAN.md) ------------------


def shifted(resp: Any, hours: int) -> Any:
    """A captured multi-point answer moved `hours` earlier: stands in for the blend's
    older past days, which the captures don't have."""
    out = copy.deepcopy(resp)
    for point in out:
        point.pop("daily", None)
        point["hourly"]["time"] = [t - hours * 3600 for t in point["hourly"]["time"]]
    return out


def test_the_older_days_make_the_past_seven_days() -> None:
    cfg = config()
    responses = dict(load_responses(SERVER / "crystal"))
    responses["blend_before"] = shifted(responses["blend"], 72)
    inputs = inputs_from_responses(
        seed()["crystal"], responses, cfg, stations=load_stations(SERVER / "shared")
    )
    assert inputs.blend_before is not None and len(inputs.blend_before) == 3
    snap = build_snapshot(seed()["crystal"], inputs, cfg, captured(SERVER))[0]
    for band in snap.bands:
        _aligned(band)
        past = band.past
        assert past is not None
        # Six whole days before today (28 Nov, midnight), hour by hour, no gaps.
        assert past.t[0] == "2026-11-22T00:00-08:00" and len(past.t) == 6 * 24
        assert len(set(past.t)) == len(past.t)
    # The blend's own hours win where both have one: 25 Nov on are the blend's.
    plain = server_snapshot("crystal").bands[1].past
    mid = snap.bands[1].past
    assert plain is not None and mid is not None
    at = mid.t.index(plain.t[0])
    assert mid.water_mm[at:] == plain.water_mm and mid.temp_c[at:] == plain.temp_c


def test_with_older_puts_the_older_hours_in_front() -> None:
    from snowwatch.analysis.series import with_older

    new = PointData("UTC", 0, {"t": {100: 1.0, 200: 2.0}})
    old = PointData("UTC", 0, {"t": {0: 9.0, 100: 9.0}, "w": {0: 5.0}})
    got = with_older(new, old)
    assert got.get("t") == {0: 9.0, 100: 1.0, 200: 2.0}
    assert got.get("w") == {0: 5.0}
    assert with_older(new, None) is new
