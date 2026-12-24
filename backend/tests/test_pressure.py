"""Air pressure: at every band in the forecast (Open-Meteo's blend), GEFS's ensemble
average past it to ~35 days and CFS's to ~60 (outlook.py, from real messages), and the
map's layer of the sea-level pressure over its own box (the world), with its isobars and
highs and lows (isobars.py) and tap-for-numbers."""

from __future__ import annotations

import dataclasses
import itertools
import json
from datetime import date
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import numpy as np
import pytest
from PIL import Image

from snowwatch import outlook
from snowwatch.analysis.build import build_snapshot
from snowwatch.analysis.pressure import Outlook, band_ratio, pressure_days, standard_ratio
from snowwatch.analysis.series import PointData
from snowwatch.maps import grib, isobars, land, layers, palette, point
from snowwatch.maps.geomet import Net
from snowwatch.maps.region import box_region
from snowwatch.maps.render import Renderer
from snowwatch.maps.sources import gfs
from snowwatch.sources import openmeteo as om
from tests.helpers import captured_at, config, fixture_inputs, seed

FIXTURES = Path(__file__).parent / "fixtures" / "grib"
MEAN = FIXTURES / "gefs_20261204t00z_f840_prmsl_mean.grib2"  # the members' average, 840 h
IDX = FIXTURES / "gefs_20261204t00z_f840_excerpt.idx"
CFS = FIXTURES / "cfs_20261204t00z_f1488_prmsl.grib2"  # one CFS run's, 62 days
RUN = 1_796_342_400  # 2026-12-04 00 UTC
H = 3600
DAY = 86400
TZ = ZoneInfo("America/Los_Angeles")
BOX = (44.0, -126.0, 52.0, -116.0)  # south, west, north, east
REGION = box_region(44, -125, 54, -110, 30)


# ---- The forecast: every band's pressure ---------------------------------------------------


def test_the_blend_asks_for_the_pressure_at_each_band_and_at_sea_level() -> None:
    for hourly in (om.BLEND_HOURLY, om.BLEND_HOURLY_RICH):
        assert {"surface_pressure", "pressure_msl"} <= set(hourly)


def point_data(start: int, hours: int, msl: float, ratio: float) -> PointData:
    times = range(start, start + hours * H, H)
    sea = {t: msl + (t - start) / DAY for t in times}  # rising 1 hPa a day
    return PointData(
        tz="America/Los_Angeles",
        utc_offset_s=-8 * H,
        hourly={
            "pressure_msl": dict(sea),
            "surface_pressure": {t: v * ratio for t, v in sea.items()},
        },
    )


# Midnight 1 Dec 2026 in Los Angeles, then 16 days and 6 hours of hours.
START = 1_796_112_000


def blends(hours: int = 16 * 24 + 6) -> list[PointData]:
    return [point_data(START, hours, 1010.0, k) for k in (0.9, 0.85, 0.8)]


def test_each_day_has_its_mean_at_every_band_and_at_sea_level() -> None:
    out = pressure_days(blends(), [900, 1400, 1900], TZ, date(2026, 12, 1))
    assert out is not None and out.ensemble_run is None
    # 16 whole days; the 6 hours of the 17th aren't enough to stand for it.
    assert [d.date for d in out.days][:2] == ["2026-12-01", "2026-12-02"]
    assert len(out.days) == 16 and {d.source for d in out.days} == {"forecast"}
    first = out.days[0]
    assert first.msl == pytest.approx(1010.5, abs=0.05)  # the day's mean
    assert first.bands == pytest.approx([1010.5 * k for k in (0.9, 0.85, 0.8)], abs=0.06)
    # A forecast without pressure (an older answer) has none.
    bare = [PointData(tz="UTC", utc_offset_s=0) for _ in range(3)]
    assert pressure_days(bare, [900, 1400, 1900], TZ, date(2026, 12, 1)) is None


def test_today_counts_however_little_is_left_of_it() -> None:
    late = [point_data(START + 20 * H, 48, 1000.0, 0.9) for _ in range(3)]
    out = pressure_days(late, [900, 1400, 1900], TZ, date(2026, 12, 1))
    assert out is not None and out.days[0].date == "2026-12-01"


def test_the_ensemble_carries_on_past_the_forecast_at_each_bands_ratio() -> None:
    last = START + 16 * DAY
    times = [last + k * 12 * H for k in range(1, 9)]
    ens = Outlook(run=RUN, times=times, mean=[1020.0] * 8, sd=[5.0] * 7 + [None])
    out = pressure_days(blends(), [900, 1400, 1900], TZ, date(2026, 12, 1), ens)
    assert out is not None and out.ensemble_run == "2026-12-04T00:00+00:00"
    after = [d for d in out.days if d.source == "ensemble"]
    assert after and after[0].date > out.days[15].date
    d = after[0]
    assert d.msl == 1020.0 and (d.msl_lo, d.msl_hi) == (1015.0, 1025.0)
    # Each band at its own ratio to sea level over the forecast's last days.
    assert d.bands == pytest.approx([918.0, 867.0, 816.0], abs=0.1)
    assert d.bands_lo == pytest.approx([913.5, 862.75, 812.0], abs=0.1)
    # Times within the forecast's days are left to the forecast.
    early = Outlook(run=RUN, times=[START + DAY], mean=[990.0], sd=[3.0])
    out = pressure_days(blends(), [900, 1400, 1900], TZ, date(2026, 12, 1), early)
    assert out is not None and out.ensemble_run is None
    assert all(d.source == "forecast" for d in out.days)


