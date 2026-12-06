"""The air pressure past the forecast's 16 days, to two months: NOAA's GEFS ensemble
average to 35 days, then NOAA's CFS (its climate model) to 60.

GEFS's 00z run reaches 35 days (840 h); the other runs stop at 384 h (probed 5 Dec 2026).
Its ensemble-mean and spread files (0.5°, NOAA Open Data Dissemination on AWS, free, no
key) each hold the sea-level pressure (`PRMSL`, Pa) every 6 hours:

  noaa-gefs-pds.s3.amazonaws.com/gefs.<YYYYMMDD>/00/atmos/pgrb2ap5/
      geavg.t00z.pgrb2a.0p50.f<HHH>   ":PRMSL:mean sea level:<H> hour fcst:ens mean"
      gespr.t00z.pgrb2a.0p50.f<HHH>   ":PRMSL:mean sea level:<H> hour fcst:ens std dev"

CFS runs four times a day, each about five months ahead (all four cycles, probed 5 Dec
2026), one member a run, its pressure-level files 1° every 6 hours:

  noaa-cfs-pds.s3.amazonaws.com/cfs.<YYYYMMDD>/<HH>/6hrly_grib_01/
      pgbf<valid YYYYMMDDHH>.01.<run YYYYMMDDHH>.grb2   ":PRMSL:mean sea level:<H> hour fcst:"

Past GEFS the outlook is the average of the newest four CFS runs (a "lagged" ensemble, a
day of starts), and their spread stands for how sure it is: four runs is a rough spread.

Only that message is fetched from each file, by byte range (grib.py; ~175 KB for GEFS's
mean, ~145 KB for its spread, ~60 KB for a CFS run): GEFS every 12 hours from FIRST_H to
840 h, CFS once a day (00 UTC) from there to LAST_H, about 19 MB a day. The worker keeps
the whole world at 1° (pressure has no finer detail that far ahead) as one small file a
GEFS run (`data/outlook/msl-<YYYYMMDD>.npz`, tenths of a hPa). Builds, spots and the
map's pressure layer read it; nothing is fetched for them.

An average smooths a pattern out, more the further ahead: weeks 3 to 5 say whether higher
or lower pressure than usual is favoured, and weeks 6 to 9 hardly more than the season's
pattern; the spread says how sure.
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
CFS_BUCKET = "https://noaa-cfs-pds.s3.amazonaws.com"
HOUR = 3600
DAY = 86400
# From day 15 of the run: the forecast's 16 days end at least that far ahead of a run
# that is a day or two old, so the outlook always meets them.
FIRST_H = 360
GEFS_LAST_H = 840
STEP_H = 12
# CFS from a day after GEFS's end to 60 days, once a day.
CFS_STEP_H = 24
LAST_H = 1440
CFS_RUNS = 4  # the newest runs averaged
CFS_MIN_RUNS = 2  # fewer than this: the outlook ends with GEFS
CFS_BACK = 12  # how many 6-hourly runs back one is looked for
PRMSL = r":PRMSL:mean sea level:{h} hour fcst:"
MEAN, SPREAD = "ens mean", "ens std dev"
KEEP = 2  # runs kept on disk
WORLD: tuple[float, float, float, float] = (-90.0, -180.0, 90.0, 180.0)
BACK_DAYS = 3  # how far back a run is looked for
MISSING = -32768  # stored where there's no value (tenths of a hPa otherwise)
Box = tuple[float, float, float, float]  # south, west, north, east


def file_url(run: int, kind: str, fhour: int) -> str:
    """One of a run's files: `geavg` (the members' average) or `gespr` (their spread)."""
    d = datetime.fromtimestamp(run, UTC)
    return (
        f"{BUCKET}/gefs.{d:%Y%m%d}/{d:%H}/atmos/pgrb2ap5/{kind}.t{d:%H}z.pgrb2a.0p50.f{fhour:03d}"
    )


def cfs_url(run: int, valid: int) -> str:
    """A CFS run's 6-hourly pressure-level file for a valid time."""
    d = datetime.fromtimestamp(run, UTC)
    v = datetime.fromtimestamp(valid, UTC)
    return f"{CFS_BUCKET}/cfs.{d:%Y%m%d}/{d:%H}/6hrly_grib_01/pgbf{v:%Y%m%d%H}.01.{d:%Y%m%d%H}.grb2"


def path_for(folder: Path, run: int) -> Path:
    return folder / f"msl-{datetime.fromtimestamp(run, UTC):%Y%m%d}.npz"


