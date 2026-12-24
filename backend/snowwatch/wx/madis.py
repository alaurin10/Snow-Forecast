"""Hourly snow depth at the ski areas' and avalanche centers' own stations, from NOAA's
MADIS snow files (public, no key), and what their gauges caught, from its hydrology files.

NOAA's API (`noaa`) has these stations' temperature and wind but no snow. NOAA's archive of
the same readings has: a netCDF file an hour, with every depth sensor in the country that
shares its readings, kept there about six days. Crystal's base, Campbell Basin and Green
Valley are in it, Alpental, Snoqualmie Pass, Washington Pass, and Mount Revelstoke, which
BC's own file leaves out. The stations have the same ids as in NOAA's API, so their depth
is added to the stations `noaa` and `snow` read.

The first run reads five days of files (about 30 MB); after that the hours missing and the
newest few again, as readings come in late. NOAA's checks call a sound reading questionable
when the one before it was a fault, so only what failed outright is dropped, and
`newsnow.clean` finds the faults over the five days.

The gauges (`refresh_gauges`) are off unless `map.base_gauges` says so: NOAA asks to be told
before these readings go on a web page. Their files have every river gauge in the country
(4 MB each, 90 unpacked), so each is read once, when it's old enough to be whole, and only
the ski areas' and avalanche centers' stations are kept.
"""

from __future__ import annotations

import logging
import math
import zlib
from collections.abc import Container, Iterable, Mapping, Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path

from pydantic import BaseModel, ValidationError

from snowwatch.http import Fetcher, FetchError
from snowwatch.netcdf3 import NetCDF3
from snowwatch.wx import model, newsnow
from snowwatch.wx.model import Box, Reading, WeatherStation

log = logging.getLogger("snowwatch.wx.madis")

SOURCE = "madis-snow"
FILES = "https://madis-data.ncep.noaa.gov/madisPublic1/data/LDAD/snow/netCDF"
FILE = "depth-madis.json"
AGAIN_H = 4  # the newest files are read again: stations send up to 2 hours late
THREADS = 4
MAX_FILE = 40_000_000  # bytes unpacked: they're about 5 MB
GIVE_UP = 6  # this many files failing (not missing) and it's down
FAILED = ("X", "B")  # NOAA's verdict: failed its checks, called bad by a person
GOOD_DAYS = 10  # a sound reading older than this says nothing about now

GAUGE_SOURCE = "madis-hydro"
GAUGE_FILES = "https://madis-data.ncep.noaa.gov/madisPublic1/data/LDAD/hydro/netCDF"
GAUGE_FILE = "precip-madis.json"
GAUGE_WHOLE_H = 2  # by then an hour's late readings are in its file
GAUGE_RUN = 24  # files a run, the newest first: the five days fill over the first few
GAUGE_GIVE_UP = 3
MAX_GAUGE_FILE = 200_000_000  # bytes unpacked: they're about 90 MB

# NOAA's id for a station another network's file has under its own.
SAME_STATION = {"2A06P:BC:ASWS": "BHMTR"}  # Mount Revelstoke

Depths = dict[str, dict[datetime, float]]


class HourFile(BaseModel):
    """What the worker keeps of one kind of file: a value an hour, by station."""

    hours_from: datetime
    files: list[datetime] = []  # the hours whose files have been read
    stations: dict[str, list[float | None]] = {}


class DepthFile(HourFile):
    """Every depth sensor in the map's box (cm)."""

    # Each one's last sound reading: when and how much.
    good: dict[str, tuple[datetime, float]] = {}


def url(hour: datetime, files: str = FILES) -> str:
    return f"{files}/{hour:%Y%m%d_%H}00.gz"


def unpack(body: bytes, limit: int | None = None) -> bytes:
    """A gzipped file's contents, no more than `limit` of them (`MAX_FILE`)."""
    d = zlib.decompressobj(wbits=zlib.MAX_WBITS | 16)
    try:
        out = d.decompress(body, limit or MAX_FILE)
    except zlib.error as e:
        raise ValueError(f"not a gzipped file: {e}") from e
    if d.unconsumed_tail:
        raise ValueError("a file far larger than they are")
    return out


def parse(data: bytes, box: Box) -> dict[str, list[Reading]]:
    """The depths in one file, by station."""
    nc = NetCDF3(data)
    ids, checks = nc.words("stationId"), nc.words("snowDepthDD")
    lat, lon = nc.numbers("latitude").tolist(), nc.numbers("longitude").tolist()
    when, depth = nc.numbers("observationTime").tolist(), nc.numbers("snowDepth").tolist()
    out: dict[str, list[Reading]] = {}
    for sid, check, y, x, t, mm in zip(ids, checks, lat, lon, when, depth, strict=True):
        if check in FAILED or not (math.isfinite(t) and 0 < t < 4e9):
            continue
        if not sid or not model.inside(box, y, x):
            continue
        cm = model.valid("depth_cm", mm / 10) if math.isfinite(mm) else None
        if cm is not None:
            out.setdefault(sid, []).append((datetime.fromtimestamp(t, UTC), {"depth_cm": cm}))
    return out


