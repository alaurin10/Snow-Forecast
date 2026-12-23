"""What the hourly snow depth says (snowwatch/wx/newsnow.py), on real readings: the storms
of 18-21 Dec 2026 at Crystal and Snoqualmie, with two sensors that lost the snow."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from snowwatch.wx import newsnow
from snowwatch.wx.newsnow import SnowLayer

STORM = json.loads((Path(__file__).parent / "fixtures/wx-storm-20261223.json").read_text())
DEPTH: dict[str, list[float | None]] = STORM["depth_cm"]
TEMP: dict[str, list[float | None]] = STORM["temp_c"]
INCH = 2.54


def kept(v: list[float | None]) -> list[float]:
    return [x for x in v if x is not None]


def total(v: list[float | None]) -> float:
    return sum(kept(v)) / INCH


def test_a_sensor_stuck_at_its_farthest_leaves_the_readings_among_them() -> None:
    raw = DEPTH["ALP44"]
    assert max(kept(raw)) > 700  # 283.5 inches, most hours for four days
    got = newsnow.clean(raw)
    assert min(kept(got)) > 50 and max(kept(got)) < 185
    assert len(kept(got)) >= 36
    # What it reads now, once it sees the snow again.
    assert got[-1] == raw[-1] and abs(kept(got)[-1] / INCH - 67.8) < 0.5


def test_no_snow_where_three_feet_lay_is_the_sensors() -> None:
    raw = DEPTH["SNO30"]
    assert raw.count(0.0) > 24
    got = newsnow.clean(raw)
    assert min(kept(got)) > 25 and abs(kept(got)[-1] / INCH - 33) < 0.5
    # Missing, not no snow: and what fell in those hours isn't known.
    new = newsnow.gains(got)
    dark = [i for i, v in enumerate(raw) if v == 0.0]
    assert all(new[i] is None for i in dark[12:])


def test_a_fault_that_fills_the_days_is_still_known_for_one() -> None:
    zeros: list[float | None] = [0.0] * 121
    assert newsnow.clean(zeros) == zeros  # summer, for all it says
    assert kept(newsnow.clean(zeros, (-30, 95.0))) == []
    # Snow that did melt away, or was never much, is believed.
    assert newsnow.clean(zeros, (-30, 8.0)) == zeros
    # A sensor put up again at another height: believed once it has varied for some hours.
    moved: list[float | None] = [300 + i % 9 for i in range(60)]
    assert newsnow.clean([None] * 61 + moved, (-5, 95.0))[61:] == moved


def test_sound_readings_are_left_as_they_are() -> None:
    for sid in ("CCB59", "GRN62", "MRSW1"):
        assert newsnow.clean(DEPTH[sid]) == DEPTH[sid]
    assert newsnow.clean([None, None]) == [None, None]
    assert newsnow.clean([]) == []


def test_what_fell_is_more_than_how_much_deeper_it_got() -> None:
    d = newsnow.clean(DEPTH["CCB59"])
    v = kept(d)
    fell = total(newsnow.gains(d, TEMP["CCB59"]))
    assert fell == pytest.approx(43, abs=1.5)  # and it's 30 inches deeper
    assert (v[-1] - v[0]) / INCH < 32
    # The base got less, by its own sensor.
    base = total(newsnow.gains(newsnow.clean(DEPTH["CMT46"]), TEMP["CMT46"]))
    assert 36 < base < fell


def test_a_wavering_sensor_makes_no_snow() -> None:
    # Tenths of an inch around a depth, and a SNOTEL's whole inches back and forth.
    assert total(newsnow.gains([100, 101, 100.5, 101.2, 100, 101, 99.8])) == 0
    flutter: list[float | None] = [INCH * (40 + (i // 3) % 2) for i in range(48)]
    assert total(newsnow.gains(flutter)) == 0
    # Two inches is snow, each hour's its own; none in air too warm for it.
    up: list[float | None] = [INCH * x for x in (40, 40, 41, 41, 42, 42, 42)]
    got = newsnow.gains(up)
    assert total(got) == pytest.approx(2) and got[0] is None
    assert total(newsnow.gains(up, [6.0] * 7)) == 0


def test_hours_without_a_reading() -> None:
    # A few: what fell is shared among them. Many: nobody knows when, so none is claimed.
    few = newsnow.gains([50, 50, 50, None, None, None, 58, 58, 58])
    assert few[1:] == [0, 0, 2, 2, 2, 2, 0, 0]
    many = newsnow.gains([50, 50, 50, *[None] * 13, 58, 58, 58])
    assert many == [None, 0, 0, *[None] * 14, 0, 0]
    assert newsnow.gains([]) == [] and newsnow.gains([None, 4]) == [None, None]


def test_rain_is_what_the_gauge_caught_in_warm_air() -> None:
    water: list[float | None] = [2.0, 2.0, 2.0, 0.0, None, 2.0]
    temp: list[float | None] = [3.0, -2.0, 3.0, None, 3.0, None]
    new: list[float | None] = [0.0, 1.0, 2.0, 0.0, 0.0, 0.0]
    # The last hour has no temperature of its own: the one an hour before says.
    assert newsnow.rain(water, temp, new) == [2.0, 0.0, 0.0, 0.0, None, 2.0]


def test_a_temperature_stands_in_for_the_next_three_hours() -> None:
    dry: list[float | None] = [0.0] * 6
    got = newsnow.rain([1.0] * 6, [None, 3.0, None, None, None, None], dry)
    assert got == [None, 1.0, 1.0, 1.0, 1.0, None]


def lay(sid: str) -> tuple[list[SnowLayer], float]:
    d = newsnow.clean(DEPTH[sid])
    t = TEMP[sid]
    layers, old = newsnow.layers(d, newsnow.gains(d, t), t, [i // 24 for i in range(len(d))])
    assert old is not None
    return layers, old


def test_the_layers_and_the_old_snow_are_what_lies_there() -> None:
    for sid in ("CCB59", "GRN62", "CMT46"):
        layers, old = lay(sid)
        now = kept(DEPTH[sid])[-1]
        assert old + sum(x.cm for x in layers) == pytest.approx(now, abs=0.3)
        assert [x.day for x in layers] == sorted((x.day for x in layers), reverse=True)
    # Campbell Basin: it got colder as it fell, so the coldest is on top.
    layers, old = lay("CCB59")
    cold = [x.temp_c for x in layers if x.temp_c is not None]
    assert cold == sorted(cold) and cold[0] < -8
    assert 100 < old < 125
    # Less is left of each day's snow than fell.
    fell = total(newsnow.gains(newsnow.clean(DEPTH["CCB59"]), TEMP["CCB59"]))
    assert sum(x.cm for x in layers) / INCH < fell * 0.8


def test_a_thaw_that_froze_again_is_a_crust() -> None:
    depth: list[float | None] = [100, 100, 104, 108, 108, 107, 106, 106, 106, 110, 114, 114]
    temp: list[float | None] = [-4, -4, -4, -3, 1, 2, 1, -2, -5, -6, -6, -6]
    new = newsnow.gains(depth, temp)
    layers, old = newsnow.layers(depth, new, temp, [0] * 12)
    assert [x.crust for x in layers] == [False, True, False]
    assert layers[0].cm == pytest.approx(8, abs=0.5) and layers[0].temp_c == -6
    assert old == pytest.approx(100, abs=1.5)
    # Nothing new on it since: the crust is the surface.
    top, _ = newsnow.layers(depth[:9], new[:9], temp[:9], [0] * 9)
    assert top[0].crust
    # A mild afternoon that never froze again isn't one.
    mild, _ = newsnow.layers(depth[:7], new[:7], temp[:7], [0] * 7)
    assert not any(x.crust for x in mild)
    assert newsnow.layers([None], [None], [None], [0]) == ([], None)


def test_thin_layers_join_their_neighbour() -> None:
    depth: list[float | None] = [100, 100, 103, 103, 111, 111]
    layers, _ = newsnow.layers(depth, newsnow.gains(depth), [None] * 6, [0, 0, 0, 1, 1, 1])
    assert [x.day for x in layers] == [1, 0]
    snow: list[float | None] = [100, 100, 101, 109, 109]
    thin, _ = newsnow.layers(snow, [None, 0, 1, 8, 0], [None] * 5, [0, 0, 0, 1, 1])
    assert [round(x.cm) for x in thin] == [9] and thin[0].day == 1
