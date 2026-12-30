"""Unofficial runs (config/unofficial-runs.geojson), served with the ski map."""

from __future__ import annotations

from typing import Any

import pytest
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
    first, *rest = r.json()["features"]
    runs = [f for f in rest if f["properties"]["kind"] == "unofficial"]
    assert first["properties"]["kind"] == "hut"
    # Each has a whole line at its own resort, and an id of its own to find it by.
    places = {
        "G1KCA0P": (133, (-121.52, 46.89, -121.46, 46.98), {"Pinball Chute", "Faith's Left"}),
        "4151G2K": (159, (-123.0, 49.98, -122.72, 50.14), {"Krakatoa", "Banana Chute"}),
    }
    # Baker and Shuksan, the North Cascades, Stevens Pass, Snoqualmie Pass, and Rainier with
    # the backcountry by Crystal: each from several maps.
    known = set(places)
    for f in runs:
        if f["properties"]["map"] not in known:
            x, y = f["geometry"]["coordinates"][0]
            areas = ((48, "baker"), (47.6, "stevens"), (47.2, "pass"), (0, "rainier"))
            area = next(area for south, area in areas if y > south)
            f["properties"]["map"] = "cascades" if area == "baker" and x > -121.4 else area
    box = (-121.53, 47.35, -121.27, 47.53)
    places["pass"] = (84, box, {"Hayden's Hallway", "Oyster Couloir", "Holy Diver"})
    box = (-121.82, 46.74, -121.42, 46.97)
    places["rainier"] = (46, box, {"Fuhrer Finger", "Haight-Ashbury", "Cement Basin"})
    box = (-121.88, 48.72, -121.53, 48.91)
    places["baker"] = (115, box, {"Hush Hush", "Coleman Headwall", "Stoneman Couloir"})
    box = (-121.12, 47.71, -120.77, 47.86)
    places["stevens"] = (68, box, {"Highlands Bowl", "Lichtenslot", "Fleur-de-Lis"})
    box = (-121.28, 48.40, -120.58, 48.76)
    places["cascades"] = (27, box, {"Birthday Tour", "Spire Gully", "Quien Sabe Glacier"})
    assert len({f["properties"]["osm"] for f in runs}) == len(runs)
    for where, (count, (west, south, east, north), some) in places.items():
        here = [f for f in runs if f["properties"]["map"] == where]
        assert len(here) == count
        assert some <= {f["properties"]["name"] for f in here}
        for f in here:
            assert set(f["properties"]) - {"aka", "type", "long"} == {"kind", "name", "osm", "map"}
            line = f["geometry"]["coordinates"]
            assert len(line) >= 2
            assert all(west < x < east and south < y < north for x, y in line)
    # Runs by one name side by side (Cowboy Ridge's four) are named once.
    named = [f["properties"]["name"] for f in rest if f["properties"]["kind"] == "unofficial-name"]
    assert named.count("Cowboy Ridge") == 1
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
    baby, k2, bowl = (f["properties"] for f in out[4:7])
    assert [f["properties"]["name"] for f in out[7:]] == ["Screaming Babies", "K2", "Bowl"]
    assert (baby["name"], baby["difficulty"]) == ("Screaming Babies", "expert")
    assert baby["aka"] == "Screaming Baby"
    # Not mapped (a lift isn't a run), or not the same: as they were.
    assert k2 == {"kind": "unofficial", "name": "K2"}
    assert bowl == {"kind": "unofficial", "name": "Bowl"}
    assert ours[0]["properties"]["same"] == "Screaming Babies"  # the file's own, untouched


def test_a_name_lies_beside_its_run_and_overhangs_a_short_one_evenly() -> None:
    def metres(line: list[list[float]]) -> tuple[float, float]:
        return tuple((46.93 - p[1]) * 111_200 for p in (line[0], line[-1]))

    def down(m: float) -> list[list[float]]:
        return [[-121.5, 46.93], [-121.5, 46.93 - m / 111_200]]

    # 110 m: 60 m past each end.
    (short,) = unofficial.name_lines(down(110))
    assert metres(short) == pytest.approx((-60, 170), abs=1)
    # Longer than any name: within the run, about its middle, or about the point given.
    assert metres(*unofficial.name_lines(down(500))) == pytest.approx((0, 500), abs=1)
    assert metres(*unofficial.name_lines(down(500), 0.3)) == pytest.approx((-60, 360), abs=1)
    # A very long one has it again.
    assert len(unofficial.name_lines(down(2600))) == 2
