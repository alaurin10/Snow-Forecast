"""The radar round the world (maps/world.py) and GFS's rain under and after it
(maps/gfsrain.py), with canned answers."""

from __future__ import annotations

import json
import re
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient

from snowwatch.analysis.backcountry import BackcountryConfig
from snowwatch.api.app import create_app
from snowwatch.maps import dataframe, point, world
from snowwatch.maps.geomet import Net
from snowwatch.maps.gfsrain import HOUR, GfsRain
from snowwatch.maps.palette import MIX_T, NONE, RAIN_T, SNOW_T
from snowwatch.maps.region import Region, box_region, stitch
from snowwatch.maps.render import Renderer
from snowwatch.maps.sources import gfs, rainviewer
from snowwatch.scheduler import Worker
from snowwatch.settings import Settings
from tests.helpers import config

RUN = 1_800_000_000 - 1_800_000_000 % (24 * HOUR)
NOW = RUN + 8 * HOUR + 600  # a scan ten minutes past the hour
RAIN_PIXEL = (0x00, 0x77, 0xAA)  # 25 dBZ, about 1.3 mm/h
REGION = box_region(-60, -180, 78, 180, 256)


class WorldNet(Net):
    """RainViewer: rain on every pixel west of Greenwich, and radars only there."""

    def __init__(self, now: int = NOW) -> None:
        self.now = now
        self.up = True
        self.missing = ""  # a tile that doesn't answer
        self.tiles = 0

    def sleep(self, seconds: float) -> None:
        pass

    def json(self, url: str, params: dict[str, str] | None = None) -> Any:
        if not self.up:
            return None
        past = [{"time": self.now - 600 * i, "path": f"/v2/{i}"} for i in range(12, -1, -1)]
        return {"host": "https://tiles.example", "radar": {"past": past}}

    def image(
        self, url: str, params: dict[str, str] | None = None, tries: int = 3
    ) -> np.ndarray | None:
        self.tiles += 1
        if not self.up or (self.missing and self.missing in url):
            return None
        got = re.search(r"/512/(\d+)/(\d+)/(\d+)/", url)
        assert got is not None
        z, x = int(got[1]), int(got[2])
        west = x < 2**z / 2
        out = np.zeros((512, 512, 4), np.uint8)
        if "coverage" in url:
            out[..., 3] = 0 if west else 255
        elif west:
            out[...] = (*RAIN_PIXEL, 255)
        return out


LATS = np.arange(90, -91, -10.0)
LONS = np.arange(0, 360, 10.0)


def gfs_files(monkeypatch: pytest.MonkeyPatch, run: int | None = RUN) -> dict[str, Any]:
    """GFS as its files list it: `n` mm falls in hour n, as snow north of 30° N and rain
    south of it. The descriptions are the real ones, so the patterns are checked too."""
    state: dict[str, Any] = {"run": run, "gone": set(), "read": []}

    def latest(net: Net, now: int, cycles: Any = (), res: str = "") -> int | None:
        return state["run"]

    def messages(self: GfsRain, lead: int, patterns: list[str]) -> list[Any]:
        state["read"].append(lead)
        if lead in state["gone"]:
            return [None] * len(patterns)
        mark = (lead - 1) // 6 * 6
        ones = np.ones((LATS.size, LONS.size), np.float32)
        snow = ones * (LATS > 30)[:, None]
        file = {
            f":APCP:surface:{mark}-{lead} hour acc fcst:": ones * sum(range(mark + 1, lead + 1))
        }
        for when in (f"{lead} hour fcst", f"{mark}-{lead} hour ave fcst"):
            for name, v in (("CSNOW", snow), ("CICEP", 0 * ones), ("CFRZR", 0 * ones)):
                file[f":{name}:surface:{when}:"] = v
            file[f":CRAIN:surface:{when}:"] = 1 - snow
        out = []
        for p in patterns:
            hit = [v for k, v in file.items() if re.search(p, k)]
            assert len(hit) == 1, p
            out.append((hit[0], LATS, LONS))
        return out

    monkeypatch.setattr(gfs, "latest_run", latest)
    monkeypatch.setattr(GfsRain, "_messages", messages)
    return state


def renderer(folder: Path, net: Net, now: int = NOW) -> Renderer:
    return Renderer(folder, net, now=lambda: now, work_dir=folder / "work")


# ---- RainViewer -----------------------------------------------------------------------


def test_the_pinks_are_wintry_mix() -> None:
    # Green falls 3.7 for each dBZ from 163 at 15 dBZ: 126 is 25 dBZ.
    got = rainviewer.decode(255, 126, 200)
    assert got is not None and got[1] == MIX_T
    assert got[0] == pytest.approx(rainviewer.rain_rate(25))
    assert rainviewer.decode(255, 180, 220) is None  # under 15 dBZ
    # The heaviest rain's pinks stay rain, and snow snow.
    assert (rainviewer.decode(0xFF, 0xAA, 0xFF) or (0, NONE))[1] == RAIN_T
    assert (rainviewer.decode(0x5F, 0x9F, 0xFF) or (0, NONE))[1] == SNOW_T


