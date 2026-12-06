"""The map past 10 days (docs/OPEN-METEO-PLAN.md, milestone 4B): NOAA's GFS at 0.25°,
from its GRIB2 files on AWS, for both countries where Canada's models (GDPS, 240 h) and
NBM (264 h) have stopped, out to 384 h.

What the files hold (probed 27 and 28 Nov 2026, the 00z runs): the 0.25° files are
3-hourly from 240 h to 384 h (`f246` … `f384`), each with an `.idx`. Past 240 h every
6-hour file has `APCP` over the 6 hours to it, `CSNOW` (categorical snow) averaged over
them, `TCDC` (entire atmosphere) averaged over them, and `TMP` at 2 m and `HGT` at the
0 °C isotherm at the hour. There's no `ASNOW` in the 0.25° files: snow water is `APCP`
× the 6-hour `CSNOW` (the share of the six hours with snow). The surface height (`HGT`
at the ground) moves the 2 m temperature to sea level like Canada's models.

The 0 °C isotherm's height is metres above sea level, and 0 where the whole column is
below freezing (probed 28 Nov 2026: 0 at the median of points colder than -10 °C at 2 m,
~420 m below their ground). Less the forecast's `snow_level_offset_m`, as the location
pages take a model's freezing level, it is the snow level for the snow by elevation past
10 days (terrain_totals.far_bins).

A whole file is ~540 MB, so only single messages are fetched by byte range (grib.py):
`APCP` 0.37 MB, `CSNOW` 0.03 MB, `TMP` 0.87 MB, `TCDC` 0.89 MB, `HGT` 0.9 MB each, cached
on disk like NBM's. GFS is a 25 km model, so its values are put on the region's grid by
bilinear interpolation between its points (grib.on_region's nearest cell would draw
25 km squares). Days 11–16 are a rough guide, and its softness is honest.

Bucket: noaa-gfs-bdp-pds (NOAA Open Data Dissemination), free, no key.
"""

from __future__ import annotations

import logging
import math
import threading
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING

import numpy as np

from snowwatch.maps import grib
from snowwatch.maps.blend import kinds_from_parts
from snowwatch.maps.geomet import Net
from snowwatch.maps.region import WORLD, Region

if TYPE_CHECKING:
    from snowwatch.config import SlrBand

log = logging.getLogger("snowwatch.precip")

BUCKET = "https://noaa-gfs-bdp-pds.s3.amazonaws.com"
HOUR = 3600
LAST_H = 384
STEP_H = 6  # the 6-hour sums and averages this uses
KELVIN = 273.15


def file_url(run: int, fhour: int, res: str = "0p25") -> str:
    """A run's file: the 0.25° grid, or `res` "0p50" (the pressure layer's: a quarter the
    size, and sea-level pressure has no finer detail to lose)."""
    d = datetime.fromtimestamp(run, UTC)
    return f"{BUCKET}/gfs.{d:%Y%m%d}/{d:%H}/atmos/gfs.t{d:%H}z.pgrb2.{res}.f{fhour:03d}"


def latest_run(
    net: Net, now: int, cycles: Iterable[int] = (0, 12), res: str = "0p25"
) -> int | None:
    """The newest run at one of these UTC hours whose last file is published."""
    hours = {int(c) % 24 for c in cycles}
    top = now - now % HOUR
    for back in range(0, 72):
        run = top - back * HOUR
        if datetime.fromtimestamp(run, UTC).hour not in hours:
            continue
        if net.get(file_url(run, LAST_H, res) + ".idx") is not None:
            return run
    return None


# Passes of a 1-2-1 smoother over the 0.5° sea-level pressure before it's drawn. Taking the
# pressure down to sea level under high ground is guesswork, and over the mountains it
# leaves small, made-up wiggles in the isobars; weather maps smooth them out.
MSL_SMOOTH_PASSES = 3


def msl_hpa(
    net: Net, run: int, fhour: int, region: Region, cache_dir: Path | None = None
) -> np.ndarray | None:
    """The sea-level pressure (hPa) at a lead from the run's 0.5° file (`PRMSL`, ~0.26 MB a
    message), lightly smoothed, on the region's grid, bilinear between GFS's points; None
    if it's missing."""
    pattern = [rf":PRMSL:mean sea level:{fhour} hour fcst:"]
    (raw,) = grib.fetch_messages(net, file_url(run, fhour, "0p50"), pattern, cache_dir)
    got = _decode(raw)
    if got is None:
        return None
    values, lats, lons = got
    pa = regrid(smooth(values, MSL_SMOOTH_PASSES), lats, lons, region)
    return pa / 100.0


# The wind aloft over the world (layers.py): the 1° files, a sixteenth the size of the
# 0.25° ones. The wind's east and north parts at one pressure level are ~50–80 KB a message
# each (probed 5 Dec 2026, f024: 850 hPa 78 + 80 KB, 700 hPa 77 + 78 KB, 250 hPa 53 + 53
# KB), so the three levels cost ~420 KB a forecast hour, ~33 MB a run every 3 h to 84 h and
# every 6 h to 384 h. The 1° files are 3-hourly to 384 h, like the 0.5° ones.
WIND_RES = "1p00"


