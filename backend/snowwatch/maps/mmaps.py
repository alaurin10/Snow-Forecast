"""Memory-mapped .npy files kept open between requests.

A tap on the map reads one cell from each of several hundred probe files; opening and
mapping each one again costs far more than reading the cell. A map is kept per file as
it is on disk (its inode and modification time), so a file rewritten in place or pruned
is never read stale, and maps of files since replaced or deleted are swept out now and
then so they don't keep deleted files' disk space.
"""

from __future__ import annotations

import os
import threading
import time
from collections import OrderedDict
from pathlib import Path

import numpy as np

KEPT = 1024  # open maps at most (a busy map has 600–800 frames)
SWEEP_EVERY = 64  # new maps between sweeps for files gone or replaced
SWEEP_S = 60.0  # and at most this long

_Key = tuple[str, int, int]


class Maps:
    def __init__(self, kept: int = KEPT) -> None:
        self.kept = kept
        self._items: OrderedDict[_Key, np.ndarray] = OrderedDict()
        self._lock = threading.Lock()
        self._added = 0
        self._swept = time.monotonic()

    def load(self, path: Path) -> np.ndarray:
        """The file, memory-mapped read-only. Raises OSError or ValueError like np.load."""
        st = os.stat(path)
        key = (str(path), st.st_ino, st.st_mtime_ns)
        with self._lock:
            arr = self._items.get(key)
            if arr is not None:
                self._items.move_to_end(key)
            stale = time.monotonic() - self._swept > SWEEP_S
        if stale:
            self.sweep()
        if arr is not None:
            return arr
        new: np.ndarray = np.load(path, mmap_mode="r")
        with self._lock:
            self._items[key] = new
            self._added += 1
            while len(self._items) > self.kept:
                self._items.popitem(last=False)
            sweep = self._added % SWEEP_EVERY == 0
        if sweep:
            self.sweep()
        return new

    def sweep(self) -> None:
        """Drop the maps of files since deleted or replaced."""
        with self._lock:
            keys = list(self._items)
            self._swept = time.monotonic()
        gone = []
        for key in keys:
            try:
                st = os.stat(key[0])
            except OSError:
                gone.append(key)
                continue
            if (st.st_ino, st.st_mtime_ns) != key[1:]:
                gone.append(key)
        with self._lock:
            for key in gone:
                self._items.pop(key, None)

    def __len__(self) -> int:
        return len(self._items)


MAPS = Maps()


def load(path: Path) -> np.ndarray:
    return MAPS.load(path)
