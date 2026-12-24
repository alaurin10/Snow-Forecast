"""Snow depth from NOAA's MADIS files (snowwatch/wx/madis.py, snowwatch/netcdf3.py)."""

from __future__ import annotations

import gzip
import struct
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from snowwatch.config import ForecastConfig
from snowwatch.http import Fetcher
from snowwatch.netcdf3 import NetCDF3
from snowwatch.scheduler import Worker
from snowwatch.settings import Settings
from snowwatch.store.db import connect, migrate
from snowwatch.wx import madis, model, noaa

NOW = datetime(2026, 12, 20, 22, 20, tzinfo=UTC)
TOP = NOW.replace(minute=0)
BOX = (31.0, -134.0, 57.0, -102.0)

Row = tuple[str, float, float, datetime, float, str]  # id, lat, lon, when, mm, NOAA's check


def _name(s: str) -> bytes:
    b = s.encode()
    return struct.pack(">i", len(b)) + b + b"\0" * (-len(b) % 4)


def netcdf(rows: list[Row], wide: bool = False, value: str = "snowDepth") -> bytes:
    """A classic netCDF file laid out as NOAA's are: a value (or a short word) a record."""
    dims = [("recNum", 0), ("maxStaIdLen", 6)]
    fields: list[tuple[str, list[int], int, Any]] = [
        ("stationId", [0, 1], 2, lambda r: r[0].encode().ljust(6, b"\0") + b"\0\0"),
        ("latitude", [0], 5, lambda r: struct.pack(">f", r[1])),
        ("longitude", [0], 5, lambda r: struct.pack(">f", r[2])),
        ("observationTime", [0], 6, lambda r: struct.pack(">d", r[3].timestamp())),
        (value, [0], 5, lambda r: struct.pack(">f", r[4])),
        (f"{value}DD", [0], 2, lambda r: r[5].encode() + b"\0\0\0"),
    ]
    sizes = [8, 4, 4, 8, 4, 4]
    attribute = _name("units") + struct.pack(">ii", 2, 2) + b"mm\0\0"

    def head(at: list[int]) -> bytes:
        out = b"CDF" + (b"\x02" if wide else b"\x01") + struct.pack(">i", len(rows))
        out += struct.pack(">ii", 10, len(dims))
        out += b"".join(_name(n) + struct.pack(">i", k) for n, k in dims)
        out += struct.pack(">ii", 12, 1) + attribute
        out += struct.pack(">ii", 11, len(fields))
        for (n, d, t, _), size, offset in zip(fields, sizes, at, strict=True):
            out += _name(n) + struct.pack(">i", len(d)) + struct.pack(f">{len(d)}i", *d)
            out += struct.pack(">ii", 0, 0) + struct.pack(">ii", t, size)
            out += struct.pack(">q" if wide else ">i", offset)
        return out

    start = len(head([0] * len(fields)))
    at = [start + sum(sizes[:i]) for i in range(len(fields))]
    return head(at) + b"".join(f(r) for r in rows for *_, f in fields)


def row(sid: str = "CMT46", mm: float = 1000, check: str = "S", at: datetime = TOP) -> Row:
    return sid, 46.93, -121.47, at, mm, check


@pytest.mark.parametrize("wide", [False, True])
def test_a_classic_netcdf_file(wide: bool) -> None:
    nc = NetCDF3(netcdf([row(), row("ALP31", 900.5, "Q")], wide))
    assert nc.records == 2 and "snowDepth" in nc and "wind" not in nc
    assert nc.words("stationId") == ["CMT46", "ALP31"]
    assert nc.words("snowDepthDD") == ["S", "Q"]
    assert nc.numbers("snowDepth").tolist() == [1000, 900.5]
    assert NetCDF3(netcdf([])).numbers("snowDepth").tolist() == []
    with pytest.raises(ValueError, match="no wind"):
        nc.numbers("wind")
    with pytest.raises(ValueError, match="isn't text"):
        nc.words("snowDepth")


def test_a_broken_file_is_an_error_not_a_crash() -> None:
    whole = netcdf([row(), row("ALP31")])
    for n in range(0, len(whole), 7):
        with pytest.raises(ValueError):
            nc = NetCDF3(whole[:n])
            nc.words("stationId")
            nc.numbers("snowDepth")
            nc.words("snowDepthDD")
    # A count or a length gone wild.
    for at in range(4, 60, 4):
        for v in (-1, 2**31 - 1):
            bad = whole[:at] + struct.pack(">i", v) + whole[at + 4 :]
            try:
                madis.parse(bad, BOX)
            except ValueError:
                continue
    with pytest.raises(ValueError, match="gzip"):
        madis.unpack(b"<html>")


