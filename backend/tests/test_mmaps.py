"""Memory-mapped .npy files kept open between map taps (maps/mmaps.py)."""

from __future__ import annotations

import os
from pathlib import Path

import numpy as np

from snowwatch.maps import mmaps


def _save(path: Path, value: int) -> None:
    tmp = path.with_suffix(".tmp.npy")
    np.save(tmp, np.full((2, 4, 5), value, np.uint8))
    os.replace(tmp, path)  # as the worker writes: a new file in its place


def test_a_kept_map_reads_the_same_and_follows_a_rewritten_file(tmp_path: Path) -> None:
    maps = mmaps.Maps(kept=8)
    path = tmp_path / "f.npy"
    _save(path, 7)
    first = maps.load(path)
    assert maps.load(path) is first  # kept open
    assert np.array_equal(first, np.load(path))
    _save(path, 9)
    assert int(maps.load(path)[0, 1, 1]) == 9  # never the old file's numbers
    maps.sweep()
    assert len(maps) == 1  # the replaced file's map is gone


def test_maps_are_capped_and_files_gone_are_swept(tmp_path: Path) -> None:
    maps = mmaps.Maps(kept=3)
    paths = [tmp_path / f"f{i}.npy" for i in range(5)]
    for i, p in enumerate(paths):
        _save(p, i)
        maps.load(p)
    assert len(maps) == 3
    paths[4].unlink()
    maps.sweep()
    assert len(maps) == 2
    try:
        maps.load(paths[4])
    except OSError:
        pass
    else:
        raise AssertionError("a file gone can't be read")
