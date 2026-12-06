"""The wind aloft at three heights (layers.py): fine over the region from RDPS, coarse over
the world from GFS at 1° (from a real message), the vectors for the map's arrows, and
tap-for-numbers at each height, fine where it can be, coarse beyond."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from snowwatch.analysis.backcountry import BackcountryConfig
from snowwatch.maps import layers, point
from snowwatch.maps.geomet import Net
from snowwatch.maps.palette import JET, PALETTE, WIND, hex_rgb
from snowwatch.maps.region import box_region
from snowwatch.maps.render import Renderer, _files
from snowwatch.maps.sources import gfs
from tests.test_layers import NOW as LAYERS_NOW
from tests.test_layers import T0 as LAYERS_T0
from tests.test_layers import LayersNet

FIXTURES = Path(__file__).parent / "fixtures" / "grib"
WIND250 = FIXTURES / "gfs_20261205t00z_f024_wind250.grib2"  # UGRD then VGRD at 250 hPa
IDX = FIXTURES / "gfs_20261205t00z_f024_wind250_excerpt.idx"
H = 3600
RUN = 1_796_428_800  # 2026-12-05 00 UTC
NOW = RUN + 4 * H
REGION = box_region(44, -125, 54, -110, 30)
WORLD = (-80.0, -180.0, 80.0, 180.0)


# ---- Speed, direction and vectors -----------------------------------------------------------


def test_speed_and_direction_from_the_winds_parts() -> None:
    # A west wind blows towards the east (u > 0) and comes from 270°; a south wind
    # blows north (v > 0) and comes from 180°.
    speed, direction = layers.speed_dir(np.array([10.0, 0.0, -3.0]), np.array([0.0, 5.0, -4.0]))
    assert speed.tolist() == pytest.approx([10, 5, 5])
    assert direction.tolist() == pytest.approx([270, 180, pytest.approx(36.87, abs=0.01)])
    u, v = layers.parts(speed, direction)
    assert u.tolist() == pytest.approx([10, 0, -3]) and v.tolist() == pytest.approx([0, 5, -4])


def test_the_regions_vectors_are_on_a_lat_lon_grid_north_first() -> None:
    region = box_region(44, -125, 54, -110, 300)
    kmh = np.full((region.height, region.width), 40.0)
    direction = np.full_like(kmh, 270.0)
    direction[region.height // 2 :] = 180.0  # from the south in the southern half
    doc = layers.region_vectors(kmh, direction, region, 1.0)
    assert (doc["lat0"], doc["lon0"], doc["dlat"], doc["dlon"]) == (54.0, -125.0, -1.0, 1.0)
    assert (doc["rows"], doc["cols"]) == (10, 15)
    u, v = np.array(doc["u"]).reshape(10, 15), np.array(doc["v"]).reshape(10, 15)
    assert u[0, 0] == 40 and v[0, 0] == 0  # from the west: blowing east
    assert u[-1, 0] == 0 and v[-1, 0] == 40  # from the south: blowing north


def test_missing_wind_is_null_in_the_vectors() -> None:
    doc = layers.vectors_doc(
        np.array([[1.4, np.nan]]), np.array([[-2.6, np.nan]]), 50.0, -120.0, -2.0, 2.0
    )
    assert doc["u"] == [1, None] and doc["v"] == [-3, None]
    json.dumps(doc)  # NaN would make it unreadable JSON


def test_the_worlds_vectors_start_at_180_degrees_west() -> None:
    lats = np.arange(90.0, -91.0, -1.0)
    lons = np.arange(0.0, 360.0, 1.0)
    u = np.broadcast_to(lons, (lats.size, lons.size)).astype(np.float32)  # u = GFS's longitude
    v = np.broadcast_to(lats[:, None], u.shape).astype(np.float32)  # v = its latitude
    doc = layers.world_vectors(u, v, lats, lons, box_region(*WORLD, 720))
    assert (doc["rows"], doc["cols"], doc["lat0"], doc["lon0"]) == (81, 180, 80.0, -180.0)
    uu, vv = np.array(doc["u"]).reshape(81, 180), np.array(doc["v"]).reshape(81, 180)
    assert uu[0, 0] == 180 and uu[0, 90] == 0 and uu[0, -1] == 178  # 180°W, 0°, 178°E
    assert vv[0, 0] == 80 and vv[-1, 0] == -80


# ---- The coarse wind over the world (GFS 1°) -------------------------------------------------


class WindNet(Net):
    """GFS's 1° files: every lead's 250 hPa wind is the real f024 message pair; the other
    levels aren't in them."""

    def __init__(self) -> None:
        self.raw = WIND250.read_bytes()
        self.idx = IDX.read_text()
        self.asked: list[str] = []

    def get(self, url: str, params: dict[str, str] | None = None, tries: int = 3) -> Any:
        self.asked.append(url)
        fhour = int(url.split(".f")[-1].split(".")[0])
        text = self.idx.replace("24 hour fcst", f"{fhour} hour fcst")
        return type("R", (), {"text": text})()

    def range(self, url: str, start: int, end: int | None, tries: int = 3) -> bytes | None:
        return self.raw[start : None if end is None else end + 1]


