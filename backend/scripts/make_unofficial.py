"""Make config/unofficial-runs.geojson: named lines people ski that no trail map shows,
which the API adds to the ski map's file (snowwatch/unofficial.py) and the map draws in pink.

From public CalTopo maps (unofficial_maps.py), as the JSON their own page reads. Every named
run is kept, without who drew it, and tidied to read well on the map rather
than to match the original (`tidy`): one way down where several laps were drawn, no second
line along a run that's already there, ends that meet the run they come out on, and chutes
in their gullies, stopping where they open out (unofficial_terrain.py). The app
never asks CalTopo: run this by hand to take a map's changes, or to add another map, with
the ski map's file as the app serves it (OpenStreetMap's runs, to tidy against):

    curl -sSLo G1KCA0P.json https://caltopo.com/api/v1/map/G1KCA0P/since/0
    curl -sSLo ski.geojson https://<the site>/api/osm/ski.geojson
    uv run python scripts/make_unofficial.py ../config/unofficial-runs.geojson ski.geojson \
        G1KCA0P.json 4151G2K.json 5D8D.json N44A.json 4APDE.json J4AD.json 1C95.json UV93K.json

Each file is named for its map's id. Give every map's file, in this order: the output is made
anew, and where two maps have a run the first keeps it.
"""

from __future__ import annotations

import json
import math
import re
import sys
from collections.abc import Iterator, Sequence
from difflib import SequenceMatcher
from itertools import pairwise
from pathlib import Path
from typing import Any

import numpy as np
from unofficial_maps import MAPS, Source
from unofficial_terrain import Height, chute_end, into_gully, lidar

from snowwatch.osm import simplify

TOLERANCE = 0.00002  # degrees, about 2 m: chutes are narrow
FINE = 0.000005  # about half a metre: as written, with its corners rounded

# Metres. Anything longer isn't a chute.
LONG = 600.0
# A line this near another, for this long from either end, is the same track there.
BESIDE = 12.0
SHARED = 15.0
# An end this near a run stops short of it by accident; one this far past it overshot.
SHORT = 25.0
MERGE = 35.0
PAST = 60.0
PAST_MAPPED = 140.0
STEP = 3.0
# Half the stretch a name is written along, and the room it likes beside it.
NAME_HALF = 60.0
NAME_ROOM = 35.0

Pt = tuple[float, float]
Line = list[Pt]


def clean_name(title: str) -> tuple[str, str]:
    """A line's name, and its other one: "Billy_s Chute (aka Billy Goat Chute)" is "Billy's
    Chute" and "Billy Goat Chute" (apostrophes were lost on the way into CalTopo, and both
    are too long to write along a chute). A name pasted twice over is said once."""
    name = " ".join(title.replace("_", "'").split())
    if twice := re.fullmatch(r"(.{4,}?) ?\1", name):
        name = twice[1]
    aka = re.fullmatch(r"(.+?) \(aka (.+)\)", name)
    return (aka[1], aka[2]) if aka else (name, "")


def length(line: Line) -> float:
    return sum(math.dist(a, b) for a, b in pairwise(line))


def cut(line: Line, start: float, end: float) -> Line:
    """The part of a line between two distances along it."""
    out: Line = []
    at = 0.0
    for a, b in pairwise(line):
        d = math.dist(a, b)
        if d and at + d >= start and at <= end:
            for s in (max(start, at), min(end, at + d)):
                t = (s - at) / d
                p = (a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t)
                if not out or math.dist(out[-1], p) > 0.5:
                    out.append(p)
        at += d
    return out


def smooth(line: Line, rounds: int = 2) -> Line:
    """Corners rounded off (Chaikin's way), so a line reads as a run and its name fits along
    it. A corner is cut no more than 15 m from itself; the ends stay."""
    for _ in range(rounds):
        out = [line[0]]
        for i, (a, b) in enumerate(pairwise(line)):
            d = math.dist(a, b)
            t = min(0.25, 15 / d) if d else 0.25
            for at, end in ((t, i == 0), (1 - t, i == len(line) - 2)):
                if not end:
                    out.append((a[0] + (b[0] - a[0]) * at, a[1] + (b[1] - a[1]) * at))
        line = [*out, line[-1]]
    return line


