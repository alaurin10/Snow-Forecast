"""Unofficial runs (config/unofficial-runs.geojson, made by scripts/make_unofficial.py) for
the Map page, beside OpenStreetMap's.

Some runs are in both: OpenStreetMap often has a short stroke where the other line follows
the whole run. Those say so (`same`: the name OpenStreetMap has it by), and are shown once:
the whole line takes the mapped run's name and difficulty (its own name goes in `aka`), and
the mapped one is marked `twin`, which the map leaves out while unofficial runs are on.
Matched each time, by name and place, so a run OpenStreetMap drops or renames just goes back
to being unofficial.
"""

from __future__ import annotations

import math
from collections.abc import Iterator
from typing import Any

# How near the two lines come, corner to corner, to be the same run (other resorts have an
# Upper Field too).
NEAR_M = 200.0


def _points(geometry: dict[str, Any]) -> Iterator[tuple[float, float]]:
    lines = geometry["coordinates"]
    for line in [lines] if geometry["type"] == "LineString" else lines:
        for lon, lat, *_ in line:
            yield lon, lat


def _near(a: dict[str, Any], b: dict[str, Any]) -> bool:
    k = math.cos(math.radians(next(_points(a))[1]))
    return any(
        math.hypot((x - u) * k, y - v) * 111_200 <= NEAR_M
        for x, y in _points(a)
        for u, v in _points(b)
    )


def add(ski: dict[str, Any], unofficial: dict[str, Any]) -> dict[str, Any]:
    """The ski map's features with the unofficial runs after them, each run once."""
    mapped: dict[str, list[dict[str, Any]]] = {}
    for f in ski["features"]:
        p = f.get("properties") or {}
        if p.get("kind") == "run" and p.get("name"):
            mapped.setdefault(p["name"], []).append(f)
    for f in unofficial["features"]:
        p = dict(f["properties"])
        same = p.pop("same", None)
        twins = [t for t in mapped.get(same, []) if _near(f["geometry"], t["geometry"])]
        for t in twins:
            t["properties"]["twin"] = True
        if twins:
            if p["name"].casefold() != same.casefold():
                p["aka"] = p["name"]
            p |= {"name": same, "difficulty": twins[0]["properties"].get("difficulty", "")}
        ski["features"].append({**f, "properties": p})
    return ski
