"""The map's Ocean temperature layer (maps/seatemp.py)."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import unquote

import numpy as np
import pytest
from fastapi.testclient import TestClient

from snowwatch.analysis.backcountry import BackcountryConfig
from snowwatch.api.app import create_app
from snowwatch.maps import layers, point, seatemp, totaldata
from snowwatch.maps.geomet import Net, iso_ts, ts_iso
from snowwatch.maps.region import box_region
from snowwatch.maps.render import Renderer
from snowwatch.maps.sources import geopolar
from snowwatch.settings import Settings
from tests.netcdf_writer import write
from tests.test_forecast_maps import resp

DAY = iso_ts("2026-12-21T12:00:00Z")
NOW = DAY + 2 * 86400
REGION = box_region(40, -130, 50, -110, 200)
COAST = -124.0


ANOM_DAY = DAY - 2 * 86400


class Erddap(Net):
    """The analyses' server: 12 °C west of COAST, 1.5 °C above the usual (served from the
    north, as the real one), land east of it."""

    def __init__(
        self, broken: tuple[str, ...] = (), land: float = -327.68, water: float | None = None
    ) -> None:
        # "time", "fine" or "wide": no answer ("anom time" … for the anomaly's)
        self.broken = broken
        self.land, self.water = land, water
        self.asked: list[str] = []

    def get(self, url: str, params: Any = None, tries: int = 3, timeout: float = 20) -> Any:
        data = next((d for d in (geopolar.SST, geopolar.ANOMALY) if url.startswith(d.base)), None)
        if data is None:
            return None
        anom = data is geopolar.ANOMALY
        url = unquote(url)
        what = "time" if ".csv" in url else "wide" if ":4:" in url else "fine"
        step = {"wide": 2.0, "fine": 0.2}.get(what, 0.0)
        what = f"anom {what}" if anom else what
        day = ts_iso(ANOM_DAY if anom else DAY)
        self.asked.append(what)
        if what in self.broken:
            return None
        if not step:
            return resp(f"time\nUTC\n{day}\n")
        assert f"[({day})]" in url
        spans = re.findall(r"\[\((-?[\d.]+)\):(\d+):\((-?[\d.]+)\)\]", url)
        # Steps of 0.2° do for a test, and of 2° for the world.
        (first, _, last), (west, _, east) = spans
        assert (float(first) > float(last)) == anom
        lats = np.arange(float(first), float(last), -step if anom else step)
        lons = np.arange(float(west), float(east), step)
        water = self.water or (1.5 if anom else 12.0)
        c = np.where(lons < COAST, water, self.land) * np.ones((lats.size, 1))
        body = write(
            {"time": 1, "latitude": lats.size, "longitude": lons.size},
            {
                "time": (("time",), np.array([float(iso_ts(day))]), {}),
                "latitude": (("latitude",), lats.astype(np.float32), {}),
                "longitude": (("longitude",), lons.astype(np.float32), {}),
                data.var: (("time", "latitude", "longitude"), c[None], {"units": "C"}),
            },
        )
        return resp(content=body)


def drawn(tmp_path: Path, net: Net, now: int = NOW, land: Path | None = None) -> dict[str, Any]:
    """The index after one job's sea."""
    r = Renderer(tmp_path / "precip", net, now=lambda: now, land=land)
    old = r._layers_of(r._read(), REGION)
    index: dict[str, Any] = r._commit(REGION, set(), None, None, seatemp.draw(r, REGION, old))
    return index


def outline(tmp_path: Path) -> Path:
    """Land's outline a little west of the analysis's own, as real outlines differ."""
    ring = [[-124.2, 30], [-100, 30], [-100, 60], [-124.2, 60], [-124.2, 30]]
    path = tmp_path / "land.geojson"
    geometry = {"type": "Polygon", "coordinates": [ring]}
    path.write_text(json.dumps({"features": [{"geometry": geometry}]}))
    return path