def nearest(p: Pt, lines: list[Line]) -> tuple[float, Pt]:
    """How far the nearest of the lines is, and where on it."""
    best = (math.inf, p)
    for line in lines:
        for a, b in pairwise(line):
            dx, dy = b[0] - a[0], b[1] - a[1]
            n = dx * dx + dy * dy
            t = max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n)) if n else 0.0
            q = (a[0] + dx * t, a[1] + dy * t)
            best = min(best, (math.dist(p, q), q))
    return best


def turn(a: Pt, b: Pt, c: Pt) -> float:
    """Degrees turned at `b` on the way from `a` to `c`."""
    d = math.atan2(c[1] - b[1], c[0] - b[0]) - math.atan2(b[1] - a[1], b[0] - a[0])
    return abs(math.degrees(math.remainder(d, math.tau)))


def crossings(line: Line, lines: list[Line]) -> list[float]:
    """How far along a line it crosses the others."""
    out = []
    at = 0.0
    for a, b in pairwise(line):
        r = (b[0] - a[0], b[1] - a[1])
        for other in lines:
            for c, d in pairwise(other):
                s = (d[0] - c[0], d[1] - c[1])
                den = r[0] * s[1] - r[1] * s[0]
                if not den:
                    continue
                t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
                u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
                if 0 <= t <= 1 and 0 <= u <= 1:
                    out.append(at + t * math.dist(a, b))
        at += math.dist(a, b)
    return out


def nearby(line: Line, lines: list[Line], margin: float = 60.0) -> list[Line]:
    """The lines that come anywhere near this one, by their boxes: the rest can't matter."""
    x0, y0 = (min(p[i] for p in line) - margin for i in (0, 1))
    x1, y1 = (max(p[i] for p in line) + margin for i in (0, 1))
    return [
        o
        for o in lines
        if min(p[0] for p in o) <= x1
        and max(p[0] for p in o) >= x0
        and min(p[1] for p in o) <= y1
        and max(p[1] for p in o) >= y0
    ]


