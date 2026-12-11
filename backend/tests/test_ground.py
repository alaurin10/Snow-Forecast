"""Snow on the ground at each elevation, by day (snowwatch/ground.py)."""

from __future__ import annotations

import gzip
import io
import json
import tarfile
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from snowwatch import ground
from snowwatch.maps.geomet import Grid

LAT, LON = 46.93, -121.5


def make_patch(slope_m_per_km: float = 200.0, base: float = 1300.0) -> ground.Patch:
    """A hillside rising to the east: 80 × 80 pixels about 100 m apart round the point."""
    n = 80
    lat1 = LAT + (np.arange(n)[::-1] - n / 2 + 0.5) * 0.0009
    lon1 = LON + (np.arange(n) - n / 2 + 0.5) * 0.0013
    lons, lats = np.meshgrid(lon1, lat1)
    km_e = (lons - LON) * 111.32 * np.cos(np.radians(LAT))
    km = np.hypot((lats - LAT) * 111.32, km_e)
    elev = (base + slope_m_per_km * (km_e + 4)).astype(np.float32)
    return ground.Patch(lats, lons, elev, km)


def depth_with_height(p: ground.Patch) -> np.ndarray:
    """Depth (cm) growing with height: 0 at 1300 m, 10 cm per 100 m above."""
    return np.maximum(0, (p.elev - 1300) / 10).astype(np.float32)


def test_a_band_reads_the_ground_at_its_own_height() -> None:
    p = make_patch()
    depth = depth_with_height(p)
    low = ground.band_depth(p, depth, 1700)
    high = ground.band_depth(p, depth, 2300)
    assert low is not None and high is not None
    assert low == pytest.approx(40, abs=3)
    assert high == pytest.approx(100, abs=3)


def test_a_band_above_all_the_ground_takes_the_highest_nearby() -> None:
    p = make_patch()
    depth = depth_with_height(p)
    top = ground.band_depth(p, depth, 4000)
    # The highest tenth within 3 km: the hillside's top, 2700 m or so at 3 km east.
    assert top is not None and top > 120


def test_no_value_where_the_grid_has_none() -> None:
    p = make_patch()
    assert ground.band_depth(p, np.full(p.elev.shape, np.nan, np.float32), 1500) is None


def test_crop_keeps_the_box_in_cm_and_samples_by_cell() -> None:
    data = np.arange(100, dtype=np.float32).reshape(10, 10) * 10  # mm
    data[0, 0] = -9999
    g = Grid(data, -122.0, 47.5, 0.1, 0.1)
    c = ground.crop(g, (47.0, -121.8, 47.3, -121.5), 0.1)
    assert c.data.dtype == np.int16
    assert c.lat0 == pytest.approx(47.3)
    assert c.lon0 == pytest.approx(-121.8)
    # The cell at 47.25 N, 121.75 W: row 2, column 2 of the full grid.
    v = c.sample(np.array([47.25]), np.array([-121.75]))
    assert v[0] == pytest.approx(data[2, 2] * 0.1)
    # Off the crop: no value.
    assert np.isnan(c.sample(np.array([47.45]), np.array([-121.75]))[0])
    whole = ground.crop(g, (40, -130, 50, -110), 0.1)
    assert np.isnan(whole.sample(np.array([47.45]), np.array([-121.95]))[0])


def test_a_saved_grid_loads_back(tmp_path: Path) -> None:
    g = ground.DepthGrid(np.array([[1, -1], [3, 4]], np.int16), -122, 47, 0.5, 0.5)
    path = ground.path_for(tmp_path, "snodas", date(2026, 12, 9))
    ground.save(path, g)
    back = ground.load(path)
    assert back is not None
    assert back.data.tolist() == [[1, -1], [3, 4]]
    assert ground.kept(tmp_path, "snodas") == {date(2026, 12, 9): path}


def snodas_tar(day: str, mm: np.ndarray, lon0: float, lat0: float, step: float) -> bytes:
    rows, cols = mm.shape
    txt = (
        f"Number of columns: {cols}\nNumber of rows: {rows}\n"
        f"Minimum x-axis coordinate: {lon0}\nMaximum y-axis coordinate: {lat0}\n"
        f"X-axis resolution: {step}\nY-axis resolution: {step}\n"
    ).encode()
    stem = f"us_ssmv11036tS__T0001TTNATS{day}05HP001"
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as tar:
        for ext, body in (("txt", txt), ("dat", mm.astype(">i2").tobytes())):
            raw = gzip.compress(body)
            info = tarfile.TarInfo(f"{stem}.{ext}.gz")
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    return buf.getvalue()


