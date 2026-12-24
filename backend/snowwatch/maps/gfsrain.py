"""What NOAA's GFS says is falling, anywhere in the world at any moment: the rain and snow
where no radar reaches, and the forecast round the world (world.py; docs/RADAR-PLAN.md,
M8).

GFS's 0.25° files (sources/gfs.py) are hourly to 120 h and 3-hourly after. `APCP` is the
water since the last 6-hour mark ("6-9 hour acc" at f009), so an hour's own amount is one
file's less the one before's; the first hour after a mark is the message as it is. Whether
it falls as snow, ice or rain comes from the yes/no fields `CSNOW`, `CICEP`, `CFRZR` and
`CRAIN`: at the hour itself for one hour's amount, else averaged since the mark (then each
is the share of the time it fell). About 0.6 MB an hour of forecast (probed 23 Dec 2026),
kept on disk like the other GRIB messages.
"""

from __future__ import annotations

import logging
import threading
from collections import OrderedDict
from pathlib import Path

import numpy as np

from snowwatch.maps import dataframe, grib
from snowwatch.maps.geomet import Net
from snowwatch.maps.region import Region
from snowwatch.maps.sources import gfs

log = logging.getLogger("snowwatch.precip")

HOUR = 3600
BUCKET_H = 6  # APCP and the averages start again at every 6-hour mark
HOURLY_TO_H = 120
CYCLES = (0, 6, 12, 18)
TRACE = 0.02  # mm/h: with less falling, GFS's type is noise
HELD = 6  # hours kept in memory (each ~12 MB)

Field = tuple[np.ndarray, np.ndarray, np.ndarray]  # rate (mm/h), snow share, mix share
Native = tuple[Field, np.ndarray, np.ndarray]  # the same on GFS's grid, its lats and lons


class GfsRain:
    """One GFS run's precipitation."""

    def __init__(self, net: Net, run: int, cache_dir: Path) -> None:
        self.net = net
        self.run = run
        self.cache_dir = cache_dir
        self._held: OrderedDict[tuple[int, int], Native | None] = OrderedDict()
        self._lock = threading.Lock()

    @classmethod
    def latest(cls, net: Net, now: int, cache_dir: Path) -> GfsRain | None:
        run = gfs.latest_run(net, now, CYCLES)
        return cls(net, run, cache_dir) if run is not None else None

    # ---- GFS's own grid ----------------------------------------------------------------

    def _messages(
        self, lead: int, patterns: list[str]
    ) -> list[tuple[np.ndarray, np.ndarray, np.ndarray] | None]:
        url = gfs.file_url(self.run, lead)
        return [gfs.decode(m) for m in grib.fetch_messages(self.net, url, patterns, self.cache_dir)]

    def _read(self, lead: int, span: int) -> Native | None:
        """The `span` hours ending at `lead` on GFS's grid (and its latitudes and
        longitudes), or None if a file isn't there."""
        mark = (lead - 1) // BUCKET_H * BUCKET_H
        since = f"{mark}-{lead} hour"
        when = f"{lead} hour fcst" if span == 1 else f"{since} ave fcst"
        got, *types = self._messages(
            lead,
            [rf":APCP:surface:{since} acc fcst:"]
            + [rf":{v}:surface:{when}:" for v in ("CSNOW", "CICEP", "CFRZR", "CRAIN")],
        )
        if got is None:
            return None
        water, lats, lons = got
        if lead - span > mark:
            (before,) = self._messages(
                lead - span, [rf":APCP:surface:{mark}-{lead - span} hour acc fcst:"]
            )
            if before is None:
                return None
            water = water - before[0]
        rate = (np.maximum(np.nan_to_num(water, nan=0.0), 0.0) / span).astype(np.float32)
        s, ice, freezing, rain = (
            np.nan_to_num(v[0], nan=0.0).astype(np.float32)
            if v is not None
            else np.zeros(rate.shape, np.float32)
            for v in types
        )
        m = np.maximum(ice, freezing)
        total = s + m + rain
        have = (total > 0) & (rate >= TRACE)
        # Carried across dry ground, so an edge never blends toward a wrong type.
        shares = []
        for part in (s, m):
            share = np.zeros(rate.shape, np.float32)
            np.divide(part, total, out=share, where=have)
            shares.append(dataframe.fill_holes(share, have))
        return (rate, shares[0], shares[1]), lats, lons

    def native(self, lead: int, span: int = 1) -> Native | None:
        key = (lead, span)
        with self._lock:
            if key in self._held:
                self._held.move_to_end(key)
                return self._held[key]
        got = self._read(lead, span)
        with self._lock:
            self._held[key] = got
            while len(self._held) > HELD:
                self._held.popitem(last=False)
            return got

    # ---- On a box ------------------------------------------------------------------------

    def field(self, lead: int, span: int, region: Region) -> Field | None:
        """The mean rate over the `span` hours ending at `lead`, and its types."""
        got = self.native(lead, span)
        if got is None:
            return None
        (rate, snow, mix), lats, lons = got
        a, b, c = (gfs.regrid(v, lats, lons, region) for v in (rate, snow, mix))
        return a, b, c

    def at(self, t: int, region: Region) -> Field | None:
        """What is falling at t, between the hours either side of it (each stands for its
        middle); None beyond the hourly files."""
        lead = (t - self.run + HOUR // 2) // HOUR
        if not 1 <= lead < HOURLY_TO_H:
            return None
        one, two = self.field(lead, 1, region), self.field(lead + 1, 1, region)
        if one is None or two is None:
            return None
        f = (t - (self.run + lead * HOUR - HOUR // 2)) / HOUR
        rate, snow, mix = (x + (y - x) * f for x, y in zip(one, two, strict=True))
        return rate, snow, mix
