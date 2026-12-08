"""NOAA's NMME beside SEAS5 (nmme.py, docs/LONG-RANGE-PLAN.md "Consensus B"): reading its
classic netCDF files (fixtures cut from the real December 2026 run of five systems), the
run and its systems from CPC's listings, what is fetched when, and the failure paths."""

from __future__ import annotations

from pathlib import Path

import httpx
import numpy as np
import pytest

from snowwatch import nmme
from snowwatch.maps.geomet import Net
from tests.netcdf_writer import nmme_file, write

FIXTURES = Path(__file__).parent / "fixtures" / "nmme"
LISTING = (FIXTURES / "listing.html").read_text()
RUN_LISTING = (FIXTURES / "listing_2026120800.html").read_text()
RUN = 1_796_688_000  # 2026-12-08 00 UTC, the run's name
NOW = RUN - 20 * 3600  # 7 Dec: the run is out before the 8th
BOX = (46.0, -126.0, 52.0, -118.0)
SYSTEMS = ["CFSv2", "CanESM5", "GEM5.2_NEMO", "NCAR_CCSM4", "NCAR_CESM1"]
JAN = 1_798_761_600  # 2027-01-01
FEB = 1_801_440_000


def serve(
    calls: list[str],
    listing: str = LISTING,
    run_listing: str = RUN_LISTING,
    files: dict[str, bytes | int] | None = None,
) -> Net:
    """CPC's server with the fixtures; `files` overrides a file's bytes or status."""

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        calls.append(url)
        name = url.rsplit("/", 1)[-1]
        if url.endswith("/ENSMEAN/"):
            return httpx.Response(200, text=listing)
        if url.endswith("/2026120800/"):
            return httpx.Response(200, text=run_listing)
        if files and name in files:
            got = files[name]
            return httpx.Response(got) if isinstance(got, int) else httpx.Response(200, content=got)
        path = FIXTURES / name
        if path.exists():
            return httpx.Response(200, content=path.read_bytes())
        return httpx.Response(404)

    return Net(httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)


def nc_calls(calls: list[str]) -> list[str]:
    return [c.rsplit("/", 1)[-1] for c in calls if c.endswith(".nc")]


def test_a_real_file_reads_as_months_and_a_grid_north_first() -> None:
    raw = (FIXTURES / "CFSv2.tmp2m.202612.ENSMEAN.anom.nc").read_bytes()
    months, lats, lons, a = nmme.read_field(raw)
    assert len(months) == 9 and months[0] == 1_796_083_200  # December 2026 to August 2027
    assert months[1] == JAN
    assert lats[0] > lats[-1] and lons[0] < lons[-1] and lons[0] == -128
    i, j = int(np.argmin(abs(lats - 50))), int(np.argmin(abs(lons + 123)))
    assert a[1, i, j] == pytest.approx(1.19, abs=0.01)  # Whistler's cell, January: +1.2 °C


def test_fill_values_and_the_usual_no_value_are_missing() -> None:
    a = np.array([[[1.0, -999.0], [9.999e20, 2.0]]])
    raw = write(
        {"lon": 2, "lat": 2, "target": 1},
        {
            "lon": (("lon",), np.array([0.0, 1.0], np.float32), {}),
            "lat": (("lat",), np.array([1.0, 0.0], np.float32), {}),
            "target": (
                ("target",),
                np.array([803.0], np.float32),
                {"units": "months since 1960-01-01"},
            ),
            "fcst": (("target", "lat", "lon"), a, {"_FillValue": -999.0}),
        },
    )
    _, _, _, got = nmme.read_field(raw)
    assert got[0, 0, 0] == 1.0 and np.isnan(got[0, 0, 1]) and np.isnan(got[0, 1, 0])


@pytest.mark.parametrize(
    "raw", [b"", b"<html>404</html>", b"CDF\x01\x00\x00\x00\x00\x00\x00\x00\x0a"]
)
def test_a_file_that_isnt_one_is_refused(raw: bytes) -> None:
    with pytest.raises(nmme.NetCDFError):
        nmme.read_field(raw)


def test_the_listing_gives_the_newest_run_and_its_whole_systems() -> None:
    calls: list[str] = []
    net = serve(calls)
    assert nmme.latest_run(net) == RUN
    # NMME.* is the systems' average, not a system.
    assert nmme.systems_in(net, RUN) == sorted(SYSTEMS)
    assert nmme.key("GEM5.2_NEMO") == "nmme-gem52nemo"
    assert nmme.label("NCAR_CESM1") == "CESM1" and nmme.centre("CanESM5") == "Environment Canada"


def test_a_system_without_its_precipitation_is_left_out() -> None:
    calls: list[str] = []
    listing = RUN_LISTING.replace('"CFSv2.prate.202612.ENSMEAN.fcst.nc"', '"x"')
    assert "CFSv2" not in (nmme.systems_in(serve(calls, run_listing=listing), RUN) or [])