def test_the_days_from_cfs_are_long_range() -> None:
    last = START + 16 * DAY
    times = [last + k * DAY for k in range(1, 7)]
    ens = Outlook(run=RUN, times=times, mean=[1015.0] * 6, sd=[4.0] * 6, long_from=times[3])
    out = pressure_days(blends(), [900, 1400, 1900], TZ, date(2026, 12, 1), ens)
    assert out is not None
    tail = [d.source for d in out.days if d.source != "forecast"]
    assert tail == ["ensemble"] * 3 + ["long"] * 3
    assert out.days[-1].msl_lo == 1011.0


def test_a_band_without_its_own_pressure_takes_the_standard_atmospheres_ratio() -> None:
    assert standard_ratio(0) == 1.0
    assert standard_ratio(1500) == pytest.approx(0.8345, abs=1e-4)
    assert band_ratio({}, {1: 1000.0}, [1], 1500) == standard_ratio(1500)
    assert band_ratio({1: 900.0, 2: 880.0}, {1: 1000.0, 2: 1000.0}, [1, 2], 0) == 0.89


def with_pressure(pd: PointData, elev_m: float) -> PointData:
    """A captured blend with pressure as Open-Meteo works it out (the captures predate it)."""
    temps = pd.get("temperature_2m")
    sea = {t: 1012.0 + 6 * np.sin(t / (2 * DAY)) for t in temps}
    sp = {
        t: m * (1 - 0.0065 * elev_m / ((temps[t] or 0) + 0.0065 * elev_m + 273.15)) ** 5.257
        for t, m in sea.items()
    }
    return dataclasses.replace(
        pd, hourly={**pd.hourly, "pressure_msl": sea, "surface_pressure": sp}
    )


def test_the_snapshot_has_pressure_hourly_at_each_band_and_day_by_day() -> None:
    loc = seed()["crystal"]
    base = fixture_inputs("crystal")
    blend = [with_pressure(pd, b.elev_m) for pd, b in zip(base.blend, loc.bands, strict=True)]
    inputs = dataclasses.replace(base, blend=blend)
    snap, _ = build_snapshot(loc, inputs, config(), captured_at())
    for b in snap.bands:
        assert len(b.hourly.pressure_hpa) == len(b.hourly.t)
        assert len(b.hourly.msl_hpa) == len(b.hourly.t)
    now = [b.hourly.pressure_hpa[0] or 0.0 for b in snap.bands]
    assert now[0] > now[1] > now[2] > 0  # less air above higher up
    # Every day the captured forecast reaches (10 days, from before it ran to 16).
    assert snap.pressure is not None and len(snap.pressure.days) >= 10
    assert snap.pressure.ensemble_run is None
    # With GEFS's outlook, the days run on past the forecast.
    last = max(blend[1].get("pressure_msl"))
    ens = Outlook(
        run=RUN, times=[last + k * 12 * H for k in range(1, 30)], mean=[1015.0] * 29, sd=[4.0] * 29
    )
    snap, _ = build_snapshot(
        loc, dataclasses.replace(inputs, pressure_outlook=ens), config(), captured_at()
    )
    assert snap.pressure is not None and snap.pressure.days[-1].source == "ensemble"
    # A captured forecast without pressure leaves the columns empty and no days.
    snap, _ = build_snapshot(loc, base, config(), captured_at())
    assert snap.bands[0].hourly.pressure_hpa == [] and snap.pressure is None


# ---- GEFS past the forecast (outlook.py) ---------------------------------------------------


def test_the_index_tells_the_average_from_the_spread() -> None:
    entries = grib.parse_idx(
        IDX.read_text()
        + "86:12300000:d=2026120400:PRMSL:mean sea level:840 hour fcst:ens std dev\n"
        + "87:12400000:d=2026120400:PRMSL:mean sea level:840 hour fcst:\n"
    )
    pattern = outlook.PRMSL.format(h=840)
    mean = grib.find(entries, pattern, extra=outlook.MEAN)
    spread = grib.find(entries, pattern, extra=outlook.SPREAD)
    plain = grib.find(entries, pattern)
    assert mean is not None and mean.start == 12109389 and mean.end == 12299999
    assert spread is not None and spread.n == 86
    assert plain is not None and plain.n == 87


def test_file_names() -> None:
    assert outlook.file_url(RUN, "geavg", 840) == (
        "https://noaa-gefs-pds.s3.amazonaws.com/gefs.20261204/00/atmos/pgrb2ap5/"
        "geavg.t00z.pgrb2a.0p50.f840"
    )
    assert outlook.path_for(Path("x"), RUN) == Path("x/msl-20261204.npz")
    assert outlook.cfs_url(RUN + 6 * H, RUN + 62 * DAY) == (
        "https://noaa-cfs-pds.s3.amazonaws.com/cfs.20261204/06/6hrly_grib_01/"
        "pgbf2027020400.01.2026120406.grb2"
    )


