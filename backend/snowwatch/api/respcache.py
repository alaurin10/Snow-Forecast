"""Finished responses for the endpoints that read every location (/overview, /compare,
/map/clouds, ...), built once per change of what they read rather than on every request.

Each entry is keyed by a version of its inputs: every location's newest snapshot run id,
the locations rows, and (where an endpoint shows avalanche danger) the avalanche
fetches. A new worker snapshot or a location edit changes the key, so the next request
rebuilds. Endpoints that also read the clock (avalanche expiry, today's date) pass a time
limit as well. The ETag is a hash of the body, so a rebuild that changes nothing still
answers 304.
"""

from __future__ import annotations

import gzip
import hashlib
import sqlite3
import threading
import time
from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass

from fastapi import Request
from fastapi.responses import Response
from pydantic import BaseModel

# Browsers keep a copy a minute (the client's own memo in api.ts is a minute too), then
# recheck with the ETag: a new run reaches them within a minute, and a recheck with
# nothing new is a 304.
CACHE_CONTROL = "public, max-age=60, stale-while-revalidate=300"


@dataclass(frozen=True)
class Entry:
    key: Hashable
    built_at: float
    etag: str
    raw: bytes
    gz: bytes


def snapshot_version(conn: sqlite3.Connection) -> tuple[tuple[str, int], ...]:
    """Every location's newest snapshot run id: changes with each new worker snapshot."""
    return tuple(
        (r[0], r[1])
        for r in conn.execute(
            "SELECT location_id, MAX(run_id) FROM snapshots GROUP BY location_id "
            "ORDER BY location_id"
        )
    )


def locations_version(conn: sqlite3.Connection) -> str:
    """A hash of the locations rows: changes with any add, edit, reorder or archive."""
    h = hashlib.sha256()
    for r in conn.execute("SELECT * FROM locations ORDER BY id"):
        h.update(repr(tuple(r)).encode())
    return h.hexdigest()[:16]


def avalanche_version(conn: sqlite3.Connection) -> tuple[int, str | None]:
    """Changes with each avalanche fetch (and each prune)."""
    row = conn.execute("SELECT COUNT(*), MAX(fetched_at) FROM avalanche").fetchone()
    return (int(row[0]), row[1])


def forecast_version(conn: sqlite3.Connection, *, avalanche: bool = False) -> Hashable:
    """The key for an endpoint built from snapshots and locations (and avalanche)."""
    key: tuple[Hashable, ...] = (snapshot_version(conn), locations_version(conn))
    if avalanche:
        key += (avalanche_version(conn),)
    return key


class ResponseCache:
    """One finished JSON response per name, rebuilt when its key changes or it is older
    than its time limit. One per app (make_router), so apps never share entries. Names
    with a query after a colon ("plan:2026-12-11") form a family that shares one key."""

    def __init__(self) -> None:
        self._entries: dict[str, Entry] = {}
        self._locks: dict[str, threading.Lock] = {}
        self._guard = threading.Lock()

    def clear(self) -> None:
        self._entries.clear()

    def _lock(self, name: str) -> threading.Lock:
        with self._guard:
            return self._locks.setdefault(name, threading.Lock())

    def _fresh(self, name: str, key: Hashable, ttl: float | None) -> Entry | None:
        hit = self._entries.get(name)
        if hit is None or hit.key != key:
            return None
        if ttl is not None and time.monotonic() - hit.built_at > ttl:
            return None
        return hit

    def get(
        self,
        name: str,
        key: Hashable,
        build: Callable[[], BaseModel | Sequence[BaseModel]],
        *,
        ttl: float | None = None,
    ) -> Entry:
        hit = self._fresh(name, key, ttl)
        if hit is not None:
            return hit
        with self._lock(name):  # two misses at once build once
            hit = self._fresh(name, key, ttl)
            if hit is not None:
                return hit
            raw = _dump(build())
            hit = Entry(
                key=key,
                built_at=time.monotonic(),
                etag='"' + hashlib.sha256(raw).hexdigest()[:16] + '"',
                raw=raw,
                gz=gzip.compress(raw, 6, mtime=0),
            )
            self._entries[name] = hit
            # Entries of the same family ("plan:2026-12-11") built on an older key are
            # out of date and may never be asked for again (a past date): drop them.
            family = name.split(":", 1)[0]
            for other in [n for n in self._entries if n.split(":", 1)[0] == family]:
                if self._entries[other].key != key:
                    del self._entries[other]
            return hit

    def respond(
        self,
        request: Request,
        name: str,
        key: Hashable,
        build: Callable[[], BaseModel | Sequence[BaseModel]],
        *,
        ttl: float | None = None,
    ) -> Response:
        return send(request, self.get(name, key, build, ttl=ttl))


def _dump(value: BaseModel | Sequence[BaseModel]) -> bytes:
    if isinstance(value, BaseModel):
        return value.model_dump_json().encode()
    return b"[" + b",".join(v.model_dump_json().encode() for v in value) + b"]"


def send(request: Request, entry: Entry) -> Response:
    """The entry as sent: 304 when the browser has it, gzipped when it takes gzip."""
    headers = {
        "ETag": entry.etag,
        "Cache-Control": CACHE_CONTROL,
        "Vary": "Accept-Encoding",
    }
    if request.headers.get("if-none-match") == entry.etag:
        return Response(status_code=304, headers=headers)
    if "gzip" in request.headers.get("accept-encoding", ""):
        headers["Content-Encoding"] = "gzip"
        return Response(entry.gz, media_type="application/json", headers=headers)
    return Response(entry.raw, media_type="application/json", headers=headers)
