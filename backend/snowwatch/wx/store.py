"""The stations' files as the API serves them (the worker writes them, `model.write`)."""

from __future__ import annotations

import threading
from collections.abc import Iterable, Sequence
from datetime import datetime
from pathlib import Path

from pydantic import ValidationError

from snowwatch.wx import model
from snowwatch.wx.model import StationDaysOut, StationNow, StationsNowOut, WeatherStation

SOURCES = ("noaa", "canada", "snow")

Stamp = tuple[int, ...]


def stamp(folder: Path) -> Stamp:
    """When each source's files were written: changes when any does."""
    out = []
    for source in SOURCES:
        try:
            out.append(model.now_path(folder, source).stat().st_mtime_ns)
        except OSError:
            out.append(0)
    return tuple(out)


def read_now(folder: Path) -> StationsNowOut | None:
    """Every station as the map draws it, or None before any source has been read."""
    out: StationsNowOut | None = None
    for source in SOURCES:
        try:
            got = StationsNowOut.model_validate_json(model.now_path(folder, source).read_bytes())
        except (OSError, ValueError):
            continue
        if out is None:
            out = StationsNowOut(generated_at=got.generated_at, stations=[], errors=[])
        out.generated_at = max(out.generated_at, got.generated_at)
        out.stations += got.stations
        out.errors += [f"{source}: {e}" for e in got.errors]
    return out


def read_stations(folder: Path, ids: Sequence[str]) -> list[StationDaysOut]:
    """Some stations' five days, in the order asked for. Their lines are found by how they
    start, not by reading every station's."""
    starts = {f'{{"id":"{sid}",': sid for sid in ids}
    prefixes = tuple(starts)
    got: dict[str, StationDaysOut] = {}
    for source in SOURCES:
        if len(got) == len(starts):
            break
        try:
            with model.days_path(folder, source).open() as f:
                head = model.Days.model_validate_json(next(f))
                for line in f:
                    if prefixes and line.startswith(prefixes):
                        s = WeatherStation.model_validate_json(line)
                        got[s.id] = StationDaysOut(
                            hours_from=head.hours_from, station=model.without_stuck_wind(s)
                        )
        except (OSError, StopIteration, ValidationError):
            continue
    return [got[sid] for sid in ids if sid in got]


def read_station(folder: Path, sid: str) -> StationDaysOut | None:
    return next(iter(read_stations(folder, [sid])), None)


def on_one_clock(got: Iterable[StationDaysOut]) -> tuple[str | None, list[WeatherStation]]:
    """Several stations with their hours starting at the same one, the newest file's."""
    all_ = list(got)
    if not all_:
        return None, []
    first = max(x.hours_from for x in all_)
    start = datetime.fromisoformat(first)
    return first, [
        model.shifted(x.station, datetime.fromisoformat(x.hours_from), start) for x in all_
    ]


class Store:
    """The merged list, kept in memory until a file changes."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._at: tuple[Path, Stamp] | None = None
        self._now: StationsNowOut | None = None
        self._json = b""

    def _fresh(self, folder: Path) -> None:
        at = (folder, stamp(folder))
        if at != self._at:
            self._now = read_now(folder)
            self._json = self._now.model_dump_json(exclude_none=True).encode() if self._now else b""
            self._at = at

    def stations(self, folder: Path) -> list[StationNow]:
        with self._lock:
            self._fresh(folder)
            return self._now.stations if self._now else []

    def json(self, folder: Path) -> tuple[bytes, str] | None:
        """The list as it's sent, and a tag that changes with it."""
        with self._lock:
            self._fresh(folder)
            if not self._now or self._at is None:
                return None
            return self._json, "-".join(f"{t:x}" for t in self._at[1])


store = Store()