def test_a_file_unpacks_to_no_more_than_they_are(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(madis, "MAX_FILE", 1000)
    assert madis.unpack(gzip.compress(b"a" * 900)) == b"a" * 900
    with pytest.raises(ValueError, match="larger"):
        madis.unpack(gzip.compress(b"a" * 100_000))


def test_the_depths_worth_keeping() -> None:
    nan = float("nan")
    got = madis.parse(
        netcdf(
            [
                row(),
                row("ALP44", 1700, "Q"),  # right after a fault: sound, as often as not
                row("BAD", 1000, "X"),
                row("NONE", -9999),
                row("FILL", 3.4e38),
                row("NAN", nan),
                row("HUGE", 50_000),
                ("KANSAS", 38.0, -98.0, TOP, 100, "S"),
            ]
        ),
        BOX,
    )
    assert got == {"CMT46": [(TOP, {"depth_cm": 100})], "ALP44": [(TOP, {"depth_cm": 170})]}


class Files:
    """A stand-in for NOAA's folder of files."""

    def __init__(self) -> None:
        self.asked: list[str] = []
        self.rows: dict[str, list[tuple[str, float]]] = {}  # an hour's, else `usual`
        self.usual: list[tuple[str, float]] = [("CMT46", 1000), ("BHMTR", 1300)]
        self.missing: set[str] = set()
        self.down = False

    def __call__(self, req: httpx.Request) -> httpx.Response:
        name = req.url.path.split("/")[-1].removesuffix(".gz")
        self.asked.append(name)
        if self.down:
            return httpx.Response(503)
        if name in self.missing:
            return httpx.Response(404)
        t = datetime.strptime(name, "%Y%m%d_%H%M").replace(tzinfo=UTC)
        rows = [row(s, mm, "S", t) for s, mm in self.rows.get(name, self.usual)]
        value = "precip1hr" if "/hydro/" in req.url.path else "snowDepth"
        return httpx.Response(200, content=gzip.compress(netcdf(rows, value=value)))


def run(files: Files, tmp: Path, now: datetime = NOW) -> madis.DepthFile:
    with Fetcher(
        user_agent="t", transport=httpx.MockTransport(files), tries=1, host_spacing={}
    ) as f:
        return madis.refresh(tmp, f, BOX, now)


def test_five_days_at_first_then_the_new_hours(tmp_path: Path) -> None:
    files = Files()
    files.missing = {"20261220_2200"}  # not there yet
    out = run(files, tmp_path)
    assert len(files.asked) == model.HOURS + 1 and len(out.files) == model.HOURS
    assert out.stations["CMT46"] == [100.0] * model.HOURS + [None]
    assert out.good["CMT46"] == (TOP - timedelta(hours=1), 100.0)
    # An hour later: the new one, the one that wasn't there, and the newest again.
    files.asked, files.missing = [], set()
    files.rows["20261220_2300"] = [("CMT46", 1020)]
    out = run(files, tmp_path, NOW + timedelta(hours=1))
    assert sorted(files.asked) == [
        "20261220_2000",
        "20261220_2100",
        "20261220_2200",
        "20261220_2300",
    ]
    assert out.stations["CMT46"][-3:] == [100, 100, 102]
    # NOAA down: it gives up soon, and what was there stands.
    files.asked, files.down = [], True
    out = run(files, tmp_path, NOW + timedelta(hours=30))
    assert len(files.asked) < 12
    assert out.stations["CMT46"][-31:-29] == [100, 102]


def test_the_stations_get_their_depth(tmp_path: Path) -> None:
    files = Files()
    out = run(files, tmp_path)
    assert set(out.stations) == {"CMT46", "BHMTR"}
    # Snow gone within the hour: the sensor's, and what it read before still stands.
    for h in range(18, 23):
        files.rows[f"20261220_{h}00"] = [("CMT46", 0), ("BHMTR", 1310)]
    (tmp_path / madis.FILE).unlink()
    run(files, tmp_path)

    def station(sid: str, depth: float | None = None) -> model.WeatherStation:
        series = None if depth is None else [depth] * (model.HOURS + 1)
        return model.WeatherStation(
            id=sid,
            name=sid,
            network="n",
            kind="mountain",
            lat=47,
            lon=-121,
            tz="America/Los_Angeles",
            obs_time="2026-12-20T22:00+00:00",
            hourly=model.StationSeries(depth_cm=series),
        )

    crystal, revelstoke, other, was = madis.with_depth(
        tmp_path,
        [station("CMT46"), station("2A06P:BC:ASWS"), station("NOPE"), station("GONE", 80)],
        NOW,
    )
    assert crystal.depth_cm == 100
    assert crystal.hourly.depth_cm == [*[100.0] * 116, *[None] * 5]
    # BC's own list has Mount Revelstoke under another id.
    assert revelstoke.depth_cm == 131
    assert other.hourly.depth_cm is None and other.depth_cm is None
    # A depth these files no longer vouch for goes.
    assert was.hourly.depth_cm is None and was.depth_cm is None
    assert madis.with_depth(tmp_path / "none", [station("CMT46")], NOW)[0].depth_cm is None


def test_the_depth_is_there_before_the_stations_are_read_again(tmp_path: Path) -> None:
    noaa.put_files(tmp_path, NOW)  # nothing read yet: nothing to add it to
    site = model.Site(
        id="CMT46",
        name="Crystal Base",
        network="n",
        kind="mountain",
        lat=47,
        lon=-121,
        elev_m=1384,
        tz="America/Los_Angeles",
    )
    before = NOW - timedelta(hours=1)
    readings = [(TOP - timedelta(hours=2), {"temp_c": -3.0})]
    s = model.station(site, readings, before, {}, model.first_hour(before), before)
    assert s is not None
    model.write(tmp_path, "noaa", [s], before, ["WA: late"])
    run(Files(), tmp_path)
    noaa.put_files(tmp_path, NOW)
    got = model.read_days(tmp_path, "noaa")
    assert got is not None and got.start == model.first_hour(NOW) and got.errors == ["WA: late"]
    now = got.stations["CMT46"]
    assert now.depth_cm == 100 and (now.hourly.temp_c or [])[-3] == -3


def test_the_worker_reads_the_depth_first_and_goes_on_without_it(
    settings: Settings, cfg: ForecastConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrate(connect(settings.database))
    done: list[str] = []

    def depth(folder: Path, *_: object) -> madis.DepthFile:
        done.append("depth")
        if len(done) > 3:
            raise ValueError("not a classic netCDF file")
        return madis.DepthFile(hours_from=TOP)

    def stations(folder: Path, *_: object) -> model.StationsNowOut:
        done.append("stations")
        return model.StationsNowOut(generated_at="x", stations=[])

    monkeypatch.setattr(madis, "refresh", depth)
    monkeypatch.setattr(noaa, "refresh", stations)
    monkeypatch.setattr(noaa, "put_files", lambda _: done.append("put"))
    worker = Worker(settings, cfg)
    worker.noaa_stations()
    worker.noaa_stations()
    assert done == ["depth", "put", "stations", "depth", "stations"]
    off = cfg.model_copy(update={"map": cfg.map.model_copy(update={"weather_stations": False})})
    Worker(settings, off).noaa_stations()
    assert len(done) == 5


# --- the gauges --------------------------------------------------------------------------


def gauges(files: Files, tmp: Path, now: datetime = NOW) -> madis.HourFile:
    with Fetcher(
        user_agent="t", transport=httpx.MockTransport(files), tries=1, host_spacing={}
    ) as f:
        return madis.refresh_gauges(tmp, f, {"CMT46", "ALP31"}, now)


def test_the_gauge_readings_worth_keeping() -> None:
    rows = [
        row("CMT46", 0.254, "C"),
        row("ALP31", 0, "Z"),
        row("SNO30", 3.4e38, "Z"),  # no gauge reading
        row("CMT69", 2, "X"),
        row("RIVER", 5, "C"),  # not one of ours
    ]
    ids = {"CMT46", "ALP31", "SNO30", "CMT69"}
    got = madis.parse_gauges(netcdf(rows, value="precip1hr"), ids)
    assert list(got) == ["CMT46", "ALP31"]
    assert got["CMT46"][0][1]["precip_mm"] == pytest.approx(0.254)
    assert got["ALP31"] == [(TOP, {"precip_mm": 0})]


def test_the_gauges_fill_five_days_over_a_few_runs(tmp_path: Path) -> None:
    files = Files()
    files.usual = [("CMT46", 0.5), ("ALP31", 0), ("RIVER", 9)]
    out = gauges(files, tmp_path)
    # The newest day first, once its files are whole.
    assert files.asked[:2] == ["20261220_2000", "20261220_1900"] and len(files.asked) == 24
    assert set(out.stations) == {"CMT46", "ALP31"}
    assert out.stations["CMT46"][-27:] == [None, *[0.5] * 24, None, None]
    # Each file once: the hour that's now whole, then further back.
    files.asked = []
    gauges(files, tmp_path, NOW + timedelta(hours=1))
    assert files.asked[:2] == ["20261220_2100", "20261219_2000"] and len(files.asked) == 24
    # One that never came isn't asked for for ever; one that's only late is.
    files.missing = {"20261217_0000", "20261221_0100"}
    for h in range(2, 7):
        files.asked = []
        out = gauges(files, tmp_path, NOW + timedelta(hours=h))
    assert files.asked == ["20261221_0200", "20261221_0100"]
    assert sum(v is None for v in out.stations["CMT46"]) == 2 + 1 + 1


def test_the_gauges_give_up_when_noaa_is_down(tmp_path: Path) -> None:
    files = Files()
    files.usual = [("CMT46", 0.5)]
    gauges(files, tmp_path)
    files.asked, files.down = [], True
    out = gauges(files, tmp_path, NOW + timedelta(hours=1))
    assert len(files.asked) == madis.GAUGE_GIVE_UP
    assert out.stations["CMT46"].count(0.5) == 24


def test_the_stations_get_what_their_gauges_caught_only_while_they_are_on(tmp_path: Path) -> None:
    files = Files()
    files.usual = [("CMT46", 0.5)]
    gauges(files, tmp_path)

    def station(sid: str) -> model.WeatherStation:
        return model.WeatherStation(
            id=sid,
            name=sid,
            network="n",
            kind="mountain",
            lat=47,
            lon=-121,
            tz="America/Los_Angeles",
            obs_time="2026-12-20T22:00+00:00",
            hourly=model.StationSeries(temp_c=[2.0] * (model.HOURS + 1)),
        )

    crystal, other = madis.with_gauges(tmp_path, [station("CMT46"), station("CMT69")], NOW)
    assert crystal.hourly.precip_mm is not None and other.hourly.precip_mm is None
    assert model.as_now(crystal).precip24_mm == 12
    assert (crystal.hourly.temp_c or [])[0] == 2
    madis.forget_gauges(tmp_path)
    madis.forget_gauges(tmp_path)  # nothing there is fine
    assert madis.with_gauges(tmp_path, [crystal], NOW)[0].hourly.precip_mm is None


def test_the_worker_reads_the_gauges_only_when_told_to(
    settings: Settings, cfg: ForecastConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    migrate(connect(settings.database))
    folder = settings.weather_stations_dir
    asked: list[object] = []

    def read(folder: Path, fetcher: object, ids: object) -> madis.HourFile:
        asked.append(ids)
        if len(asked) > 1:
            raise ValueError("not a classic netCDF file")
        return madis.HourFile(hours_from=TOP)

    monkeypatch.setattr(madis, "refresh", lambda *_: madis.DepthFile(hours_from=TOP))
    monkeypatch.setattr(
        noaa, "refresh", lambda *_: model.StationsNowOut(generated_at="x", stations=[])
    )
    monkeypatch.setattr(noaa, "put_files", lambda _: None)
    monkeypatch.setattr(madis, "refresh_gauges", read)
    assert cfg.map.base_gauges is False
    model.write_text(folder / madis.GAUGE_FILE, "{}")
    Worker(settings, cfg).noaa_stations()
    assert not asked and not (folder / madis.GAUGE_FILE).exists()

    on = Worker(
        settings, cfg.model_copy(update={"map": cfg.map.model_copy(update={"base_gauges": True})})
    )
    on.noaa_stations()  # no stations known yet
    assert not asked
    now = datetime.now(UTC)
    found = []
    for sid, kind in (("CMT46", "mountain"), ("KSEA", "weather")):
        site = model.Site(
            id=sid, name=sid, network="n", kind=kind, lat=47, lon=-121, elev_m=1, tz="UTC"
        )
        s = model.station(site, [(now, {"temp_c": 1.0})], now, {}, model.first_hour(now), now)
        assert s is not None
        found.append(s)
    model.write(folder, "noaa", found, now, [])
    on.noaa_stations()
    on.noaa_stations()  # a broken file is only logged
    assert asked == [{"CMT46"}, {"CMT46"}]
