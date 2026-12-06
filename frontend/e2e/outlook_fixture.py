"""A made-up pressure outlook for the e2e tests (e2e/serve.sh): the file the worker keeps
(snowwatch/outlook.py), over southern British Columbia and Washington, GEFS's from 15 to
35 days ahead every 12 hours, then CFS's daily to 60, so a spot's air pressure runs on
past its forecast.

Usage: python outlook_fixture.py FOLDER
"""

from __future__ import annotations

import math
import sys
import time
from pathlib import Path

import numpy as np

from snowwatch import outlook

DAY = 86400


def main(folder: Path) -> None:
    run = int(time.time()) // DAY * DAY
    gefs = range(outlook.FIRST_H, outlook.GEFS_LAST_H + 1, outlook.STEP_H)
    cfs = range(outlook.GEFS_LAST_H + outlook.CFS_STEP_H, outlook.LAST_H + 1, outlook.CFS_STEP_H)
    times = [run + h * 3600 for h in [*gefs, *cfs]]
    lats = np.arange(56.0, 43.5, -1.0)
    lons = np.arange(-126.0, -114.5, 1.0)
    means = [
        np.full((lats.size, lons.size), 1014 + 4 * math.sin(2 * math.pi * k / 10), np.float32)
        for k in range(len(times))
    ]
    sds = [np.full_like(m, 4.0 + 0.1 * k) for k, m in enumerate(means)]
    folder.mkdir(parents=True, exist_ok=True)
    long_from = run + cfs[0] * 3600
    outlook.save(outlook.path_for(folder, run), run, times, lats, lons, means, sds, long_from)


if __name__ == "__main__":
    main(Path(sys.argv[1]))
