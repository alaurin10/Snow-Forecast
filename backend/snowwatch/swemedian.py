"""SNOTEL's median snow water by day of the year (the Observed tab's snow station chart).

NRCS's 1991-2020 normals, the median being its official one, are published as one file
per calendar day for every station with a record long enough
(nwcc-apps.sc.egov.usda.gov/awdb/data/WTEQ/DAILY/MED/WTEQ_DAILY_MED_MM-DD.json, inches).
The worker gathers the 366 days into one file a month (they change once a year at most);
a snapshot reads its snow station's row. Snow depth has no daily median there, so the
chart compares snow water.
"""

from __future__ import annotations

import json
import logging
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Protocol

from snowwatch.doc import SnowSeason

log = logging.getLogger(__name__)

URL = "https://nwcc-apps.sc.egov.usda.gov/awdb/data/WTEQ/DAILY/MED/WTEQ_DAILY_MED_{md}.json"
FILE = "wteq-median.json"
MAX_AGE_S = 30 * 86400
IN_TO_MM = 25.4
# The chart's season: 1 Oct to 31 Jul (304 days), the snow year where the median isn't 0.
SEASON_DAYS = 304


class Getter(Protocol):
    def json(self, url: str) -> Any: ...


def days_of_year() -> list[str]:
    """Every calendar day, "MM-DD", 29 Feb included (a leap year's)."""
    d = date(2024, 1, 1)
    return [(d + timedelta(days=i)).strftime("%m-%d") for i in range(366)]


def refresh(folder: Path, get: Getter, now: float | None = None) -> bool:
    """Gather the 366 days into `folder`/wteq-median.json unless it's under a month old.
    A day that fails leaves the old file alone; returns whether a new one was written."""
    path = folder / FILE
    t = time.time() if now is None else now
    if path.exists() and t - path.stat().st_mtime < MAX_AGE_S:
        return False
    table: dict[str, dict[str, float]] = {}
    for md in days_of_year():
        try:
            day = get.json(URL.format(md=md))
        except Exception:
            log.warning("swe median %s: not fetched", md)
            return False
        for triplet, vals in (day or {}).items():
            v = vals[0] if isinstance(vals, list) and vals else None
            if isinstance(v, int | float):
                table.setdefault(triplet, {})[md] = round(float(v) * IN_TO_MM, 1)
    if not table:
        return False
    folder.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(table, separators=(",", ":")))
    tmp.replace(path)
    return True


def read_station(folder: Path, triplet: str) -> dict[str, float] | None:
    """A station's median by "MM-DD" (mm), or None."""
    path = folder / FILE
    try:
        row = json.loads(path.read_text()).get(triplet)
    except (OSError, ValueError):
        return None
    return row or None


def season_start(today: date) -> date:
    """1 Oct of the snow year `today` is in."""
    return date(today.year if today.month >= 10 else today.year - 1, 10, 1)


def season(
    today: date, daily: list[tuple[str, float | None]], median: dict[str, float] | None
) -> SnowSeason | None:
    """This season's snow water by day to `today` (from the station's daily rows, date and
    mm) beside the median for every day of the season. None without a median."""
    if not median:
        return None
    start = season_start(today)
    days = [start + timedelta(days=i) for i in range(SEASON_DAYS)]
    by = dict(daily)
    upto = (today - start).days + 1
    swe = [by.get(d.isoformat()) for d in days[:upto]]
    med = [median.get(d.strftime("%m-%d")) for d in days]
    if not any(v is not None for v in swe):
        return None
    return SnowSeason(start=start.isoformat(), swe_mm=swe, median_mm=med)