class FakeNet:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files
        self.asked: list[str] = []

    def get(self, url: str, params: Any = None, tries: int = 3) -> Any:
        self.asked.append(url)
        for name, body in self.files.items():
            if url.endswith(name):
                return SimpleNamespace(content=body, text="", headers={})
        return None


def test_the_worker_keeps_the_days_and_writes_each_locations_bands(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    p = make_patch()
    monkeypatch.setattr(ground, "patch", lambda folder, net, lat, lon: p)
    # A 1 km grid over the hillside: depth from the patch's height, more on the 9th.
    step = 0.01
    lon0, lat0 = LON - 0.1, LAT + 0.1
    lons = lon0 + (np.arange(20) + 0.5) * step
    km_e = (lons - LON) * 111.32 * np.cos(np.radians(LAT))
    elev = 1300 + 200 * (km_e + 4)
    mm_row = np.maximum(0, (elev - 1300) / 10) * 10
    files = {}
    for day, extra in (("20261208", 0), ("20261209", 100)):
        mm = np.tile(mm_row + extra, (20, 1)).astype(np.int16)
        files[f"SNODAS_{day}.tar"] = snodas_tar(day, mm, lon0, lat0, step)
    net = FakeNet(files)
    loc = SimpleNamespace(
        id="crystal",
        country="US",
        bands=[
            SimpleNamespace(band="base", elev_m=1500.0),
            SimpleNamespace(band="mid", elev_m=1900.0),
            SimpleNamespace(band="summit", elev_m=2300.0),
        ],
        band=lambda name: SimpleNamespace(lat=LAT, lon=LON),
    )
    now = datetime(2026, 12, 9, 18, tzinfo=UTC)
    box = (46.5, -122.0, 47.5, -121.0)
    assert ground.refresh(tmp_path, box, net, [loc], now=now) == 2  # type: ignore[arg-type]
    got = json.loads(ground.location_path(tmp_path, "crystal").read_text())
    assert [d["date"] for d in got["base"]] == ["2026-12-08", "2026-12-09"]
    assert got["base"][0]["src"] == "snodas"
    assert got["base"][0]["depth_cm"] < got["mid"][0]["depth_cm"] < got["summit"][0]["depth_cm"]
    assert got["mid"][1]["depth_cm"] == pytest.approx(got["mid"][0]["depth_cm"] + 10, abs=1)
    assert ground.read_location(tmp_path, "crystal") == got
    # Kept days aren't asked for again.
    net.asked.clear()
    assert ground.refresh(tmp_path, box, net, [loc], now=now) == 0  # type: ignore[arg-type]
    assert not any("20261208" in u or "20261209" in u for u in net.asked)


def test_old_days_are_dropped(tmp_path: Path) -> None:
    g = ground.DepthGrid(np.zeros((2, 2), np.int16), -122, 47, 0.5, 0.5)
    old = ground.path_for(tmp_path, "caldas", date(2026, 11, 20))
    new = ground.path_for(tmp_path, "caldas", date(2026, 12, 5))
    ground.save(old, g)
    ground.save(new, g)
    ground.prune(tmp_path, date(2026, 12, 9))
    assert not old.exists() and new.exists()


def test_a_snapshot_carries_each_bands_depth() -> None:
    from snowwatch.analysis.build import build_snapshot
    from tests.helpers import captured_at, config, fixture_inputs, seed

    inputs = replace(fixture_inputs("crystal"))  # the fixture's own is shared
    row = {"date": "2026-11-04", "depth_cm": 12.5, "src": "snodas"}
    inputs.ground = {"base": [], "mid": [row], "summit": [{**row, "depth_cm": 30.0}]}
    snap = build_snapshot(seed()["crystal"], inputs, config(), captured_at())[0]
    base, mid, summit = snap.bands
    assert base.past_depth is None
    assert mid.past_depth is not None and mid.past_depth[0].depth_cm == 12.5
    assert summit.past_depth is not None and summit.past_depth[0].src == "snodas"
    # Without the worker's file: none.
    plain = build_snapshot(seed()["crystal"], fixture_inputs("crystal"), config(), captured_at())[0]
    assert all(b.past_depth is None for b in plain.bands)


def test_caldas_offers_its_earlier_analyses_as_reference_times() -> None:
    dims = {
        "time": "2026-12-10T18:00:00Z/2026-12-10T18:00:00Z/PT0H",
        "time.default": "2026-12-10T18:00:00Z",
        "reference_time": "2026-12-09T09:00:00Z/2026-12-10T18:00:00Z/PT3H",
    }
    times = ground.caldas_times(dims)
    days = {datetime.fromtimestamp(t, UTC).date() for t in times}
    assert days == {date(2026, 12, 9), date(2026, 12, 10)}
    assert max(times) == int(datetime(2026, 12, 10, 18, tzinfo=UTC).timestamp())
