"""The air pressure past the forecast's 16 days: NOAA's GEFS ensemble average.

GEFS's 00z run reaches 35 days (840 h); the other runs stop at 384 h (probed 5 Dec 2026).
Its ensemble-mean and spread files (0.5°, NOAA Open Data Dissemination on AWS, free, no
key) each hold the sea-level pressure (`PRMSL`, Pa) every 6 hours:

  noaa-gefs-pds.s3.amazonaws.com/gefs.<YYYYMMDD>/00/atmos/pgrb2ap5/
      geavg.t00z.pgrb2a.0p50.f<HHH>   ":PRMSL:mean sea level:<H> hour fcst:ens mean"
      gespr.t00z.pgrb2a.0p50.f<HHH>   ":PRMSL:mean sea level:<H> hour fcst:ens std dev"

Only that message is fetched from each file, by byte range (grib.py; ~175 KB for the mean,
~145 KB for the spread), every 12 hours from FIRST_H to the end: about 13 MB a day. The
worker crops each to the box (the map's wide box, so spots anywhere in the US and Canada
have it) and keeps a run as one small file (`data/outlook/pressure-<YYYYMMDD>.npz`, tenths
of a hPa). Builds, spots and the map's pressure layer read it; nothing is fetched for them.

The ensemble average smooths a pattern out, more the further ahead: weeks 3 to 5 say
whether higher or lower pressure than usual is favoured, and the spread says how sure.
"""

from __future__ import annotations

import contextlib
import io
import logging
import math
from dataclasses import dataclass
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

from snowwatch.analysis.pressure import Outlook
from snowwatch.maps import grib
from snowwatch.maps.files import write_atomic
from snowwatch.maps.geomet import Net
from snowwatch.maps.region import Region

log = logging.getLogger("snowwatch.outlook")

BUCKET = "https://noaa-gefs-pds.s3.amazonaws.com"
HOUR = 3600
DAY = 86400
# From day 15 of the run: the forecast's 16 days end at least that far ahead of a run
# that is a day or two old, so the outlook always meets them.
FIRST_H = 360
LAST_H = 840
STEP_H = 12
PRMSL = r":PRMSL:mean sea level:{h} hour fcst:"
MEAN, SPREAD = "ens mean", "ens std dev"
KEEP = 2  # runs kept on disk
BACK_DAYS = 3  # how far back a run is looked for
MISSING = -32768  # stored where there's no value (tenths of a hPa otherwise)
Box = tuple[float, float, float, float]  # south, west, north, east


def file_url(run: int, kind: str, fhour: int) -> str:
    """One of a run's files: `geavg` (the members' average) or `gespr` (their spread)."""
    d = datetime.fromtimestamp(run, UTC)
    return (
        f"{BUCKET}/gefs.{d:%Y%m%d}/{d:%H}/atmos/pgrb2ap5/{kind}.t{d:%H}z.pgrb2a.0p50.f{fhour:03d}"
    )


def path_for(folder: Path, run: int) -> Path:
    return folder / f"pressure-{datetime.fromtimestamp(run, UTC):%Y%m%d}.npz"


def latest_run(net: Net, now: int) -> int | None:
    """The newest 00z run whose last file is published."""
    today = now - now % DAY
    for back in range(BACK_DAYS + 1):
        run = today - back * DAY
        if run + 3 * HOUR > now:  # not out for hours yet
            continue
        if net.get(file_url(run, "geavg", LAST_H) + ".idx") is not None:
            return run
    return None


