"""Where a chute opens out, by the ground (scripts/unofficial_terrain.py), on made-up slopes."""

from __future__ import annotations

import math
import sys

import numpy as np
import pytest

from snowwatch.settings import REPO_ROOT

sys.path.insert(0, str(REPO_ROOT / "backend" / "scripts"))
from unofficial_terrain import FAN, Array, chute_end, into_gully


def face(top: float, below: float = 34.0, chute: float = 150.0) -> object:
    """A face running down to the south from y = 0: `top` degrees for `chute` metres, with a
    gully along x = 0 there, then an even slope of `below` degrees."""

    def height(x: Array, y: Array) -> Array:
        down = -np.asarray(y, float)
        steep, rest = np.minimum(down, chute), np.maximum(down - chute, 0)
        z = -steep * math.tan(math.radians(top)) - rest * math.tan(math.radians(below))
        walls = 6 * (1 - np.exp(-((np.asarray(x, float) / 12) ** 2)))
        return z + np.where(down < chute, walls, 0)

    return height


DOWN = [(0.0, 0.0), (0.0, -450.0)]


@pytest.mark.parametrize("top", [44.0, 35.0])  # steep; or no steeper than below, but walled
def test_a_chute_ends_a_little_past_where_it_opens_out(top: float) -> None:
    end = chute_end(face(top), DOWN)
    assert end == pytest.approx(150 + FAN, abs=15)


def test_it_ends_sooner_where_the_ground_goes_flat() -> None:
    end = chute_end(face(44, below=10), DOWN)
    assert end is not None and 145 < end < 170


def test_an_even_slope_is_no_chute() -> None:
    assert chute_end(face(34, chute=0), DOWN) is None


def test_a_line_beside_its_gully_moves_into_it_and_only_there() -> None:
    out = into_gully(face(44), [(8.0, 0.0), (8.0, -450.0)])
    middle = [x for x, y in out if -110 < y < -40]
    assert max(map(abs, middle)) < 3.5
    assert out[-1][0] == pytest.approx(8, abs=0.5)
    # One already in it stays.
    assert max(abs(x) for x, _ in into_gully(face(44), DOWN)) < 1