def test_a_real_message_gives_the_wind_at_250_hpa() -> None:
    net = WindNet()
    got = gfs.wind_fields(net, RUN, 24, [850, 250])
    assert list(got) == [250]  # 850 hPa isn't in the excerpt: left out
    u, v, lats, lons = got[250]
    assert u.shape == v.shape == (181, 360) and lats[0] == 90 and lons[0] == 0
    kmh = np.hypot(u, v) * 3.6
    assert 300 < np.nanmax(kmh) < 400  # a strong jet, in km/h
    assert net.asked == [gfs.file_url(RUN, 24, gfs.WIND_RES) + ".idx"]
    assert gfs.file_url(RUN, 24, gfs.WIND_RES).endswith("/gfs.t00z.pgrb2.1p00.f024")


def fake_fields(asked: list[tuple[int, tuple[int, ...]]]) -> Any:
    """GFS's wind: 250 hPa a 30 m/s west wind, 850 hPa 10 m/s from the south, 700 hPa
    missing at 6 h."""

    def fields(
        net: Net, run: int, fhour: int, levels: Any
    ) -> dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
        asked.append((fhour, tuple(levels)))
        lats = np.arange(90.0, -91.0, -1.0)
        lons = np.arange(0.0, 360.0, 1.0)
        zero = np.zeros((lats.size, lons.size), np.float32)
        out = {}
        for hpa in levels:
            if hpa == 700 and fhour == 6:
                continue
            u, v = (zero + 30, zero) if hpa == 250 else (zero, zero + 10)
            out[hpa] = (u, v, lats, lons)
        return out

    return fields