@dataclass
class Grid:
    """A run's sea-level pressure (hPa) over the box: the members' average and spread at
    each valid time, on GEFS's own 0.5° points (rows north to south, columns west to
    east)."""

    run: int
    times: np.ndarray  # Unix seconds
    lats: np.ndarray  # degrees, descending
    lons: np.ndarray  # degrees east of Greenwich, -180..180, ascending
    mean: np.ndarray  # (times, rows, cols), NaN where missing
    sd: np.ndarray

    def at(self, lat: float, lon: float) -> Outlook | None:
        """The values at a point, between the four points round it; None outside."""
        cell = _cell(self.lats, self.lons, lat, lon)
        if cell is None:
            return None
        i, j, wi, wj = cell

        def bilinear(a: np.ndarray) -> list[float | None]:
            v = (
                a[:, i, j] * (1 - wi) * (1 - wj)
                + a[:, i, j + 1] * (1 - wi) * wj
                + a[:, i + 1, j] * wi * (1 - wj)
                + a[:, i + 1, j + 1] * wi * wj
            )
            return [round(float(x), 1) if math.isfinite(x) else None for x in v]

        return Outlook(
            run=self.run,
            times=[int(t) for t in self.times],
            mean=bilinear(self.mean),
            sd=bilinear(self.sd),
        )

    def on_region(self, i: int, region: Region) -> tuple[np.ndarray, np.ndarray]:
        """Step i's average and spread (hPa) on the map region's grid, bilinear between
        GEFS's points (NaN off the box)."""
        from snowwatch.maps.sources.gfs import region_lonlat

        lon, lat = region_lonlat(region)
        if self.lats.size < 2 or self.lons.size < 2:
            empty = np.full((lat.size, lon.size), np.nan, np.float32)
            return empty, empty.copy()
        lon = (lon + 180) % 360 - 180
        fi = (float(self.lats[0]) - lat) / (float(self.lats[0]) - float(self.lats[1]))
        fj = (lon - float(self.lons[0])) / (float(self.lons[1]) - float(self.lons[0]))
        rows, cols = self.lats.size, self.lons.size
        inside_i = (fi >= 0) & (fi <= rows - 1)
        inside_j = (fj >= 0) & (fj <= cols - 1)
        i0 = np.clip(np.floor(fi).astype(np.int64), 0, rows - 2)
        j0 = np.clip(np.floor(fj).astype(np.int64), 0, cols - 2)
        wi = np.clip(fi - i0, 0, 1)[:, None]
        wj = np.clip(fj - j0, 0, 1)[None, :]
        inside = inside_i[:, None] & inside_j[None, :]

        def regrid(a: np.ndarray) -> np.ndarray:
            top = a[i0][:, j0] * (1 - wj) + a[i0][:, j0 + 1] * wj
            low = a[i0 + 1][:, j0] * (1 - wj) + a[i0 + 1][:, j0 + 1] * wj
            out: np.ndarray = np.where(inside, top * (1 - wi) + low * wi, np.nan)
            return out.astype(np.float32)

        return regrid(self.mean[i]), regrid(self.sd[i])


def _cell(
    lats: np.ndarray, lons: np.ndarray, lat: float, lon: float
) -> tuple[int, int, float, float] | None:
    """The grid cell holding a point (its top-left corner's row and column) and the
    point's place in it (0..1 down and across); None outside the grid."""
    if lats.size < 2 or lons.size < 2:
        return None
    lon = (lon + 180) % 360 - 180
    fi = (float(lats[0]) - lat) / (float(lats[0]) - float(lats[1]))
    fj = (lon - float(lons[0])) / (float(lons[1]) - float(lons[0]))
    if not (0 <= fi <= lats.size - 1 and 0 <= fj <= lons.size - 1):
        return None
    i = min(int(fi), lats.size - 2)
    j = min(int(fj), lons.size - 2)
    return i, j, fi - i, fj - j


