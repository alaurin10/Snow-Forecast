"""Tidying the unofficial runs (scripts/make_unofficial.py)."""

from __future__ import annotations

import math
import sys

import numpy as np
import pytest

from snowwatch.settings import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "backend" / "scripts"))
from make_unofficial import (
    alike,
    clean_name,
    from_top,
    is_mapped,
    length,
    name_at,
    read,
    smooth,
    tidy,
)
from unofficial_maps import MAPS, WHISTLER

ROAD = [(-200.0, 0.0), (200.0, 0.0)]  # a runout, east to west


def test_names() -> None:
    assert clean_name("Billy_s Chute (aka Billy Goat Chute)") == (
        "Billy's Chute",
        "Billy Goat Chute",
    )
    assert clean_name("Main Goat ChuteMain Goat Chute") == ("Main Goat Chute", "")
    assert clean_name("Hush Hush") == ("Hush Hush", "")
    assert clean_name("Leaning Tree Chute (Niagaras)") == ("Leaning Tree Chute (Niagaras)", "")


@pytest.mark.parametrize("end", [-30.0, 0.0, 20.0])
def test_a_run_ends_at_its_runout_whether_it_overshot_or_stopped_short(end: float) -> None:
    out = tidy({"a": [(0.0, 300.0), (0.0, end)]}, [ROAD], set())["a"]
    assert out[0] == (0.0, 300.0)
    assert out[-1] == pytest.approx((0.0, 0.0), abs=0.6)


def test_a_stretch_along_another_run_goes() -> None:
    long = [(0.0, 500.0), (0.0, 0.0)]
    # Beside the long one for its last 100 m, then off on its own to the top.
    short = [(150.0, 400.0), (5.0, 100.0), (5.0, 5.0)]
    out = tidy({"short": short, "long": long}, [], set())
    assert out["long"] == long
    assert out["short"][0] == (150.0, 400.0)
    x, y = out["short"][-1]
    assert x == pytest.approx(0.0, abs=0.1) and 60 < y < 100
    # But never most of a line, however close it runs.
    beside = tidy({"long": long, "b": [(6.0, 400.0), (6.0, 100.0)]}, [], set())["b"]
    assert length(beside) > 180


def test_corners_are_rounded_and_the_ends_stay() -> None:
    line = [(0.0, 100.0), (0.0, 0.0), (100.0, 0.0)]
    out = smooth(line)
    assert (out[0], out[-1]) == (line[0], line[-1])
    assert (0.0, 0.0) not in out
    assert min(math.dist(p, (0.0, 0.0)) for p in out) < 15
    assert smooth(line[:2])[0] == line[0] and smooth(line[:2])[-1] == line[1]


def test_like_names() -> None:
    assert alike("Bushwhip", "Bushwip (CLOSED FOR 2027)")
    assert alike("Seppo's", "Seppos")
    assert not alike("Ruby Chute", "Ruby Bowl")
    assert not alike("", "")


def test_a_run_openstreetmap_has_is_known_by_name_or_by_its_line() -> None:
    line = [(0.0, 300.0), (0.0, 0.0)]
    beside = [(40.0, 300.0), (40.0, 0.0)]
    assert is_mapped("Adagio", line, [("Adagios", beside)])
    assert not is_mapped("Adagio", line, [("Glissando", beside)])
    # In two pieces, by another name.
    pieces = [("Upper", [(5.0, 300.0), (5.0, 150.0)]), ("Lower", [(5.0, 150.0), (5.0, 0.0)])]
    assert is_mapped("Adagio", line, pieces)
    assert not is_mapped("Adagio", line, pieces[:1])


