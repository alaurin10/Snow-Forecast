"""NOAA's Climate Prediction Center in words (cpc.py): its 8–14 day and week 3–4 outlooks
(fixtures: the real 7 Dec 2026 8–14 day temperature and 4 Dec week 3–4 precipitation KMLs,
every fifth point kept), its heavy-snow risk (the real 7 Dec shapefile, in Lambert
metres), the ENSO discussion (12 Nov), what is asked for when, and the failure paths."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

import httpx
import numpy as np
import pytest

from snowwatch import cpc
from snowwatch.maps.geomet import Net

FIXTURES = Path(__file__).parent / "fixtures" / "cpc"
T814 = (FIXTURES / "814temp_latest.kmz").read_bytes()
PWK34 = (FIXTURES / "wk34prcp_latest.kmz").read_bytes()
SNOW = (FIXTURES / "Snowprob_D8-14_latest.zip").read_bytes()
ENSO = (FIXTURES / "ensodisc.html").read_text()
NOW = 1_797_120_000  # 2026-12-13 00 UTC
CRYSTAL = (46.94, -121.48)
SUMMIT_CO = (39.6, -106.0)
WHISTLER = (50.06, -122.95)


def files() -> dict[str, bytes]:
    # The fixtures stand in for the fields they lack (the same layout).
    return {
        "814temp_latest.kmz": T814,
        "814prcp_latest.kmz": T814,
        "wk34temp_latest.kmz": PWK34,
        "wk34prcp_latest.kmz": PWK34,
        "Snowprob_D8-14_latest.zip": SNOW,
        "ensodisc.shtml": ENSO.encode(),
    }


def serve(
    calls: list[tuple[str, str | None]],
    over: dict[str, bytes | int] | None = None,
    modified: str = "Mon, 07 Dec 2026 20:05:39 GMT",
) -> Net:
    got: dict[str, bytes | int] = {**files(), **(over or {})}

    def handler(request: httpx.Request) -> httpx.Response:
        name = str(request.url).rsplit("/", 1)[-1]
        since = request.headers.get("if-modified-since")
        calls.append((name, since))
        body = got.get(name, 404)
        if isinstance(body, int):
            return httpx.Response(body)
        if since == modified:
            return httpx.Response(304)
        return httpx.Response(200, content=body, headers={"Last-Modified": modified})

    return Net(httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda _: None)


def kml_areas(raw: bytes) -> list[cpc.Area]:
    return cpc.parse_kml(cpc._kml_from_kmz(raw))


def at(cat: np.ndarray, prob: np.ndarray, where: tuple[float, float]) -> str:
    ij = cpc.cell(*where)
    assert ij is not None
    return f"{cpc.CAT_NAMES.get(int(cat[ij]), '-')} {prob[ij]}"


def test_an_outlooks_areas_and_dates() -> None:
    areas = kml_areas(T814)
    assert len(areas) == 22
    a = areas[0]
    assert (a.issued, a.start, a.end) == ("2026-12-07", "2026-12-15", "2026-12-21")
    assert {x.cat for x in areas} == {"Above", "Below", "Normal"}
    cat, prob = cpc.rasterize(areas)
    # As CPC's own map: the West milder than usual, 50 %; nothing past the border.
    assert at(cat, prob, CRYSTAL) == "Above 50"
    assert at(cat, prob, SUMMIT_CO) == "Above 50"
    assert at(cat, prob, WHISTLER) == "- 0"


def test_equal_chances_and_holes() -> None:
    areas = kml_areas(PWK34)
    assert "EC" in {a.cat for a in areas}
    cat, prob = cpc.rasterize(areas)
    assert at(cat, prob, CRYSTAL) == "EC 33"
    assert at(cat, prob, (39.2, -120.2)) == "Above 33"  # Tahoe
    # A hole leaves what's under it to the area inside it.
    ring = np.array([[-120.0, 40.0], [-110.0, 40.0], [-110.0, 45.0], [-120.0, 45.0]])
    hole = np.array([[-116.0, 42.0], [-114.0, 42.0], [-114.0, 43.0], [-116.0, 43.0]])
    outer = cpc.Area("Above", 33, "2026-12-07", "2026-12-15", "2026-12-21", [ring], [hole])
    inner = cpc.Area("Below", 40, "2026-12-07", "2026-12-15", "2026-12-21", [hole], [])
    for order in ([outer, inner], [inner, outer]):
        cat, prob = cpc.rasterize(order)
        assert at(cat, prob, (42.5, -115.0)) == "Below 40"
        assert at(cat, prob, (44.0, -118.0)) == "Above 33"


def test_a_kml_with_nothing_usable_has_no_areas() -> None:
    assert cpc.parse_kml("<kml><Placemark><name>x</name></Placemark></kml>") == []
    with pytest.raises(ValueError):
        cpc._kml_from_kmz(_zip({"a.txt": b"x"}))


def _zip(members: dict[str, bytes]) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in members.items():
            z.writestr(k, v)
    return buf.getvalue()


def test_the_lambert_projection_inverts_to_degrees() -> None:
    with zipfile.ZipFile(io.BytesIO(SNOW)) as z:
        prj = z.read(next(n for n in z.namelist() if n.endswith(".prj"))).decode()
    proj = cpc.projection(prj)
    assert isinstance(proj, cpc.Lambert)
    # The origin is the projection's centre, 40° N 96° W.
    got = proj.to_lonlat(np.array([[0.0, 0.0]]))[0]
    assert got == pytest.approx([-96.0, 40.0], abs=1e-6)
    assert cpc.projection('GEOGCS["GCS_North_American_1983"]') == "lonlat"
    assert cpc.projection('PROJCS["x",PROJECTION["Mercator"]]') is None


def test_heavy_snow_risk_areas() -> None:
    areas = cpc.parse_snow(SNOW)
    assert [(r.risk, r.start, r.end) for r, _ in areas] == [
        (1, "2026-12-15", "2026-12-18"),
        (1, "2026-12-17", "2026-12-21"),
    ]
    west = areas[1][1]
    ij = cpc.cell(*CRYSTAL)
    assert ij is not None and west[ij]  # the Cascades
    ii, jj = np.nonzero(west)
    assert cpc.NORTH - ii.max() * cpc.STEP > 42 and cpc.NORTH - ii.min() * cpc.STEP < 49.5
    assert -123 < cpc.WEST + jj.min() * cpc.STEP < cpc.WEST + jj.max() * cpc.STEP < -119.5


def test_the_enso_status_and_synopsis() -> None:
    got = cpc.parse_enso(ENSO)
    assert got is not None
    assert got.status == "El Niño Advisory" and got.phase == "el_nino"
    assert got.issued == "2026-11-12"
    assert got.synopsis.startswith("El Niño continues to strengthen")
    assert got.synopsis.endswith("(remaining greater than a 79% chance).")
    quiet = ENSO.replace("El Ni&ntilde;o Advisory", "Not Active")
    q = cpc.parse_enso(quiet)
    assert q is not None and q.phase is None
    watch = ENSO.replace("El Ni&ntilde;o Advisory", "La Ni&ntilde;a Watch")
    w = cpc.parse_enso(watch)
    assert w is not None and w.phase == "la_nina"
    assert cpc.parse_enso("<html>nothing</html>") is None


def test_everything_is_fetched_and_a_tap_reads_it(tmp_path: Path) -> None:
    calls: list[tuple[str, str | None]] = []
    assert cpc.refresh(tmp_path, serve(calls), NOW) == ["814", "wk34", "snow", "enso"]
    got = cpc.point(tmp_path, *CRYSTAL, NOW)
    assert got is not None
    o814, wk34 = got.outlooks
    assert (o814.kind, o814.label) == ("814", "8–14 days")
    assert (o814.start, o814.end) == ("2026-12-15", "2026-12-21")
    assert o814.temp is not None and (o814.temp.cat, o814.temp.prob) == ("above", 50)
    assert wk34.precip is not None and (wk34.precip.cat, wk34.precip.prob) == ("equal", 33)
    assert [(s.risk, s.start, s.end) for s in got.heavy_snow] == [
        ("slight", "2026-12-17", "2026-12-21")
    ]
    assert cpc.load_enso(tmp_path) is not None
    # Past the border: nothing.
    assert cpc.point(tmp_path, *WHISTLER, NOW) is None
    assert cpc.point(tmp_path, 10.0, -100.0, NOW) is None


def test_ended_outlooks_and_risks_leave(tmp_path: Path) -> None:
    cpc.refresh(tmp_path, serve([]), NOW)
    later = NOW + 9 * cpc.DAY  # 22 Dec: the 8–14 day and the risk are over
    got = cpc.point(tmp_path, *CRYSTAL, later)
    assert got is not None and [o.kind for o in got.outlooks] == ["wk34"]
    assert got.heavy_snow == []


def test_unchanged_files_cost_nothing_and_checks_are_spaced(tmp_path: Path) -> None:
    calls: list[tuple[str, str | None]] = []
    net = serve(calls)
    cpc.refresh(tmp_path, net, NOW)
    calls.clear()
    assert cpc.refresh(tmp_path, net, NOW + 3600) == []
    assert calls == []  # not asked again within CHECK_S
    assert cpc.refresh(tmp_path, net, NOW + cpc.CHECK_S) == ["enso"]
    kmz = [c for c in calls if c[0].endswith((".kmz", ".zip"))]
    assert kmz and all(since == "Mon, 07 Dec 2026 20:05:39 GMT" for _, since in kmz)


def test_a_failing_product_keeps_the_rest(tmp_path: Path) -> None:
    calls: list[tuple[str, str | None]] = []
    over: dict[str, bytes | int] = {
        "wk34temp_latest.kmz": 500,
        "Snowprob_D8-14_latest.zip": b"not a zip",
        "ensodisc.shtml": 404,
    }
    assert cpc.refresh(tmp_path, serve(calls, over), NOW) == ["814"]
    got = cpc.point(tmp_path, *CRYSTAL, NOW)
    assert got is not None and [o.kind for o in got.outlooks] == ["814"]
    # Later, once they answer, they're fetched.
    assert cpc.refresh(tmp_path, serve([]), NOW + cpc.CHECK_S) == ["wk34", "snow", "enso"]


def test_without_files_a_tap_has_nothing(tmp_path: Path) -> None:
    assert cpc.point(tmp_path, *CRYSTAL, NOW) is None
    assert cpc.point(None, *CRYSTAL, NOW) is None
    assert cpc.load_enso(tmp_path) is None


def test_the_maps_index_carries_the_enso_status(tmp_path: Path) -> None:
    from snowwatch.maps.render import Renderer

    def renderer(folder: Path | None) -> Renderer:
        net = Net(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404))))
        return Renderer(tmp_path / "precip", net, now=lambda: NOW, longrange_dir=folder)

    assert renderer(tmp_path)._enso() is None
    cpc.refresh(tmp_path, serve([]), NOW)
    got = renderer(tmp_path)._enso()
    assert got is not None and got["phase"] == "el_nino" and got["status"] == "El Niño Advisory"
    assert renderer(None)._enso() is None  # the layer off