def latest_run(net: Net, now: int) -> int | None:
    """The newest 00z run whose last file is published."""
    today = now - now % DAY
    for back in range(BACK_DAYS + 1):
        run = today - back * DAY
        if run + 3 * HOUR > now:  # not out for hours yet
            continue
        if net.get(file_url(run, "geavg", GEFS_LAST_H) + ".idx") is not None:
            return run
    return None


def cfs_runs(net: Net, now: int, last: int) -> list[int]:
    """The newest CFS_RUNS runs (6-hourly) whose file for `last` is published, newest
    first; fewer if not that many are found."""
    top = now - now % (6 * HOUR)
    out: list[int] = []
    for back in range(CFS_BACK):
        run = top - back * 6 * HOUR
        if run + 6 * HOUR > now:  # not out for hours yet
            continue
        if net.get(cfs_url(run, last) + ".idx") is not None:
            out.append(run)
            if len(out) == CFS_RUNS:
                break
    return out


@dataclass
class Grid:
    """A run's sea-level pressure (hPa) over the box: the members' average and spread at
    each valid time, on whole degrees (rows north to south, columns west to east, a
    world-round grid's first column again at +180°)."""

    run: int
    times: np.ndarray  # Unix seconds
    lats: np.ndarray  # degrees, descending
    lons: np.ndarray  # degrees east of Greenwich, -180..180, ascending
    mean: np.ndarray  # (times, rows, cols), NaN where missing
    sd: np.ndarray
    # The first time from CFS (its runs' average and spread), 0 if none: GEFS before it.
    long_from: int = 0

    def model(self, i: int) -> str:
        """Which model step i is from: "gefs" or "cfs"."""
        return "cfs" if self.long_from and int(self.times[i]) >= self.long_from else "gefs"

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
            long_from=self.long_from or None,
        )

    def on_region(self, i: int, region: Region) -> tuple[np.ndarray, np.ndarray]:
        """Step i's average and spread (hPa) on the map region's grid, bilinear between
        the grid's points (NaN off the box)."""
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
    """A global field cut to the box and a point beyond it each way, its columns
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
        log.warning("outlook message unreadable: %s", e)
        return None
    if lats.ndim != 1 or lons.ndim != 1 or values.shape != (lats.size, lons.size):
        log.warning("outlook grid isn't a regular latitude/longitude grid: %s", values.shape)
        return None
    return values / 100.0, lats, lons


def whole_degrees(
    values: np.ndarray, lats: np.ndarray, lons: np.ndarray
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Only the points on whole degrees (GEFS's 0.5° grid to CFS's 1°)."""
    rows = np.flatnonzero(np.isclose(lats % 1, 0) | np.isclose(lats % 1, 1))
    cols = np.flatnonzero(np.isclose(lons % 1, 0) | np.isclose(lons % 1, 1))
    return values[np.ix_(rows, cols)], lats[rows], lons[cols]


def _field(raw: bytes | None, box: Box) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """A message on whole degrees, cropped to the box; None if unreadable."""
    got = _decode(raw)
    if got is None:
        return None
    return crop(*whole_degrees(*got), box)


def _gefs(
    net: Net, run: int, box: Box, cache_dir: Path | None
) -> tuple[list[int], list[np.ndarray], list[np.ndarray], np.ndarray, np.ndarray] | None:
    """GEFS's average and spread every STEP_H from FIRST_H to its end; None unless every
    step's average could be had."""
    times: list[int] = []
    means: list[np.ndarray] = []
    sds: list[np.ndarray] = []
    lats = lons = np.empty(0)
    for h in range(FIRST_H, GEFS_LAST_H + 1, STEP_H):
        pattern = [PRMSL.format(h=h)]
        avg = grib.fetch_messages(net, file_url(run, "geavg", h), pattern, cache_dir, extra=MEAN)
        got = _field(avg[0], box)
        if got is None:
            log.warning("pressure outlook: GEFS %s has no average at %d h yet", run, h)
            return None
        part, lats, lons = got
        if lats.size < 2 or lons.size < 2:
            log.warning("pressure outlook: the box %s holds no GEFS cell", box)
            return None
        spr = grib.fetch_messages(net, file_url(run, "gespr", h), pattern, cache_dir, extra=SPREAD)
        sd = _field(spr[0], box)
        times.append(run + h * HOUR)
        means.append(part)
        sds.append(sd[0] if sd is not None and sd[0].shape == part.shape else part * np.nan)
    return times, means, sds, lats, lons


