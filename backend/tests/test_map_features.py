"""The map's field reports and ATES files (docs/MAP-PLAN.md, B7.4, B7.5)."""

from __future__ import annotations

import io
import json
import sqlite3
import zipfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from snowwatch import observations, overlays
from snowwatch.api.app import create_app
from snowwatch.http import Fetcher
from snowwatch.settings import Settings

BOX = (31.0, -134.0, 57.0, -102.0)
NOW = datetime(2026, 11, 12, 18, 0, tzinfo=UTC)


# --- field reports ------------------------------------------------------------------


def min_item(i: int, lat: float, lon: float, when: str, **counts: int) -> dict[str, Any]:
    return {
        "id": f"0000000{i}-1b77-11f1-9993-0a58a9feac02",
        "userID": "auth0|someone",
        "username": "A Person",
        "title": f"Report {i}",
        "datetime": when,
        "location": {"latitude": lat, "longitude": lon},
        "region": "Purcells",
        "observations": {"avalanche": 0, "incident": 0, "quick": 1, "snowpack": 0} | counts,
        "imageCount": 2,
    }


CLOUD = "https://res.cloudinary.com/avcan-min/image/upload/"


def min_detail(sid: str) -> dict[str, Any]:
    return {
        "id": sid,
        "username": "A Person",
        "images": [
            {"url": CLOUD + "v1/min/prod/abc.jpg", "caption": "Wind slab", "width": 2000},
            {"url": "https://evil.example/x.jpg", "caption": "not theirs"},
            {"url": CLOUD + "v1/min/prod/x.jpg?x=1", "caption": "query"},
            {"url": "javascript:alert(1)"},
        ],
    }


def min_transport(
    pages: list[list[dict[str, Any]]], status: int = 200, details: list[str] | None = None
) -> httpx.MockTransport:
    def handler(req: httpx.Request) -> httpx.Response:
        assert req.url.host == "api.avalanche.ca"
        if req.url.path.startswith("/min/en/submissions/"):
            sid = req.url.path.rsplit("/", 1)[1]
            if details is not None:
                details.append(sid)
            return httpx.Response(200, json=min_detail(sid))
        assert req.url.params["fromdate"] == "2026-10-29"
        if status != 200:
            return httpx.Response(status, json={"error": "nope"})
        page = int(req.url.params["page"])
        return httpx.Response(
            200,
            json={"items": {"data": pages[page - 1]}, "page": page, "totalPages": len(pages)},
        )

    return httpx.MockTransport(handler)


def test_observations_keep_reports_in_the_box_without_names(tmp_path: Path) -> None:
    pages = [
        [
            min_item(1, 51.3, -117.1, "2026-11-10T05:00:00.000Z", avalanche=1),
            min_item(2, 60.0, -135.5, "2026-11-11T05:00:00.000Z"),  # Yukon: outside
            {"id": "bad"},
        ],
        [
            min_item(3, 50.1, -122.9, "2026-11-11T19:00:00.000Z", snowpack=2),
            min_item(1, 51.3, -117.1, "2026-11-10T05:00:00.000Z", avalanche=1),  # repeated
            min_item(4, 50.1, -122.9, "2026-10-01T19:00:00.000Z"),  # too old
        ],
    ]
    path = tmp_path / "obs.geojson"
    with Fetcher(user_agent="t", transport=min_transport(pages), tries=1) as f:
        out = observations.refresh(path, f, BOX, 14, NOW)
    props = [x.properties for x in out.features]
    assert [p.title for p in props] == ["Report 3", "Report 1"]
    assert props[0].kinds == ["snowpack", "quick"] and props[1].kinds == ["avalanche", "quick"]
    assert props[0].time == "2026-11-11T19:00+00:00"
    assert props[0].url == (
        "https://avalanche.ca/mountain-information-network/submissions/"
        "00000003-1b77-11f1-9993-0a58a9feac02"
    )
    text = path.read_text()
    assert "A Person" not in text and "auth0" not in text
    # Photos: only Avalanche Canada's own image addresses, a small copy for the tab.
    assert [(ph.thumb, ph.url, ph.caption, ph.width) for ph in props[0].photos] == [
        (
            CLOUD + "c_limit,w_480/v1/min/prod/abc.jpg",
            CLOUD + "c_limit,w_1600/v1/min/prod/abc.jpg",
            "Wind slab",
            2000,
        )
    ]
    # The next refresh takes the photos from the file: no report is asked twice.
    asked: list[str] = []
    with Fetcher(user_agent="t", transport=min_transport(pages, details=asked), tries=1) as f:
        again = observations.refresh(path, f, BOX, 14, NOW)
    assert asked == [] and again.features[0].properties.photos == props[0].photos
    # The network failing keeps the file as it was.
    with Fetcher(user_agent="t", transport=min_transport([], status=500), tries=1) as f:
        again = observations.refresh(path, f, BOX, 14, NOW)
    assert len(again.features) == 2 and again.errors
    assert json.loads(path.read_text())["features"][0]["properties"]["title"] == "Report 3"