def test_the_world_layer_every_height_to_sixteen_days(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[tuple[int, tuple[int, ...]]] = []
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": RUN)
    monkeypatch.setattr(gfs, "wind_fields", fake_fields(asked))
    r = Renderer(tmp_path, Net.__new__(Net), now=lambda: NOW, pressure_box=WORLD)
    got = layers.wind_wide(r, REGION, {})
    assert got is not None and set(got) == {"wide850", "wide700", "wide250"}
    leads = [(f.t - RUN) // H for f in got["wide250"]]
    # The pressure layer's times: every 3 h to 84 h, every 6 h to 384 h, after now.
    assert leads == [*range(6, 85, 3), *range(90, 385, 6)]
    assert (got["wide700"][0].t - RUN) // H == 9  # 6 h had no 700 hPa wind
    box = box_region(*WORLD, layers.WIND_WIDE_WIDTH)
    f = got["wide250"][0]
    assert f.bounds == box.bounds and f.size == [box.width, box.height] == [720, 558]
    assert f.src == {"north": "gfs", "south": "gfs"} and f.runs == {"gfs": RUN}
    assert f.file.startswith("gh") and f.vectors.startswith("uh")
    # The probe: every 3rd pixel, the speed (km/h) and where it comes from.
    probe = np.load(tmp_path / "probe" / f"{f.file}.npy").astype(np.float32)
    assert probe.shape == (2, 186, 240)
    assert np.allclose(probe[0], 108, atol=0.1) and np.allclose(probe[1], 270)
    low = np.load(tmp_path / "probe" / f"{got['wide850'][0].file}.npy").astype(np.float32)
    assert np.allclose(low[0], 36, atol=0.05) and np.allclose(low[1], 180)
    doc = json.loads((tmp_path / f.vectors).read_text())
    assert (doc["rows"], doc["cols"]) == (81, 180) and set(doc["u"]) == {108}
    # Every lead's three heights from one request (two at a time, in either order);
    # drawn again, nothing is asked for.
    assert (6, (850, 700, 250)) in asked
    assert {heights for _, heights in asked} == {(850, 700, 250)}
    n = len(asked)
    again = layers.wind_wide(r, REGION, got)
    assert again is not None and [x.file for x in again["wide250"]] == [
        x.file for x in got["wide250"]
    ]
    assert asked[n:] == [(6, (700,))]  # only what was missing


def test_without_a_box_the_world_layer_covers_the_region(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": RUN)
    monkeypatch.setattr(gfs, "wind_fields", fake_fields([]))
    r = Renderer(tmp_path, Net.__new__(Net), now=lambda: NOW)
    got = layers.wind_wide(r, REGION, {})
    assert got is not None
    box = layers.wind_box(r, REGION)
    assert box.width == layers.WIND_WIDE_WIDTH and got["wide250"][0].bounds == box.bounds
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": None)
    assert layers.wind_wide(r, REGION, {}) is None


def test_the_jet_from_a_real_message_read_with_a_tap(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": RUN)
    monkeypatch.setattr(gfs, "LAST_H", 6)
    r = Renderer(tmp_path, WindNet(), now=lambda: NOW, pressure_box=WORLD)
    got = layers.wind_wide(r, REGION, {})
    assert got is not None and len(got["wide250"]) == 1 and not got["wide850"]
    index = {
        "bounds": REGION.bounds,
        "width": REGION.width,
        "height": REGION.height,
        "frames": [],
        "totals": [],
        "layers": {"wide250": {"frames": [dataclasses.asdict(got["wide250"][0])]}},
    }
    json.dumps(index)
    # The message's strongest wind: 47°S 30°E, 356 km/h from the south-southwest.
    p = point.probe(index, tmp_path, tmp_path, -47.0, 30.0, NOW, BackcountryConfig())
    assert not p.inside and [a.hpa for a in p.aloft] == [250]
    w = p.aloft[0].winds[0]
    assert w.kmh is not None and w.kmh > 300
    assert w.dir is not None and 200 < w.dir < 225
    # The jet's colours are the jet ramp's.
    from PIL import Image

    im = np.asarray(Image.open(tmp_path / got["wide250"][0].file))
    used = {PALETTE[i] for i in np.unique(im) if i}
    assert used and used <= {hex_rgb(c) for _, c in JET}


# ---- The fine wind over the region (RDPS) ---------------------------------------------------


def test_the_region_has_each_height_from_rdps(tmp_path: Path) -> None:
    from snowwatch.maps.palette import index_ramp

    r = Renderer(tmp_path, LayersNet(), now=lambda: LAYERS_NOW)
    seen = {}
    for lv in layers.LEVELS:
        frames = layers.wind_local(r, REGION, lv, [])
        assert frames, lv.hpa
        assert [(f.t - LAYERS_T0) // H for f in frames] == list(range(6, 85, 3))
        f = frames[0]
        assert f.vectors.startswith(f"v{lv.letter}") and (tmp_path / f.vectors).exists()
        assert f.src == {"north": "rdps", "south": "rdps"} and f"{lv.local}@" in f.key
        probe = np.load(tmp_path / "probe" / f"{f.file}.npy").astype(np.float32)
        seen[lv.hpa] = (float(probe[0, 0, 0]), float(probe[1, 0, 0]))
        doc = json.loads((tmp_path / f.vectors).read_text())
        assert doc["dlat"] == -layers.LOCAL_VECTOR_DEG and doc["rows"] > 0
    assert seen == {850: (54.0, 200.0), 700: (72.0, 225.0), 250: (180.0, 270.0)}
    assert layers.LEVELS[1].picture == "w" and layers.LEVELS[2].picture == "hw"
    # 180 km/h is mid-jet on the jet's ramp, and past the top of the wind's.
    assert index_ramp(np.array([180.0]), JET)[0] != index_ramp(np.array([180.0]), WIND)[0]


def test_vectors_are_listed_and_kept_with_their_frames(tmp_path: Path) -> None:
    index = {
        "layers": {"ridge": {"frames": [{"file": "w1-a.png", "vectors": "vm1-b.json"}]}},
    }
    assert {"w1-a.png", "vm1-b.json"} <= _files(index)


# ---- Tap for numbers --------------------------------------------------------------------------


def test_a_tap_reads_each_height_fine_first_then_coarse(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": RUN)
    monkeypatch.setattr(gfs, "wind_fields", fake_fields([]))
    monkeypatch.setattr(gfs, "LAST_H", 12)
    r = Renderer(tmp_path, Net.__new__(Net), now=lambda: NOW, pressure_box=WORLD)
    wide = layers.wind_wide(r, REGION, {})
    assert wide is not None
    shape = (REGION.height, REGION.width)
    # One fine 700 hPa frame at 6 h: 50 km/h from the west-southwest.
    fine = r._save_ramp(
        np.full(shape, 50.0), WIND, "w1", np.stack([np.full(shape, 50.0), np.full(shape, 250.0)])
    )
    t6 = RUN + 6 * H
    index = {
        "bounds": REGION.bounds,
        "width": REGION.width,
        "height": REGION.height,
        "frames": [],
        "totals": [],
        "layers": {
            "ridge": {"frames": [{"t": t6, "file": fine}]},
            **{k: {"frames": [dataclasses.asdict(f) for f in v]} for k, v in wide.items()},
        },
    }
    p = point.probe(index, tmp_path, tmp_path, 49.0, -118.0, NOW, BackcountryConfig())
    assert p.inside and [a.hpa for a in p.aloft] == [850, 700, 250]
    mid = {w.t: (w.kmh, w.dir) for w in p.aloft[1].winds}
    # 6 h from the fine picture; 9 and 12 h from the coarse one (6 h's was missing).
    assert mid == {t6: (50.0, 250.0), RUN + 9 * H: (36.0, 180.0), RUN + 12 * H: (36.0, 180.0)}
    assert [w.kmh for w in p.aloft[2].winds] == [108.0, 108.0, 108.0]
    # Beyond the region: the coarse pictures only.
    off = point.probe(index, tmp_path, tmp_path, 20.0, -160.0, NOW, BackcountryConfig())
    assert not off.inside
    assert [w.t for w in off.aloft[1].winds] == [RUN + 9 * H, RUN + 12 * H]
    assert tuple((lv.hpa, lv.local, lv.wide) for lv in layers.LEVELS) == point.ALOFT
