"""Unofficial runs and named spots (config/unofficial-runs.geojson, made by
scripts/make_unofficial.py) for the Map page, beside OpenStreetMap's runs.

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
from itertools import pairwise
from typing import Any

# How near the two lines come, corner to corner, to be the same run (other resorts have an
# Upper Field too).
NEAR_M = 200.0
# Room for a name from about zoom 16; and how often a long run has its name again.
NAME_M = 230.0
NAME_EVERY_M = 800.0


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


def name_lines(line: list[list[float]]) -> list[list[list[float]]]:
    """Lines to write a run's name along, one name at the middle of each. A name needs a line
    longer than itself, which a chute isn't until zoomed right in: a short one carries on
    straight below the chute, over the open slope. A very long run has its name again."""
    ky = 111_200.0
    kx = ky * math.cos(math.radians(line[0][1]))
    at = [0.0]
    for a, b in pairwise(line):
        at.append(at[-1] + math.hypot((b[0] - a[0]) * kx, (b[1] - a[1]) * ky))
    whole = at[-1]
    if whole < NAME_M:
        # The way it's heading over its last 40 m or so.
        back = [p for p, d in zip(line, at, strict=True) if d <= max(0.0, whole - 40)][-1]
        dx, dy = (line[-1][0] - back[0]) * kx, (line[-1][1] - back[1]) * ky
        far = (NAME_M - whole) / (math.hypot(dx, dy) or 1)
        end = [line[-1][0] + dx * far / kx, line[-1][1] + dy * far / ky]
        return [[*line, [round(v, 6) for v in end]]]
    pieces = max(1, round(whole / NAME_EVERY_M))
    out: list[list[list[float]]] = [[] for _ in range(pieces)]
    for p, d in zip(line, at, strict=True):
        i = min(int(d / whole * pieces), pieces - 1)
        if not out[i] and i:
            out[i - 1].append(p)  # no gap between one piece and the next
        out[i].append(p)
    return [piece for piece in out if len(piece) > 1]


def add(ski: dict[str, Any], unofficial: dict[str, Any]) -> dict[str, Any]:
    """The ski map's features with the unofficial runs after them, each run once, and then
    the lines their names are written along (`unofficial-name`)."""
    mapped: dict[str, list[dict[str, Any]]] = {}
    for f in ski["features"]:
        p = f.get("properties") or {}
        if p.get("kind") == "run" and p.get("name"):
            mapped.setdefault(p["name"], []).append(f)
    names: list[dict[str, Any]] = []
    for f in unofficial["features"]:
        p = dict(f["properties"])
        same, quiet = p.pop("same", None), p.pop("quiet", False)
        twins = [t for t in mapped.get(same, []) if _near(f["geometry"], t["geometry"])]
        for t in twins:
            t["properties"]["twin"] = True
        if twins:
            if p["name"].casefold() != same.casefold():
                p["aka"] = p["name"]
            p |= {"name": same, "difficulty": twins[0]["properties"].get("difficulty", "")}
        ski["features"].append({**f, "properties": p})
        # Spots are named where they are; runs by one name side by side, on one of them.
        if quiet or p["kind"] != "unofficial":
            continue
        name = {k: p[k] for k in ("name", "difficulty") if k in p} | {"kind": "unofficial-name"}
        for line in name_lines(f["geometry"]["coordinates"]):
            shape = {"type": "LineString", "coordinates": line}
            names.append({"type": "Feature", "geometry": shape, "properties": name})
    ski["features"] += names
    return ski