def parse_gauges(data: bytes, ids: Container[str]) -> dict[str, list[Reading]]:
    """What the gauges of some stations caught in the hour before each reading (mm)."""
    nc = NetCDF3(data)
    names, checks = nc.words("stationId"), nc.words("precip1hrDD")
    when, caught = nc.numbers("observationTime").tolist(), nc.numbers("precip1hr").tolist()
    out: dict[str, list[Reading]] = {}
    for sid, check, t, v in zip(names, checks, when, caught, strict=True):
        if sid not in ids or check in FAILED or not (math.isfinite(t) and 0 < t < 4e9):
            continue
        mm = model.valid("precip_mm", v)  # what it leaves out is a huge number
        if mm is not None:
            out.setdefault(sid, []).append((datetime.fromtimestamp(t, UTC), {"precip_mm": mm}))
    return out


def read(folder: Path) -> DepthFile | None:
    try:
        return DepthFile.model_validate_json((folder / FILE).read_bytes())
    except (OSError, ValidationError):
        return None


def _hours(kept: HourFile | None, start: datetime) -> Depths:
    """What's kept, as readings by hour, from `start` on."""
    out: Depths = {}
    for sid, vals in (kept.stations if kept else {}).items():
        assert kept is not None
        got = {
            t: v
            for i, v in enumerate(vals)
            if v is not None and (t := kept.hours_from + timedelta(hours=i)) >= start
        }
        if got:
            out[sid] = got
    return out


def _series(
    hours: Mapping[str, Mapping[datetime, float]], start: datetime
) -> dict[str, list[float | None]]:
    """Readings by hour as a file keeps them."""
    times = [start + timedelta(hours=i) for i in range(model.HOURS + 1)]
    return {
        sid: [None if (v := got.get(t)) is None else round(v, 1) for t in times]
        for sid, got in sorted(hours.items())
    }


def refresh(folder: Path, fetcher: Fetcher, box: Box, now: datetime | None = None) -> DepthFile:
    """Read the files that are new and write what's kept. A file that fails is asked for
    again next time; one that isn't there yet, too."""
    now = now or datetime.now(UTC)
    start = model.first_hour(now)
    top = start + timedelta(hours=model.HOURS)
    kept = read(folder)
    have = {t for t in (kept.files if kept else []) if t >= start}
    again = top - timedelta(hours=AGAIN_H - 1)
    wanted = [
        t
        for i in range(model.HOURS + 1)
        if (t := top - timedelta(hours=i)) not in have or t >= again
    ]

    def ask(t: datetime) -> dict[str, list[Reading]] | Exception:
        try:
            return parse(unpack(fetcher.get_bytes(url(t), source=SOURCE)), box)
        except (FetchError, ValueError) as e:
            return e

    hours = _hours(kept, start)
    failed: list[Exception] = []
    for i in range(0, len(wanted), THREADS):
        batch = wanted[i : i + THREADS]
        with ThreadPoolExecutor(THREADS) as pool:
            answers = list(pool.map(ask, batch))
        # The oldest first: a reading in two files is the newer file's.
        for t, got in sorted(zip(batch, answers, strict=True), key=lambda x: x[0]):
            if isinstance(got, Exception):
                if getattr(got, "status", None) != 404:
                    failed.append(got)
                continue
            have.add(t)
            for sid, readings in got.items():
                for at, vals in model.by_hour(readings).items():
                    if start <= at <= top:
                        hours.setdefault(sid, {})[at] = vals["depth_cm"]
        if len(failed) >= GIVE_UP:
            break
    if failed:
        log.warning("snow files: %d not read: %s", len(failed), failed[0])
    out = DepthFile(
        hours_from=start,
        files=sorted(have),
        stations=_series(hours, start),
    )
    old = kept.good if kept else {}
    for sid, series in out.stations.items():
        good = _sound(series, old.get(sid), start, now)
        last = next((i for i in range(len(series) - 1, -1, -1) if good[i] is not None), None)
        if last is not None:
            out.good[sid] = (start + timedelta(hours=last), series[last] or 0.0)
        elif sid in old:
            out.good[sid] = old[sid]
    model.write_text(folder / FILE, out.model_dump_json(exclude_none=False))
    return out


