"""Unofficial runs (config/unofficial-runs.geojson), served with the ski map."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from snowwatch import unofficial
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
        assert set(f["properties"]) - {"aka"} == {"kind", "name", "osm", "map"}
        line = f["geometry"]["coordinates"]
        assert len(line) >= 2
        assert all(-121.52 < x < -121.46 and 46.89 < y < 46.98 for x, y in line)
    # Browsers ask again each time, so new runs show on the next load.
    assert r.headers["cache-control"] == "public, no-cache"
    same = {"If-None-Match": r.headers["etag"]}
    assert api.get("/api/osm/ski.geojson", headers=same).status_code == 304


def run(kind: str, name: str, *at: tuple[float, float], **more: str) -> dict[str, Any]:
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": [list(p) for p in at]},
        "properties": {"kind": kind, "name": name, **more},
    }


def test_a_run_in_both_is_shown_once_by_its_mapped_name_and_grade() -> None:
    osm = [
        run("run", "Screaming Babies", (-121.5, 46.9281), (-121.5, 46.927), difficulty="expert"),
        run("run", "Screaming Babies", (-115.0, 49.0), (-115.0, 49.01), difficulty="easy"),
        run("run", "Queens", (-121.5, 46.928), (-121.49, 46.928), difficulty="easy"),
        run("lift", "K2", (-121.5, 46.928), (-121.49, 46.928)),
    ]
    ours = [
        run(
            "unofficial",
            "Screaming Baby",
            (-121.5001, 46.929),
            (-121.5, 46.926),
            same="Screaming Babies",
        ),
        run("unofficial", "K2", (-121.5, 46.928), (-121.49, 46.928), same="K2"),
        run("unofficial", "Bowl", (-121.5, 46.928), (-121.49, 46.928)),
    ]
    out = unofficial.add({"features": osm}, {"features": ours})["features"]
    # The mapped one steps aside; one of the same name elsewhere, and other runs, don't.
    assert [f["properties"].get("twin", False) for f in out[:4]] == [True, False, False, False]
    baby, k2, bowl = (f["properties"] for f in out[4:])
    assert (baby["name"], baby["difficulty"]) == ("Screaming Babies", "expert")
    assert baby["aka"] == "Screaming Baby"
    # Not mapped (a lift isn't a run), or not the same: as they were.
    assert k2 == {"kind": "unofficial", "name": "K2"}
    assert bowl == {"kind": "unofficial", "name": "Bowl"}
    assert ours[0]["properties"]["same"] == "Screaming Babies"  # the file's own, untouched
