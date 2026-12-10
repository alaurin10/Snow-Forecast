"""NBM's cloud heights at points, read back from the map's cloud frames (maps/cloudpoint.py)."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from snowwatch.maps import cloudheights as ch
from snowwatch.maps.cloudpoint import read_points, region_of
from snowwatch.maps.region import box_region
from snowwatch.models import Location
from tests.conftest import make_location

REGION = box_region(46.0, -123.0, 48.0, -120.0, 200)
NOW = 1_765_000_000 // 3600 * 3600


def _heights(top: bool) -> ch.Heights:
    shape = (REGION.height, REGION.width)
    low = np.zeros(shape, np.float32)
    base = np.full(shape, np.nan, np.float32)
    tops = np.full(shape, np.nan, np.float32)
    # The east half: a deck from 1,500 m to 2,400 m, 90% cover.
    low[:, REGION.width // 2 :] = 90
    base[:, REGION.width // 2 :] = 1500
    tops[:, REGION.width // 2 :] = 2400
    above = np.full(shape, 30, np.float32)
    known = np.ones(shape, bool)
    known[: REGION.height // 4] = False  # the north quarter: beyond NBM
    return ch.Heights(low, base, tops if top else None, above, known)


def _write(folder: Path, frames: list[tuple[int, bytes]]) -> None:
    listed = []
    for i, (t, data) in enumerate(frames):
        name = f"kh{t}-{i}.bin"
        (folder / name).write_bytes(data)
        listed.append({"t": t, "file": f"k{t}.webp", "key": "x", "data": name})
    index = {"region": REGION.key, "layers": {"clouds": {"frames": listed}}}
    (folder / "index.json").write_text(json.dumps(index))


def test_the_deck_is_read_back_where_it_is_and_nowhere_else(tmp_path: Path) -> None:
    cover = np.full((REGION.height, REGION.width), 80, np.float32)
    _write(
        tmp_path,
        [
            (NOW + 3 * 3600, ch.encode(cover, _heights(top=True))),
            (NOW + 48 * 3600, ch.encode(cover, _heights(top=False))),
            (NOW + 120 * 3600, ch.encode(cover, None)),  # past NBM's heights
        ],
    )
    pts = {"east": (46.8, -120.5), "west": (46.8, -122.6), "north": (47.9, -121.0)}
    got = read_points(tmp_path, pts, now=NOW)
    east = got["east"]
    assert sorted(east) == [NOW + 3 * 3600, NOW + 48 * 3600]
    early = east[NOW + 3 * 3600]
    assert early.low == 90 and early.above == 30
    assert early.base is not None and abs(early.base - 1500) <= ch.STEP_M
    assert early.top is not None and abs(early.top - 2400) <= ch.STEP_M
    assert east[NOW + 48 * 3600].top is None  # past 36 h only the base is known
    west = got["west"][NOW + 3 * 3600]
    assert west.low == 0 and west.base is None and west.above == 30
    assert got["north"] == {}  # beyond NBM's reach


def test_no_index_or_a_broken_frame_is_no_nbm(tmp_path: Path) -> None:
    assert read_points(tmp_path, {"a": (47.0, -121.0)}, now=NOW) == {"a": {}}
    _write(tmp_path, [(NOW + 3600, b"not gzip")])
    assert read_points(tmp_path, {"a": (47.0, -121.0)}, now=NOW) == {"a": {}}
    assert region_of("nonsense") is None
    back = region_of(REGION.key)
    assert back is not None and back.key == REGION.key


def test_a_run_reads_each_frame_once_for_all_its_locations(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from snowwatch import pipeline
    from snowwatch.maps import cloudpoint

    cover = np.full((REGION.height, REGION.width), 80, np.float32)
    _write(tmp_path, [(NOW + 3 * 3600, ch.encode(cover, _heights(top=True)))])
    monkeypatch.setattr(
        "snowwatch.settings.get_settings", lambda: SimpleNamespace(precip_dir=tmp_path)
    )
    opened: list[Path] = []
    real = cloudpoint._frame

    def frame(path: Path) -> bytes | None:
        opened.append(path)
        return real(path)

    monkeypatch.setattr(cloudpoint, "_frame", frame)

    def at(name: str, lat: float, lon: float) -> Location:
        bands = [
            {"band": b, "label": b, "lat": lat, "lon": lon, "elev_m": 1000 + 500 * i}
            for i, b in enumerate(("base", "mid", "summit"))
        ]
        return make_location(id=name, bands=bands)

    east, west = at("east", 46.8, -120.5), at("west", 46.8, -122.6)
    now = datetime.fromtimestamp(NOW + 600, UTC)
    alone = {loc.id: pipeline._nbm_clouds(loc, now) for loc in (east, west)}
    assert len(opened) == 2
    opened.clear()
    run = pipeline.NbmClouds([east, west])
    assert {loc.id: run(loc, now) for loc in (east, west)} == alone
    assert len(opened) == 1  # once for both
    assert alone["east"] and alone["east"][NOW + 3 * 3600].low == 90
    run(east, now + timedelta(hours=1))  # a new hour reads them again
    assert len(opened) == 2