def wind_patterns(hpa: int, fhour: int) -> list[str]:
    """The `.idx` patterns of the wind's east (UGRD) and north (VGRD) parts at a pressure
    level and lead."""
    return [rf":{var}:{hpa} mb:{fhour} hour fcst:" for var in ("UGRD", "VGRD")]


def wind_fields(
    net: Net, run: int, fhour: int, levels: Sequence[int]
) -> dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]]:
    """The wind (m/s, east and north parts, earth-relative) at each pressure level (hPa)
    at a lead, on GFS's own 1° grid with its latitudes and longitudes: {hpa: (u, v, lats,
    lons)}. One `.idx` request, then two range requests a level; a level missing either
    part is left out. Not kept on disk: each frame is drawn once a run."""
    patterns = [p for hpa in levels for p in wind_patterns(hpa, fhour)]
    raw = grib.fetch_messages(net, file_url(run, fhour, WIND_RES), patterns)
    out: dict[int, tuple[np.ndarray, np.ndarray, np.ndarray, np.ndarray]] = {}
    for i, hpa in enumerate(levels):
        u, v = _decode(raw[2 * i]), _decode(raw[2 * i + 1])
        if u is None or v is None or u[0].shape != v[0].shape:
            continue
        out[hpa] = (u[0], v[0], u[1], u[2])
    return out


def smooth(values: np.ndarray, passes: int) -> np.ndarray:
    """A global lat/lon field smoothed `passes` times by a 1-2-1 filter each way (round
    the globe in longitude, the poles' rows kept at the edge)."""
    out = values.astype(np.float64)
    for _ in range(passes):
        out = (np.roll(out, 1, axis=1) + 2 * out + np.roll(out, -1, axis=1)) / 4
        padded = np.concatenate([out[:1], out, out[-1:]])
        out = (padded[:-2] + 2 * padded[1:-1] + padded[2:]) / 4
    return out


def block(var: str, fhour: int, kind: str) -> str:
    """The `.idx` pattern of a 6-hour sum ("acc") or average ("ave") ending at fhour."""
    return rf":{var}:surface:{fhour - STEP_H}-{fhour} hour {kind} fcst:"


# ---- On the region's grid ------------------------------------------------------------

_PIXELS: dict[str, tuple[np.ndarray, np.ndarray]] = {}


def region_lonlat(region: Region) -> tuple[np.ndarray, np.ndarray]:
    """Each region pixel's longitude and latitude (degrees), at its centre."""
    have = _PIXELS.get(region.key)
    if have is not None:
        return have
    sx = region.width / (region.x1 - region.x0)
    sy = region.height / (region.y1 - region.y0)
    x = region.x0 + (np.arange(region.width) + 0.5) / sx
    y = region.y1 - (np.arange(region.height) + 0.5) / sy
    lon = x * 180 / WORLD
    lat = np.degrees(2 * np.arctan(np.exp(y * math.pi / WORLD)) - math.pi / 2)
    out = (lon.astype(np.float64), lat.astype(np.float64))
    if len(_PIXELS) >= 4:
        _PIXELS.pop(next(iter(_PIXELS)))
    _PIXELS[region.key] = out
    return out


def regrid(values: np.ndarray, lats: np.ndarray, lons: np.ndarray, region: Region) -> np.ndarray:
    """A regular lat/lon field (rows = `lats`, columns = `lons`, the globe round in
    longitude) on the region's grid, interpolated bilinearly between its points."""
    lon, lat = region_lonlat(region)
    dlat = float(lats[1] - lats[0])
    dlon = float(lons[1] - lons[0])
    nlat, nlon = values.shape
    fi = np.clip((lat - float(lats[0])) / dlat, 0, nlat - 1)
    fj = ((lon - float(lons[0])) % 360) / dlon
    i0 = np.minimum(np.floor(fi).astype(np.int64), nlat - 2)
    j0 = np.floor(fj).astype(np.int64) % nlon
    j1 = (j0 + 1) % nlon
    wi = (fi - i0)[:, None]
    wj = (fj - np.floor(fj))[None, :]
    a = values[i0][:, j0]
    b = values[i0][:, j1]
    c = values[i0 + 1][:, j0]
    d = values[i0 + 1][:, j1]
    out: np.ndarray = ((a * (1 - wj) + b * wj) * (1 - wi) + (c * (1 - wj) + d * wj) * wi).astype(
        np.float32
    )
    return out


def _decode(raw: bytes | None) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """A message's values and its latitudes and longitudes, or None if it's missing,
    unreadable or not on a regular lat/lon grid."""
    if raw is None:
        return None
    try:
        values, md = grib.decode(raw)
        lats, lons = (np.asarray(a, dtype=np.float64) for a in md.latlng())
    except Exception as e:  # a bad message costs that field, not the job
        log.warning("GFS message unreadable: %s", e)
        return None
    if lats.ndim != 1 or lons.ndim != 1 or values.shape != (lats.size, lons.size):
        log.warning("GFS grid isn't a regular lat/lon grid: %s", values.shape)
        return None
    return values, lats, lons