def _cfs(
    net: Net,
    runs: list[int],
    times: list[int],
    shape: tuple[int, ...],
    box: Box,
    cache_dir: Path | None,
) -> tuple[list[np.ndarray], list[np.ndarray]] | None:
    """The CFS runs' average and spread at each time, on GEFS's points (the same whole
    degrees), from the runs that have it; None if fewer than CFS_MIN_RUNS do at any time
    (tried again next time, the messages had cached)."""
    means: list[np.ndarray] = []
    sds: list[np.ndarray] = []
    for t in times:
        members: list[np.ndarray] = []
        for run in runs:
            pattern = [PRMSL.format(h=(t - run) // HOUR)]
            (raw,) = grib.fetch_messages(net, cfs_url(run, t), pattern, cache_dir)
            got = _field(raw, box)
            if got is None or got[0].shape != shape:
                log.warning("pressure outlook: CFS run %d has nothing for %d", run, t)
                continue
            members.append(got[0])
        if len(members) < CFS_MIN_RUNS:
            return None
        stack = np.stack(members)
        means.append(stack.mean(axis=0))
        sds.append(stack.std(axis=0, ddof=1))
    return means, sds


def refresh(
    folder: Path, box: Box, net: Net, now: int, cache_dir: Path | None = None
) -> int | None:
    """Fetch the newest 00z GEFS run, and CFS's newest runs after it, into the folder,
    unless it's there; drop older runs past KEEP. Returns the GEFS run written, or None
    (nothing new, or a message missing: tried again next time, the others cached).
    Without enough CFS runs, the outlook ends at 35 days."""
    run = latest_run(net, now)
    if run is None:
        log.info("pressure outlook: no GEFS run found")
        return None
    path = path_for(folder, run)
    if path.exists():
        return None
    gefs = _gefs(net, run, box, cache_dir)
    if gefs is None:
        return None
    times, means, sds, lats, lons = gefs
    long_times = list(
        range(run + (GEFS_LAST_H + CFS_STEP_H) * HOUR, run + LAST_H * HOUR + 1, CFS_STEP_H * HOUR)
    )
    runs = cfs_runs(net, now, long_times[-1])
    long_from = 0
    if len(runs) >= CFS_MIN_RUNS:
        cfs = _cfs(net, runs, long_times, means[0].shape, box, cache_dir)
        if cfs is None:
            return None
        times += long_times
        means += cfs[0]
        sds += cfs[1]
        long_from = long_times[0]
    else:
        log.warning("pressure outlook: %d CFS runs found, ending with GEFS", len(runs))
    save(path, run, times, lats, lons, means, sds, long_from)
    for old in sorted(folder.glob("msl-*.npz"))[:-KEEP] + list(folder.glob("pressure-*.npz")):
        with contextlib.suppress(OSError):
            old.unlink()
    log.info("pressure outlook: %s, %d steps (%d CFS runs)", path.stem, len(times), len(runs))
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
    long_from: int = 0,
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
        long_from=np.int64(long_from),
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, buf.getvalue())


def newest(folder: Path) -> Path | None:
    got = sorted(folder.glob("msl-*.npz"))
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


def _wrapped(lons: np.ndarray, *fields: np.ndarray) -> tuple[np.ndarray, ...]:
    """A grid round the whole globe gets its first column again at the east end (+360°),
    so a point between the last column and 180° has points either side of it."""
    if lons.size < 2:
        return (lons, *fields)
    step = float(lons[1] - lons[0])
    if abs(float(lons[-1] - lons[0]) + step - 360) > 1e-6:
        return (lons, *fields)
    return (
        np.append(lons, lons[0] + 360),
        *(np.concatenate([f, f[..., :1]], axis=-1) for f in fields),
    )


@lru_cache(maxsize=1)
def _load(path: str, mtime: float) -> Grid | None:
    try:
        with np.load(path) as z:

            def hpa(a: np.ndarray) -> np.ndarray:
                return np.where(a == MISSING, np.nan, a / 10.0).astype(np.float32)

            lons, mean, sd = _wrapped(z["lons"].astype(np.float64), hpa(z["mean"]), hpa(z["sd"]))
            return Grid(
                run=int(z["run"]),
                times=z["times"].astype(np.int64),
                lats=z["lats"].astype(np.float64),
                lons=lons,
                mean=mean,
                sd=sd,
                long_from=int(z["long_from"]) if "long_from" in z else 0,
            )
    except (OSError, ValueError, KeyError) as e:
        log.warning("pressure outlook %s unreadable: %s", path, e)
        return None


def point(folder: Path, lat: float, lon: float) -> Outlook | None:
    """The newest run's values at a point, or None (no file, or outside its box)."""
    grid = load(folder)
    return grid.at(lat, lon) if grid is not None else None