def points(line: Line, step: float = 8.0) -> Line:
    """Points along a line, at most `step` metres apart."""
    out = [line[0]]
    for a, b in pairwise(line):
        n = max(1, math.ceil(math.dist(a, b) / step))
        out += [
            (a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(1, n + 1)
        ]
    return out


def share_along(line: Line, other: Line, within: float) -> float:
    """The share of a line that lies this near another."""
    at = points(line)
    return sum(nearest(p, [other])[0] <= within for p in at) / len(at)


def alike(a: str, b: str) -> bool:
    """The same name, near enough: "The Bushwhip" and "Bushwip (closed)"."""
    x, y = (
        re.sub(r"[^a-z0-9]", "", re.sub(r"\(.*?\)|\bthe\b|\bmount\b", "", n.lower())).rstrip("s")
        for n in (a, b)
    )
    return bool(x and y) and SequenceMatcher(None, x, y).ratio() > 0.8


def name_at(line: Line, others: list[Line]) -> float:
    """How far along a run (0 to 1) its name reads best: where the run is straight, with room
    beside it, and near the middle."""
    whole = length(line)
    n = max(2, round(whole / 12))
    at = [cut(line, 0, whole * i / n)[-1] if i else line[0] for i in range(n + 1)]
    bends = [0.0, *(turn(a, b, c) for a, b, c in zip(at, at[1:], at[2:], strict=False)), 0.0]
    room = (
        [min(nearest(p, others)[0], NAME_ROOM) / NAME_ROOM for p in at] if others else [1] * len(at)
    )
    near = max(1, round(min(NAME_HALF, whole / 2) / whole * n))

    def cost(share: float) -> float:
        i = round(share * n)
        part = slice(max(0, i - near), i + near + 1)
        crowded = 1 - sum(room[part]) / len(room[part])
        return sum(bends[part]) / 60 + 2.5 * crowded + 3 * abs(share - 0.5)

    # A short one's name covers all of it, wherever it's centred.
    reach = 0.32 if whole > 4 * NAME_HALF else 0.15
    shares = [round(0.5 + reach * i / 8, 3) for i in range(-8, 9)]
    return min(shares, key=lambda x: (round(cost(x), 2), abs(x - 0.5)))


def from_top(height: Height, line: Line) -> Line:
    """The way down of a line drawn as a tour (its top first): from its highest point, on the
    longer side of it, and no further than its lowest if it climbs out again."""

    def heights(line: Line) -> tuple[Line, np.ndarray]:
        at = points(line, 15)
        return at, height(*(np.array(v) for v in zip(*at, strict=True)))

    at, z = heights(line)
    top = int(z.argmax())
    if z[top] > z[0] + 20:
        x, whole = length(at[: top + 1]), length(line)
        line = cut(line, x, whole) if x < whole / 2 else cut(line, 0, x)[::-1]
        at, z = heights(line)
    low = int(z.argmin())
    return cut(line, 0, length(at[: low + 1])) if z[-1] > z[low] + 40 else line


def is_mapped(name: str, line: Line, mapped: list[tuple[str, Line]]) -> bool:
    """Whether OpenStreetMap has this run: one by a like name within 80 m, or runs it lies
    along by whatever name (it may have it in pieces)."""
    near = [(other, run) for other, run in mapped if nearby(line, [run], 80)]
    at = points(line, 20)
    if any(alike(name, n) and min(nearest(p, [run])[0] for p in at) < 80 for n, run in near):
        return True
    on = sum(nearest(p, [run for _, run in near])[0] <= 15 for p in at)
    return on > 0.7 * len(at)


def tidy_end(
    line: Line,
    mapped: list[Line],
    ours: list[Line],
    join: float = SHORT,
    spare: float = 0.4,
    beside: float = BESIDE,
) -> Line:
    """A line whose far end meets the run it comes out on: the stretch along that run goes,
    or what's past it, or the gap before it is closed (`join`: gaps up to this). No more than
    the `spare` share of the line goes."""
    whole = length(line)
    room = spare * whole
    every = mapped + ours
    past = [
        x
        for lines, most in ((mapped, PAST_MAPPED), (ours, PAST))
        for x in crossings(line, lines)
        if 0.5 < whole - x <= min(most, room)
    ]
    if past:
        line = cut(line, 0, min(past))
        room -= whole - min(past)
        whole = min(past)
    shared = 0.0
    while shared < whole:
        at = cut(line, max(0.0, whole - shared - 1), whole - shared)
        if not at or nearest(at[-1], every)[0] > beside:
            break
        shared += STEP
    if SHARED <= shared <= room:
        # Onto the other run a little further along, as skiers merge, not square across.
        ahead = cut(line, 0, whole - shared + min(shared, MERGE))[-1]
        return [*cut(line, 0, whole - shared), nearest(ahead, every)[1]]
    gap, to = nearest(line[-1], every)
    return [*line, to] if 0.5 < gap <= join and turn(line[-2], line[-1], to) <= 60 else line


def tidy(
    lines: dict[str, Line],
    mapped: list[Line],
    first: set[str],
    chutes: frozenset[str] = frozenset(),
    beside: float = BESIDE,
) -> dict[str, Line]:
    """Every line tidied against the mapped runs and those before it: runs OpenStreetMap has
    too (`first`), then the longest, since the short ones branch off the long. `chutes` end
    in the open, wherever that is."""
    out: dict[str, Line] = {}
    for key in sorted(lines, key=lambda k: (k not in first, -length(lines[k]))):
        near = nearby(lines[key], mapped)
        done = nearby(lines[key], list(out.values()))
        line = tidy_end(lines[key], near, done, 0 if key in chutes else SHORT, beside=beside)
        # The way in can be most of a chute's line: a traverse along the ridge with its
        # neighbours. Tops stay apart unless they all but touch.
        line = tidy_end(line[::-1], near, done, BESIDE, 0.6, beside)[::-1]
        out[key] = smooth(line)
    return out


def read(
    source: Source, map_id: str, data: dict[str, Any]
) -> Iterator[tuple[dict[str, Any], list[list[float]]]]:
    """A map's runs: each one's properties and its line."""
    features = data["result"]["state"]["features"]
    folder = {f["id"]: (f.get("properties") or {}).get("title") for f in features}
    for f in features:
        p, geometry = f.get("properties") or {}, f.get("geometry") or {}
        name, aka = clean_name(p.get("title") or "")
        name = source.rename.get(name, name)
        kind = geometry.get("type")
        where = folder.get(p.get("folderId"))
        if not name or (source.folders is not None and where not in source.folders):
            continue
        if source.skip and source.skip.search(name):
            continue
        if source.box:
            at = geometry.get("coordinates") or [0, 0]
            x, y = (at[0] if kind == "LineString" else at)[:2]
            west, south, east, north = source.box
            if not (west < x < east and south < y < north):
                continue
        aka = source.aka.get(name, aka)
        props = {"kind": "unofficial", "name": name, **({"aka": aka} if aka else {})}
        # Where OpenStreetMap's runs have their id: finds the whole line again.
        props |= {"osm": f"c{f['id']}", "map": map_id}
        if source.folders and source.folders[where] and name not in source.in_bounds:
            props["type"] = source.folders[where]
        elif source.sort:
            props["type"] = source.sort
        if kind == "LineString" and len(geometry["coordinates"]) > 1:
            if source.only is not None and name not in source.only:
                continue
            if not (p.get("pattern") or "").startswith(source.pattern):
                continue
            if source.colours is not None and p.get("stroke") not in source.colours:
                continue
            line = [[round(c[0], 6), round(c[1], 6)] for c in geometry["coordinates"]]
            line = simplify(line, TOLERANCE)
            if name in source.laps:
                line = [line[i] for i in source.laps[name]]
            if name in source.same:
                props["same"] = source.same[name]
            yield props, line


def to_features(
    map_id: str, data: dict[str, Any], ski: dict[str, Any], before: Sequence[dict[str, Any]] = ()
) -> list[dict[str, Any]]:
    """The runs in one map, tidied, by name. Those taken from other maps
    `before` it count as mapped: the first to have a run keeps it."""
    source = MAPS.get(map_id, Source())
    props: dict[str, dict[str, Any]] = {}
    raw: dict[str, list[list[float]]] = {}
    taken = {f["properties"]["osm"] for f in before}
    for p, line in read(source, map_id, data):
        if p["osm"] in taken:  # one map copied from another: its lines keep their ids
            p["osm"] += f"-{map_id}"
        props[p["osm"]], raw[p["osm"]] = p, line
    if not raw:
        return []

    # In metres round the map's first line.
    lon0, lat0 = next(iter(raw.values()))[0]
    ky = 111_200.0
    kx = ky * math.cos(math.radians(lat0))

    def metres(line: list[list[float]]) -> Line:
        return [((x - lon0) * kx, (y - lat0) * ky) for x, y in line]

    def lonlat(x: Any, y: Any) -> tuple[Any, Any]:
        return x / kx + lon0, y / ky + lat0

    lines = {k: metres(line) for k, line in raw.items()}
    # OpenStreetMap's runs nearby, but those drawn whole here.
    drawn = set(source.same.values())
    runs: list[tuple[str, Line]] = []
    for f in ski["features"]:
        p, g = f["properties"], f["geometry"]
        if p["kind"] != "run" or p.get("twin") or p["name"] in drawn:
            continue
        line = metres(g["coordinates"])
        if any(math.hypot(*q) < 25_000 for q in line):
            runs.append((p["name"], line))
    for f in before:
        if f["geometry"]["type"] == "LineString":
            line = metres(f["geometry"]["coordinates"])
            if any(math.hypot(*q) < 25_000 for q in line):
                runs.append((f["properties"]["name"], line))
    if source.new_only:
        for k in list(lines):
            name = props[k]["name"]
            if name not in source.distinct and is_mapped(name, lines[k], runs):
                del lines[k]
    # The same run drawn twice.
    for k in sorted(lines, key=lambda k: length(lines[k])) if source.new_only else []:
        twin = [o for o in lines if o != k and props[o]["name"] == props[k]["name"]]
        if any(share_along(lines[k], lines[o], 25) > 0.6 for o in twin):
            del lines[k]
    lines = {k: line for k, line in lines.items() if length(line) >= source.shortest}

    height = lidar(lonlat)
    chutes = set()
    for k, line in lines.items():
        # Drawn from the top, whichever way it came.
        ends = height(*(np.array(v) for v in zip(line[0], line[-1], strict=True)))
        if ends[1] > ends[0] + 3:
            lines[k] = line = line[::-1]
        if source.from_top:
            lines[k] = line = from_top(height, line)
        name = props[k]["name"]
        whole = name in source.whole or (source.whole_words and source.whole_words.search(name))
        if props[k].get("type") == "backcountry" and source.backcountry_chutes:
            whole = not source.backcountry_chutes.search(name)
        if whole or length(line) > LONG:
            continue
        lines[k] = into_gully(height, line, source.aside)
        end = chute_end(height, lines[k])
        if end is not None and end < length(lines[k]):
            lines[k] = cut(lines[k], 0, end)
            chutes.add(k)
    # An outline round a bowl is no run to meet.
    mapped = [line for _, line in runs if line[0] != line[-1]]
    same = {k for k, p in props.items() if "same" in p}
    done = tidy(lines, mapped, same, frozenset(chutes), source.beside)
    # Runs by one name side by side have it on the longest.
    for k, line in done.items():
        others = (o for o in done if o != k and props[o]["name"] == props[k]["name"])
        if any(
            (length(done[o]), o) > (length(line), k) and nearby(line, [done[o]], 1000)
            for o in others
        ):
            props[k]["quiet"] = True

    # Where along each its name reads best, if not at the middle.
    other_runs = [line for _, line in runs]
    for k, line in done.items():
        rest = [o for n, o in done.items() if n != k]
        if (at := name_at(line, nearby(line, other_runs + rest))) != 0.5:
            props[k]["at"] = at

    def feature(k: str, kind: str, coordinates: Any) -> dict[str, Any]:
        shape = {"type": kind, "coordinates": coordinates}
        return {"type": "Feature", "geometry": shape, "properties": props[k]}

    def written(line: Line) -> list[list[float]]:
        return [[round(v, 6) for v in lonlat(*p)] for p in line]

    out = [feature(k, "LineString", simplify(written(line), FINE)) for k, line in done.items()]

    def order(f: dict[str, Any]) -> tuple[str, str, str]:
        p = f["properties"]
        return p["kind"], p["name"], p["osm"]

    return sorted(out, key=order)


def main(target: str, ski: str, *sources: str) -> None:
    runs = json.loads(Path(ski).read_text())
    features: list[dict[str, Any]] = []
    for s in sources:
        features += to_features(Path(s).stem, json.loads(Path(s).read_text()), runs, features)
    if not features:
        sys.exit("no named lines in those files")
    # A line each, so a change to one run reads as one in git.
    rows = ",\n".join(json.dumps(f, separators=(",", ":")) for f in features)
    Path(target).write_text(f'{{"type":"FeatureCollection","features":[\n{rows}\n]}}\n')
    print(f"{len(features)} runs")


if __name__ == "__main__":
    main(*sys.argv[1:])