def test_a_real_message_decodes_to_hpa_and_crops_to_the_box() -> None:
    got = outlook._decode(MEAN.read_bytes())
    assert got is not None
    values, lats, lons = got
    assert values.shape == (361, 720)
    assert np.nanmin(values) > 950 and np.nanmax(values) < 1070  # hPa, not Pa
    part, la, lo = outlook.crop(values, lats, lons, BOX)
    assert la[0] == 53.0 and la[-1] == 43.0  # a point past the box each way, north first
    assert lo[0] == -127.0 and lo[-1] == -115.0  # west to east, from -180
    assert part.shape == (la.size, lo.size)
    assert np.all(np.diff(lo) > 0)
    assert outlook._decode(b"GRIB nonsense") is None
    # On whole degrees, as CFS's own grid is.
    whole, wla, wlo = outlook.whole_degrees(values, lats, lons)
    assert whole.shape == (181, 360) and wla[1] - wla[0] == -1 and wlo[1] - wlo[0] == 1
    cfs = outlook._decode(CFS.read_bytes())
    assert cfs is not None and cfs[0].shape == whole.shape
    assert np.array_equal(cfs[1], wla) and np.array_equal(cfs[2], wlo)


def datetime_stamp(t: int) -> str:
    from datetime import UTC, datetime

    return f"{datetime.fromtimestamp(t, UTC):%Y%m%d%H}"


def _when(stamp: str) -> int:
    from datetime import UTC, datetime

    return int(datetime.strptime(stamp, "%Y%m%d%H").replace(tzinfo=UTC).timestamp())