def test_reads_whistlers_runs_and_not_its_pins_signs_or_roads() -> None:
    def shape(title: str, folder: str, kind: str = "LineString", **style: str) -> dict:
        at = [-122.9, 50.1] if kind == "Point" else [[-122.9, 50.1], [-122.9, 50.09]]
        props = {"title": title, "folderId": folder, "pattern": "M-5 8 L0 -2", **style}
        shape = {"type": kind, "coordinates": at}
        return {"id": title, "properties": {"stroke": "#000000", **props}, "geometry": shape}

    folders = [
        {"id": i, "properties": {"class": "Folder", "title": t}}
        for i, t in (("r", "Resort Runs"), ("s", "Spearhead Lines"), ("x", "Khybers"))
    ]
    data = [
        shape("Krakatoa", "r", stroke="#FF0000"),
        shape("Chekamus", "s"),
        shape("Flute Main", "s"),
        shape("Die Hard Sign Line", "r"),
        shape("High Road", "r"),
        shape("Some Hike", "r"),
        shape("Goat Path", "r", stroke="#0000FF"),  # a traverse
        shape("Fence", "r", pattern="M-4 0L4 0"),
        shape("Flat Cliffs", "x"),
        shape("Coop's Couloir", "r", "Point"),
    ]
    got = read(WHISTLER, "4151G2K", {"result": {"state": {"features": folders + data}}})
    assert [(p["kind"], p["name"], p.get("type", "")) for p, _ in got] == [
        ("unofficial", "Krakatoa", ""),
        ("unofficial", "Cheakamus", "backcountry"),
        ("unofficial", "Flute Main", ""),
    ]


def test_a_tour_is_cut_to_its_way_down() -> None:
    def height(x: np.ndarray, y: np.ndarray) -> np.ndarray:
        return 1000 - np.abs(y)  # a ridge along y = 0

    # Up 200 m from the south, over, and down 600 m to the north.
    out = from_top(height, [(0.0, -200.0), (0.0, 600.0)])
    assert out[0][1] == pytest.approx(0, abs=8) and out[-1] == (0.0, 600.0)
    # Down only: as it was.
    down = [(0.0, 0.0), (0.0, 600.0)]
    assert from_top(height, down) == down
    # Down and out the other side of a valley: to its floor.
    valley = from_top(lambda x, y: np.abs(y), [(0.0, -300.0), (0.0, 100.0)])
    assert valley[-1][1] == pytest.approx(0, abs=8)


def test_takes_only_what_was_chosen_from_a_map_and_only_near_the_pass() -> None:
    def shape(title: str, lon: float = -121.45) -> dict:
        at = [[lon, 47.46], [lon, 47.45]]
        geometry = {"type": "LineString", "coordinates": at}
        return {"id": title + str(lon), "properties": {"title": title}, "geometry": geometry}

    def names(map_id: str, *shapes: dict) -> list[tuple[str, str, str]]:
        data = {"result": {"state": {"features": [*shapes]}}}
        got = [p for p, _ in read(MAPS[map_id], map_id, data)]
        return [(p["name"], p.get("aka", ""), p["type"]) for p in got]

    assert names("4APDE", shape("Oyster Couloir"), shape("Holy Diver")) == [
        ("Oyster Couloir", "", "backcountry")
    ]
    assert names(
        "UV93K",
        shape("The Biznatch Couloir"),
        shape("Rebecca's trees"),
        shape("Commonwealth Approach"),
        shape("Mt. Daniel"),
        shape("Hayden's Hallway", -121.0),
    ) == [
        ("The Biznatch Couloir", "Cupcake Couloir", "backcountry"),
        ("Rebecca's Trees", "", "backcountry"),
    ]


def test_a_name_goes_where_a_run_is_straight_and_has_room() -> None:
    straight = [(0.0, 400.0), (0.0, 0.0)]
    assert name_at(straight, []) == 0.5
    # Another run alongside its lower half: higher up.
    assert name_at(straight, [[(12.0, 230.0), (12.0, 0.0)]]) < 0.4
    # A sharp bend at the middle: off to one side of it.
    bent = [(0.0, 200.0), (0.0, 0.0), (200.0, 0.0)]
    assert abs(name_at(bent, []) - 0.5) > 0.1
