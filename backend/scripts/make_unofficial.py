"""Make config/unofficial-runs.geojson: named lines people ski that no trail map shows,
which the API adds to the ski map's file (snowwatch/unofficial.py) and the map draws in pink.

From public CalTopo maps (G1KCA0P: Crystal Mountain), as the JSON their own page reads.
Every named line is kept, without who drew it, and tidied to read well on the map rather
than to match the original (`tidy`): one way down where several laps were drawn, no second
line along a run that's already there, ends that meet the run they come out on, and chutes
in their gullies, stopping where they open out (unofficial_terrain.py). The app
never asks CalTopo: run this by hand to take a map's changes, or to add another map, with
the ski map's file as the app serves it (OpenStreetMap's runs, to tidy against):

    curl -sSLo G1KCA0P.json https://caltopo.com/api/v1/map/G1KCA0P/since/0
    curl -sSLo ski.geojson https://<the site>/api/osm/ski.geojson
    uv run python scripts/make_unofficial.py ../config/unofficial-runs.geojson ski.geojson \
        G1KCA0P.json

Each file is named for its map's id. Give every map's file: the output is made anew. Runs
OpenStreetMap has too go in SAME below, found by drawing the two over each other.
"""

from __future__ import annotations

import json
import math
import re
import sys
from itertools import pairwise
from pathlib import Path
from typing import Any

from unofficial_terrain import chute_end, into_gully, lidar

from snowwatch.osm import simplify

TOLERANCE = 0.00002  # degrees, about 2 m: chutes are narrow
FINE = 0.000005  # about half a metre: as written, with its corners rounded

# Runs OpenStreetMap has too, by our name and its name, compared line by line on 30 Dec 2026.
SAME = {
    "Appliance Store": "Appliance Store",
    "Boxcar": "Boxcar",
    "Brain Damage": "Brain Damage",
    "Chairline Left": "Chairline Left",
    "Chairline Right": "Chairline Right",
    "Damn Fine Forest": "Damn Fine Forest",
    "Divider Chute": "Divider Chute",
    "Frisco": "Frisco",
    "Hourglass": "Hourglass",
    "K2": "K2",
    # OpenStreetMap's Last Scream is another line, 70 m west; this one is its Elevator Shaft.
    "Last Scream": "Elevator Shaft",
    "Lower Niagara's Chute": "Niagaras",
    "Neanderthal Rocks": "Neanderthal",
    "OO Left": "Double Ought's Left",
    "OO Right": "Double Ought's Right",
    "Powder 8s": "Powder 8s",
    "Powder Bowl Lower Field": "Lower Field",
    "Powder Bowl Upper Field": "Upper Field",
    "Rabbit Ears": "Rabbit Ears",
    "Screaming Baby": "Screaming Babies",
    "SE King Right Upper Field": "SE Right",
    "Summit Chute": "Summit Chute",
    "The Doors": "The Doors",
    "Threeway Exit Chute": "Three Way Exit Chute",
    "Throne Chute A": "Hamburger",
    "Watch Out For Livestock": "Watch Out for Livestock",
}


# Lines drawn as several laps, climbs back up and all: the corners (of the simplified line)
# that make one way down, chosen by their heights and OpenStreetMap's line where it has one.
LAPS = {
    "Crystal Myth": [*range(0, 7)],
    "Joe's Badass Shoulder": [*range(12, 17), 9, 10, 11],
    "Little AK": [*range(0, 7)],
    "OO Right": [*range(0, 3), *range(14, 25)],
    "Omas and Opas": [*range(0, 11)],
    "Pinball Face": [0, 1, 2],
    "Queen Elbow": [0, 1, 2, *range(4, 10)],
    "SE Right Lower Field": [*range(0, 3), *range(14, 25)],
    "Snag Chute": [*range(7, 14), 3, 4],
    "The Doors": [*range(0, 6), *range(23, 27)],
}

# Not chutes, though some of their ground is steep: drawn to the end, as is anything longer
# than this (metres).
WHOLE = {
    "Boxcar",
    "Damn Fine Forest",
    "Elizabeth Lake (Run)",
    "SE Right Lower Field",
    "Sparkle Trees",
    "The Doors",
}
LONG = 600.0

# Metres. A line this near another, for this long from either end, is the same track there.
BESIDE = 12.0
SHARED = 15.0
# An end this near a run stops short of it by accident; one this far past it overshot.
SHORT = 25.0
MERGE = 35.0
PAST = 60.0
PAST_MAPPED = 140.0
STEP = 3.0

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


