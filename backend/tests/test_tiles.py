"""The map's tile and label-font cache, and the ski runs, lifts and peaks from OpenStreetMap."""

from __future__ import annotations

import io
import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from PIL import Image

from snowwatch.api.app import create_app
from snowwatch.settings import Settings


def png(color: tuple[int, int, int], w: int, h: int) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), color).save(buf, "PNG")
    return buf.getvalue()


# ---- Map tile cache -------------------------------------------------------------


def test_tile_cache_fetches_once_repairs_esri_and_prunes(tmp_path: Path) -> None:
    import httpx

    from snowwatch.tiles import TileCache, prune

    calls: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        calls.append(str(req.url))
        if "arcgisonline" in str(req.url):
            im = Image.new("RGB", (256, 256), (100, 100, 100))
            for i in range(256):
                im.putpixel((i, 255), (240, 240, 240))  # the light edge
                im.putpixel((255, i), (240, 240, 240))
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=95)
            return httpx.Response(
                200, content=buf.getvalue(), headers={"content-type": "image/jpeg"}
            )
        if "/9/0/0" in str(req.url):
            return httpx.Response(404)
        return httpx.Response(
            200, content=png((1, 2, 3), 4, 4), headers={"content-type": "image/png"}
        )

    cache = TileCache(tmp_path, "test", httpx.Client(transport=httpx.MockTransport(answer)))
    first = cache.get("otm", 5, 3, 4)
    again = cache.get("otm", 5, 3, 4)
    assert first is not None and again == first and len(calls) == 1
    assert "opentopomap.org/5/3/4.png" in calls[0]

    esri = cache.get("esri", 6, 10, 22)
    assert esri is not None and esri[1] == "image/jpeg"
    im = Image.open(io.BytesIO(esri[0])).convert("RGB")
    assert abs(im.getpixel((10, 255))[0] - 100) < 12  # the edge now matches the tile
    assert abs(im.getpixel((255, 10))[0] - 100) < 12
    assert "/tile/6/22/10" in calls[-1]  # Esri wants z/y/x

    assert cache.get("otm", 9, 0, 0) is None  # upstream has none
    assert cache.get("nope", 1, 0, 0) is None
    assert cache.get("otm", 3, 8, 0) is None  # off the world
    assert cache.get("otm", 18, 0, 0) is None  # beyond its zoom

    assert prune(tmp_path, now=time.time() + 100 * 86400) == 2
    assert not any(p.is_file() for p in tmp_path.rglob("*"))


