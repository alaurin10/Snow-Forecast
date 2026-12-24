"""Milestone 4B, the map's data: NOAA's GFS from 10 to 16 days (sources/gfs.py) in the
precipitation loop, the snow totals, the temperature and the forecast cloud cover."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from snowwatch.analysis.backcountry import BackcountryConfig
from snowwatch.maps import bins, grib, layers, point, terrain_totals, totaldata, totals
from snowwatch.maps.geomet import Net
from snowwatch.maps.palette import RAIN_T, SNOW_T
from snowwatch.maps.region import box_region
from snowwatch.maps.render import LESS_CERTAIN_H, Renderer
from snowwatch.maps.sources import gfs, hrrr, nbm
from snowwatch.maps.sources.gfs import Gfs
from tests.test_forecast_maps import BANDS, FakeNbm, ModelsNet, near, rates, resp

FIXTURES = Path(__file__).parent / "fixtures" / "grib"
CSNOW = FIXTURES / "gfs_20261128t00z_f300_csnow.grib2"  # the 6 hours to 300 h, worldwide
IDX = FIXTURES / "gfs_20261128t00z_f300_excerpt.idx"
H = 3600
T0 = 1_800_000_000 - 1_800_000_000 % (6 * H)  # a synoptic hour
REGION = box_region(44, -125, 54, -110, 30)


class FakeGfs(Gfs):
    """GFS everywhere: `water` mm in each 6 hours, `share` of it snow, -1 °C at 2 m on
    its 500 m ground, 0 °C at `freezing` m, 70% cloud. Nothing past `stop` hours (its last
    file)."""

    def __init__(
        self,
        run: int,
        region: Any,
        water: float = 3.6,
        share: float = 1.0,
        stop: int = 384,
        freezing: float = 800.0,
    ) -> None:
        super().__init__(Net.__new__(Net), run, region)
        self.water = water
        self.share = share
        self.stop = stop
        self.freezing = freezing
        self.asked: list[tuple[int, str]] = []

    def _fields(self, fhour: int, patterns: list[str]) -> list[np.ndarray | None]:
        out: list[np.ndarray | None] = []
        shape = (self.region.height, self.region.width)
        for p in patterns:
            self.asked.append((fhour, p))
            var = p.split(":")[1]
            if "0C isotherm" in p:
                var = "0C"
            value = {
                "APCP": self.water,
                "CSNOW": self.share,
                "TMP": gfs.KELVIN - 1.0,
                "HGT": 500.0,
                "0C": self.freezing,
                "TCDC": 70.0,
            }[var]
            ok = 0 <= fhour <= self.stop if var == "0C" else 0 < fhour <= self.stop
            out.append(np.full(shape, value, np.float32) if ok else None)
        return out


# ---- The files ---------------------------------------------------------------------------


def test_file_names_and_messages() -> None:
    run = 1_795_824_000  # 2026-11-28 00 UTC
    assert gfs.file_url(run, 300) == (
        "https://noaa-gfs-bdp-pds.s3.amazonaws.com/gfs.20261128/00/atmos/gfs.t00z.pgrb2.0p25.f300"
    )
    # Each pattern finds its message in a real index: the 6-hour sum and averages, not the
    # run's whole sum or the value at the hour.
    entries = grib.parse_idx(IDX.read_text())
    for pat, start in (
        (gfs.block("APCP", 300, "acc"), 423604769),
        (gfs.block("CSNOW", 300, "ave"), 426243454),
        (r":TCDC:entire atmosphere:294-300 hour ave fcst:", 443826446),
        (r":TMP:2 m above ground:300 hour fcst:", 412044520),
        (r":HGT:surface:300 hour fcst:", 403950398),
    ):
        hit = grib.find(entries, pat)
        assert hit is not None and hit.start == start, pat


def test_latest_run_needs_its_last_file() -> None:
    now = T0 + 13 * H

    class Bucket(Net):
        def __init__(self) -> None:
            self.asked: list[str] = []

        def get(self, url: str, params: dict[str, str] | None = None, tries: int = 3) -> Any:
            self.asked.append(url)
            # The newest run (T0 + 12 h) isn't complete yet.
            return None if f"t{(T0 // H + 12) % 24:02d}z" in url else resp("x")

    b = Bucket()
    assert gfs.latest_run(b, now, (0, 6, 12, 18)) == T0 + 6 * H
    assert all(u.endswith(".f384.idx") for u in b.asked)
    assert gfs.latest_run(Bucket(), now, ()) is None


def test_a_real_message_on_the_region() -> None:
    raw = CSNOW.read_bytes()
    values, md = grib.decode(raw)
    lats, lons = (np.asarray(a, np.float64) for a in md.latlng())
    # A regular 0.25° grid from 90°N, longitudes 0–360: one row and column each.
    assert values.shape == (721, 1440) and lats.shape == (721,) and lons.shape == (1440,)
    got = gfs.on_region(raw, REGION)
    assert got is not None and got.shape == (REGION.height, REGION.width)
    assert got.dtype == np.float32
    assert float(got.min()) >= 0.0 and float(got.max()) <= 1.0
    # Each pixel is the bilinear mix of the four GFS points around it.
    lon, lat = gfs.region_lonlat(REGION)
    r, c = REGION.height // 2, REGION.width // 3
    fi, fj = (90 - lat[r]) / 0.25, (lon[c] % 360) / 0.25
    i, j = int(fi), int(fj)
    wi, wj = fi - i, fj - j
    want = (values[i, j] * (1 - wj) + values[i, j + 1] * wj) * (1 - wi) + (
        values[i + 1, j] * (1 - wj) + values[i + 1, j + 1] * wj
    ) * wi
    assert float(got[r, c]) == pytest.approx(float(want), abs=1e-5)
    assert gfs.on_region(None, REGION) is None
    assert gfs.on_region(b"GRIB nonsense", REGION) is None


def test_regrid_is_smooth_and_wraps_round_the_globe() -> None:
    # A field that rises 1 a degree east: bilinear gives each pixel's longitude exactly,
    # from either side of the 0°/360° seam.
    lats = np.arange(90, -90.1, -1.0)
    lons = np.arange(0, 360, 1.0)
    east = np.broadcast_to(lons, (lats.size, lons.size)).astype(np.float32)
    lon, _ = gfs.region_lonlat(REGION)
    got = gfs.regrid(east, lats, lons, REGION)
    assert np.allclose(got[0], lon % 360, atol=1e-3)
    seam = box_region(50, -1.5, 52, 1.5, 4)
    wrap = gfs.regrid(np.cos(np.radians(east)), lats, lons, seam)
    slon, _ = gfs.region_lonlat(seam)
    assert np.allclose(wrap[0], np.cos(np.radians(slon)), atol=2e-4)


# ---- One run ------------------------------------------------------------------------------


def test_times_are_six_hourly_to_384_hours() -> None:
    g = FakeGfs(T0, REGION)
    assert g.end() == T0 + 384 * H
    assert [t - T0 for t in g.times(T0 + 240 * H)] == [h * H for h in range(246, 385, 6)]
    assert g.times(g.end()) == []


def test_precipitation_snow_and_rain_from_the_share() -> None:
    g = FakeGfs(T0, REGION, water=6.0, share=1.0)
    got = g.precip(T0 + 300 * H)
    assert got is not None
    water, share, kinds = got
    assert np.allclose(water, 6.0) and np.allclose(share, 1.0) and (kinds == SNOW_T).all()
    assert (g.asked[0][0], g.asked[1][1]) == (300, gfs.block("CSNOW", 300, "ave"))
    wet = FakeGfs(T0, REGION, water=6.0, share=0.0).precip(T0 + 300 * H)
    assert wet is not None and (wet[2] == RAIN_T).all()
    assert g.precip(T0 + 303 * H) is None  # 3-hourly files have no 6-hour sums here
    assert g.precip(T0 + 390 * H) is None  # past the run
    assert FakeGfs(T0, REGION, stop=300).precip(T0 + 306 * H) is None


def test_snow_depth_from_water_share_and_temperature() -> None:
    g = FakeGfs(T0, REGION, water=6.0)
    # 6 mm a block, all snow, at -1 °C (11:1): 6.6 cm a block, four blocks a day.
    cm = g.snow_cm(T0 + 240 * H, T0 + 264 * H, BANDS)
    assert cm is not None and np.allclose(cm, 26.4)
    half = FakeGfs(T0, REGION, water=6.0, share=0.5).snow_cm(T0 + 240 * H, T0 + 252 * H, BANDS)
    assert half is not None and np.allclose(half, 6.6)
    assert FakeGfs(T0, REGION, stop=300).snow_cm(T0 + 240 * H, T0 + 384 * H, BANDS) is None


def test_snow_level_from_the_freezing_level() -> None:
    g = FakeGfs(T0, REGION, freezing=800.0)
    fz = g.freezing_m(T0 + 300 * H)
    assert fz is not None and np.allclose(fz, 800.0)
    assert any(p == r":HGT:0C isotherm:300 hour fcst:" for _, p in g.asked)
    # The block's mean less the offset, never below sea level.
    lv = g.snow_level_m(T0 + 294 * H, T0 + 300 * H, 305.0)
    assert lv is not None and np.allclose(lv, 495.0)
    low = FakeGfs(T0, REGION, freezing=100.0).snow_level_m(T0 + 294 * H, T0 + 300 * H, 305.0)
    assert low is not None and np.allclose(low, 0.0)
    # One end past the run: the other alone; neither: none.
    end = FakeGfs(T0, REGION, freezing=800.0, stop=300)
    edge = end.snow_level_m(T0 + 300 * H, T0 + 306 * H, 305.0)
    assert edge is not None and np.allclose(edge, 495.0)
    assert end.snow_level_m(T0 + 306 * H, T0 + 312 * H, 305.0) is None


def test_far_bins_carry_the_grid_on_by_elevation() -> None:
    """From the 10-day grid on with GFS: 6 mm a block, all snow, at -1 °C (11:1), the
    freezing level at 500 m, so the snow level at 195 m: nothing at sea level, part
    snow at 250 m (inside the mix band), 6.6 cm a block from 500 m up."""
    g = FakeGfs(T0, REGION, water=6.0, freezing=500.0)
    shape = (*bins.shape_for(REGION), len(bins.ELEVS))
    base = np.ones(shape, np.float16)
    got: dict[int, np.ndarray] = {}
    start = T0 + 240 * H
    ends = [start - 6 * H, start + 12 * H, start + 24 * H]  # one before `start`: skipped
    ok = terrain_totals.far_bins(
        g, start, base, ends, BANDS, 305.0, lambda e, acc: got.setdefault(e, acc.copy())
    )
    assert ok and sorted(got) == ends[1:]
    day = got[start + 24 * H]
    assert np.allclose(day[..., 0], 1.0)  # 0 m: below the mix band
    share_250 = (250 - 195 + bins.MIX_M) / (2 * bins.MIX_M)
    assert np.allclose(day[..., 1], 1 + 4 * 6.6 * share_250, atol=1e-3)
    assert np.allclose(day[..., 2:], 1 + 4 * 6.6, atol=1e-3)
    assert np.allclose(got[start + 12 * H][..., 2:], 1 + 2 * 6.6, atol=1e-3)
    # GFS stops: what it reached is handed on, nothing past it.
    short: dict[int, np.ndarray] = {}
    stops = FakeGfs(T0, REGION, water=6.0, stop=252)
    assert terrain_totals.far_bins(
        stops, start, base, ends, BANDS, 305.0, lambda e, acc: short.setdefault(e, acc)
    )
    assert sorted(short) == [start + 12 * H]
    assert not terrain_totals.far_bins(
        FakeGfs(T0, REGION, stop=240), start, base, ends, BANDS, 305.0, lambda e, a: None
    )


def test_temperature_ground_and_clouds() -> None:
    g = FakeGfs(T0, REGION)
    tc = g.temp_c(T0 + 300 * H)
    assert tc is not None and np.allclose(tc, -1.0)
    assert g.ground_m() is not None and g.ground_m() is not None
    assert sum(1 for _, p in g.asked if ":HGT:surface:" in p) == 1  # once per run
    cloud = g.cloud_pct(T0 + 300 * H)
    assert cloud is not None and np.allclose(cloud, 70.0)


# ---- The precipitation loop ------------------------------------------------------------


def test_the_loop_runs_on_to_16_days(tmp_path: Path, monkeypatch: Any) -> None:
    """GDPS (Canada) stops at 240 h and NBM (US) at 264 h: GFS carries both on, every 6 h,
    to 384 h, with NBM over it in the US while NBM lasts."""
    now = T0 + 4 * H + 600
    g = FakeGfs(T0, REGION)  # 0.6 mm/h; NBM 1 mm/h
    monkeypatch.setattr(hrrr, "slots", lambda net, now: {})
    monkeypatch.setattr(Renderer, "_nbm", lambda self, region: FakeNbm(T0, region))
    monkeypatch.setattr(Renderer, "_gfs", lambda self, region: g)
    net = ModelsNet()
    ix = Renderer(tmp_path, net, now=lambda: now).forecast(REGION)
    six = [f for f in ix["frames"] if f["span_h"] == 6]
    assert [f["t"] - T0 for f in six] == [h * H for h in range(90, 385, 6)]
    by_h = {(f["t"] - T0) // H: f for f in six}
    assert by_h[240]["src"] == {"north": "gdps", "south": "nbm"}
    assert by_h[246]["src"] == {"north": "gfs", "south": "nbm"}
    assert by_h[264]["src"] == {"north": "gfs", "south": "nbm"}
    assert by_h[270]["src"] == {"north": "gfs", "south": "gfs"}
    assert by_h[384]["src"] == {"north": "gfs", "south": "gfs"}
    assert (by_h[264]["south"], by_h[270]["south"]) == ("nbm", "")
    # Canada GFS's 0.6 mm/h; the US NBM's 1 mm/h to 264 h, then GFS's too.
    v, k = rates(tmp_path / by_h[246]["file"])
    assert near(float(v[0, 5]), 0.6) and near(float(v[-1, 5]), 1.0) and (k == SNOW_T).all()
    v, _ = rates(tmp_path / by_h[300]["file"])
    assert near(float(v[0, 5]), 0.6) and near(float(v[-1, 5]), 0.6)
    assert by_h[300]["palette"] == "fine" and by_h[300]["ds"] == by_h[240]["ds"]
    # The second "Less certain" mark, 10 days from this hour, and GFS credited.
    assert ix["less_certain_from"] == now - now % H + LESS_CERTAIN_H * H
    assert any("GFS" in a for a in ix["attribution"])
    # Nothing new: nothing fetched or redrawn.
    asked = len(g.asked)
    again = Renderer(tmp_path, net, now=lambda: now).forecast(REGION)
    assert len(g.asked) == asked
    assert [f["file"] for f in again["frames"]] == [f["file"] for f in ix["frames"]]


def test_without_gfs_the_loop_stops_where_it_did(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(hrrr, "slots", lambda net, now: {})
    monkeypatch.setattr(Renderer, "_nbm", lambda self, region: FakeNbm(T0, region))
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles: None)
    ix = Renderer(tmp_path, ModelsNet(), now=lambda: T0 + 4 * H + 600).forecast(REGION)
    assert max(f["t"] for f in ix["frames"]) == T0 + 240 * H
    assert not any("GFS" in a for a in ix["attribution"])


# ---- Snow totals ------------------------------------------------------------------------


def test_totals_and_steps_run_on_to_16_days(tmp_path: Path, monkeypatch: Any) -> None:
    now = T0 + 4 * H + 600
    t0 = T0 + 4 * H
    g = FakeGfs(T0, REGION, water=6.0)  # 6.6 cm a block at -1 °C
    monkeypatch.setattr(nbm, "latest_run", lambda net, now, cycles: T0)
    monkeypatch.setattr(Renderer, "_nbm", lambda self, region: FakeNbm(T0, region))
    monkeypatch.setattr(Renderer, "_gfs", lambda self, region: g)
    out = tmp_path / "precip"
    net = ModelsNet()
    ix = Renderer(out, net, now=lambda: now, slr_bands=BANDS).snow_totals(REGION)
    wins = {t["window"]: t for t in ix["totals"]}
    assert list(wins) == [12, 24, 48, 72, 120, 168, 240, *totals.FAR_WINDOWS]
    # 14 days ends on the synoptic hour before; "to the end" where GFS's run stops.
    assert wins[336]["end"] == T0 + 336 * H and wins[336]["hours"] == 332
    assert wins[384]["end"] == T0 + 384 * H and wins[384]["hours"] == 380
    assert wins[384]["source"] == "hrdps+rdps+gdps+nbm+gfs" and wins[384]["runs"]["gfs"] == T0
    assert wins[240]["source"] == "hrdps+rdps+gdps+nbm"  # the 10-day total doesn't change
    # Past 10 days: the 10-day total plus GFS's snow from there, both sides of the border.
    work = out / ".work" / "totals"
    ten, fourteen, end = (np.load(work / f"{w}h.npy").astype(np.float32) for w in (240, 336, 384))
    assert np.allclose(fourteen - ten, 16 * 6.6, atol=0.5)
    assert np.allclose(end - ten, 24 * 6.6, atol=0.5)
    # Their snow by elevation: the 10-day grid plus GFS's (freezing level 800 m, so the
    # snow level 495 m: from 750 m up all snow, 6.6 cm a block).
    assert wins[336]["tiles"] and wins[384]["tiles"]
    grid = {
        w: np.load(work / f"bins-{wins[w]['tiles_id']}.npy").astype(np.float32) for w in (240, 384)
    }
    assert np.allclose(grid[384][..., 3:] - grid[240][..., 3:], 24 * 6.6, atol=0.5)
    assert np.allclose(grid[384][..., 0], grid[240][..., 0], atol=0.05)  # sea level: rain
    # Steps every 24 h on to 16 days, with their snow by elevation too.
    steps = ix["steps"]["steps"]
    far = [s for s in steps if s["end"] > T0 + 240 * H]
    assert [s["hours"] for s in far] == [h - 4 for h in totaldata.FAR_STEPS]
    step = totaldata.decode((out / far[-1]["data"]).read_bytes())
    assert step is not None and step.bands.shape[0] > 0
    assert any("GFS" in a for a in ix["attribution"])
    # Nothing new: nothing recomputed.
    asked, cov = len(g.asked), len(net.coverages)
    again = Renderer(out, net, now=lambda: now, slr_bands=BANDS).snow_totals(REGION)
    assert (len(g.asked), len(net.coverages)) == (asked, cov)
    assert [t["file"] for t in again["totals"]] == [t["file"] for t in ix["totals"]]
    assert t0 == ix["steps"]["start"]


def test_totals_without_gfs_stop_at_10_days(tmp_path: Path, monkeypatch: Any) -> None:
    monkeypatch.setattr(nbm, "latest_run", lambda net, now, cycles: T0)
    monkeypatch.setattr(Renderer, "_nbm", lambda self, region: FakeNbm(T0, region))
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles: None)
    r = Renderer(tmp_path / "precip", ModelsNet(), now=lambda: T0 + 4 * H + 600, slr_bands=BANDS)
    ix = r.snow_totals(REGION)
    assert [t["window"] for t in ix["totals"]][-1] == 240
    assert max(s["end"] for s in ix["steps"]["steps"]) <= T0 + 240 * H


# ---- The temperature round the world (layers.wide_temperature) ----------------------------


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """A small world: GFS's newest run at T0 (`run`), its fields from FakeGfs, none at the
    hours in `missing`; the real ground at 1,000 m."""
    at: dict[str, Any] = {"run": T0, "missing": set(), "drawn": []}

    class World(FakeGfs):
        def temp_c(self, t: int) -> np.ndarray | None:
            if self.lead(t) in at["missing"]:
                return None
            at["drawn"].append(self.lead(t))
            return super().temp_c(t)

    monkeypatch.setattr(layers, "WIDE_TEMP_WIDTH", 72)
    monkeypatch.setattr(layers, "Gfs", lambda net, run, box: World(run, box))
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles, res="0p25": at["run"])
    monkeypatch.setattr(
        layers,
        "region_elevation",
        lambda net, box, d: np.full((box.height, box.width), 1000, np.float32),
    )
    return at


def wide_frames(folder: Path, old: Any = (), now: int = T0 + 5 * H) -> Any:
    return layers.wide_temperature(Renderer(folder, Net.__new__(Net), now=lambda: now), list(old))


def test_the_temperature_goes_round_the_world(tmp_path: Path, world: dict[str, Any]) -> None:
    got = wide_frames(tmp_path)
    leads = [(f.t - T0) // H for f in got]
    assert leads == [*range(6, 85, 3), *range(90, 385, 6)]
    f = got[0]
    assert f.src == {"north": "gfs", "south": "gfs"} and f.runs == {"gfs": T0}
    assert f.file == f.data and f.size[0] == 72
    (south, west), (north, east) = f.bounds
    assert (west, east) == pytest.approx((-180, 180)) and south < -79 and north > 84
    # -1 °C on GFS's 500 m is 2.25 °C at sea level and -4.25 °C on the real 1,000 m.
    step = totaldata.decode((tmp_path / f.data).read_bytes())
    assert step is not None and step.bands.shape[0] == 1
    assert step.area.shape == (f.size[1], 72) and step.bands.shape[2] == 36
    assert totaldata.code_temp(step.area[5, 5]) == pytest.approx(-4.25, abs=0.26)
    assert totaldata.code_temp(step.bands[0, 5, 5]) == pytest.approx(2.25, abs=0.26)

    # The same run again: nothing drawn.
    n = len(world["drawn"])
    assert wide_frames(tmp_path, got) == got and len(world["drawn"]) == n


def test_an_hour_the_new_run_lacks_keeps_the_last_ones(
    tmp_path: Path, world: dict[str, Any]
) -> None:
    old = wide_frames(tmp_path)
    world |= {"run": T0 + 6 * H, "missing": {6}}
    new = wide_frames(tmp_path, old, T0 + 7 * H)
    by_t = {f.t: f for f in new}
    assert by_t[T0 + 12 * H].runs == {"gfs": T0}
    assert by_t[T0 + 15 * H].runs == {"gfs": T0 + 6 * H}
    # No run answering, or no ground: the caller keeps what it has.
    world["run"] = None
    assert wide_frames(tmp_path, old) is None


def test_without_the_ground_the_world_waits(
    tmp_path: Path, world: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(layers, "region_elevation", lambda net, box, d: None)
    assert wide_frames(tmp_path) is None


def test_a_tap_beyond_the_box_reads_the_worlds_temperature(
    tmp_path: Path, world: dict[str, Any]
) -> None:
    r = Renderer(tmp_path, Net.__new__(Net), now=lambda: T0 + 5 * H)
    wide = layers.wide_temperature(r, [])
    ix = r._commit(REGION, set(), None, None, {"widetemp": wide})

    def at(lat: float, lon: float) -> point.PointOut:
        return point.probe(ix, tmp_path, tmp_path, lat, lon, T0, BackcountryConfig())

    paris = at(48.9, 2.3)
    assert not paris.inside and [x.t for x in paris.temp] == [f.t for f in wide]
    assert (paris.temp[0].c, paris.temp[0].sea_c) == pytest.approx((-4.25, 2.25), abs=0.06)
    # In the box, the box's own frames answer (none here).
    assert at(49, -118).inside and at(49, -118).temp == []