def tidy_end(
    line: Line, mapped: list[Line], ours: list[Line], join: float = SHORT, spare: float = 0.4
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
        if not at or nearest(at[-1], every)[0] > BESIDE:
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
) -> dict[str, Line]:
    """Every line tidied against the mapped runs and those before it: runs OpenStreetMap has
    too (`first`), then the longest, since the short ones branch off the long. `chutes` end
    in the open, wherever that is."""
    out: dict[str, Line] = {}
    for key in sorted(lines, key=lambda k: (k not in first, -length(lines[k]))):
        done = list(out.values())
        line = tidy_end(lines[key], mapped, done, 0 if key in chutes else SHORT)
        # The way in can be most of a chute's line: a traverse along the ridge with its
        # neighbours. Tops stay apart unless they all but touch.
        line = tidy_end(line[::-1], mapped, done, BESIDE, 0.6)[::-1]
        out[key] = smooth(line)
    return out


def to_features(map_id: str, data: dict[str, Any], ski: dict[str, Any]) -> list[dict[str, Any]]:
    """The named lines in one map, tidied, by name."""
    props: dict[str, dict[str, Any]] = {}
    raw: dict[str, list[list[float]]] = {}
    for f in data["result"]["state"]["features"]:
        geometry = f.get("geometry") or {}
        name, aka = clean_name((f.get("properties") or {}).get("title") or "")
        if geometry.get("type") != "LineString" or not name:
            continue
        line = [[round(c[0], 6), round(c[1], 6)] for c in geometry["coordinates"]]
        if len(line) < 2:
            continue
        line = simplify(line, TOLERANCE)
        # Where OpenStreetMap's runs have their id: finds the whole line again.
        key = f"c{f['id']}"
        raw[key] = [line[i] for i in LAPS[name]] if name in LAPS else line
        props[key] = {
            "kind": "unofficial",
            "name": name,
            **({"aka": aka} if aka else {}),
            "osm": key,
            "map": map_id,
            **({"same": SAME[name]} if name in SAME else {}),
        }
    if not raw:
        return []

    # In metres round the map's middle.
    lon0, lat0 = next(iter(raw.values()))[0]
    ky = 111_200.0
    kx = ky * math.cos(math.radians(lat0))

    def metres(line: list[list[float]]) -> Line:
        return [((x - lon0) * kx, (y - lat0) * ky) for x, y in line]

    lines = {k: metres(line) for k, line in raw.items()}
    # OpenStreetMap's runs nearby: not an outline round a bowl, nor one drawn whole here.
    mapped = []
    for f in ski["features"]:
        p, g = f["properties"], f["geometry"]
        if p["kind"] != "run" or p.get("twin") or g["coordinates"][0] == g["coordinates"][-1]:
            continue
        line = metres(g["coordinates"])
        if any(math.hypot(*q) < 10_000 for q in line):
            mapped.append(line)

    def lonlat(x: Any, y: Any) -> tuple[Any, Any]:
        return x / kx + lon0, y / ky + lat0

    xs, ys = zip(*(q for line in lines.values() for q in line), strict=True)
    height = lidar(*lonlat(min(xs) - 50, min(ys) - 50), *lonlat(max(xs) + 50, max(ys) + 50), lonlat)
    chutes = set()
    for k, line in lines.items():
        if props[k]["name"] in WHOLE or length(line) > LONG:
            continue
        lines[k] = into_gully(height, line)
        end = chute_end(height, lines[k])
        if end is not None and end < length(lines[k]):
            lines[k] = cut(lines[k], 0, end)
            chutes.add(k)
    same = {k for k, p in props.items() if "same" in p}
    done = tidy(lines, mapped, same, frozenset(chutes))
    out = [
        {
            "type": "Feature",
            "geometry": {
                "type": "LineString",
                "coordinates": simplify(
                    [[round(x / kx + lon0, 6), round(y / ky + lat0, 6)] for x, y in line], FINE
                ),
            },
            "properties": props[k],
        }
        for k, line in done.items()
    ]
    return sorted(out, key=lambda f: (f["properties"]["name"], f["properties"]["osm"]))


def main(target: str, ski: str, *sources: str) -> None:
    runs = json.loads(Path(ski).read_text())
    features = [
        f for s in sources for f in to_features(Path(s).stem, json.loads(Path(s).read_text()), runs)
    ]
    if not features:
        sys.exit("no named lines in those files")
    # A line each, so a change to one run reads as one in git.
    rows = ",\n".join(json.dumps(f, separators=(",", ":")) for f in features)
    Path(target).write_text(f'{{"type":"FeatureCollection","features":[\n{rows}\n]}}\n')
    print(f"{len(features)} runs")


if __name__ == "__main__":
    main(*sys.argv[1:])