def test_a_run_is_fetched_over_the_box_and_kept(tmp_path: Path) -> None:
    calls: list[str] = []
    assert nmme.refresh(tmp_path, BOX, serve(calls), NOW) == RUN
    assert len(nc_calls(calls)) == 25  # five systems, five files each
    got = nmme.load(tmp_path)
    assert got is not None and got.run == RUN and got.systems == sorted(SYSTEMS)
    assert got.t_anom.shape == (5, 9, got.lats.size, got.lons.size)
    rows = {r["system"]: r for r in got.at(JAN, 50.06, -122.95)}
    assert rows["CFSv2"]["t_anom"] == pytest.approx(1.2, abs=0.15)
    assert rows["CanESM5"]["t_anom"] == pytest.approx(2.9, abs=0.3)  # the warm one
    # Precipitation in mm over the month: CanESM5's January at Whistler, about −3 mm.
    assert rows["CanESM5"]["precip_anom"] == pytest.approx(-3, abs=3)
    assert rows["CFSv2"]["precip"] is not None and rows["CFSv2"]["precip"] > 100
    assert got.at(JAN, 30.0, -100.0) == []  # off the grid
    assert got.at(1_000, 50.0, -123.0) == []  # a month it hasn't


def test_a_run_is_asked_for_once_and_its_listing_at_most_daily(tmp_path: Path) -> None:
    calls: list[str] = []
    net = serve(calls)
    nmme.refresh(tmp_path, BOX, net, NOW)
    calls.clear()
    assert nmme.refresh(tmp_path, BOX, net, NOW + 3600) is None
    assert nc_calls(calls) == [] and not any(c.endswith("/2026120800/") for c in calls)
    assert nmme.refresh(tmp_path, BOX, net, NOW + 25 * 3600) is None
    assert nc_calls(calls) == []  # the listing again, nothing new in it


def test_a_system_added_later_is_fetched_alone(tmp_path: Path) -> None:
    calls: list[str] = []
    without = RUN_LISTING.replace("NCAR_CCSM4", "XX")
    nmme.refresh(tmp_path, BOX, serve(calls, run_listing=without), NOW)
    got = nmme.load(tmp_path)
    assert got is not None and "NCAR_CCSM4" not in got.systems
    calls.clear()
    assert nmme.refresh(tmp_path, BOX, serve(calls), NOW + 25 * 3600) == RUN
    assert sorted(nc_calls(calls)) == sorted(
        f"NCAR_CCSM4.{f}.202612.ENSMEAN.{k}.nc"
        for f, k in (
            ("tmp2m", "anom"),
            ("prate", "anom"),
            ("prate", "fcst"),
            ("tmpsfc", "anom"),
            ("tmpsfc", "fcst"),
        )
    )
    got = nmme.load(tmp_path)
    assert got is not None and len(got.systems) == 5


def test_a_failing_system_is_left_out(tmp_path: Path) -> None:
    calls: list[str] = []
    files: dict[str, bytes | int] = {
        "CanESM5.prate.202612.ENSMEAN.fcst.nc": 404,
        "GEM5.2_NEMO.tmp2m.202612.ENSMEAN.anom.nc": b"not netcdf",
    }
    assert nmme.refresh(tmp_path, BOX, serve(calls, files=files), NOW) == RUN
    got = nmme.load(tmp_path)
    assert got is not None and got.systems == ["CFSv2", "NCAR_CCSM4", "NCAR_CESM1"]


def test_fewer_than_three_systems_keep_nothing_and_wait(tmp_path: Path) -> None:
    calls: list[str] = []
    files: dict[str, bytes | int] = {
        f"{s}.tmp2m.202612.ENSMEAN.anom.nc": 500 for s in ("CFSv2", "CanESM5", "GEM5.2_NEMO")
    }
    assert nmme.refresh(tmp_path, BOX, serve(calls, files=files), NOW) is None
    assert nmme.load(tmp_path) is None
    calls.clear()
    assert nmme.refresh(tmp_path, BOX, serve(calls), NOW + 3600) is None
    assert nc_calls(calls) == []  # not again for a while
    assert nmme.refresh(tmp_path, BOX, serve(calls), NOW + 7 * 3600) == RUN


def test_without_a_listing_nothing_is_fetched(tmp_path: Path) -> None:
    calls: list[str] = []

    def down(request: httpx.Request) -> httpx.Response:
        calls.append(str(request.url))
        return httpx.Response(503)

    net = Net(httpx.Client(transport=httpx.MockTransport(down)), sleep=lambda _: None)
    assert nmme.refresh(tmp_path, BOX, net, NOW) is None
    assert nc_calls(calls) == [] and nmme.load(tmp_path) is None