def on_region(raw: bytes | None, region: Region) -> np.ndarray | None:
    """One GFS message on the region's grid, or None if it's missing or unreadable."""
    got = _decode(raw)
    return None if got is None else regrid(*got, region)


class Gfs:
    """One GFS run's fields on the region past Canada's and NBM's reach, fetched (and
    cached) as they're asked for."""

    def __init__(self, net: Net, run: int, region: Region, cache_dir: Path | None = None) -> None:
        self.net = net
        self.run = run
        self.region = region
        self.cache_dir = cache_dir
        self._ground: np.ndarray | None = None
        self._lock = threading.Lock()

    def lead(self, t: int) -> int:
        return (t - self.run) // HOUR

    def valid(self, fhour: int) -> int:
        return self.run + fhour * HOUR

    def end(self) -> int:
        return self.valid(LAST_H)

    def times(self, after: int) -> list[int]:
        """Every 6-hour time after `after` that the run reaches, on the synoptic hours."""
        return [
            t
            for fhour in range(STEP_H, LAST_H + 1, STEP_H)
            if (t := self.valid(fhour)) > after and t % (STEP_H * HOUR) == 0
        ]

    def _fields(self, fhour: int, patterns: list[str]) -> list[np.ndarray | None]:
        raw = grib.fetch_messages(self.net, file_url(self.run, fhour), patterns, self.cache_dir)
        return [on_region(m, self.region) for m in raw]

    def precip(self, t: int) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
        """The 6 hours to t: water (mm), the share of it as snow (0–1), and type codes;
        None if the files haven't them (t not on a 6-hour step, or past the run)."""
        fhour = self.lead(t)
        if fhour % STEP_H or not STEP_H <= fhour <= LAST_H:
            return None
        apcp, csnow = self._fields(
            fhour, [block("APCP", fhour, "acc"), block("CSNOW", fhour, "ave")]
        )
        if apcp is None:
            return None
        water = np.maximum(np.nan_to_num(apcp, nan=0.0), 0.0)
        share = np.clip(np.nan_to_num(csnow, nan=0.0) if csnow is not None else 0.0, 0.0, 1.0)
        share = np.broadcast_to(share, water.shape).astype(np.float32)
        return water, share, kinds_from_parts(water, water * share, 0.0)

    def snow_cm(self, start: int, end: int, bands: Sequence[SlrBand]) -> np.ndarray | None:
        """Snow depth (cm) between two times on 6-hour steps: each block's water × its
        share as snow × the snow ratio from the 2 m temperature at its end (the forecast's
        `slr_bands`, as totals.py does). None if a block's water is missing."""
        from snowwatch.maps.totals import ratio_grid

        total: np.ndarray | None = None
        for t in range(start + STEP_H * HOUR, end + 1, STEP_H * HOUR):
            got = self.precip(t)
            if got is None:
                return None
            water, share, _ = got
            cm = water * share * ratio_grid(self.temp_c(t), bands) / 10
            total = cm if total is None else total + cm
        return total

    def temp_c(self, t: int) -> np.ndarray | None:
        """The 2 m temperature (°C) at t, at GFS's own ground."""
        fhour = self.lead(t)
        (v,) = self._fields(fhour, [rf":TMP:2 m above ground:{fhour} hour fcst:"])
        return None if v is None else v - KELVIN

    def ground_m(self) -> np.ndarray | None:
        """GFS's surface height (m) on the region: what its 2 m temperature stands on."""
        with self._lock:
            if self._ground is None:
                (self._ground,) = self._fields(LAST_H, [rf":HGT:surface:{LAST_H} hour fcst:"])
            return self._ground

    def freezing_m(self, t: int) -> np.ndarray | None:
        """The 0 °C isotherm's height (m above sea level; 0 where it's below freezing all
        the way up) at t."""
        fhour = self.lead(t)
        if not 0 <= fhour <= LAST_H:
            return None
        (v,) = self._fields(fhour, [rf":HGT:0C isotherm:{fhour} hour fcst:"])
        return None if v is None else np.clip(np.nan_to_num(v, nan=0.0), 0.0, 9000.0)

    def snow_level_m(self, start: int, end: int, offset_m: float) -> np.ndarray | None:
        """The snow level (m) over the block from start to end: the mean of the freezing
        level at its two ends (either, if one is missing) less `offset_m`, never below sea
        level. None if neither end has it."""
        got = [v for v in (self.freezing_m(start), self.freezing_m(end)) if v is not None]
        if not got:
            return None
        mean = sum(got) / len(got)
        out: np.ndarray = np.maximum(mean - offset_m, 0.0).astype(np.float32)
        return out

    def cloud_pct(self, t: int) -> np.ndarray | None:
        """Total cloud cover (%) averaged over the 6 hours to t."""
        fhour = self.lead(t)
        (v,) = self._fields(
            fhour, [rf":TCDC:entire atmosphere:{fhour - STEP_H}-{fhour} hour ave fcst:"]
        )
        return None if v is None else np.clip(v, 0.0, 100.0)
