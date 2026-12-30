"""Make config/unofficial-runs.geojson: named lines people ski that no trail map shows,
which the API adds to the ski map's file (snowwatch/unofficial.py) and the map draws in pink.

From public CalTopo maps (G1KCA0P: Crystal Mountain), as the JSON their own page reads.
Every named line is kept, simplified by about 2 m, without who drew it. The app never
asks CalTopo: run this by hand to take a map's changes, or to add another map:

    curl -sSLo G1KCA0P.json https://caltopo.com/api/v1/map/G1KCA0P/since/0
    uv run python scripts/make_unofficial.py ../config/unofficial-runs.geojson G1KCA0P.json

Each file is named for its map's id. Give every map's file: the output is made anew. Runs
OpenStreetMap has too go in SAME below, found by drawing the two over each other.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

from snowwatch.osm import simplify

TOLERANCE = 0.00002  # degrees, about 2 m: chutes are narrow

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
    "The Doors (aka Tree Run)": "The Doors",
    "Threeway Exit Chute (aka Threeway Notch)": "Three Way Exit Chute",
    "Throne Chute A": "Hamburger",
    "Watch Out For Livestock (aka Livestock)": "Watch Out for Livestock",
}


def clean_name(title: str) -> str:
    """A line's name: "Faith_s Left" is "Faith's Left" (apostrophes were lost on the way into
    CalTopo), and a name pasted twice over is said once."""
    name = " ".join(title.replace("_", "'").split())
    twice = re.fullmatch(r"(.{4,}?) ?\1", name)
    return twice[1] if twice else name


def to_features(map_id: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """The named lines in one map, by name."""
    out: list[dict[str, Any]] = []
    for f in data["result"]["state"]["features"]:
        geometry = f.get("geometry") or {}
        name = clean_name((f.get("properties") or {}).get("title") or "")
        if geometry.get("type") != "LineString" or not name:
            continue
        line = [[round(c[0], 6), round(c[1], 6)] for c in geometry["coordinates"]]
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
                    "osm": f"c{f['id']}",
                    "map": map_id,
                    **({"same": SAME[name]} if name in SAME else {}),
                },
            }
        )
    return sorted(out, key=lambda f: (f["properties"]["name"], f["properties"]["osm"]))


def main(target: str, *sources: str) -> None:
    features = [
        f for s in sources for f in to_features(Path(s).stem, json.loads(Path(s).read_text()))
    ]
    if not features:
        sys.exit("no named lines in those files")
    # A line each, so a change to one run reads as one in git.
    rows = ",\n".join(json.dumps(f, separators=(",", ":")) for f in features)
    Path(target).write_text(f'{{"type":"FeatureCollection","features":[\n{rows}\n]}}\n')
    print(f"{len(features)} runs")


if __name__ == "__main__":
    main(*sys.argv[1:])