def test_observations_days_are_capped(tmp_path: Path) -> None:
    seen: list[str] = []

    def handler(req: httpx.Request) -> httpx.Response:
        seen.append(req.url.params["fromdate"])
        return httpx.Response(200, json={"items": {"data": []}, "totalPages": 0})

    with Fetcher(user_agent="t", transport=httpx.MockTransport(handler), tries=1) as f:
        out = observations.refresh(tmp_path / "o.geojson", f, BOX, 90, NOW)
    assert out.days == 30 and seen == ["2026-10-13"]


# --- ATES files ---------------------------------------------------------------------

KML = b"""<?xml version="1.0" encoding="UTF-8"?>
<kml xmlns="http://www.opengis.net/kml/2.2"><Document>
<StyleMap id="ates_complex"><Pair><styleUrl>#s1</styleUrl></Pair></StyleMap>
<Placemark><name>Upper bowl</name>
  <ExtendedData><Data name="ATES_Rating"><value>Challenging</value></Data></ExtendedData>
  <Polygon><outerBoundaryIs><LinearRing><coordinates>
    -117.1,51.1,0 -117.0,51.1,0 -117.0,51.2,0 -117.1,51.2,0 -117.1,51.1,0
  </coordinates></LinearRing></outerBoundaryIs>
  <innerBoundaryIs><LinearRing><coordinates>
    -117.06,51.14 -117.04,51.14 -117.04,51.16 -117.06,51.14
  </coordinates></LinearRing></innerBoundaryIs></Polygon>
</Placemark>
<Placemark><name>Couloir</name><styleUrl>#ates_complex</styleUrl>
  <MultiGeometry>
    <LineString><coordinates>-117.2,51.0 -117.21,51.01</coordinates></LineString>
    <Polygon><outerBoundaryIs><LinearRing><coordinates>
      -117.3,51.0 -117.2,51.0 -117.2,51.1 -117.3,51.0
    </coordinates></LinearRing></outerBoundaryIs></Polygon>
  </MultiGeometry>
</Placemark>
<Placemark><name>Hut</name><Point><coordinates>-117.0,51.0</coordinates></Point></Placemark>
<Placemark><name>Mystery</name><description>ask the guide</description>
  <LineString><coordinates>-117.4,51.0 -117.41,51.01 bad,coord</coordinates></LineString>
</Placemark>
</Document></kml>"""


def kmz(kml: bytes) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("doc.kml", kml)
        z.writestr("files/icon.png", b"png")
    return buf.getvalue()


def test_ates_ratings_from_kml_and_kmz() -> None:
    for name, data in (("area.kml", KML), ("area.kmz", kmz(KML))):
        feats = overlays.read_file(name, data)
        got = [(f.properties.name, f.properties.rating, f.geometry["type"]) for f in feats]
        assert got == [
            ("Upper bowl", "challenging", "Polygon"),
            ("Couloir", "complex", "LineString"),
            ("Couloir", "complex", "Polygon"),
            ("Mystery", "unrated", "LineString"),
        ]
        assert len(feats[0].geometry["coordinates"]) == 2  # with its hole
        assert feats[0].properties.file == name


