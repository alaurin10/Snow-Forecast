"""Hourly analyses of observations kept for the past days behind the chart
(docs/PAST-DAY-PLAN.md, milestone 3).

MRMS Multi-Sensor QPE, 1 h, Pass 2: NOAA's hourly precipitation from radar corrected with
gauges (gauges spread by a precipitation climatology where radar can't see, in the
mountains), on a 0.01° grid, about an hour after the hour ends.

  noaa-mrms-pds.s3.amazonaws.com/CONUS/MultiSensor_QPE_01H_Pass2_00.00/<YYYYMMDD>/
      MRMS_MultiSensor_QPE_01H_Pass2_00.00_<YYYYMMDD-HH>0000.grib2.gz      0.64 MB

The value at a time is the hour ending then (mm); -3 where no radar or gauge sees. The
worker keeps the last KEEP_H hours cropped to the map's box, as compressed 0.1 mm
integers (`data/past/mrms-<YYYYMMDD-HH>.npz`, mostly zeros: small), and builds and spots
read their points from them. The backtest (2025-26, 20 storm days, 72 Washington
stations): MRMS scaled by a station beat the model scaled by it (storm halves' typical
error 9.4 -> 8.1 mm); MRMS alone did not beat the model alone, so it's used only with a
station.
"""

from __future__ import annotations

import gzip
import logging
from collections.abc import Callable, Iterable, Mapping
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

import numpy as np

log = logging.getLogger("snowwatch.pastgrids")

URL = (
    "https://noaa-mrms-pds.s3.amazonaws.com/CONUS/MultiSensor_QPE_01H_Pass2_00.00/"
    "{t:%Y%m%d}/MRMS_MultiSensor_QPE_01H_Pass2_00.00_{t:%Y%m%d-%H}0000.grib2.gz"
)
LAT0, LON0, STEP = 54.995, -129.995, 0.01  # the grid's first row and column; 3500 × 7000
HOURS = 72  # hours fetched back from now
KEEP_H = 80  # files kept
MISSING = 65535
Box = tuple[float, float, float, float]  # south, west, north, east


def path_for(folder: Path, ts: int) -> Path:
    return folder / f"mrms-{datetime.fromtimestamp(ts, UTC):%Y%m%d-%H}.npz"


def _rows_cols(box: Box) -> tuple[int, int, int, int]:
    s, w, n, e = box
    r0 = max(0, int((LAT0 - n) / STEP))
    r1 = min(3500, int((LAT0 - s) / STEP) + 1)
    c0 = max(0, int((w - LON0) / STEP))
    c1 = min(7000, int((e - LON0) / STEP) + 1)
    return r0, r1, c0, c1


def crop(values: np.ndarray, box: Box) -> tuple[np.ndarray, int, int]:
    """The box's part of a full grid as 0.1 mm integers (MISSING where nothing sees)."""
    r0, r1, c0, c1 = _rows_cols(box)
    part = values[r0:r1, c0:c1]
    out = np.where(part >= 0, np.round(part * 10), MISSING).clip(0, MISSING)
    return out.astype(np.uint16), r0, c0


def decode(body: bytes) -> np.ndarray:
    import gribberish  # type: ignore[import-untyped]

    msg = gribberish.parse_grib_message(gzip.decompress(body), 0)
    return np.asarray(msg.data(), dtype=np.float32).reshape(msg.metadata.grid_shape)


def refresh(
    folder: Path,
    box: Box,
    get: Callable[[str], bytes | None],
    now: datetime | None = None,
    hours: int = HOURS,
) -> int:
    """Fetch the hours not yet kept (newest first; an hour not out yet is tried next time),
    and drop files older than KEEP_H. Returns how many were added."""
    folder.mkdir(parents=True, exist_ok=True)
    now_h = int((now or datetime.now(UTC)).timestamp()) // 3600 * 3600
    added = 0
    for k in range(hours):
        ts = now_h - k * 3600
        path = path_for(folder, ts)
        if path.exists():
            continue
        body = get(URL.format(t=datetime.fromtimestamp(ts, UTC)))
        if not body:
            continue
        try:
            data, r0, c0 = crop(decode(body), box)
        except Exception as e:  # a broken file: tried again next time
            log.warning("MRMS %s unreadable: %s", path.name, e)
            continue
        tmp = path.with_suffix(".tmp.npz")
        np.savez_compressed(tmp, data=data, origin=np.array([r0, c0]))
        tmp.replace(path)
        added += 1
    cutoff = now_h - KEEP_H * 3600
    for p in folder.glob("mrms-*.npz"):
        try:
            ts = int(datetime.strptime(p.stem[5:], "%Y%m%d-%H").replace(tzinfo=UTC).timestamp())
        except ValueError:
            continue
        if ts < cutoff:
            p.unlink(missing_ok=True)
    return added


@lru_cache(maxsize=96)
def _load(path: str, mtime: float) -> tuple[np.ndarray, int, int] | None:
    try:
        with np.load(path) as z:
            r0, c0 = (int(v) for v in z["origin"])
            return z["data"], r0, c0
    except (OSError, ValueError, KeyError):
        return None


def read_points(
    folder: Path, points: Mapping[str, tuple[float, float]], hours: Iterable[int]
) -> dict[str, dict[int, float]]:
    """MRMS at each point (`{key: (lat, lon)}`), mm in the hour ending at each Unix time,
    for the hours kept; a point outside the box or unseen has no value."""
    out: dict[str, dict[int, float]] = {k: {} for k in points}
    for ts in hours:
        path = path_for(folder, ts)
        try:
            got = _load(str(path), path.stat().st_mtime)
        except OSError:
            continue
        if got is None:
            continue
        data, r0, c0 = got
        for key, (lat, lon) in points.items():
            r = round((LAT0 - lat) / STEP) - r0
            c = round((lon - LON0) / STEP) - c0
            if 0 <= r < data.shape[0] and 0 <= c < data.shape[1] and data[r, c] != MISSING:
                out[key][ts] = data[r, c] / 10.0
    return out