def test_label_tiles_follow_the_tilejson_and_are_vector(tmp_path: Path) -> None:
    import httpx

    from snowwatch import tiles
    from snowwatch.tiles import VECTOR, TileCache

    calls: list[str] = []
    release = {"v": "20261201_000000_pt", "up": True}

    def answer(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        calls.append(url)
        if url == "https://tiles.openfreemap.org/planet":
            if not release["up"]:
                return httpx.Response(503)
            tpl = f"https://tiles.openfreemap.org/planet/{release['v']}/{{z}}/{{x}}/{{y}}.pbf"
            return httpx.Response(200, json={"tiles": [tpl]})
        if url.endswith(".pbf"):
            return httpx.Response(200, content=b"\x1a\x02pbf", headers={"content-type": VECTOR})
        return httpx.Response(404)

    cache = TileCache(tmp_path, "test", httpx.Client(transport=httpx.MockTransport(answer)))
    got = cache.get("labels", 10, 166, 358)
    assert got == (b"\x1a\x02pbf", VECTOR)
    assert calls[-1] == "https://tiles.openfreemap.org/planet/20261201_000000_pt/10/166/358.pbf"
    # The TileJSON is asked once a day, not for every tile.
    cache.get("labels", 10, 166, 359)
    assert sum(c.endswith("/planet") for c in calls) == 1
    # A new release a day later; a TileJSON that doesn't answer keeps the last URL.
    release["v"] = "20261208_000000_pt"
    with cache._guard:
        cache._templates["labels"] = (time.time() - 25 * 3600, cache._templates["labels"][1])
    cache.get("labels", 10, 167, 358)
    assert "/20261208_000000_pt/10/167/358.pbf" in calls[-1]
    release["up"] = False
    with cache._guard:
        cache._templates["labels"] = (time.time() - 25 * 3600, cache._templates["labels"][1])
    cache.get("labels", 10, 167, 359)
    assert "/20261208_000000_pt/10/167/359.pbf" in calls[-1]
    assert cache.get("labels", 15, 0, 0) is None  # beyond its zooms
    assert "satlabels" not in tiles.UPSTREAMS  # Esri's labels, with county lines, are gone


def test_tiles_upstream_stands_in_for_every_tile_host(
    tmp_path: Path, settings: Settings, monkeypatch: Any
) -> None:
    """TILES_UPSTREAM (the e2e tests' stand-in): every proxied tile comes from that one
    server, at /{layer}/{z}/{x}/{y}, and nothing goes to the real hosts."""
    from datetime import date

    import httpx
    import numpy as np

    from snowwatch.maps.tiles_render import elevation
    from snowwatch.tiles import VECTOR, TileCache, gibs_tile

    calls: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        url = str(req.url)
        calls.append(url)
        if "/labels/" in url:
            return httpx.Response(200, content=b"", headers={"content-type": VECTOR})
        # Terrarium: 133 × 256 + 220 − 32768 = 1,500 m.
        color = (133, 220, 0) if "/dem/" in url else (232, 232, 228)
        return httpx.Response(
            200, content=png(color, 256, 256), headers={"content-type": "image/png"}
        )

    stand_in = "http://127.0.0.1:8039"
    client = httpx.Client(transport=httpx.MockTransport(answer))
    cache = TileCache(tmp_path, "test", client, upstream=stand_in + "/")
    got = cache.get("otm", 5, 3, 4)
    assert got is not None and got[1] == "image/png"
    assert calls[-1] == f"{stand_in}/otm/5/3/4"
    got = cache.get("esri", 6, 10, 22)
    assert got is not None and got[1] == "image/jpeg"
    assert calls[-1] == f"{stand_in}/esri/6/10/22"  # z/x/y, whatever the real host wants
    assert cache.get("labels", 10, 166, 358) == (b"", VECTOR)  # no TileJSON asked
    assert calls[-1] == f"{stand_in}/labels/10/166/358"
    viirs = "VIIRS_NOAA20_CorrectedReflectance_TrueColor"
    assert gibs_tile(cache, viirs, "2026-11-04", 5, 3, 4, today=date(2026, 11, 5)) is not None
    assert calls[-1] == f"{stand_in}/gibs/{viirs}/2026-11-04/5/3/4"
    assert np.allclose(elevation(cache, 9, 80, 180), 1500)
    assert calls[-1] == f"{stand_in}/dem/9/80/180"
    assert len(calls) == 5 and all(c.startswith(stand_in + "/") for c in calls)
    assert cache.get("otm", 5, 3, 4) is not None and len(calls) == 5  # cached as ever

    # Unset (production), the real hosts.
    real = TileCache(tmp_path / "real", "test", client)
    assert real.url("dem/9/80/180", "https://tiles.mapterhorn.com/9/80/180.webp") == (
        "https://tiles.mapterhorn.com/9/80/180.webp"
    )
    assert Settings(_env_file=None).tiles_upstream == ""
    monkeypatch.setenv("TILES_UPSTREAM", stand_in + "/")
    assert Settings(_env_file=None).tiles_upstream == stand_in

    # The API's tile cache uses the setting.
    asked: list[str] = []

    def through_status(
        self: TileCache, path: Path, url: str, *args: Any
    ) -> tuple[bytes | None, int]:
        asked.append(url)
        return b"png", 200

    monkeypatch.setattr(TileCache, "through_status", through_status)
    app = create_app(settings.model_copy(update={"tiles_upstream": stand_in}))
    assert TestClient(app).get("/api/tiles/otm/5/3/4.png").status_code == 200
    assert asked == [f"{stand_in}/otm/5/3/4"]


def test_api_serves_cached_tiles(settings: Settings, monkeypatch: Any) -> None:
    from snowwatch.tiles import TileCache

    monkeypatch.setattr(
        TileCache,
        "get",
        lambda self, layer, z, x, y: {
            "otm": (b"png", "image/png"),
            "labels": (b"pbf", "application/x-protobuf"),
        }.get(layer),
    )
    client = TestClient(create_app(settings))
    r = client.get("/api/tiles/otm/5/3/4.png")
    assert r.status_code == 200 and r.content == b"png"
    assert "max-age" in r.headers["cache-control"]
    r = client.get("/api/tiles/labels/5/3/4.pbf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/x-protobuf"
    assert client.get("/api/tiles/nope/5/3/4.png").status_code == 404


# ---- Ski runs, lifts and peaks (OpenStreetMap) -------------------------------------


OVERPASS_SAMPLE = {
    "elements": [
        {
            "type": "way",
            "id": 1,
            "tags": {
                "piste:type": "downhill",
                "piste:difficulty": "advanced",
                "name": "Upper International",
            },
            "geometry": [{"lat": 47.44, "lon": -121.44}, {"lat": 47.445, "lon": -121.445}],
        },
        {
            "type": "way",
            "id": 2,
            "tags": {"piste:type": "skitour", "piste:name": "Slot Couloir"},
            "geometry": [{"lat": 47.46, "lon": -121.41}, {"lat": 47.465, "lon": -121.415}],
        },
        {
            "type": "way",
            "id": 3,
            "tags": {"aerialway": "chair_lift", "name": "Edelweiss"},
            "geometry": [{"lat": 47.44, "lon": -121.44}, {"lat": 47.442, "lon": -121.441}],
        },
        {
            "type": "way",
            "id": 4,
            "tags": {"aerialway": "station"},
            "geometry": [{"lat": 1, "lon": 1}] * 2,
        },
        {
            "type": "way",
            "id": 5,
            "tags": {"piste:type": "ice_skate"},
            "geometry": [{"lat": 1, "lon": 1}] * 2,
        },
        {
            "type": "node",
            "id": 6,
            "lat": 47.46,
            "lon": -121.41,
            "tags": {"natural": "peak", "name": "Snoqualmie Mountain", "ele": "2,014 m"},
        },
        {
            "type": "node",
            "id": 7,
            "lat": 47.45,
            "lon": -121.42,
            "tags": {"natural": "peak", "name": "Guye Peak"},
        },
        {
            "type": "way",
            "id": 1,
            "tags": {"piste:type": "downhill"},
            "geometry": [{"lat": 1, "lon": 1}] * 2,
        },
    ]
}


def test_osm_to_geojson_keeps_runs_lifts_and_peaks() -> None:
    from snowwatch.osm import ISO_MAX, to_geojson

    fc = to_geojson(OVERPASS_SAMPLE["elements"])
    props = [f["properties"] for f in fc["features"]]
    assert [p["kind"] for p in props] == ["run", "run", "lift", "peak", "peak"]
    assert props[0] == {
        "kind": "run",
        "type": "downhill",
        "difficulty": "advanced",
        "name": "Upper International",
        "osm": "w1",
    }
    assert props[1]["name"] == "Slot Couloir" and props[1]["type"] == "skitour"
    assert props[3] == {"kind": "peak", "name": "Snoqualmie Mountain", "ele": 2014, "iso": ISO_MAX}
    assert "ele" not in props[4]
    assert fc["features"][0]["geometry"]["coordinates"][0] == [-121.44, 47.44]


def test_osm_refresh_falls_back_and_keeps_fresh_files(tmp_path: Path) -> None:
    import httpx

    from snowwatch import osm

    hits: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        hits.append(req.url.host)
        if req.url.host == "overpass-api.de":
            return httpx.Response(504)
        if req.url.host == "maps.mail.ru":
            # Timed out: Overpass still answers 200, with a remark and no data.
            return httpx.Response(
                200, json={"elements": [], "remark": "runtime error: Query timed out"}
            )
        assert b"piste" in req.content
        return httpx.Response(200, json=OVERPASS_SAMPLE)

    client = httpx.Client(transport=httpx.MockTransport(answer))
    path = tmp_path / "osm" / "ski.geojson"
    pts = [(47.42, -121.42)]
    assert osm.refresh(path, pts, client, now=1000.0, pause=0)
    assert hits == ["overpass-api.de", "maps.mail.ru", "overpass.private.coffee"]
    assert len(json.loads(path.read_text())["features"]) == 5
    # Fresh and same locations: no new request.
    assert not osm.refresh(path, pts, client, now=1000.0 + 3600, pause=0)
    assert len(hits) == 3
    # New locations (one query each), or a week later: fetch again.
    hits.clear()
    two = [*pts, (50.06, -122.95)]
    assert osm.refresh(path, two, client, now=2000.0, pause=0)
    assert len(hits) == 6
    assert osm.refresh(path, two, client, now=2000.0 + 8 * 86400, pause=0)

    def down(req: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    # Overpass down: the old file stays.
    dead = httpx.Client(transport=httpx.MockTransport(down))
    assert not osm.refresh(path, pts, dead, force=True, pause=0)
    assert path.exists()


def test_osm_refresh_retries_an_empty_file_sooner(tmp_path: Path) -> None:
    import httpx

    from snowwatch import osm

    def empty(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"elements": []})

    client = httpx.Client(transport=httpx.MockTransport(empty))
    path = tmp_path / "ski.geojson"
    pts = [(47.42, -121.42)]
    assert osm.refresh(path, pts, client, now=1000.0, pause=0)
    assert not osm.refresh(path, pts, client, now=1000.0 + 3600, pause=0)
    assert osm.refresh(path, pts, client, now=1000.0 + 7 * 3600, pause=0)


def test_api_serves_ski_map_and_glyphs(settings: Settings, monkeypatch: Any) -> None:
    from snowwatch import tiles

    client = TestClient(create_app(settings))
    assert client.get("/api/osm/ski.geojson").status_code == 503
    settings.osm_path.parent.mkdir(parents=True)
    settings.osm_path.write_text('{"type":"FeatureCollection","features":[]}')
    r = client.get("/api/osm/ski.geojson")
    assert r.status_code == 200
    assert {f["properties"]["kind"] for f in r.json()["features"]} == {
        "unofficial",
        "unofficial-name",
        "unofficial-spot",
    }

    monkeypatch.setattr(
        tiles, "glyphs", lambda cache, stack, rng: b"pbf" if stack == "Open Sans Semibold" else None
    )
    import snowwatch.api.app as app_mod

    monkeypatch.setattr(app_mod, "glyphs", tiles.glyphs)
    assert client.get("/api/glyphs/Open Sans Semibold/0-255.pbf").content == b"pbf"
    assert client.get("/api/glyphs/Comic Sans/0-255.pbf").status_code == 404


def test_glyph_names_are_checked(tmp_path: Path) -> None:
    import httpx

    from snowwatch.tiles import TileCache, glyphs

    def answer(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=b"font")

    cache = TileCache(tmp_path, "t", httpx.Client(transport=httpx.MockTransport(answer)))
    assert glyphs(cache, "Open Sans Semibold", "0-255") == b"font"
    assert (tmp_path / "glyphs" / "Open_Sans_Semibold" / "0-255.pbf").exists()
    assert glyphs(cache, "../../etc", "0-255") is None
    assert glyphs(cache, "Open Sans Semibold", "../x") is None
    assert glyphs(cache, "Open Sans Semibold", "65280-65535") == b"font"
    for made_up in ("0-1", "1-256", "256-512", "00-255", "65536-65791"):
        assert glyphs(cache, "Open Sans Semibold", made_up) is None


def test_tiles_leave_no_locks_behind(tmp_path: Path) -> None:
    import httpx

    from snowwatch.tiles import TileCache

    asked: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(str(req.url))
        if len(asked) == 2:
            return httpx.Response(404)
        if len(asked) == 3:
            raise httpx.ConnectError("offline")
        return httpx.Response(200, content=b"tile", headers={"content-type": "image/png"})

    cache = TileCache(tmp_path, "t", httpx.Client(transport=httpx.MockTransport(answer)))
    assert cache.get("otm", 10, 1, 1) == (b"tile", "image/png")  # new
    assert cache.get("otm", 10, 1, 1) == (b"tile", "image/png")  # saved
    assert cache.get("otm", 10, 1, 2) is None  # missing
    assert cache.get("otm", 10, 1, 3) is None  # no answer
    assert len(asked) == 3 and cache._locks == {}


def test_full_cache_serves_but_stops_storing(tmp_path: Path) -> None:
    import httpx

    from snowwatch.tiles import TileCache

    tile = png((9, 9, 9), 64, 64)

    def answer(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=tile, headers={"content-type": "image/png"})

    client = httpx.Client(transport=httpx.MockTransport(answer))
    cache = TileCache(tmp_path, "t", client, max_bytes=len(tile) + 10)
    assert cache.get("otm", 5, 1, 1) is not None
    assert cache.get("otm", 5, 1, 2) is not None  # served...
    assert cache.cached("otm", 5, 1, 1) and not cache.cached("otm", 5, 1, 2)  # ...not kept


def test_oversized_upstream_answers_are_refused(tmp_path: Path) -> None:
    import httpx

    from snowwatch.tiles import MAX_TILE_BYTES, TileCache

    def answer(req: httpx.Request) -> httpx.Response:
        body = b"x" * (MAX_TILE_BYTES + 1)
        return httpx.Response(200, content=body, headers={"content-type": "image/png"})

    cache = TileCache(tmp_path, "t", httpx.Client(transport=httpx.MockTransport(answer)))
    assert cache.get("otm", 5, 1, 1) is None


def test_prune_removes_least_recently_used_beyond_the_cap(tmp_path: Path) -> None:
    import os

    from snowwatch.tiles import prune

    now = time.time()
    for i in range(10):
        p = tmp_path / "otm" / "5" / str(i) / "0"
        p.parent.mkdir(parents=True)
        p.write_bytes(b"x" * 100)
        os.utime(p, (now - 1000 + i, now - 1000 + i))  # tile 0 is the oldest
    assert prune(tmp_path, now=now, max_bytes=500) == 6  # down to 90% of the cap
    left = sorted(int(p.parent.name) for p in tmp_path.rglob("*") if p.is_file())
    assert left == [6, 7, 8, 9]
    assert not (tmp_path / "otm" / "5" / "0").exists()  # empty folders go too


def test_tile_misses_are_rate_limited(settings: Settings, monkeypatch: Any) -> None:
    from snowwatch.api import ratelimit
    from snowwatch.tiles import TileCache

    monkeypatch.setattr(ratelimit, "now", lambda: 1000.0)  # no refill during the test
    monkeypatch.setattr(TileCache, "cached", lambda self, layer, z, x, y: False)
    monkeypatch.setattr(TileCache, "get", lambda self, layer, z, x, y: (b"png", "image/png"))
    client = TestClient(create_app(settings))
    codes = [client.get(f"/api/tiles/otm/10/{i}/0.png").status_code for i in range(310)]
    assert codes.count(200) == 300 and codes[-1] == 429
    # Fonts not kept yet count towards the same limit.
    assert client.get("/api/glyphs/Noto Sans Regular/0-255.pbf").status_code == 429
    assert client.get("/api/glyphs/Noto Sans Regular/0-1.pbf").status_code == 404


def test_osm_to_geojson_keeps_mountain_features() -> None:
    from snowwatch.osm import to_geojson

    def g(*pts: tuple[float, float]) -> list[dict[str, float]]:
        return [{"lat": la, "lon": lo} for la, lo in pts]

    els = [
        {
            "type": "node",
            "id": 1,
            "lat": 50.1,
            "lon": -122.9,
            "tags": {"tourism": "alpine_hut", "name": "Himmelsbach Hut", "ele": "1880"},
        },
        # A hut mapped as a building: its middle.
        {
            "type": "way",
            "id": 2,
            "tags": {"tourism": "wilderness_hut", "name": "Cabin"},
            "geometry": g((50.0, -123.0), (50.0, -122.998), (50.002, -122.998), (50.0, -123.0)),
        },
        {
            "type": "node",
            "id": 3,
            "lat": 50.2,
            "lon": -122.8,
            "tags": {"amenity": "shelter", "shelter_type": "picnic_shelter", "name": "Picnic"},
        },
        {"type": "node", "id": 4, "lat": 50.2, "lon": -122.8, "tags": {"amenity": "shelter"}},
        {
            "type": "node",
            "id": 5,
            "lat": 50.21,
            "lon": -122.81,
            "tags": {"amenity": "shelter", "shelter_type": "basic_hut"},
        },
        {
            "type": "node",
            "id": 6,
            "lat": 50.3,
            "lon": -122.7,
            "tags": {"highway": "trailhead", "name": "Rainbow Lake trailhead"},
        },
        {
            "type": "node",
            "id": 7,
            "lat": 50.4,
            "lon": -122.6,
            "tags": {"mountain_pass": "yes", "name": "Singing Pass", "ele": "1650 m"},
        },
        {
            "type": "way",
            "id": 8,
            "tags": {"natural": "cliff"},
            "geometry": g((50.0, -122.0), (50.00001, -121.9995), (50.0, -121.999)),
        },
        {
            "type": "way",
            "id": 9,
            "tags": {
                "natural": "glacier",
                "name": "Small Glacier",
                "glacier:type": "cirque",
                "wikipedia": "en:Small Glacier",
            },
            "geometry": g((50.0, -122.0), (50.0, -121.99), (50.01, -121.99), (50.0, -122.0)),
        },
        # A glacier in pieces: two outer ways that join into one ring, and a hole.
        {
            "type": "relation",
            "id": 10,
            "tags": {"natural": "glacier", "name": "Big Glacier"},
            "members": [
                {"type": "way", "role": "outer", "geometry": g((50.0, -121.0), (50.0, -120.9))},
                {
                    "type": "way",
                    "role": "outer",
                    "geometry": g((50.1, -120.9), (50.1, -121.0), (50.0, -121.0)),
                },
                {"type": "way", "role": "outer", "geometry": g((50.0, -120.9), (50.1, -120.9))},
                {
                    "type": "way",
                    "role": "inner",
                    "geometry": g(
                        (50.04, -120.96), (50.04, -120.94), (50.06, -120.94), (50.04, -120.96)
                    ),
                },
            ],
        },
        {
            "type": "relation",
            "id": 11,
            "tags": {"route": "ski", "name": "Spearhead Traverse"},
            "members": [
                {"type": "way", "role": "", "geometry": g((50.0, -122.9), (50.01, -122.89))},
                {"type": "way", "role": "", "geometry": g((50.01, -122.89), (50.02, -122.88))},
                {"type": "node", "role": "", "lat": 50.0, "lon": -122.9},
            ],
        },
        # A glacier whose outline the query cut off: nothing to draw.
        {
            "type": "relation",
            "id": 12,
            "tags": {"natural": "glacier"},
            "members": [{"type": "way", "role": "outer", "geometry": g((1, 1), (1, 2))}],
        },
    ]
    fc = to_geojson(els)
    by = [(f["properties"]["kind"], f["properties"].get("name")) for f in fc["features"]]
    assert by == [
        ("hut", "Himmelsbach Hut"),
        ("hut", "Cabin"),
        ("hut", ""),
        ("trailhead", "Rainbow Lake trailhead"),
        ("pass", "Singing Pass"),
        ("cliff", ""),
        ("glacier", "Small Glacier"),
        ("glacier", "Big Glacier"),
        ("route", "Spearhead Traverse"),
    ]
    # Huts, passes and glaciers keep their OpenStreetMap id, so the map can link to them.
    ids = [f["properties"].get("osm") for f in fc["features"]]
    assert ids == ["n1", "w2", "n5", "n6", "n7", None, "w9", "r10", "r11"]
    f = fc["features"]
    assert f[0]["properties"] == {
        "kind": "hut",
        "type": "alpine_hut",
        "name": "Himmelsbach Hut",
        "osm": "n1",
        "ele": 1880,
    }
    assert f[1]["geometry"]["coordinates"] == pytest.approx([-122.998667, 50.000667])
    assert f[2]["properties"]["type"] == "shelter"
    assert f[4]["properties"]["ele"] == 1650
    # The cliff's middle point is within a metre of the line: simplified away.
    assert len(f[5]["geometry"]["coordinates"]) == 2
    big = f[7]["geometry"]
    assert big["type"] == "MultiPolygon" and len(big["coordinates"]) == 1
    outer, hole = big["coordinates"][0]
    assert outer[0] == outer[-1] and len(outer) == 5
    assert hole[0] == [-120.96, 50.04]
    route = f[8]
    assert route["geometry"]["type"] == "MultiLineString"
    assert len(route["geometry"]["coordinates"]) == 2
    assert route["properties"]["type"] == "skitour"
    assert route["properties"]["osm"] == "r11"
    # What mappers say of a glacier comes along.
    assert f[6]["properties"] == {
        "kind": "glacier",
        "name": "Small Glacier",
        "osm": "w9",
        "type": "cirque",
        "wikipedia": "en:Small Glacier",
    }


def test_osm_rings_and_simplify() -> None:
    from snowwatch.osm import rings, simplify

    # Ways in any order and direction close into one ring.
    r = rings([[[0, 0], [1, 0]], [[1, 1], [1, 0]], [[0, 1], [1, 1]], [[0, 0], [0, 1]]])
    assert len(r) == 1 and r[0][0] == r[0][-1] and len(r[0]) == 5
    assert rings([[[0, 0], [1, 0]]]) == []
    line = [[0.0, 50.0], [0.001, 50.0], [0.002, 50.0], [0.003, 50.001]]
    assert simplify(line) == [[0.0, 50.0], [0.002, 50.0], [0.003, 50.001]]


def test_osm_query_asks_for_the_new_features() -> None:
    from snowwatch.osm import query

    q = query([(50.0, -123.0, 50.3, -122.7)])
    assert '"tourism"~"^(alpine_hut|wilderness_hut)$"' in q
    assert 'relation["route"~"^(ski|piste)$"]' in q
    assert q.count("out tags geom;") == 1 and q.endswith("out geom;")


def test_peaks_get_their_isolation_and_old_files_get_it_without_a_fetch(tmp_path: Path) -> None:
    import httpx

    from snowwatch import osm

    def peak(name: str, lon: float, lat: float, ele: str | None) -> dict[str, Any]:
        tags = {"natural": "peak", "name": name} | ({"ele": ele} if ele else {})
        return {"type": "node", "id": hash(name) % 10**6, "lat": lat, "lon": lon, "tags": tags}

    fc = osm.to_geojson(
        [
            peak("Big", -121.40, 47.40, "2100"),
            peak("Shoulder", -121.40, 47.41, "1900"),  # ~1.1 km from Big
            peak("Far", -121.00, 47.40, "1800"),  # ~30 km from Big
            peak("Nameless height", -121.30, 47.40, None),
        ]
    )
    iso = {f["properties"]["name"]: f["properties"]["iso"] for f in fc["features"]}
    assert iso["Big"] == osm.ISO_MAX and iso["Nameless height"] == 0
    assert 1.0 <= iso["Shoulder"] <= 1.2 and 29 <= iso["Far"] <= 31

    # A fresh file from before isolation is updated in place, with no Overpass call.
    path = tmp_path / "ski.geojson"
    for f in fc["features"]:
        f["properties"].pop("iso")
    path.write_text(json.dumps(fc))
    pts = [(47.4, -121.4)]
    key = json.dumps({"v": osm.QUERY_VERSION, "boxes": osm.boxes(pts)})
    path.with_suffix(".meta.json").write_text(json.dumps({"key": key, "at": 1000.0, "features": 4}))
    dead = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert osm.refresh(path, pts, dead, now=1000.0 + 60, pause=0)
    assert all("iso" in f["properties"] for f in json.loads(path.read_text())["features"])
    assert not osm.refresh(path, pts, dead, now=1000.0 + 120, pause=0)  # nothing more to do