def _sound(
    vals: list[float | None], good: tuple[datetime, float] | None, start: datetime, now: datetime
) -> list[float | None]:
    """A station's depths without the sensor's faults, given its last sound reading."""
    if good is None or now - good[0] > timedelta(days=GOOD_DAYS):
        return newsnow.clean(vals)
    return newsnow.clean(vals, (round((good[0] - start) / timedelta(hours=1)), good[1]))


def depths(folder: Path, ids: Iterable[str], now: datetime) -> Depths:
    """The sound depths of some stations, by hour: each under the id it's asked for by."""
    kept = read(folder)
    if kept is None:
        return {}
    out: Depths = {}
    for sid in ids:
        name = SAME_STATION.get(sid, sid)
        vals = kept.stations.get(name)
        if not vals:
            continue
        got = _sound(vals, kept.good.get(name), kept.hours_from, now)
        found = {
            kept.hours_from + timedelta(hours=i): v for i, v in enumerate(got) if v is not None
        }
        if found:
            out[sid] = found
    return out


def with_depth(
    folder: Path, stations: Sequence[WeatherStation], now: datetime
) -> list[WeatherStation]:
    """The stations with the depth from these files put in: the whole of it each time, as a
    reading once taken for sound can turn out a fault."""
    start = model.first_hour(now)
    found = depths(folder, [s.id for s in stations], now)
    out = []
    for s in stations:
        got = found.get(s.id, {})
        if got or s.hourly.depth_cm:
            series = [got.get(start + timedelta(hours=i)) for i in range(model.HOURS + 1)]
            some = any(v is not None for v in series)
            last = max(got) if got else None
            fresh = last is not None and now - last <= timedelta(hours=model.SNOW_NOW_H)
            s = s.model_copy(
                update={
                    "hourly": s.hourly.model_copy(update={"depth_cm": series if some else None}),
                    "depth_cm": got[last] if fresh and last else None,
                }
            )
        out.append(s)
    return out


# --- the gauges --------------------------------------------------------------------------


def read_gauges(folder: Path) -> HourFile | None:
    try:
        return HourFile.model_validate_json((folder / GAUGE_FILE).read_bytes())
    except (OSError, ValidationError):
        return None


def forget_gauges(folder: Path) -> None:
    """Switched off: nothing kept is shown."""
    (folder / GAUGE_FILE).unlink(missing_ok=True)


def refresh_gauges(
    folder: Path, fetcher: Fetcher, ids: Container[str], now: datetime | None = None
) -> HourFile:
    """Read the files not read yet, one at a time, the newest first and `GAUGE_RUN` at most,
    and write what's kept of the stations asked for."""
    now = now or datetime.now(UTC)
    start = model.first_hour(now)
    kept = read_gauges(folder)
    have = {t for t in (kept.files if kept else []) if t >= start}
    hours = _hours(kept, start)
    whole = start + timedelta(hours=model.HOURS - GAUGE_WHOLE_H)
    span = range(model.HOURS - GAUGE_WHOLE_H + 1)
    wanted = [t for i in span if (t := whole - timedelta(hours=i)) not in have]
    failed: list[Exception] = []
    for t in wanted[:GAUGE_RUN]:
        try:
            body = fetcher.get_bytes(url(t, GAUGE_FILES), source=GAUGE_SOURCE)
            got = parse_gauges(unpack(body, MAX_GAUGE_FILE), ids)
        except (FetchError, ValueError) as e:
            if getattr(e, "status", None) != 404:
                failed.append(e)
            elif now - t > timedelta(days=1):
                have.add(t)  # it isn't coming any more
            if len(failed) >= GAUGE_GIVE_UP:
                break
            continue
        have.add(t)
        for sid, readings in got.items():
            for at, vals in model.by_hour(readings).items():
                if start <= at:
                    hours.setdefault(sid, {})[at] = vals["precip_mm"]
    if failed:
        log.warning("gauge files: %d not read: %s", len(failed), failed[0])
    out = HourFile(hours_from=start, files=sorted(have), stations=_series(hours, start))
    model.write_text(folder / GAUGE_FILE, out.model_dump_json(exclude_none=False))
    return out


def with_gauges(
    folder: Path, stations: Sequence[WeatherStation], now: datetime
) -> list[WeatherStation]:
    """The stations with what their gauges caught, or nothing while the gauges are off: all
    of it each time, as with the depth."""
    start = model.first_hour(now)
    caught = _series(_hours(read_gauges(folder), start), start)
    return [
        s.model_copy(update={"hourly": s.hourly.model_copy(update={"precip_mm": caught.get(s.id)})})
        for s in stations
    ]
