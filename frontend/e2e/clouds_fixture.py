"""Made-up cloud answers for the e2e server (e2e/serve.sh): the captured fixtures predate
the cloud requests, so locations had no cloud profile (`sky`) and spots one flat deck.

`answer(start, days)` is a clouds response as Open-Meteo gives it, hourly from `start`:
a low deck whose base and top rise and fall over the days (and clears now and then),
mid cloud building ahead of it, and high cloud that comes and goes, all at the standard
heights of the pressure levels, with the model's own low, mid and high cover to match.

Run as a script, it copies a fixture folder and adds each location's clouds answer (and
the blend's older past days, which the captures also predate):
python clouds_fixture.py SRC DST (the copy is rebuilt from, so the locations get a sky).
"""

from __future__ import annotations

import gzip
import json
import math
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

DAY = 86400
# Heights of the standard atmosphere's pressure levels (m).
STD = {1000: 110, 950: 540, 925: 760, 900: 990, 850: 1460, 800: 1950, 750: 2470, 700: 3010}
STD |= {650: 3590, 600: 4210, 500: 5570, 400: 7190, 300: 9160}


def cover(p: int, h: float) -> float:
    """Level `p`'s cover (%) at hour `h` from the start."""
    z = STD[p]
    base = 1300 + 500 * math.sin(2 * math.pi * h / 40)  # the deck's base, metres
    depth = 700 + 400 * math.sin(2 * math.pi * h / 27)
    deck = 90 * max(0.0, math.sin(2 * math.pi * h / 60) + 0.35)  # clears now and then
    low = min(95.0, deck) if base <= z <= base + depth else 0.0
    mid = 70 * max(0.0, math.sin(2 * math.pi * (h + 10) / 60)) if 3500 <= z <= 5600 else 0.0
    high = 100 * max(0.0, math.sin(2 * math.pi * h / 33)) if z >= 7000 else 0.0
    return round(max(low, mid, high), 1)


def answer(start: int, days: int) -> dict[str, Any]:
    times = [start + k * 3600 for k in range(days * 24)]
    hourly: dict[str, list[float | int]] = {"time": times}
    for p, z in STD.items():
        hourly[f"geopotential_height_{p}hPa"] = [z] * len(times)
        hourly[f"cloud_cover_{p}hPa"] = [cover(p, k) for k in range(len(times))]

    def most(lo: float, hi: float) -> list[float]:
        levels = [p for p, z in STD.items() if lo <= z < hi]
        return [max(hourly[f"cloud_cover_{p}hPa"][k] for p in levels) for k in range(len(times))]

    hourly["cloud_cover_low"] = most(0, 3000)
    hourly["cloud_cover_mid"] = most(3000, 8000)
    hourly["cloud_cover_high"] = most(8000, 99999)
    return {"timezone": "UTC", "utc_offset_seconds": 0, "hourly": hourly}


def main(src: Path, dst: Path) -> None:
    shutil.copytree(src, dst)
    meta = json.loads((src / "meta.json").read_text())
    start = int(datetime.fromisoformat(meta["captured_at"]).timestamp()) // DAY * DAY
    body = gzip.compress(json.dumps(answer(start, 10)).encode())
    for loc in meta["locations"]:
        folder = dst / loc["id"]
        if folder.is_dir() and not (folder / "clouds.json.gz").exists():
            (folder / "clouds.json.gz").write_bytes(body)
        # The blend's older past days (the Observed tab's last 7 days): the captures
        # predate them, so the captured blend three days earlier stands in.
        blend = folder / "blend.json.gz"
        if blend.exists() and not (folder / "blend_before.json.gz").exists():
            older = json.loads(gzip.decompress(blend.read_bytes()))
            for point in older if isinstance(older, list) else [older]:
                point.pop("daily", None)
                point["hourly"]["time"] = [t - 3 * DAY for t in point["hourly"]["time"]]
            (folder / "blend_before.json.gz").write_bytes(gzip.compress(json.dumps(older).encode()))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
