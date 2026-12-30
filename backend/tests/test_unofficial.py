"""Unofficial runs (config/unofficial-runs.geojson), served with the ski map."""

from __future__ import annotations

from fastapi.testclient import TestClient

from snowwatch.api.app import create_app
from snowwatch.settings import Settings


def test_api_serves_the_unofficial_runs_with_the_ski_map(settings: Settings) -> None:
    api = TestClient(create_app(settings))
    hut = '{"type":"Feature","geometry":null,"properties":{"kind":"hut","name":"A"}}'
    settings.osm_path.parent.mkdir(parents=True)
    settings.osm_path.write_text(f'{{"type":"FeatureCollection","features":[{hut}]}}')
    r = api.get("/api/osm/ski.geojson")
    first, *runs = r.json()["features"]
    assert first["properties"]["kind"] == "hut"
    assert len(runs) == 133
    names = {f["properties"]["name"] for f in runs}
    assert {"Pinball Chute", "Faith's Left", "Main Goat Chute"} <= names
    # Each has a whole line at Crystal, and an id of its own to find it by.
    assert len({f["properties"]["osm"] for f in runs}) == len(runs)
    for f in runs:
        assert set(f["properties"]) == {"kind", "name", "osm", "map"}
        line = f["geometry"]["coordinates"]
        assert len(line) >= 2
        assert all(-121.52 < x < -121.46 and 46.89 < y < 46.98 for x, y in line)
    # Browsers ask again each time, so new runs show on the next load.
    assert r.headers["cache-control"] == "public, no-cache"
    same = {"If-None-Match": r.headers["etag"]}
    assert api.get("/api/osm/ski.geojson", headers=same).status_code == 304
