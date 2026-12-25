"""Finished responses for the endpoints that read every location (/overview, /compare,
/map/clouds, ...), built once per change of what they read rather than on every request.

Each entry is keyed by a version of its inputs: every location's newest snapshot run id,
the locations rows, and (where an endpoint shows avalanche danger) the avalanche
fetches. A new worker snapshot or a location edit changes the key, so the next request
rebuilds. Endpoints that also read the clock (avalanche expiry, today's date) pass a time
limit as well. The ETag is a hash of the body, so a rebuild that changes nothing still
answers 304.

`send` and `reply` are how every endpoint sends JSON that browsers keep: tagged, and a 304
when the browser has it already.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import sqlite3
import threading
import time
from collections.abc import Callable, Hashable, Mapping, Sequence
from dataclasses import dataclass

from fastapi import Request
from fastapi.responses import Response
from pydantic import BaseModel

# Browsers keep a copy a minute (the client's own memo in api.ts is a minute too), then
# recheck with the ETag: a new run reaches them within a minute, and a recheck with
# nothing new is a 304.
CACHE_CONTROL = "public, max-age=60, stale-while-revalidate=300"


@dataclass(frozen=True)
class Body:
    """A finished answer: its tag, and the body gzipped and (when at hand) plain."""

    etag: str
    gz: bytes
    raw: bytes | None = None


@dataclass(frozen=True, kw_only=True)
class Entry(Body):
    key: Hashable
    built_at: float


def tag(raw: bytes) -> str:
    """An ETag from the content."""
    return f'"{hashlib.sha256(raw).hexdigest()[:20]}"'


def packed(raw: bytes) -> Body:
    """An answer ready to send, any number of times."""
    return Body(tag(raw), gzip.compress(raw, 6, mtime=0), raw)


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

    def _forget(self, name: str) -> None:
        """Drop a name's lock. One still waiting on it goes ahead when it's released."""
        with self._guard:
            self._locks.pop(name, None)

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
            try:
                body = packed(dump(build()))
            except BaseException:
                self._forget(name)  # a made-up date leaves nothing behind
                raise
            hit = Entry(body.etag, body.gz, body.raw, key=key, built_at=time.monotonic())
            self._entries[name] = hit
            # Entries of the same family ("plan:2026-12-11") built on an older key are
            # out of date and may never be asked for again (a past date): drop them.
            family = name.split(":", 1)[0]
            for other in [n for n in self._entries if n.split(":", 1)[0] == family]:
                if self._entries[other].key != key:
                    del self._entries[other]
                    self._forget(other)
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


Answer = BaseModel | Sequence[BaseModel] | Mapping[str, BaseModel]


def dump(value: Answer) -> bytes:
    if isinstance(value, BaseModel):
        return value.model_dump_json().encode()
    if isinstance(value, Mapping):
        items = (json.dumps(k) + ":" + v.model_dump_json() for k, v in value.items())
        return ("{" + ",".join(items) + "}").encode()
    return b"[" + b",".join(v.model_dump_json().encode() for v in value) + b"]"


def unchanged(request: Request, etag: str) -> bool:
    """Whether the browser has this version already: its If-None-Match names the tag. The
    comparison is the weak one, as the standard asks. A proxy that compresses an answer on
    its way (Cloudflare) marks the tag as weak (W/"..."), and the browser sends that back."""
    sent = request.headers.get("if-none-match", "")
    own = etag.removeprefix("W/")
    return any(t.strip().removeprefix("W/") in (own, "*") for t in sent.split(","))


def send(
    request: Request,
    body: Body,
    *,
    cache_control: str = CACHE_CONTROL,
    media_type: str = "application/json",
) -> Response:
    """A kept answer as sent: 304 when the browser has it, gzipped when it takes gzip."""
    headers = {"ETag": body.etag, "Cache-Control": cache_control, "Vary": "Accept-Encoding"}
    if unchanged(request, body.etag):
        return Response(status_code=304, headers=headers)
    if "gzip" in request.headers.get("accept-encoding", ""):
        headers["Content-Encoding"] = "gzip"
        return Response(body.gz, media_type=media_type, headers=headers)
    raw = gzip.decompress(body.gz) if body.raw is None else body.raw
    return Response(raw, media_type=media_type, headers=headers)


def reply(request: Request, value: Answer, *, cache_control: str = CACHE_CONTROL) -> Response:
    """An answer made for this request alone: 304 when it's what the browser has, else the
    JSON (compressed on its way out by the app's GZipMiddleware)."""
    raw = dump(value)
    headers = {"ETag": tag(raw), "Cache-Control": cache_control}
    if unchanged(request, headers["ETag"]):
        return Response(status_code=304, headers=headers | {"Vary": "Accept-Encoding"})
    return Response(raw, media_type="application/json", headers=headers)
