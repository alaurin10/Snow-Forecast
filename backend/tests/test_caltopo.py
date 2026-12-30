"""Unofficial runs from public CalTopo maps."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import httpx
from fastapi.testclient import TestClient

from snowwatch import caltopo
from snowwatch.api.app import create_app
from snowwatch.settings import Settings


def shape(title: str, coords: list[Any], kind: str = "LineString") -> dict[str, Any]:
    return {
        "id": title,
        "type": "Feature",
        "properties": {"title": title, "creator": "ABC123", "class": "Shape"},
        "geometry": {"type": kind, "coordinates": coords},
    }


LINE = [[-121.5, 46.94, 0, 0], [-121.501, 46.941, 0, 0]]
MAP = {
    "status": "ok",
    "result": {
        "state": {
            "features": [
                shape("Faith_s Left ", LINE),
                shape("", LINE),
                shape("A marker", [-121.5, 46.9], "Point"),
                {"id": "f", "type": "Feature", "properties": {"class": "Folder"}, "geometry": None},
            ]
        }
    },
}


def client(answer: Any, asked: list[str] | None = None) -> httpx.Client:
    def handle(req: httpx.Request) -> httpx.Response:
        if asked is not None:
            asked.append(str(req.url))
        return httpx.Response(200, json=answer) if answer else httpx.Response(500)

    return httpx.Client(transport=httpx.MockTransport(handle))


def test_names_are_tidied() -> None:
    assert caltopo.clean_name("Flyin_ Floyds (aka Middle Finger Chute)").startswith("Flyin' Floyds")
    assert caltopo.clean_name("Main Goat ChuteMain Goat Chute") == "Main Goat Chute"
    assert caltopo.clean_name("Dieter_s ") == "Dieter's"
    assert caltopo.clean_name("K2") == "K2"


def test_keeps_named_lines_and_not_who_drew_them() -> None:
    (f,) = caltopo.to_features("G1KCA0P", MAP)
    assert f["properties"] == {
        "kind": "unofficial",
        "name": "Faith's Left",
        "osm": "cFaith_s Left ",
        "map": "G1KCA0P",
    }
    assert f["geometry"]["coordinates"] == [[-121.5, 46.94], [-121.501, 46.941]]


def test_reads_weekly_and_keeps_the_file_on_failure(tmp_path: Path) -> None:
    path = tmp_path / "caltopo" / "lines.geojson"
    asked: list[str] = []
    ok = client(MAP, asked)
    assert caltopo.refresh(path, ["G1KCA0P"], ok, now=1000.0)
    assert asked == ["https://caltopo.com/api/v1/map/G1KCA0P/since/0"]
    assert not caltopo.refresh(path, ["G1KCA0P"], ok, now=2000.0) and len(asked) == 1
    before = path.read_text()
    week = 1001.0 + 7 * 86400
    gone = {"status": "error"}
    empty = {"result": {"state": {"features": []}}}
    for bad in (None, gone, empty):
        assert not caltopo.refresh(path, ["G1KCA0P"], client(bad), now=week)
        assert path.read_text() == before
    assert caltopo.refresh(path, ["G1KCA0P"], ok, now=week)
    assert caltopo.refresh(path, ["OTHER1"], ok, now=week)  # another map: at once
    assert not caltopo.refresh(path, [], ok) and not path.exists()


def test_api_serves_them_with_the_ski_map(settings: Settings) -> None:
    api = TestClient(create_app(settings))
    settings.osm_path.parent.mkdir(parents=True)
    settings.osm_path.write_text('{"type":"FeatureCollection","features":[]}')
    first = api.get("/api/osm/ski.geojson")
    assert first.json()["features"] == []
    # Browsers ask again each time, so new runs show on the next load.
    assert first.headers["cache-control"] == "public, no-cache"
    same = {"If-None-Match": first.headers["etag"]}
    assert api.get("/api/osm/ski.geojson", headers=same).status_code == 304
    # The lines arrive after the ski map was first served.
    caltopo.refresh(settings.caltopo_path, ["G1KCA0P"], client(MAP))
    got = api.get("/api/osm/ski.geojson", headers=same).json()
    assert [f["properties"]["name"] for f in got["features"]] == ["Faith's Left"]
    settings.caltopo_path.write_text("broken")
    assert caltopo.with_lines(b"{}", settings.caltopo_path) == b"{}"
    assert json.loads(settings.osm_path.read_text())["features"] == []