def test_a_new_box_fetches_the_run_again(tmp_path: Path) -> None:
    calls: list[str] = []
    nmme.refresh(tmp_path, BOX, serve(calls), NOW)
    calls.clear()
    assert nmme.refresh(tmp_path, (44.0, -128.0, 54.0, -116.0), serve(calls), NOW + 3600) == RUN
    assert len(nc_calls(calls)) == 25


def test_two_runs_are_kept(tmp_path: Path) -> None:
    lats, lons = np.array([52.0, 51.0, 50.0]), np.array([236.0, 237.0, 238.0])

    def run_files(ym: str, k: int) -> dict[str, bytes | int]:
        out: dict[str, bytes | int] = {}
        for s in SYSTEMS[:3]:
            for f, kind in (("tmp2m", "anom"), ("prate", "anom"), ("prate", "fcst")):
                out[f"{s}.{f}.{ym}.ENSMEAN.{kind}.nc"] = nmme_file(
                    lats, lons, [k, k + 1], np.ones((2, 3, 3)), "K"
                )
        return out

    def server(ym: str, k: int) -> Net:
        files = run_files(ym, k)
        names = "".join(f'<a href="{n}">' for n in files)

        def handler(request: httpx.Request) -> httpx.Response:
            url = str(request.url)
            if url.endswith("/ENSMEAN/"):
                return httpx.Response(200, text=f'<a href="{ym}0800/">')
            if url.endswith(f"/{ym}0800/"):
                return httpx.Response(200, text=names)
            got = files.get(url.rsplit("/", 1)[-1])
            return httpx.Response(404) if got is None else httpx.Response(200, content=got)

        return Net(httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)

    for i, (ym, k) in enumerate((("202610", 801), ("202611", 802), ("202612", 803))):
        box = (50.0, -124.0, 52.0, -122.0)
        assert nmme.refresh(tmp_path, box, server(ym, k), NOW + i * 40 * 86400)
    assert sorted(p.name for p in tmp_path.glob("nmme-*.npz")) == [
        "nmme-202611.npz",
        "nmme-202612.npz",
    ]


def test_the_seas_temperature_comes_with_each_system_and_leaves_out_ice(tmp_path: Path) -> None:
    calls: list[str] = []
    assert nmme.refresh(tmp_path, BOX, serve(calls), NOW) == RUN
    got = nmme.load(tmp_path)
    assert got is not None and got.sst_anom is not None
    assert got.sst_anom.shape == got.t_anom.shape
    # Off Vancouver Island, 49° N 127° W, January: each system's own, CanESM5 the warmest.
    i, j = int(np.argmin(abs(got.lats - 49))), int(np.argmin(abs(got.lons + 127)))
    sea = got.sst_anom[:, 1, i, j]
    assert np.isfinite(sea).all() and sea[got.systems.index("CanESM5")] == sea.max()
    # Inland and high, the surface goes below freezing in January: left out, as ice is.
    assert np.isnan(got.sst_anom[:, 1]).any()


def test_a_system_without_the_seas_temperature_keeps_its_place(tmp_path: Path) -> None:
    calls: list[str] = []
    files: dict[str, bytes | int] = {"CFSv2.tmpsfc.202612.ENSMEAN.fcst.nc": 404}
    assert nmme.refresh(tmp_path, BOX, serve(calls, files=files), NOW) == RUN
    got = nmme.load(tmp_path)
    assert got is not None and got.sst_anom is not None and len(got.systems) == 5
    k = got.systems.index("CFSv2")
    assert np.isnan(got.sst_anom[k]).all() and np.isfinite(got.sst_anom[k + 1]).any()


def test_an_older_file_without_the_seas_temperature_is_fetched_again(tmp_path: Path) -> None:
    calls: list[str] = []
    nmme.refresh(tmp_path, BOX, serve(calls), NOW)
    got = nmme.load(tmp_path)
    assert got is not None
    got.sst_anom = None
    nmme.save(nmme.path_for(tmp_path, RUN), got)
    assert nmme.load(tmp_path) is not None and nmme.load(tmp_path).sst_anom is None  # type: ignore[union-attr]
    calls.clear()
    assert nmme.refresh(tmp_path, BOX, serve(calls), NOW + 3600) == RUN
    assert len(nc_calls(calls)) == 25
    again = nmme.load(tmp_path)
    assert again is not None and again.sst_anom is not None


def test_the_date_line_is_the_grids_first_column() -> None:
    lats, lons = np.array([1.0, 0.0]), np.array([0.0, 90.0, 180.0, 270.0])
    a = np.arange(8, dtype=np.float32).reshape(1, 2, 4)
    _, _, got_lons, got = nmme.read_field(nmme_file(lats, lons, [803], a, "K"))
    assert got_lons.tolist() == [-180.0, -90.0, 0.0, 90.0]
    assert got[0, 0].tolist() == [2.0, 3.0, 0.0, 1.0]
