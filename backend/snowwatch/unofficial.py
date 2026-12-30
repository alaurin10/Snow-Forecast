"""Unofficial runs (config/unofficial-runs.geojson, made by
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
# Room for a name, from about zoom 15.5 beside a short chute and 14.5 beside a longer run;
# and how often a very long one has its name again.
NAME_M = 230.0
NAME_MOST_M = 420.0
NAME_EVERY_M = 1200.0
# Down a whole mountain: the map names these along the run itself, zoomed out too.
LONG_M = 2500.0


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


def _length(line: list[list[float]]) -> float:
    k = math.cos(math.radians(line[0][1]))
    return sum(math.hypot((b[0] - a[0]) * k, b[1] - a[1]) for a, b in pairwise(line)) * 111_200


def name_lines(line: list[list[float]], share: float = 0.5) -> list[list[list[float]]]:
    """Lines to write a run's name along, one name at the middle of each: about the point
    `share` of the way down it, so the name lies beside the run. A name needs a line longer
    than itself, which a chute isn't until zoomed right in: it carries on straight past both
    ends alike, and the name overhangs them evenly. A very long run has its name again."""
    ky = 111_200.0
    kx = ky * math.cos(math.radians(line[0][1]))
    x0, y0 = line[0]
    run = [((x - x0) * kx, (y - y0) * ky) for x, y in line]
    whole = sum(math.dist(a, b) for a, b in pairwise(run))
    if not whole:
        return []
    pieces = max(1, round(whole / NAME_EVERY_M))
    middles = [(i + 0.5) / pieces * whole for i in range(pieces)] if pieces > 1 else [share * whole]
    room = max(NAME_M, min(NAME_MOST_M, 1.8 * whole))
    out = []
    for middle in middles:
        half = max(room / 2, min(middle, whole - middle, NAME_EVERY_M / 2))
        part = _part(run, middle - half, middle + half)
        out.append([[round(x / kx + x0, 6), round(y / ky + y0, 6)] for x, y in part])
    return out


def _part(run: list[tuple[float, float]], start: float, end: float) -> list[tuple[float, float]]:
    """A line between two distances along it, carried on straight where they're past its ends."""

    def beyond(
        tip: tuple[float, float], back: tuple[float, float], far: float
    ) -> tuple[float, float]:
        d = math.dist(tip, back) or 1.0
        return (tip[0] + (tip[0] - back[0]) / d * far, tip[1] + (tip[1] - back[1]) / d * far)

    at = [0.0]
    for a, b in pairwise(run):
        at.append(at[-1] + math.dist(a, b))

    def point(d: float) -> tuple[float, float]:
        i = max(1, next((i for i, x in enumerate(at) if x >= d), len(at) - 1))
        t = (d - at[i - 1]) / ((at[i] - at[i - 1]) or 1.0)
        a, b = run[i - 1], run[i]
        return (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)

    whole = at[-1]
    # The way it's heading over its first and last 30 m.
    heading = min(30.0, whole)
    first = beyond(run[0], point(heading), -start) if start < 0 else point(start)
    last = beyond(run[-1], point(whole - heading), end - whole) if end > whole else point(end)
    between = [p for p, d in zip(run, at, strict=True) if start < d < end]
    return [first, *between, last]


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
        same, quiet, share = p.pop("same", None), p.pop("quiet", False), p.pop("at", 0.5)
        twins = [t for t in mapped.get(same, []) if _near(f["geometry"], t["geometry"])]
        for t in twins:
            t["properties"]["twin"] = True
        if twins:
            if p["name"].casefold() != same.casefold():
                p["aka"] = p["name"]
            p |= {"name": same, "difficulty": twins[0]["properties"].get("difficulty", "")}
        if _length(f["geometry"]["coordinates"]) > LONG_M:
            p["long"] = True
        ski["features"].append({**f, "properties": p})
        if quiet or "long" in p:  # runs by one name side by side have it on one of them
            continue
        name = {k: p[k] for k in ("name", "difficulty") if k in p} | {"kind": "unofficial-name"}
        for line in name_lines(f["geometry"]["coordinates"], share):
            shape = {"type": "LineString", "coordinates": line}
            names.append({"type": "Feature", "geometry": shape, "properties": name})
    ski["features"] += names
    return ski