def test_ates_ratings_from_geojson_and_words() -> None:
    gj = {
        "type": "FeatureCollection",
        "features": [
            {
                "type": "Feature",
                "properties": {"name": "A", "ates_class": 3},
                "geometry": {
                    "type": "MultiPolygon",
                    "coordinates": [[[[-117, 51], [-116.9, 51], [-116.9, 51.1], [-117, 51]]]],
                },
            },
            {
                "type": "Feature",
                "properties": {"Name": "B", "notes": "Simple terrain, mostly trees"},
                "geometry": {"type": "LineString", "coordinates": [[-117, 51], [-117.01, 51.01]]},
            },
            {"type": "Feature", "properties": None, "geometry": {"type": "Point"}},
        ],
    }
    feats = overlays.read_file("x.geojson", json.dumps(gj).encode())
    assert [(f.properties.name, f.properties.rating) for f in feats] == [
        ("A", "complex"),
        ("B", "simple"),
    ]
    assert overlays.rating_of(["Non-avalanche terrain"]) == "non"
    assert overlays.rating_of(["ATES 4"]) == "extreme"
    assert overlays.rating_of(["", "nothing here"]) == "unrated"


@pytest.mark.parametrize(
    ("name", "data", "why"),
    [
        ("a.kml", b"<kml><Document></Document></kml>", "no polygons"),
        ("a.kml", b"not xml", "not valid KML"),
        ("a.kmz", b"not a zip", "not a KMZ"),
        ("a.kmz", b"PK\x05\x06" + b"\0" * 18, "no KML"),
        ("a.geojson", b"[1, 2]", "feature collection"),
        ("a.txt", b"x", "only .kmz"),
        (
            "a.kml",
            b'<?xml version="1.0"?><!DOCTYPE k [<!ENTITY a "aa">]><kml>&a;</kml>',
            "entity",
        ),
    ],
)
def test_ates_files_that_cannot_be_read(name: str, data: bytes, why: str) -> None:
    with pytest.raises(overlays.BadOverlay, match=why):
        overlays.read_file(name, data)


def test_ates_names() -> None:
    assert overlays.valid_name("Rogers Pass ATES.kmz")
    assert not overlays.valid_name("../x.kmz")
    assert not overlays.valid_name(".hidden.kmz")
    assert not overlays.valid_name("x.exe")


# --- the API ------------------------------------------------------------------------

PASSWORD = "correct horse battery"
H = {"Origin": "http://testserver"}


@pytest.fixture
def client(settings: Settings, conn: sqlite3.Connection) -> TestClient:
    s = settings.model_copy(
        update={"owner_password": PASSWORD, "static_dir": settings.data_dir / "none"}
    )
    return TestClient(create_app(s))