class GefsNet(Net):
    """GEFS's files: every step's average is the real 840 h message; the spread files are
    missing unless `spread`; nothing at all for the steps in `missing`. CFS's: the real
    62-day message for every run in `cfs` (run start times) at any lead, and none for
    others."""

    def __init__(
        self,
        spread: bool = False,
        missing: tuple[int, ...] = (),
        cfs: tuple[int, ...] = (),
    ) -> None:
        self.spread = spread
        self.missing = missing
        self.cfs = cfs
        self.asked: list[str] = []
        self.raw = MEAN.read_bytes()
        self.cfs_raw = CFS.read_bytes()

    def _cfs(self, url: str) -> tuple[int, int] | None:
        """A CFS file's run and lead (hours), or None if it isn't one we have."""
        name = url.rsplit("/", 1)[-1].replace(".idx", "")
        valid, _, init = name.removeprefix("pgbf").split(".")[:3]
        run = _when(init)
        return (run, (_when(valid) - run) // H) if run in self.cfs else None

    def get(self, url: str, params: dict[str, str] | None = None, tries: int = 3) -> Any:
        self.asked.append(url)
        if "noaa-cfs-pds" in url:
            got = self._cfs(url)
            if got is None:
                return None
            line = f"1:0:d=x:PRMSL:mean sea level:{got[1]} hour fcst:\n"
            return type("R", (), {"text": line + f"2:{len(self.cfs_raw)}:d=x:X:y:z:\n"})()
        fhour = int(url.split(".f")[-1].split(".")[0])
        if fhour in self.missing or ("gespr" in url and not self.spread):
            return None
        tag = outlook.SPREAD if "gespr" in url else outlook.MEAN
        line = f"1:0:d=2026120400:PRMSL:mean sea level:{fhour} hour fcst:{tag}\n"
        return type("R", (), {"text": line + f"2:{len(self.raw)}:d=2026120400:X:y:z:\n"})()

    def range(self, url: str, start: int, end: int | None, tries: int = 3) -> bytes | None:
        if "noaa-cfs-pds" in url:
            got = self._cfs(url)
            return None if got is None else self.cfs_raw
        return self.raw


def test_the_newest_00z_run_out_for_a_few_hours() -> None:
    net = GefsNet()
    assert outlook.latest_run(net, RUN + 4 * H) == RUN
    # Two hours after 00z: not out yet, so the day before's.
    assert outlook.latest_run(net, RUN + 2 * H) == RUN - DAY
    assert outlook.latest_run(GefsNet(missing=(840,)), RUN + 4 * H) is None


def test_refresh_keeps_the_box_and_reads_it_at_a_point(tmp_path: Path) -> None:
    folder = tmp_path / "outlook"
    assert outlook.refresh(folder, BOX, GefsNet(spread=True), RUN + 4 * H) == RUN
    # Already there: nothing to do.
    assert outlook.refresh(folder, BOX, GefsNet(spread=True), RUN + 4 * H) is None
    grid = outlook.load(folder)
    assert grid is not None and grid.run == RUN
    steps = list(range(360, 841, 12))
    assert [int(t) for t in grid.times] == [RUN + h * H for h in steps]
    assert grid.long_from == 0 and grid.model(0) == "gefs"
    at = outlook.point(folder, 47.0, -121.5)
    assert at is not None and len(at.mean) == len(steps) and at.long_from is None
    assert at.mean[0] is not None and 960 < at.mean[0] < 1060
    # The decoded message on whole degrees, halfway between two points (0.1 hPa kept).
    values, _, _ = outlook._decode(MEAN.read_bytes())  # type: ignore[misc]
    i, j = int((90 - 47.0) / 0.5), int((360 - 122) / 0.5)
    want = (float(values[i, j]) + float(values[i, j + 2])) / 2
    assert at.mean[0] == pytest.approx(want, abs=0.06)
    assert outlook.point(folder, 30.0, -121.5) is None  # outside the box


def test_refresh_needs_every_average_but_not_the_spread(tmp_path: Path) -> None:
    folder = tmp_path / "outlook"
    assert outlook.refresh(folder, BOX, GefsNet(missing=(600,)), RUN + 4 * H) is None
    assert outlook.newest(folder) is None
    assert outlook.refresh(folder, BOX, GefsNet(), RUN + 4 * H) == RUN
    at = outlook.point(folder, 47.0, -121.5)
    assert at is not None and at.sd == [None] * len(at.sd)
    # Two runs are kept.
    for back in (1, 2):
        old = outlook.path_for(folder, RUN - back * DAY)
        old.write_bytes(outlook.path_for(folder, RUN).read_bytes())
    later = RUN + DAY
    net = GefsNet()
    assert outlook.refresh(folder, BOX, net, later + 4 * H) == later
    kept = sorted(p.name for p in folder.glob("msl-*.npz"))
    assert kept == ["msl-20261204.npz", "msl-20261205.npz"]


def test_the_outlook_on_the_maps_grid(tmp_path: Path) -> None:
    folder = tmp_path / "outlook"
    outlook.refresh(folder, BOX, GefsNet(spread=True), RUN + 4 * H)
    grid = outlook.load(folder)
    assert grid is not None
    mean, sd = grid.on_region(0, REGION)
    assert mean.shape == (REGION.height, REGION.width)
    # The box ends at 116° W (and 52° N); the region runs on to 110° W, which stays clear.
    row = mean[REGION.height // 2]
    assert np.isfinite(row[0]) and np.isnan(row[-1])
    assert np.nanmin(mean) > 960 and np.nanmax(sd) > 900  # the spread is the same message here


def test_cfs_carries_the_outlook_on_to_sixty_days(tmp_path: Path) -> None:
    folder = tmp_path / "outlook"
    now = RUN + 4 * H
    # The newest four runs out by now: the day before's 18z back to its 00z.
    runs = tuple(RUN - DAY + c * H for c in (18, 12, 6, 0))
    net = GefsNet(spread=True, cfs=(*runs, RUN - 2 * DAY))
    assert outlook.cfs_runs(net, now, RUN + 60 * DAY) == list(runs)
    assert outlook.refresh(folder, BOX, net, now) == RUN
    grid = outlook.load(folder)
    assert grid is not None
    gefs = list(range(360, 841, 12))
    cfs = list(range(864, 1441, 24))
    assert [int(t) for t in grid.times] == [RUN + h * H for h in gefs + cfs]
    assert grid.long_from == RUN + 864 * H
    assert grid.model(len(gefs) - 1) == "gefs" and grid.model(len(gefs)) == "cfs"
    # Each CFS step averages the four runs (their messages are the same here: no spread).
    values, _lats, _lons = outlook.whole_degrees(*outlook._decode(CFS.read_bytes()))  # type: ignore[misc]
    i, j = (90 - 47), (360 - 121)
    at = outlook.point(folder, 47.0, -121.0)
    assert at is not None and at.long_from == RUN + 864 * H
    assert at.mean[-1] == pytest.approx(float(values[i, j]), abs=0.06)
    assert at.sd[-1] == 0.0
    # Every run's file at every step was looked up; none of the older run's.
    asked = set(net.asked)
    assert all(outlook.cfs_url(r, RUN + h * H) + ".idx" in asked for r in runs for h in cfs)
    assert not any(f".{datetime_stamp(RUN - 2 * DAY)}." in u for u in asked)


def test_a_cfs_run_missing_a_step_leaves_it_to_the_others(tmp_path: Path) -> None:
    runs = tuple(RUN - DAY + c * H for c in (18, 12, 6, 0))

    class Patchy(GefsNet):
        """The 18z run hasn't the first CFS step; the 12z, 6z and 0z have every step."""

        def _cfs(self, url: str) -> tuple[int, int] | None:
            got = super()._cfs(url)
            first = f"pgbf{datetime_stamp(RUN + 864 * H)}.01.{datetime_stamp(runs[0])}"
            return None if got is None or first in url else got

    folder = tmp_path / "outlook"
    assert outlook.refresh(folder, BOX, Patchy(cfs=runs), RUN + 4 * H) == RUN
    grid = outlook.load(folder)
    assert grid is not None and grid.long_from == RUN + 864 * H
    # Two runs aren't enough at any step: tried again later.
    folder2 = tmp_path / "outlook2"
    assert outlook.refresh(folder2, BOX, Patchy(cfs=runs[:2]), RUN + 4 * H) is None


def test_without_enough_cfs_runs_the_outlook_ends_with_gefs(tmp_path: Path) -> None:
    folder = tmp_path / "outlook"
    net = GefsNet(cfs=(RUN - DAY,))  # one run only
    assert outlook.refresh(folder, BOX, net, RUN + 4 * H) == RUN
    grid = outlook.load(folder)
    assert grid is not None and grid.long_from == 0
    assert int(grid.times[-1]) == RUN + 840 * H


def test_a_world_grid_wraps_round_180(tmp_path: Path) -> None:
    folder = tmp_path / "outlook"
    assert outlook.refresh(folder, outlook.WORLD, GefsNet(), RUN + 4 * H) == RUN
    grid = outlook.load(folder)
    assert grid is not None
    assert grid.lons[0] == -180 and grid.lons[-1] == 180 and grid.lats.size == 181
    assert np.array_equal(grid.mean[:, :, 0], grid.mean[:, :, -1])
    # Between 179.5° E and 179.5° W: points either side, the same both ways round.
    east, west = outlook.point(folder, 50.0, 179.5), outlook.point(folder, 50.0, -180.5)
    assert east is not None and west is not None and east.mean == west.mean
    region = box_region(-80, -180, 80, 180, 72)
    mean, _ = grid.on_region(0, region)
    assert np.isfinite(mean).all()


# ---- The map's layer ---------------------------------------------------------------------


def test_the_colours_blend_from_blue_lows_to_red_highs() -> None:
    hpa = np.array([[950.0, 1013.0, 1015.5, 1060.0, np.nan]])
    rgba = palette.paint_pressure(hpa)
    first, mid, last = (palette.hex_rgb(c) for _, c in palette.PRESSURE_COLOURS[::5])
    assert tuple(rgba[0, 0, :3]) == first  # held at the ends
    assert tuple(rgba[0, 1, :3]) == mid
    assert tuple(rgba[0, 3, :3]) == last
    # Halfway from 1013 to the next stop (1018): halfway between their colours.
    nxt = palette.hex_rgb(palette.PRESSURE_COLOURS[6][1])
    got = rgba[0, 2, :3].tolist()
    assert all(abs(v - (a + b) / 2) <= 1 for v, a, b in zip(got, mid, nxt, strict=True))
    assert rgba[0, :4, 3].tolist() == [255] * 4 and rgba[0, 4, 3] == 0


def bowl(n: int = 41, depth: float = 20.0) -> np.ndarray:
    """A low in the middle of an n × n grid: 1000 hPa there, rising with the square of
    the distance to 1000 + depth at the edge's middle."""
    y, x = np.mgrid[0:n, 0:n] - (n - 1) / 2
    out: np.ndarray = 1000.0 + depth * (x**2 + y**2) / ((n - 1) / 2) ** 2
    return out


def test_an_isobar_round_a_low_is_one_closed_line_at_the_right_distance() -> None:
    z = bowl()
    lines = isobars.join(isobars.segments(z, 1005.0))
    assert len(lines) == 1
    line = lines[0]
    assert line[0] == line[-1]  # round to where it started
    pts = np.array([isobars._position(z, 1005.0, e) for e in line])
    r = np.hypot(pts[:, 0] - 20, pts[:, 1] - 20)
    assert np.allclose(r, 10.0, atol=0.15)  # 1005 = 1000 + 20 (r / 20)²: r = 10


def test_a_line_across_the_grid_is_open_and_missing_cells_break_it() -> None:
    _, x = np.mgrid[0:6, 0:8]
    z = 1000.0 + x  # rising to the east
    lines = isobars.join(isobars.segments(z, 1003.5))
    assert len(lines) == 1 and len(lines[0]) == 6 and lines[0][0] != lines[0][-1]
    z[3, 3] = np.nan
    assert len(isobars.join(isobars.segments(z, 1003.5))) == 2


def test_a_saddle_joins_the_two_highs_when_its_middle_is_high() -> None:
    z = np.array([[1010.0, 1000.0], [1000.0, 1010.0]])
    up = isobars.segments(z, 1004.0)  # middle 1005: above
    down = isobars.segments(z, 1006.0)  # below
    assert len(up) == len(down) == 2
    # Above: the pieces cut off the two low corners (top right, bottom left), so the
    # top edge pairs with the right one.
    top, right = (
        isobars._edge_ids(np.array(0), np.array(0), 2, "T"),
        isobars._edge_ids(np.array(0), np.array(0), 2, "R"),
    )
    assert any({int(a), int(b)} == {int(top), int(right)} for a, b in up)
    assert not any({int(a), int(b)} == {int(top), int(right)} for a, b in down)


def test_thinning_keeps_the_bends_and_the_ends() -> None:
    pts = np.array([[0, 0], [1, 0.01], [2, 0], [3, 0], [3, 1], [3, 2]], dtype=float)
    assert isobars.thin(pts).tolist() == [[0, 0], [3, 0], [3, 2]]


def test_the_highs_and_lows_and_not_the_edge_of_a_slope() -> None:
    y, x = np.mgrid[0:80, 0:120].astype(float)
    z = 1012.0 + 0.05 * x  # rising to the east, highest at the east edge
    z -= 20 * np.exp(-((x - 30) ** 2 + (y - 40) ** 2) / 150)  # a low
    z += 15 * np.exp(-((x - 85) ** 2 + (y - 35) ** 2) / 200)  # a high
    got = isobars.centres(z)
    assert [(k, i, j) for k, _, i, j in got] == [("L", 40, 30), ("H", 35, 85)]
    assert got[0][1] == pytest.approx(z[40, 30])
    assert isobars.centres(np.full((50, 50), 1013.0)) == []  # flat: none
    assert isobars.centres(np.full((50, 50), np.nan)) == []


def test_round_the_world_a_low_on_the_seam_is_found() -> None:
    y, x = np.mgrid[0:60, 0:200].astype(float)
    # A low centred on the last column, reaching round to the first.
    dx = np.minimum(abs(x - 199), 200 - abs(x - 199))
    z = 1012.0 - 20 * np.exp(-(dx**2 + (y - 30) ** 2) / 150)
    assert isobars.centres(z, 20) == []  # at the edge: not on a box
    got = isobars.centres(z, 20, wrap=True)
    assert [(k, i, j) for k, _, i, j in got] == [("L", 30, 199)]


def test_on_the_world_the_lines_meet_at_180() -> None:
    region = box_region(-80, -180, 80, 180, 360)
    lon, lat = gfs.region_lonlat(region)
    dlon = 180 - abs(lon)  # degrees from 180°
    hpa = 1000.0 + 0.2 * (dlon[None, :] ** 2 + (lat[:, None] - 45) ** 2)
    iso = isobars.draw(hpa, region)
    # A low on 180°: its 1004 hPa isobar a ring round it in two pieces, the east one
    # running on past 180° to where the west one starts, so no gap is drawn.
    at = [pts for p, pts in iso.lines if p == 1004]
    assert len(at) == 2
    past = np.concatenate([pts[pts[:, 0] > 180] for pts in at])
    west = np.concatenate([pts[pts[:, 0] < -175] for pts in at])
    assert past.size
    for x, y in past:
        assert np.hypot(west[:, 0] - (x - 360), west[:, 1] - y).min() < 0.01
    assert [(k, round(x)) for k, _, x, _ in iso.centres] in ([("L", 180)], [("L", -180)])


def test_the_lines_file_in_degrees() -> None:
    region = box_region(30, -150, 60, -100, 120)
    lons, lats = region.lonlats()
    lon, lat = np.meshgrid(lons, lats)
    # A low over 47° N 125° W, 990 hPa at its middle.
    hpa = 1016.0 - 26 * np.exp(-(((lon + 125) / 6) ** 2 + ((lat - 47) / 5) ** 2))
    doc = json.loads(isobars.encode(isobars.draw(hpa, region)))
    assert doc["every"] == 4.0
    levels = [line[0] for line in doc["lines"]]
    assert levels and all(v % 4 == 0 for v in levels) and 992 in levels and 1012 in levels
    for line in doc["lines"]:
        pts = np.cumsum(np.array(line[1:]).reshape(-1, 2), axis=0) / 100
        assert ((pts[:, 0] >= -150) & (pts[:, 0] <= -100)).all()
        assert ((pts[:, 1] >= 30) & (pts[:, 1] <= 60)).all()
    # 992 runs round the low: a closed line about its middle.
    ring = next(line for line in doc["lines"] if line[0] == 992)
    pts = np.cumsum(np.array(ring[1:]).reshape(-1, 2), axis=0) / 100
    assert pts[0].tolist() == pts[-1].tolist()
    assert abs(pts[:, 0].mean() + 125) < 0.5 and abs(pts[:, 1].mean() - 47) < 0.5
    ((kind, value, clon, clat),) = doc["centres"]
    assert (kind, value) == ("L", 990)
    assert abs(clon / 100 + 125) < 1 and abs(clat / 100 - 47) < 1


def test_gfs_sea_level_pressure_is_smoothed_round_the_globe() -> None:
    flat = np.full((5, 8), 1013.0)
    assert np.allclose(gfs.smooth(flat, 3), 1013.0)
    spike = flat.copy()
    spike[2, 0] = 1021.0
    out = gfs.smooth(spike, 1)
    assert out[2, 0] == pytest.approx(1015.0)  # 1/4 of the spike stays (1/2 × 1/2)
    assert out[2, -1] == pytest.approx(1014.0)  # spreads west, across the date line
    assert out.sum() == pytest.approx(spike.sum())


T0 = RUN + 6 * H
NOW = T0 + 2 * H


def fake_gfs(monkeypatch: pytest.MonkeyPatch, asked: list[int]) -> None:
    def msl(net: Net, run: int, fhour: int, region: Any, cache_dir: Any = None) -> np.ndarray:
        asked.append(fhour)
        _, xs = np.mgrid[0 : region.height, 0 : region.width]
        out: np.ndarray = (1000.0 + xs * 60.0 / region.width).astype(np.float32)  # to 1060
        return out

    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": T0)
    monkeypatch.setattr(gfs, "msl_hpa", msl)


def test_the_layer_runs_gfs_then_gefs_to_five_weeks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "outlook"
    outlook.refresh(folder, BOX, GefsNet(spread=True), RUN + 4 * H)
    asked: list[int] = []
    fake_gfs(monkeypatch, asked)
    out = tmp_path / "precip"
    out.mkdir()
    r = Renderer(out, Net.__new__(Net), now=lambda: NOW, outlook_dir=folder)
    frames = layers.pressure(r, REGION, [])
    assert frames is not None
    leads = [(f.t - T0) // H for f in frames if f.src["north"] == "gfs"]
    # Every 3 h to 84 h, every 6 h to 384 h, after now.
    assert leads == [*range(3, 85, 3), *range(90, 385, 6)]
    far = [f for f in frames if f.src["north"] == "gefs"]
    assert far and far[0].t > T0 + 384 * H and far[-1].t == RUN + 840 * H
    assert not [f for f in frames if f.src["north"] == "cfs"]  # no CFS runs here
    assert far[0].runs == {"gefs": RUN} and frames[0].runs == {"gfs": T0}
    # Each a picture and its lines, on the region (no box of its own given).
    assert all((out / f.file).exists() and (out / f.lines).exists() for f in frames)
    assert frames[0].file.endswith(".webp") and frames[0].lines.endswith(".json")
    assert frames[0].bounds == REGION.bounds and frames[0].size == [REGION.width, REGION.height]
    # The probes hold the pressure less 1,000 hPa (and GEFS's spread).
    near = np.load(out / "probe" / f"{frames[0].file}.npy")
    # (the probe's first cell is the region's third column: 2 × 60 / width hPa over 1000)
    assert near.shape[0] == 1
    assert float(near[0, 0, 0]) == pytest.approx(2 * 60 / REGION.width, abs=0.05)
    assert np.load(out / "probe" / f"{far[0].file}.npy").shape[0] == 2
    # Drawn again later: the pictures it has are kept, nothing fetched twice.
    n = len(asked)
    again = layers.pressure(r, REGION, frames)
    assert again is not None and [f.file for f in again] == [f.file for f in frames]
    assert len(asked) == n


def test_the_layer_runs_on_to_sixty_days_with_cfs(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "outlook"
    runs = tuple(RUN - DAY + c * H for c in (18, 12, 6, 0))
    outlook.refresh(folder, BOX, GefsNet(spread=True, cfs=runs), RUN + 4 * H)
    fake_gfs(monkeypatch, [])
    out = tmp_path / "precip"
    out.mkdir()
    r = Renderer(out, Net.__new__(Net), now=lambda: NOW, outlook_dir=folder)
    frames = layers.pressure(r, REGION, [])
    assert frames is not None
    long = [f for f in frames if f.src["north"] == "cfs"]
    assert long[0].t == RUN + 864 * H and long[-1].t == RUN + 1440 * H
    assert all(b.t - a.t == DAY for a, b in itertools.pairwise(long))
    assert long[0].runs == {"cfs": RUN} and "|cfs:" in long[0].key


def test_without_a_gfs_run_or_an_outlook(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": None)
    r = Renderer(tmp_path, Net.__new__(Net), now=lambda: NOW, outlook_dir=tmp_path / "none")
    assert layers.pressure(r, REGION, []) is None
    fake_gfs(monkeypatch, [])
    frames = layers.pressure(r, REGION, [])
    assert frames and all(f.src["north"] == "gfs" for f in frames)


def test_implausible_values_are_left_clear(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def msl(net: Net, run: int, fhour: int, region: Any, cache_dir: Any = None) -> np.ndarray:
        return np.full((region.height, region.width), 600.0, np.float32)

    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": T0)
    monkeypatch.setattr(gfs, "msl_hpa", msl)
    r = Renderer(tmp_path, Net.__new__(Net), now=lambda: NOW)
    frames = layers.pressure(r, REGION, [])
    assert frames
    probe = np.load(tmp_path / "probe" / f"{frames[0].file}.npy")
    assert np.isnan(probe.astype(np.float32)).all()
    doc = json.loads((tmp_path / frames[0].lines).read_text())
    assert doc["lines"] == [] and doc["centres"] == []


WIDE = (30.0, -140.0, 60.0, -100.0)


def test_the_layer_has_a_box_of_its_own(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(layers, "PRESSURE_WIDTH", 160)  # 97 pictures: small ones
    asked: list[Any] = []

    def msl(net: Net, run: int, fhour: int, region: Any, cache_dir: Any = None) -> np.ndarray:
        asked.append(region)
        return np.full((region.height, region.width), 1013.0, np.float32)

    monkeypatch.setattr(gfs, "latest_run", lambda net, now, cycles=(0, 12), res="0p25": T0)
    monkeypatch.setattr(gfs, "msl_hpa", msl)
    r = Renderer(tmp_path, Net.__new__(Net), now=lambda: NOW, pressure_box=WIDE)
    frames = layers.pressure(r, REGION, [])
    assert frames
    box = box_region(*WIDE, layers.PRESSURE_WIDTH)
    assert all(a == box for a in asked)
    assert frames[0].bounds == box.bounds and frames[0].size == [box.width, box.height]
    assert box.key in frames[0].key


def test_a_tap_reads_the_pressure(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(layers, "PRESSURE_WIDTH", 160)  # 97 pictures: small ones
    folder = tmp_path / "outlook"
    outlook.refresh(folder, BOX, GefsNet(spread=True), RUN + 4 * H)
    fake_gfs(monkeypatch, [])
    out = tmp_path / "precip"
    out.mkdir()
    r = Renderer(out, Net.__new__(Net), now=lambda: NOW, outlook_dir=folder, pressure_box=WIDE)
    frames = layers.pressure(r, REGION, [])
    assert frames
    index = {
        "bounds": REGION.bounds,
        "width": REGION.width,
        "height": REGION.height,
        "frames": [],
        "totals": [],
        "layers": {"pressure": {"frames": [dataclasses.asdict(f) for f in frames]}},
    }
    json.dumps(index)  # as the index file holds it
    from snowwatch.analysis.backcountry import BackcountryConfig

    got = point.probe(index, out, tmp_path, 47.0, -121.5, NOW, BackcountryConfig())
    assert len(got.pressure) == len(frames)
    first = got.pressure[0]
    assert first.msl is not None and 1000 <= first.msl <= 1060
    assert first.sd is None
    last = got.pressure[-1]
    assert last.msl is not None and 960 < last.msl < 1060 and last.sd is not None
    # Beyond the region, but in the pressure's box: read all the same (GFS's; GEFS's
    # file was kept over a smaller box, so none from it there).
    off = point.probe(index, out, tmp_path, 35.0, -135.0, NOW, BackcountryConfig())
    assert not off.inside and len(off.pressure) == len(frames)
    assert off.pressure[0].msl is not None and off.pressure[-1].msl is None
    # Beyond its box too: nothing.
    assert point.probe(index, out, tmp_path, 20.0, -135.0, NOW, BackcountryConfig()).pressure == []


def test_the_coastline_is_served_for_the_pressure_layer(tmp_path: Path) -> None:
    from fastapi.testclient import TestClient

    from snowwatch.api.app import create_app
    from snowwatch.settings import Settings

    client = TestClient(create_app(Settings(data_dir=tmp_path)))
    r = client.get("/api/map/coastline.geojson")
    assert r.status_code == 200
    (coast,) = r.json()["features"]
    assert coast["geometry"]["type"] == "MultiLineString"
    assert len(coast["geometry"]["coordinates"]) > 1000  # every island
    assert "max-age=86400" in r.headers["cache-control"]


def land_file(tmp_path: Path) -> Path:
    """A square of land from 0° to 20° east, 0° to 20° north; sea all round."""
    square = [[[0.0, 0.0], [20.0, 0.0], [20.0, 20.0], [0.0, 20.0], [0.0, 0.0]]]
    f = tmp_path / "land.geojson"
    doc = {"type": "Feature", "geometry": {"type": "Polygon", "coordinates": square}}
    f.write_text(json.dumps({"type": "FeatureCollection", "features": [doc]}))
    return f


def test_the_land_mask_tells_land_from_sea(tmp_path: Path) -> None:
    region = box_region(-20, -20, 40, 40, 120)
    share = land.cover(land_file(tmp_path), region)
    assert share is not None and share.shape == (region.height, region.width)
    lon, lat = region.lonlats()
    col = lambda x: int(np.argmin(abs(lon - x)))  # noqa: E731
    row = lambda y: int(np.argmin(abs(lat - y)))  # noqa: E731
    assert share[row(10), col(10)] == pytest.approx(1)
    assert share[row(-10), col(-10)] == 0 and share[row(30), col(30)] == 0
    assert ((share > 0) & (share < 1)).any()  # the coast is soft
    assert land.cover(None, region) is None
    assert land.cover(tmp_path / "missing.geojson", region) is None


def test_the_pressure_picture_lets_the_land_show_through(tmp_path: Path) -> None:
    region = box_region(-20, -20, 40, 40, 120)
    hpa = np.full((region.height, region.width), 1013.0, np.float32)
    probe = (hpa - 1000)[None]
    alphas = []
    for f in (None, land_file(tmp_path)):
        out = tmp_path / ("plain" if f is None else "land")
        out.mkdir()
        name, _ = Renderer(out, Net.__new__(Net), land=f)._save_pressure(hpa, region, "p", probe)
        alphas.append(np.asarray(Image.open(out / name).convert("RGBA"))[..., 3].astype(int))
    plain, over = alphas
    lon, lat = region.lonlats()
    x, y = int(np.argmin(abs(lon - 10))), int(np.argmin(abs(lat - 10)))
    sea_x, sea_y = int(np.argmin(abs(lon + 10))), int(np.argmin(abs(lat + 10)))
    assert over[sea_y, sea_x] == plain[sea_y, sea_x] > 0  # the sea as before
    assert over[y, x] == pytest.approx(plain[y, x] * palette.PRESSURE_LAND_ALPHA, abs=2)


def test_a_new_outlook_redraws_the_layers_at_once(
    settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from snowwatch.scheduler import Worker

    drawn: list[str] = []
    monkeypatch.setattr(Worker, "weather_layers", lambda self: drawn.append("layers"))
    w = Worker(settings, config())
    monkeypatch.setattr(outlook, "refresh", lambda *a, **k: None)  # nothing new
    w.pressure_outlook()
    assert drawn == []
    monkeypatch.setattr(outlook, "refresh", lambda *a, **k: RUN)
    w.pressure_outlook()
    assert drawn == ["layers"]
    w.pressure_outlook(redraw=False)  # `snowwatch precip` draws them next itself
    assert drawn == ["layers"]

    def boom(*a: Any, **k: Any) -> None:
        raise OSError("offline")

    monkeypatch.setattr(outlook, "refresh", boom)
    w.pressure_outlook()  # only logged
    assert drawn == ["layers"]