def test_the_sea_is_drawn_over_the_box_and_the_world(tmp_path: Path) -> None:
    net = Erddap()
    ix = drawn(tmp_path, net, land=outline(tmp_path))
    (fine,), (wide,) = (ix["layers"][k]["frames"] for k in ("sst", "widesst"))
    assert fine["t"] == wide["t"] == DAY and fine["kind"] == "observed"
    assert fine["bounds"] == ix["bounds"] and fine["size"] == [100, REGION.height // 2]
    assert wide["size"][0] == seatemp.WIDE_WIDTH and wide["bounds"][1][1] == 180
    assert any("Geo-polar" in a for a in ix["attribution"])

    step = totaldata.decode((tmp_path / "precip" / fine["data"]).read_bytes())
    assert step is not None
    near = step.bands[0] / 255
    assert near.shape == step.area.shape
    row = step.area.shape[0] // 2
    lons = np.linspace(-130, -110, 201)[1::2]
    # Water by the outline, 12 °C; its temperature is carried past the coast it's cut along.
    at_sea = near[row] >= totaldata.SHORE_AT
    assert at_sea[lons < -124.3].all() and not at_sea[lons > -124.1].any()
    assert np.allclose(totaldata.code_temp(step.area[row, near[row] > 0]), 12)
    assert (near[row, lons > -123] == 0).all()

    # Nothing newer: only the time is asked for, and the pictures stay.
    again = drawn(tmp_path, net, land=outline(tmp_path))
    first = ["time", "fine", "wide", "anom time", "anom fine", "anom wide"]
    assert sorted(net.asked) == sorted([*first, "time", "anom time"])
    assert again["layers"] == ix["layers"]


def test_the_sea_is_drawn_against_the_usual_too(tmp_path: Path) -> None:
    ix = drawn(tmp_path, Erddap(), land=outline(tmp_path))
    (fine,), (wide,) = (ix["layers"][k]["frames"] for k in ("sstanom", "widesstanom"))
    # By its own newest day, over the same boxes.
    assert fine["t"] == wide["t"] == ANOM_DAY and fine["runs"] == {"crw": ANOM_DAY}
    assert fine["bounds"] == ix["layers"]["sst"]["frames"][0]["bounds"]
    assert wide["size"] == ix["layers"]["widesst"]["frames"][0]["size"]
    assert any("Coral Reef Watch" in a for a in ix["attribution"])
    step = totaldata.decode((tmp_path / "precip" / fine["data"]).read_bytes())
    assert step is not None
    # 1.5 °C above: 30 codes over the usual's 128, up to the same coast.
    at_sea = step.bands[0] / 255 >= totaldata.SHORE_AT
    assert at_sea.any() and (step.area[at_sea] == 158).all()


def test_the_anomalys_codes() -> None:
    c = np.array([-20, -6.35, -0.05, 0, 0.05, 6.35, 20, np.nan], np.float32)
    assert totaldata.anomaly_codes(c).tolist() == [1, 1, 127, 128, 129, 255, 255, 0]


def test_without_the_lands_outline_the_analysis_draws_its_own_coast(tmp_path: Path) -> None:
    ix = drawn(tmp_path, Erddap())
    data = (tmp_path / "precip" / ix["layers"]["sst"]["frames"][0]["data"]).read_bytes()
    step = totaldata.decode(data)
    assert step is not None
    lons = np.linspace(-130, -110, 201)[1::2]
    at_sea = step.bands[0][10] / 255 >= totaldata.SHORE_AT
    assert at_sea[lons < COAST - 0.3].all() and not at_sea[lons > COAST + 0.3].any()


LAYERS = {"sst", "widesst", "sstanom", "widesstanom"}


@pytest.mark.parametrize(
    ("broken", "missing"),
    [
        ("time", {"sst", "widesst"}),
        ("fine", {"sst"}),
        ("wide", {"widesst"}),
        ("anom time", {"sstanom", "widesstanom"}),
        ("anom fine", {"sstanom"}),
        ("anom wide", {"widesstanom"}),
    ],
)
def test_a_grid_that_doesnt_come_keeps_the_one_there_is(
    tmp_path: Path, broken: str, missing: set[str]
) -> None:
    ix = drawn(tmp_path, Erddap(broken=(broken,)))
    assert LAYERS - set(ix["layers"]) == missing
    full = drawn(tmp_path, Erddap())
    kept = drawn(tmp_path, Erddap(broken=(broken,)))
    assert kept["layers"] == full["layers"]


def test_an_analysis_too_old_goes(tmp_path: Path) -> None:
    drawn(tmp_path, Erddap())
    late = drawn(tmp_path, Erddap(), now=DAY + seatemp.MAX_AGE_S + 3600)
    assert [late["layers"][k]["frames"] for k in sorted(LAYERS)] == [[]] * 4


def test_an_unreadable_or_empty_answer_draws_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    class Html(Erddap):
        def get(self, url: str, *a: Any, **k: Any) -> Any:
            return super().get(url) if ".csv" in url else resp("<html>busy</html>")

    assert drawn(tmp_path, Html())["layers"] == {}

    class NoTime(Erddap):
        def get(self, url: str, *a: Any, **k: Any) -> Any:
            return resp("")

    assert geopolar.latest(NoTime()) is None
    # All land, or all nonsense: no sea.
    assert drawn(tmp_path, Erddap(land=99.0, water=99.0))["layers"] == {}


def test_a_tap_reads_the_sea_over_the_box_and_beyond(tmp_path: Path) -> None:
    ix = drawn(tmp_path, Erddap(), land=outline(tmp_path))

    def at(lat: float, lon: float) -> point.PointSea | None:
        folder = tmp_path / "precip"
        return point.probe(ix, folder, tmp_path, lat, lon, NOW, BackcountryConfig()).sea

    sea = point.PointSea(t=DAY, c=12, water=True, anom_t=ANOM_DAY, anom_c=1.5)
    assert at(45, -127) == sea
    assert at(10, -150) == sea  # beyond the box
    beach = at(45, -124.05)  # land by the outline, but beside the water
    assert beach is not None and not beach.water
    assert at(45, -115) is None

    # Without the anomaly (ice, or not drawn yet), the temperature alone.
    (tmp_path / "other").mkdir()
    ix = drawn(tmp_path / "other", Erddap(broken=("anom time",)), land=outline(tmp_path))
    got = point.probe(
        ix, tmp_path / "other" / "precip", tmp_path, 45, -127, NOW, BackcountryConfig()
    ).sea
    assert got == point.PointSea(t=DAY, c=12, water=True)


def test_the_temperature_is_carried_past_the_coast_and_round_the_world() -> None:
    c = np.full((3, 7), np.nan, np.float32)
    c[:, 0] = 10
    assert np.isfinite(seatemp.fill(c, 2)[1]).tolist() == [True] * 3 + [False] * 4
    assert np.isfinite(seatemp.fill(c, 2, around=True)[1]).tolist() == [True] * 3 + [
        False,
        False,
        True,
        True,
    ]


def test_the_shore_is_a_distance_in_pixels() -> None:
    sea = np.array([[1, 1, 0.75, 0, 0, 0, 0, 0, 0]], np.float32)
    d = seatemp.shore(sea)[0]
    assert d.tolist() == [-0.5, -0.5, -0.25, 0.75, 1.75, 2.75, 3.75, 4, 4]
    codes = totaldata.shore_codes(np.array([-0.5, 0, totaldata.SHORE_REACH]))
    assert codes.tolist() == [255, round(255 * totaldata.SHORE_AT), 0]


def test_the_coast_is_drawn_once_with_no_satellite(tmp_path: Path, settings: Settings) -> None:
    net = Erddap()
    r = Renderer(settings.precip_dir, net, now=lambda: NOW, land=outline(tmp_path))
    ix = r._commit(REGION, set(), None, None, seatemp.draw_coast(r, REGION, {}))
    (fine,), (wide,) = (ix["layers"][k]["frames"] for k in ("coast", "widecoast"))
    assert net.asked == []
    assert fine["bounds"] == ix["bounds"] and wide["size"][0] == seatemp.WIDE_WIDTH
    step = totaldata.decode((settings.precip_dir / fine["data"]).read_bytes())
    assert step is not None
    at_sea = step.bands[0][step.area.shape[0] // 2] / 255 >= totaldata.SHORE_AT
    lons = np.linspace(-130, -110, 201)[1::2]
    assert at_sea[lons < -124.3].all() and not at_sea[lons > -124.1].any()

    client = TestClient(create_app(settings))
    for frame in (fine, wide):  # the map can have them
        assert client.get(f"/api/precip/{frame['data']}").status_code == 200

    # A week on, the same files.
    later = Renderer(settings.precip_dir, net, now=lambda: NOW + 7 * 86400, land=r.land)
    old = later._layers_of(later._read(), REGION)
    assert seatemp.draw_coast(later, REGION, old) == {k: old[k] for k in ("coast", "widecoast")}
    # Without the outline there is none.
    bare = Renderer(settings.precip_dir, net, now=lambda: NOW)
    assert seatemp.draw_coast(bare, REGION, old) == {}


def test_the_layers_job_draws_the_sea_and_outlives_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    r = Renderer(tmp_path / "precip", Erddap(), now=lambda: NOW)
    assert set(layers.draw(r, REGION)) >= LAYERS

    def boom(*a: Any) -> Any:
        raise RuntimeError("no")

    monkeypatch.setattr(seatemp, "draw", boom)
    assert "sst" not in layers.draw(r, REGION)