def crop(
    values: np.ndarray, lats: np.ndarray, lons: np.ndarray, box: Box
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """A global 0.5° field cut to the box and a point beyond it each way, its columns
    turned to run west to east from -180°. Returns the values, their latitudes and
    longitudes."""
    south, west, north, east = box
    rows = np.flatnonzero((lats >= south - 1) & (lats <= north + 1))
    lon180 = (lons + 180) % 360 - 180
    order = np.argsort(lon180, kind="stable")
    keep = order[(lon180[order] >= west - 1) & (lon180[order] <= east + 1)]
    return values[np.ix_(rows, keep)], lats[rows], lon180[keep]


def _decode(raw: bytes | None) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """A message's values (hPa) and its latitudes and longitudes; None if unreadable or
    not a regular latitude/longitude grid."""
    if raw is None:
        return None
    try:
        values, md = grib.decode(raw)
        lats, lons = (np.asarray(a, dtype=np.float64) for a in md.latlng())
    except Exception as e:  # a bad message costs that step, not the job
        log.warning("GEFS message unreadable: %s", e)
        return None
    if lats.ndim != 1 or lons.ndim != 1 or values.shape != (lats.size, lons.size):
        log.warning("GEFS grid isn't a regular latitude/longitude grid: %s", values.shape)
        return None
    return values / 100.0, lats, lons


def refresh(
    folder: Path, box: Box, net: Net, now: int, cache_dir: Path | None = None
) -> int | None:
    """Fetch the newest 00z run into the folder, unless it's there; drop older runs past
    KEEP. Returns the run written, or None (nothing new, or not every step's average could
    be had: tried again next time, its messages cached)."""
    run = latest_run(net, now)
    if run is None:
        log.info("pressure outlook: no GEFS run found")
        return None
    path = path_for(folder, run)
    if path.exists():
        return None
    steps = list(range(FIRST_H, LAST_H + 1, STEP_H))
    means: list[np.ndarray] = []
    sds: list[np.ndarray] = []
    lats = lons = np.empty(0)
    for h in steps:
        pattern = [PRMSL.format(h=h)]
        avg = grib.fetch_messages(net, file_url(run, "geavg", h), pattern, cache_dir, extra=MEAN)
        got = _decode(avg[0])
        if got is None:
            log.warning("pressure outlook: GEFS %s has no average at %d h yet", path.stem, h)
            return None
        part, lats, lons = crop(*got, box)
        if lats.size < 2 or lons.size < 2:
            log.warning("pressure outlook: the box %s holds no GEFS cell", box)
            return None
        means.append(part)
        spr = grib.fetch_messages(net, file_url(run, "gespr", h), pattern, cache_dir, extra=SPREAD)
        sd = _decode(spr[0])
        sds.append(crop(*sd, box)[0] if sd is not None else np.full_like(part, np.nan))
    save(path, run, [run + h * HOUR for h in steps], lats, lons, means, sds)
    for old in sorted(folder.glob("pressure-*.npz"))[:-KEEP]:
        with contextlib.suppress(OSError):
            old.unlink()
    log.info("pressure outlook: GEFS %s, %d steps", path.stem, len(steps))
    return run


def _tenths(a: np.ndarray) -> np.ndarray:
    out = np.where(np.isfinite(a), np.round(a * 10), MISSING)
    return out.clip(MISSING, 32767).astype(np.int16)


def save(
    path: Path,
    run: int,
    times: list[int],
    lats: np.ndarray,
    lons: np.ndarray,
    means: list[np.ndarray],
    sds: list[np.ndarray],
) -> None:
    buf = io.BytesIO()
    np.savez_compressed(
        buf,
        run=np.int64(run),
        times=np.asarray(times, np.int64),
        lats=lats.astype(np.float32),
        lons=lons.astype(np.float32),
        mean=_tenths(np.stack(means)),
        sd=_tenths(np.stack(sds)),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, buf.getvalue())


def newest(folder: Path) -> Path | None:
    got = sorted(folder.glob("pressure-*.npz"))
    return got[-1] if got else None


def load(folder: Path) -> Grid | None:
    """The newest run kept, or None."""
    path = newest(folder)
    if path is None:
        return None
    try:
        return _load(str(path), path.stat().st_mtime)
    except OSError:
        return None


@lru_cache(maxsize=2)
def _load(path: str, mtime: float) -> Grid | None:
    try:
        with np.load(path) as z:

            def hpa(a: np.ndarray) -> np.ndarray:
                return np.where(a == MISSING, np.nan, a / 10.0).astype(np.float32)

            return Grid(
                run=int(z["run"]),
                times=z["times"].astype(np.int64),
                lats=z["lats"].astype(np.float64),
                lons=z["lons"].astype(np.float64),
                mean=hpa(z["mean"]),
                sd=hpa(z["sd"]),
            )
    except (OSError, ValueError, KeyError) as e:
        log.warning("pressure outlook %s unreadable: %s", path, e)
        return None


def point(folder: Path, lat: float, lon: float) -> Outlook | None:
    """The newest run's values at a point, or None (no file, or outside its box)."""
    grid = load(folder)
    return grid.at(lat, lon) if grid is not None else None
