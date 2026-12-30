"""Unofficial runs (named lines people ski that no trail map shows) from public CalTopo
maps, for the Map page.

`map.caltopo_maps` in config/forecast.yaml lists the maps by the id in their link
(caltopo.com/m/G1KCA0P). The worker reads each once a week, or when the list changes, and
keeps every named line in `data/caltopo/lines.geojson`; the API serves them in the ski
map's file, beside OpenStreetMap's runs (`with_lines`). The lines belong to whoever drew
them, so they are fetched, never kept in this repository. Who drew each line isn't kept.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import httpx

from snowwatch.osm import MAX_AGE_S, simplify

log = logging.getLogger("snowwatch.caltopo")

# What CalTopo's own page reads a public map from.
URL = "https://caltopo.com/api/v1/map/{id}/since/0"
# Simplify by about 2 m: chutes are narrow.
TOLERANCE = 0.00002


def clean_name(title: str) -> str:
    """A line's name: "Faith_s Left" is "Faith's Left" (apostrophes are lost on the way into
    CalTopo), and a name pasted twice over is said once."""
    name = " ".join(title.replace("_", "'").split())
    twice = re.fullmatch(r"(.{4,}?) ?\1", name)
    return twice[1] if twice else name


def to_features(map_id: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """The named lines in one map, as CalTopo's API gives it."""
    out: list[dict[str, Any]] = []
    for f in data["result"]["state"]["features"]:
        geometry = f.get("geometry") or {}
        name = clean_name((f.get("properties") or {}).get("title") or "")
        if geometry.get("type") != "LineString" or not name:
            continue
        line = [[round(c[0], 6), round(c[1], 6)] for c in geometry.get("coordinates") or []]
        if len(line) < 2:
            continue
        out.append(
            {
                "type": "Feature",
                "geometry": {"type": "LineString", "coordinates": simplify(line, TOLERANCE)},
                "properties": {
                    "kind": "unofficial",
                    "name": name,
                    # Where OpenStreetMap's runs have their id: finds the whole line again.
                    "osm": f"c{f.get('id', len(out))}",
                    "map": map_id,
                },
            }
        )
    return out


def refresh(
    path: Path,
    maps: Sequence[str],
    client: httpx.Client,
    *,
    now: float | None = None,
    force: bool = False,
) -> bool:
    """Read the maps again if the file is missing, a week old or for other maps. Returns
    whether it wrote a new file. Keeps the old one if CalTopo fails; no maps, no file."""
    if not maps:
        path.unlink(missing_ok=True)
        return False
    now = now or time.time()
    try:
        old = json.loads(path.read_text())
        if not force and old["maps"] == list(maps) and now - old["at"] < MAX_AGE_S:
            return False
    except (OSError, ValueError, KeyError, TypeError):
        pass
    features: list[dict[str, Any]] = []
    for map_id in maps:
        try:
            r = client.get(URL.format(id=map_id), timeout=60)
            r.raise_for_status()
            got = to_features(map_id, r.json())
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError, IndexError) as e:
            log.warning("caltopo map %s failed, keeping the old file: %s", map_id, e)
            return False
        if not got:
            log.warning("caltopo map %s has no named lines, keeping the old file", map_id)
            return False
        features.extend(got)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    out = {"type": "FeatureCollection", "maps": list(maps), "at": now, "features": features}
    tmp.write_text(json.dumps(out, separators=(",", ":")))
    tmp.replace(path)
    log.info("caltopo: %d unofficial runs", len(features))
    return True


def with_lines(ski: bytes, path: Path) -> bytes:
    """The ski map's file with the unofficial runs added; as it was if there are none."""
    try:
        lines = json.loads(path.read_text())["features"]
        fc = json.loads(ski)
        fc["features"].extend(lines)
    except FileNotFoundError:
        return ski
    except (OSError, ValueError, KeyError, TypeError) as e:
        log.warning("unofficial runs left out: %s", e)
        return ski
    return json.dumps(fc, separators=(",", ":")).encode()