def test_a_world_frame_needs_every_tile() -> None:
    net = WorldNet()
    template = "https://tiles.example/512/{z}/{x}/{y}/2/0_1.png"
    whole = stitch(net, template, REGION, 1, 512, whole=True)
    assert whole is not None and whole.shape == (REGION.height, 256, 4)
    assert tuple(whole[60, 20][:3]) == RAIN_PIXEL and whole[60, 200, 3] == 0
    net.missing = "/512/1/1/0/"
    assert stitch(net, template, REGION, 1, 512, whole=True) is None
    assert stitch(net, template, REGION, 1, 512) is not None


# ---- GFS ------------------------------------------------------------------------------


def test_an_hours_rain_is_what_fell_since_the_hour_before(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = gfs_files(monkeypatch)
    rain = GfsRain(WorldNet(), RUN, tmp_path)
    for lead, span, want in ((7, 1, 7), (9, 1, 9), (12, 3, 11), (12, 6, 9.5)):
        field = rain.field(lead, span, REGION)
        assert field is not None
        assert np.allclose(field[0], want), (lead, span)
    rate, snow, mix = rain.field(9, 1, REGION) or (None, None, None)
    assert rate is not None and snow is not None and mix is not None
    assert snow[10, 5] == 1 and snow[-5, 5] == 0 and not mix.any()
    # Hour 8's amount stands for its middle, 7:30; 8:00 is half way to hour 9's.
    at = rain.at(RUN + 8 * HOUR, REGION)
    assert at is not None and np.allclose(at[0], 8.5)
    assert rain.at(RUN + 200 * HOUR, REGION) is None  # 3-hourly by then
    # Without the hour before, an hour's own amount can't be told: none, not a guess.
    state["gone"].add(10)
    assert rain.field(11, 1, REGION) is None


def test_the_plan_runs_from_three_hours_back_to_the_runs_end() -> None:
    out = world.plan(RUN, NOW)
    assert out[0] == (RUN + 6 * HOUR, 1)
    # No gaps and no overlaps, on each length's own marks, to 16 days.
    for (a, _), (b, span) in pairwise(out):
        assert b - span * HOUR == a and b % (span * HOUR) == 0
    assert {s for _, s in out} == {1, 3, 6}
    assert out[-1] == (RUN + gfs.LAST_H * HOUR, 6)


# ---- The loop ---------------------------------------------------------------------------


def test_the_world_loop(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    gfs_files(monkeypatch)
    net = WorldNet()
    index = renderer(tmp_path, net).world(REGION)
    radar = [f for f in index["frames"] if f["kind"] == "radar"]
    ahead = [f for f in index["frames"] if f["kind"] == "forecast"]
    # Every 20 minutes, and the newest scan.
    assert [f["t"] for f in radar if f["t"] % 1200] == [NOW] and radar[-1]["t"] == NOW
    assert index["now"] == NOW
    frame = dataframe.decode((tmp_path / radar[-1]["data"]).read_bytes())
    assert frame is not None and frame.filled is None
    # What the radars saw and nothing else.
    rate = dataframe.code_rates(frame.rate)
    assert rate[60, 20] == pytest.approx(1.3, abs=0.15) and rate[60, 200] == 0
    # The forecast starts half an hour past the scan at least, and runs 16 days.
    assert ahead[0]["valid"] >= NOW + 1800
    assert ahead[-1]["t"] == RUN + gfs.LAST_H * HOUR
    later = dataframe.decode((tmp_path / ahead[0]["data"]).read_bytes())
    assert later is not None and (later.ds, later.type_ds) == (4, 8)
    # GFS's hours under the radar meet the forecast, with where the radars see.
    fill = index["layers"]["fill"]["frames"]
    assert fill[0]["t"] <= NOW - 2 * HOUR
    assert ahead[0]["valid"] - fill[-1]["t"] == HOUR
    (seen,) = index["layers"]["seen"]["frames"]
    mask = dataframe.decode((tmp_path / seen["data"]).read_bytes())
    assert mask is not None and mask.rate[15, 5] == 126 and mask.rate[15, 50] == 0
    assert index["attribution"][0].startswith("Radar: RainViewer")

    # Again with nothing new: nothing drawn or fetched, the same files.
    before = net.tiles
    again = renderer(tmp_path, net).world(REGION)
    assert net.tiles == before
    assert [f["file"] for f in again["frames"]] == [f["file"] for f in index["frames"]]
    assert again["layers"] == index["layers"]


def test_a_tap_reads_the_world_where_nothing_finer_reaches(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gfs_files(monkeypatch)
    index = renderer(tmp_path, WorldNet()).world(REGION)
    home = {"bounds": [[31, -134], [57, -102]], "width": 100, "height": 100, "frames": []}
    bc = BackcountryConfig()

    def tap(lat: float, lon: float, loops: list[Any]) -> point.PointOut:
        return point.probe(home, tmp_path, tmp_path, lat, lon, NOW, bc, loops)

    loops = [(index, tmp_path)]
    seen, blind = tap(-10, -60, loops), tap(-10, 60, loops)
    assert seen.wide and {(r.kind, r.type, r.filled) for r in seen.rates} == {
        ("radar", "rain", False)
    }
    # Beyond the radars, GFS's, and marked as the forecast's.
    assert {(r.kind, r.type, r.filled) for r in blind.rates} == {("radar", "rain", True)}
    assert not tap(-80, 0, loops).wide
    # A finer loop that reaches the point is read first, unless it's one of its blind spots.
    dry = {**index, "frames": [{**index["frames"][0], "file": "gone"}]}
    assert tap(-10, -60, [(dry, tmp_path), *loops]).rates == tap(-10, -60, [(dry, tmp_path)]).rates


def test_without_rainviewer_the_radar_stays_then_gfs_stands_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gfs_files(monkeypatch)
    net = WorldNet()
    first = renderer(tmp_path, net).world(REGION)
    net.up = False
    soon = renderer(tmp_path, net, NOW + HOUR).world(REGION)
    assert soon["now"] == first["now"]
    late = renderer(tmp_path, net, NOW + 4 * HOUR).world(REGION)
    assert {f["kind"] for f in late["frames"]} == {"forecast"}
    assert late["frames"][0]["t"] >= NOW + HOUR
    assert late["layers"]["fill"]["frames"] == []


def test_without_gfs_the_radar_is_drawn_with_its_blind_spots(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    state = gfs_files(monkeypatch, run=None)
    net = WorldNet()
    index = renderer(tmp_path, net).world(REGION)
    assert {f["kind"] for f in index["frames"]} == {"radar"}
    # GFS back, then gone again: its last frames stay.
    state["run"] = RUN
    there = renderer(tmp_path, net).world(REGION)
    state["run"] = None
    kept = renderer(tmp_path, net).world(REGION)
    assert [f["file"] for f in kept["frames"]] == [f["file"] for f in there["frames"]]
    # A new run with a file missing keeps the last run's frame for that hour.
    state["run"], state["gone"] = RUN, {30, 31}
    assert len(renderer(tmp_path, net).world(REGION)["frames"]) == len(there["frames"])


def test_a_half_fetched_scan_is_left_for_next_time(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    gfs_files(monkeypatch)
    net = WorldNet()
    net.missing = "example/v2/0/"
    index = renderer(tmp_path, net).world(REGION)
    assert index["now"] == NOW - 600
    net.missing = ""
    assert renderer(tmp_path, net).world(REGION)["now"] == NOW


# ---- Files and routes -------------------------------------------------------------------


def test_type_planes_at_another_size_round_trip() -> None:
    region = Region(0, 0, 64, 64, 64, 64)
    rate = np.full((16, 16), 2.0, np.float32)
    snow = np.zeros((16, 16), np.float32)
    snow[:, 8:] = 1
    got = dataframe.decode(world.encode((rate, snow, 0 * snow)))
    assert got is not None and got.type_ds == 8 and got.snow.shape == (8, 8)
    r, s, _ = dataframe.on_grid(got, region.height, region.width)
    assert r.shape == (64, 64) and r[30, 30] == pytest.approx(2, rel=0.1)
    assert s[30, 5] == 0 and s[30, 60] == 1


def test_the_world_loop_is_served(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    assert client.get("/api/precip/world").status_code == 503
    d = settings.precip_dir / "world"
    d.mkdir(parents=True)
    (d / "index.json").write_text(json.dumps({"frames": []}))
    (d / "c2-0123456789ab.bin").write_bytes(b"\x1f\x8b world")
    assert client.get("/api/precip/world").json() == {"frames": []}
    r = client.get("/api/precip/world/c2-0123456789ab.bin")
    assert r.content == b"\x1f\x8b world" and "immutable" in r.headers["cache-control"]
    assert client.get("/api/precip/c2-0123456789ab.bin").status_code == 404
    assert client.get("/api/precip/world/..%2Findex.json").status_code == 404


def test_the_worker_draws_it_or_takes_it_away(
    settings: Settings, conn: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    drawn: list[Region] = []
    monkeypatch.setattr(Renderer, "world", lambda self, region: drawn.append(region) or {})
    index = settings.precip_dir / "world" / "index.json"
    index.parent.mkdir(parents=True)
    index.write_text("{}")
    cfg = config()
    Worker(settings, cfg).world_radar()
    assert drawn == [world.world_region()] and index.exists()
    # Switched off: nothing drawn, and the last frames don't show for ever.
    off = cfg.model_copy(update={"map": cfg.map.model_copy(update={"world_radar": False})})
    Worker(settings, off).world_radar()
    assert len(drawn) == 1 and not index.exists()
