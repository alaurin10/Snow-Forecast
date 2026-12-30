"""Tidying the unofficial runs (scripts/make_unofficial.py)."""

from __future__ import annotations

import math
import sys

import pytest

from snowwatch.settings import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "backend" / "scripts"))
from make_unofficial import clean_name, length, smooth, tidy

ROAD = [(-200.0, 0.0), (200.0, 0.0)]  # a runout, east to west


def test_names() -> None:
    assert clean_name("Billy_s Chute (aka Billy Goat Chute)") == (
        "Billy's Chute",
        "Billy Goat Chute",
    )
    assert clean_name("Main Goat ChuteMain Goat Chute") == ("Main Goat Chute", "")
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