def test_api_serves_reports_gzipped(client: TestClient, settings: Settings) -> None:
    assert client.get("/api/avalanche/observations.geojson").status_code == 503
    settings.obs_path.parent.mkdir(parents=True, exist_ok=True)
    settings.obs_path.write_text(
        observations.ObsOut(generated_at="x", days=14, features=[]).model_dump_json()
    )
    r = client.get("/api/avalanche/observations.geojson")
    assert r.status_code == 200 and r.json()["features"] == []
    same = {"If-None-Match": f"W/{r.headers['etag']}"}
    assert client.get("/api/avalanche/observations.geojson", headers=same).status_code == 304
    # The ski map is now served the same way.
    settings.osm_path.parent.mkdir(parents=True)
    settings.osm_path.write_text('{"type":"FeatureCollection","features":[]}')
    r = client.get("/api/osm/ski.geojson", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200 and r.headers["content-encoding"] == "gzip"
    assert {f["properties"]["kind"] for f in r.json()["features"]} == {
        "unofficial",
        "unofficial-name",
        "unofficial-spot",
    }


def test_nearby_lists_close_reports(
    client: TestClient, settings: Settings, conn: sqlite3.Connection
) -> None:
    from snowwatch.locations.service import import_yaml
    from snowwatch.settings import REPO_ROOT

    import_yaml(conn, REPO_ROOT / "config" / "seed-locations.yaml", max_locations=25)
    conn.commit()
    assert client.get("/api/locations/nowhere/nearby").status_code == 404
    # Before the worker's first fetch: empty, not an error.
    empty = client.get("/api/locations/snoqualmie/nearby").json()
    assert empty["reports"] == [] and empty["reports_at"] is None and empty["board"] is None

    def report(
        rid: str, lat: float, lon: float, time: str, photos: int = 0
    ) -> observations.ObsFeature:
        pics = [
            observations.ObsPhoto(url=f"{CLOUD}a{i}.jpg", thumb=f"{CLOUD}t{i}.jpg")
            for i in range(photos)
        ]
        return observations.ObsFeature(
            geometry={"type": "Point", "coordinates": [lon, lat]},
            properties=observations.ObsProps(
                id=rid,
                title=rid,
                time=time,
                region="x",
                kinds=["quick"],
                images=photos,
                url=None,
                photos=pics,
            ),
        )

    settings.obs_path.parent.mkdir(parents=True, exist_ok=True)
    settings.obs_path.write_text(
        observations.ObsOut(
            generated_at="2026-11-12T18:00:00+00:00",
            days=14,
            features=[
                report("old", 47.4, -121.4, "2026-11-01T19:00+00:00", photos=2),
                report("new", 47.5, -121.5, "2026-11-11T19:00+00:00"),
                report("away", 51.3, -117.1, "2026-11-12T19:00+00:00", photos=1),
            ],
        ).model_dump_json()
    )
    body = client.get("/api/locations/snoqualmie/nearby").json()
    assert [r["report"]["id"] for r in body["reports"]] == ["new", "old"]
    assert body["reports_days"] == 14
    # The Webcams tab: only the nearby reports with photos.
    assert [r["report"]["id"] for r in body["photo_reports"]] == ["old"]
    assert len(body["photo_reports"][0]["report"]["photos"]) == 2


def test_owner_manages_ates_files(client: TestClient, settings: Settings) -> None:
    assert client.get("/api/overlays/ates.geojson").status_code == 404
    # Visitors can't add files.
    assert client.put("/api/admin/overlays/a.kmz", content=kmz(KML), headers=H).status_code == 401
    assert client.post("/api/auth/login", json={"password": PASSWORD}, headers=H).status_code == 200
    r = client.put("/api/admin/overlays/Rogers%20Pass.kmz", content=kmz(KML), headers=H)
    assert r.status_code == 200, r.text
    assert r.json()["features"] == 4 and r.json()["ratings"]["complex"] == 2
    bad = client.put("/api/admin/overlays/b.kml", content=b"<kml/>", headers=H)
    assert bad.status_code == 400 and "no polygons" in bad.json()["detail"]
    assert client.put("/api/admin/overlays/x.exe", content=b"x", headers=H).status_code == 400
    # A broken file dropped in by hand is listed with why, and draws nothing.
    (settings.overlays_dir / "hand.kml").write_text("oops")
    files = client.get("/api/admin/overlays").json()
    assert [(f["name"], f["error"] is None) for f in files] == [
        ("Rogers Pass.kmz", True),
        ("hand.kml", False),
    ]
    r = client.get("/api/overlays/ates.geojson")
    out = r.json()
    assert len(out["features"]) == 4 and len(out["files"]) == 2
    same = {"If-None-Match": r.headers["etag"]}
    assert client.get("/api/overlays/ates.geojson", headers=same).status_code == 304
    assert client.delete("/api/admin/overlays/hand.kml", headers=H).json() == {"ok": True}
    assert client.delete("/api/admin/overlays/hand.kml", headers=H).status_code == 404
    r = client.get("/api/overlays/ates.geojson", headers=same)  # a file fewer: sent anew
    assert [f["name"] for f in r.json()["files"]] == ["Rogers Pass.kmz"]
