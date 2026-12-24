"""FastAPI app: JSON under /api, plus the built frontend with an SPA fallback."""

from __future__ import annotations

import base64
import gzip
import hashlib
import json
import logging
import re
import secrets
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from starlette.datastructures import Headers, MutableHeaders
from starlette.middleware.gzip import GZipMiddleware
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from snowwatch import __version__, cpc, longrange, observations, overlays, spots, webcams
from snowwatch.api.admin import make_admin_router
from snowwatch.api.auth import MIN_PASSWORD, make_auth_router
from snowwatch.api.models import MetaOut
from snowwatch.api.public import make_router
from snowwatch.api.push_api import make_push_router
from snowwatch.api.ratelimit import RateLimiter
from snowwatch.config import load_forecast_config
from snowwatch.http import fetcher_for
from snowwatch.maps import tiles_render as snow_tiles
from snowwatch.maps.point import PointOut
from snowwatch.maps.point import probe as point_probe
from snowwatch.maps.point import read_index as read_point_index
from snowwatch.maps.sat import SatOut, read_index
from snowwatch.observations import ObsOut
from snowwatch.overlays import AtesOut
from snowwatch.settings import Settings, get_settings
from snowwatch.store.db import connect
from snowwatch.tiles import TileCache, gibs_path, gibs_tile, glyphs
from snowwatch.wx.model import StationDaysOut, StationsNowOut
from snowwatch.wx.store import read_station, store

log = logging.getLogger("snowwatch.api")
access = logging.getLogger("snowwatch.access")


def _last_good_run(db: Path) -> dict[str, Any] | None:
    if not db.exists():
        return None
    try:
        conn = connect(db, readonly=True)
        row = conn.execute(
            "SELECT id, kind, status, started_at, finished_at, api_weight, errors_json FROM runs "
            "WHERE status IN ('ok', 'partial') AND finished_at IS NOT NULL "
            "ORDER BY finished_at DESC LIMIT 1"
        ).fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    out = dict(row)
    out["errors"] = len(json.loads(out.pop("errors_json") or "[]"))
    return out


def inline_script_hashes(index: Path) -> list[str]:
    """CSP hashes of the inline scripts in the built index.html (SvelteKit's start-up code)."""
    if not index.exists():
        return []
    html = index.read_text(encoding="utf-8")
    scripts = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, flags=re.S)
    return [
        "'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'"
        for s in scripts
        if s.strip()
    ]


def content_security_policy(script_hashes: list[str]) -> str:
    """What the page may load. Third parties: Mapterhorn elevation tiles (with AWS terrain
    tiles as the fallback) for 3D, shading, slope and contours (fetched),
    any https image (webcam stills come from each resort's own server), and the
    webcam video players in `webcams.frame_hosts` (framed, only when a visitor presses play)."""
    return "; ".join(
        [
            "default-src 'self'",
            "script-src 'self' " + " ".join(script_hashes),
            "worker-src 'self' blob:",
            "child-src 'self' blob:",
            "frame-src " + " ".join(webcams.frame_hosts),
            "style-src 'self' 'unsafe-inline'",
            "img-src 'self' data: blob: https:",
            "font-src 'self' data:",
            "connect-src 'self' https://tiles.mapterhorn.com https://s3.amazonaws.com",
            "manifest-src 'self'",
            "object-src 'none'",
            "base-uri 'self'",
            "form-action 'self'",
            "frame-ancestors 'none'",
        ]
    )


class AccessLog:
    """Each answer's request id and security headers, and the access log line.

    Plain ASGI, not ``@app.middleware("http")``: Starlette's BaseHTTPMiddleware raises
    "No response returned." when a browser drops a request before the answer starts (a
    file answer then sends nothing), so every image or script cancelled by a page closing
    mid-load was logged as a server error with a traceback."""

    def __init__(self, app: ASGIApp, headers: dict[str, str]) -> None:
        self.app = app
        self.headers = headers

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = time.perf_counter()
        method, path = scope["method"], scope["path"]
        request_id = Headers(scope=scope).get("x-request-id", "")[:64] or secrets.token_hex(6)
        answered = False

        async def send_with_headers(message: Message) -> None:
            nonlocal answered
            if message["type"] == "http.response.start":
                answered = True
                status = message["status"]
                ms = (time.perf_counter() - started) * 1000
                # Errors, writes and slow requests at INFO; the steady stream of reads at DEBUG.
                level = (
                    logging.INFO if status >= 400 or method != "GET" or ms > 2000 else logging.DEBUG
                )
                access.log(level, "%s %s %d %.0f ms [%s]", method, path, status, ms, request_id)
                headers = MutableHeaders(scope=message)
                headers["X-Request-ID"] = request_id
                for name, value in self.headers.items():
                    headers.setdefault(name, value)
            await send(message)

        try:
            await self.app(scope, receive, send_with_headers)
        except Exception:
            access.exception("%s %s failed [%s]", method, path, request_id)
            raise
        if not answered:
            access.debug("%s %s client went away [%s]", method, path, request_id)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    prod = settings.env == "prod"
    app = FastAPI(
        title="Snow Watch",
        version=__version__,
        # The interactive API docs are for development; the public site doesn't need them.
        docs_url=None if prod else "/api/docs",
        openapi_url=None if prod else "/api/openapi.json",
        redoc_url=None,
    )
    static = settings.static_root
    csp = content_security_policy(inline_script_hashes(static / "index.html") if static else [])
    security_headers = {
        "Content-Security-Policy": csp,
        "X-Content-Type-Options": "nosniff",
        "X-Frame-Options": "DENY",
        "Referrer-Policy": "strict-origin-when-cross-origin",
        "Permissions-Policy": "geolocation=(self), camera=(), microphone=(), payment=(), usb=()",
        "Cross-Origin-Opener-Policy": "same-origin",
    }
    if prod:
        security_headers["Strict-Transport-Security"] = "max-age=31536000"

    # Compressed answers: JSON (the precipitation index, forecasts, the overview) and the
    # app's own scripts and styles. Behind a tunnel the edge compresses for visitors, but
    # the bytes leave this machine as sent, over the home connection's upload. Pictures
    # and answers already compressed (json_file) pass through as they are. Level 6: most
    # of the gain for a fraction of level 9's time. Added before AccessLog, so it sits
    # inside it and sees each response whole.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)

    app.add_middleware(AccessLog, headers=security_headers)

    @app.get("/api/livez")
    async def livez() -> dict[str, bool]:
        """Process is up. Used by the Docker healthcheck. Async, so it answers on the event
        loop even while every worker thread is busy."""
        return {"ok": True}

    @app.get("/api/health")
    def health() -> JSONResponse:
        """Data freshness. 503 when there is no good run or it is older than STALE_AFTER_H."""
        run = _last_good_run(settings.database)
        stale_after_s = settings.stale_after_h * 3600
        if run is None:
            body: dict[str, Any] = {"status": "no_data", "last_run": None, "age_s": None}
            return JSONResponse(body, status_code=503)
        finished = datetime.fromisoformat(run["finished_at"])
        age_s = (datetime.now(UTC) - finished).total_seconds()
        stale = age_s > stale_after_s
        body = {
            "status": "stale" if stale else "ok",
            "last_run": run,
            "age_s": round(age_s),
            "stale_after_s": round(stale_after_s),
        }
        return JSONResponse(body, status_code=503 if stale else 200)

    app.state.settings = settings
    app.state.forecast_config = load_forecast_config(settings.config_dir / "forecast.yaml")
    # The Manage page's auto-detect (elevation and time zone): the self-hosted server when
    # configured, like the worker.
    app.state.make_fetcher = lambda: fetcher_for(
        settings, tries=2, timeout_s=20, local_timeout_s=30
    )
    # Forecasts anywhere (spots, milestone 2): the API's first forecasts of its own, from
    # the self-hosted server, cached and rate-limited (snowwatch/spots.py). One try at the
    # public hosts (ensembles, NWS alerts): a visitor is waiting, and a 429 would hold the
    # build for a minute.
    app.state.spots = spots.make_service(
        settings,
        app.state.forecast_config,
        lambda: fetcher_for(settings, tries=1, timeout_s=20, local_timeout_s=spots.LOCAL_TIMEOUT_S),
    )

    @app.get("/api/meta", response_model=MetaOut)
    def meta() -> MetaOut:
        """Version and the server-side numbers the app shows (budgets, alert thresholds)."""
        cfg = app.state.forecast_config
        return MetaOut(
            version=__version__,
            commit=settings.git_commit or None,
            open_meteo_daily_budget=settings.open_meteo_daily_budget,
            powder_cm=cfg.flags.powder_cm,
            storm_cm=cfg.flags.storm_cm,
            snowfall_cm_per_mm=cfg.snowfall_cm_per_mm,
            hazard_index=settings.hazard_index != "off",
            local_forecasts=settings.local_open_meteo,
        )

    @app.get("/api/precip")
    def precip_index(request: Request) -> Response:
        """The map's precipitation timeline: frame files, times and the box they cover."""
        return json_file(
            settings.precip_dir / "index.json",
            request,
            0,
            "precipitation frames not ready yet",
            media_type="application/json",
            cache_control="no-cache",
        )

    @app.get("/api/precip/wide")
    def precip_wide_index(request: Request) -> Response:
        """The radar beyond the box: radar and nowcast over most of North America, coarser
        (the same index format; docs/RADAR-PLAN.md M6)."""
        return json_file(
            settings.precip_dir / "wide" / "index.json",
            request,
            0,
            "wide radar frames not ready yet",
            media_type="application/json",
            cache_control="no-cache",
        )

    @app.get("/api/precip/wide/{name}")
    def precip_wide_frame(name: str) -> FileResponse:
        """One frame of the radar beyond the box (as /api/precip/{name})."""
        return _precip_file(name, settings.precip_dir / "wide")

    @app.get("/api/precip/world")
    def precip_world_index(request: Request) -> Response:
        """The radar round the world and its forecast (the same index format, frames as
        numbers alone; docs/RADAR-PLAN.md M8)."""
        return json_file(
            settings.precip_dir / "world" / "index.json",
            request,
            0,
            "world radar frames not ready yet",
            media_type="application/json",
            cache_control="no-cache",
        )

    @app.get("/api/precip/world/{name}")
    def precip_world_frame(name: str) -> FileResponse:
        """One frame of the radar round the world (as /api/precip/{name})."""
        return _precip_file(name, settings.precip_dir / "world")

    @app.get("/api/precip/{name}")
    def precip_frame(name: str) -> FileResponse:
        """One file: a precipitation frame (as a picture, or as numbers), a snow total or a
        frame of another weather layer. Names carry a hash of the contents, so they never
        change."""
        return _precip_file(name, settings.precip_dir)

    def _precip_file(name: str, folder: Path) -> FileResponse:
        """A picture or frame file from `folder` (never from the request: only the
        routes above choose it), checked by name."""
        m = re.fullmatch(r"[a-z]{1,2}\d+l?-[0-9a-f]{12}\.(png|webp|bin|json)", name)
        if not m:
            raise HTTPException(404)
        path = folder / name
        if not path.exists():
            raise HTTPException(404)
        ext = m.group(1)
        types = {
            # A frame as numbers (maps/dataframe.py), a gzip stream as it is.
            "bin": "application/gzip",
            # The pressure layer's isobars and highs and lows (maps/isobars.py).
            "json": "application/json",
        }
        return FileResponse(
            path,
            media_type=types.get(ext, f"image/{ext}"),
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    # The index as last read for tap-for-numbers: (file time, parsed). The worker
    # rewrites it every few minutes.
    point_index: dict[str, tuple[float, dict[str, Any]]] = {}
    # Each tap reads one cell from ~200 small memory-mapped files: cheap, but bounded.
    point_taps = RateLimiter(rate=3, burst=40)

    @app.get("/api/map/point", response_model=PointOut)
    def map_point(
        request: Request,
        lat: float = Query(ge=-85, le=85),
        lon: float = Query(ge=-180, le=180),
    ) -> PointOut:
        """What the map's weather says at a point: snow totals, the typed precipitation
        timeline, snow level, wind, snow on the ground and observed snowfall, with
        loading roses for the next 24 and 72 hours (see snowwatch/maps/point.py)."""
        point_taps.check(request)
        path = settings.precip_dir / "index.json"
        try:
            mtime = path.stat().st_mtime
        except OSError as e:
            raise HTTPException(503, "the map's pictures aren't drawn yet") from e
        hit = point_index.get("index")
        if hit is None or hit[0] != mtime:
            index = read_point_index(path)
            if index is None:
                raise HTTPException(503, "the map's pictures aren't drawn yet")
            hit = (mtime, index)
            point_index["index"] = hit
        bc = app.state.forecast_config.backcountry
        # Beyond the box: the wide loop's radar, else the world's.
        beyond = [
            (loop, settings.precip_dir / name)
            for name in ("wide", "world")
            if (loop := cached_index(name, settings.precip_dir / name / "index.json")) is not None
        ]
        now = time.time()
        out = point_probe(
            hit[1],
            settings.precip_dir,
            settings.map_work_dir / "totals",
            lat,
            lon,
            now,
            bc,
            beyond,
        )
        if app.state.forecast_config.map.long_range:
            out.long_range = longrange.point(settings.longrange_dir, lat, lon, now)
            out.cpc = cpc.point(settings.longrange_dir, lat, lon, now)
        return out

    def cached_index(key: str, path: Path) -> dict[str, Any] | None:
        """An index read once per change of the file (None if it isn't there)."""
        try:
            mtime = path.stat().st_mtime
        except OSError:
            return None
        hit = point_index.get(key)
        if hit is None or hit[0] != mtime:
            index = read_point_index(path)
            if index is None:
                return None
            hit = (mtime, index)
            point_index[key] = hit
        return hit[1]

    tile_cache: TileCache | None = None
    # Tiles already cached are free; each visitor may cause a burst of 300 upstream
    # fetches (a few map screens), then 10 a second.
    tile_misses = RateLimiter(rate=10, burst=300)
    # Snow-total tiles drawn on request have an allowance of their own: a 3D view of a few
    # windows asks for hundreds, and they mustn't use up the base map's (or it theirs).
    snow_tile_draws = RateLimiter(rate=20, burst=600)

    def tiles() -> TileCache:
        nonlocal tile_cache
        tile_cache = tile_cache or TileCache(
            settings.tiles_dir,
            settings.user_agent,
            max_bytes=settings.tiles_max_mb * 1_000_000,
            upstream=settings.tiles_upstream,
        )
        return tile_cache

    @app.get("/api/tiles/{layer}/{z}/{x}/{y}.png")
    @app.get("/api/tiles/{layer}/{z}/{x}/{y}.pbf")
    def tile(layer: str, z: int, x: int, y: int, request: Request) -> Response:
        """Base map, label and ski-run tiles, cached here (see snowwatch/tiles.py)."""
        cache = tiles()
        if not cache.cached(layer, z, x, y):
            tile_misses.check(request)
        got = cache.get(layer, z, x, y)
        if got is None:
            raise HTTPException(404)
        data, media_type = got
        return Response(
            data, media_type=media_type, headers={"Cache-Control": "public, max-age=604800"}
        )

    @app.get("/api/snowtiles/{tiles_id}/{z}/{x}/{y}.png")
    def snow_tile(tiles_id: str, z: int, x: int, y: int, request: Request) -> Response:
        """Terrain-adjusted snow totals: a window's snow by elevation painted on the
        terrain (see snowwatch/maps/tiles_render.py). The id changes with the forecast,
        so a tile never changes."""
        work = settings.map_work_dir
        drawn = (work / "snowtiles" / tiles_id / str(z) / str(x) / f"{y}.png").exists()
        if not drawn and not snow_tiles.known_empty(tiles_id, z, x, y):
            snow_tile_draws.check(request)  # drawing one costs a little, may fetch elevation
        try:
            data = snow_tiles.tile(work / "totals", work / "snowtiles", tiles(), tiles_id, z, x, y)
        except snow_tiles.Unavailable as e:
            raise HTTPException(
                503,
                "elevation tiles unavailable",
                headers={"Cache-Control": "no-store", "Retry-After": "2"},
            ) from e
        if data is None:
            raise HTTPException(404)
        return Response(
            data,
            media_type="image/png",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    # The satellite index as last read: (file time, JSON, gzipped JSON). The worker
    # rewrites it every few hours; the parts' outlines make it worth compressing.
    sat_cache: dict[str, tuple[float, bytes, bytes]] = {}

    @app.get("/api/sat", response_model=SatOut)
    def sat(request: Request) -> Response:
        """Recent satellite imagery: each location's stitched newest-clear view and whole
        clear scenes, and the newest daily VIIRS day (see snowwatch/maps/sat.py)."""
        path = settings.sat_dir / "index.json"
        try:
            mtime = path.stat().st_mtime
        except OSError as e:
            raise HTTPException(503, "satellite views not drawn yet") from e
        hit = sat_cache.get("index")
        if hit is None or hit[0] != mtime:
            index = read_index(path)
            if index is None:
                raise HTTPException(503, "satellite views not drawn yet")
            body = index.model_dump_json().encode()
            hit = (mtime, body, gzip.compress(body, 6))
            sat_cache["index"] = hit
        headers = {"Cache-Control": "public, max-age=300", "Vary": "Accept-Encoding"}
        if "gzip" in request.headers.get("accept-encoding", ""):
            headers["Content-Encoding"] = "gzip"
            return Response(hit[2], media_type="application/json", headers=headers)
        return Response(hit[1], media_type="application/json", headers=headers)

    @app.get("/api/sat/tiles/{view}/{mode}/{z}/{x}/{y}.webp")
    def sat_tile(view: str, mode: str, z: int, x: int, y: int) -> FileResponse:
        """A tile of a drawn satellite view. Names change with the content: kept forever."""
        if not re.fullmatch(r"[0-9a-f]{16}", view) or mode not in ("natural", "snow"):
            raise HTTPException(404)
        if not (0 <= z <= 20 and 0 <= x < 2**z and 0 <= y < 2**z):
            raise HTTPException(404)
        path = settings.sat_dir / "views" / view / mode / str(z) / str(x) / f"{y}.webp"
        if not path.exists():
            raise HTTPException(404)
        return FileResponse(
            path,
            media_type="image/webp",
            headers={"Cache-Control": "public, max-age=31536000, immutable"},
        )

    @app.get("/api/tiles/gibs/{layer}/{day}/{z}/{x}/{y}")
    def gibs(layer: str, day: str, z: int, x: int, y: int, request: Request) -> Response:
        """NASA GIBS daily imagery (VIIRS, HLS) for one day, cached here."""
        cache = tiles()
        path = gibs_path(cache, layer, day, z, x, y)
        if path is None:
            raise HTTPException(404)
        if not path.exists():
            tile_misses.check(request)
        got = gibs_tile(cache, layer, day, z, x, y)
        if got is None:
            raise HTTPException(404)
        data, media_type = got
        return Response(
            data, media_type=media_type, headers={"Cache-Control": "public, max-age=604800"}
        )

    @app.get("/api/glyphs/{stack}/{rng}.pbf")
    def glyph(stack: str, rng: str) -> Response:
        """Fonts for the map's labels, cached here."""
        data = glyphs(tiles(), stack, rng)
        if data is None:
            raise HTTPException(404)
        return Response(
            data,
            media_type="application/x-protobuf",
            headers={"Cache-Control": "public, max-age=2592000"},
        )

    # Small JSON files the worker rewrites now and then, as last read: (file time, JSON,
    # gzipped JSON, ETag). Glaciers and runs compress to about a quarter.
    json_files: dict[Path, tuple[float, bytes, bytes, str]] = {}

    def json_file(
        path: Path,
        request: Request,
        max_age: int,
        missing: str,
        media_type: str = "application/geo+json",
        cache_control: str | None = None,
    ) -> Response:
        """The file, gzipped when the browser takes gzip, and a 304 when it has it already
        (the ETag is a hash of the file)."""
        try:
            mtime = path.stat().st_mtime
        except OSError as e:
            raise HTTPException(503, missing) from e
        hit = json_files.get(path)
        if hit is None or hit[0] != mtime:
            try:
                body = path.read_bytes()
            except OSError as e:  # replaced between the stat and the read: try again
                raise HTTPException(503, missing) from e
            etag = f'"{hashlib.sha256(body).hexdigest()[:20]}"'
            hit = (mtime, body, gzip.compress(body, 6), etag)
            json_files[path] = hit
        headers = {
            "Cache-Control": cache_control or f"public, max-age={max_age}",
            "Vary": "Accept-Encoding",
            "ETag": hit[3],
        }
        if request.headers.get("if-none-match") == hit[3]:
            return Response(status_code=304, headers=headers)
        if "gzip" in request.headers.get("accept-encoding", ""):
            headers["Content-Encoding"] = "gzip"
            return Response(hit[2], media_type=media_type, headers=headers)
        return Response(hit[1], media_type=media_type, headers=headers)

    # The weather stations as last merged: (tag, JSON, gzipped JSON).
    weather_cache: dict[str, tuple[str, bytes, bytes]] = {}

    @app.get("/api/map/weather-stations", response_model=StationsNowOut)
    def map_weather_stations(request: Request) -> Response:
        """Every weather and snow station in the map's box and what it reads now:
        temperature, humidity, wind, snow and precipitation, each only where it's measured
        (hourly, see snowwatch/wx/)."""
        got = store.json(settings.weather_stations_dir)
        if got is None:
            raise HTTPException(503, "weather stations not fetched yet")
        body, tag = got
        hit = weather_cache.get("all")
        if hit is None or hit[0] != tag:
            hit = (tag, body, gzip.compress(body, 6))
            weather_cache["all"] = hit
        headers = {
            "Cache-Control": "public, max-age=600",
            "Vary": "Accept-Encoding",
            "ETag": f'"{tag}"',
        }
        if request.headers.get("if-none-match") == headers["ETag"]:
            return Response(status_code=304, headers=headers)
        if "gzip" in request.headers.get("accept-encoding", ""):
            headers["Content-Encoding"] = "gzip"
            return Response(hit[2], media_type="application/json", headers=headers)
        return Response(hit[1], media_type="application/json", headers=headers)

    @app.get("/api/map/weather-stations/{station_id}")
    def map_weather_station(station_id: str, response: Response) -> StationDaysOut:
        """One station's last five days, a value an hour."""
        got = read_station(settings.weather_stations_dir, station_id)
        if got is None:
            raise HTTPException(404, "no such station")
        response.headers["Cache-Control"] = "public, max-age=300"
        return got

    # The two report files as last merged: (their modification times, JSON, gzipped JSON).
    reports_cache: dict[str, tuple[Any, bytes, bytes]] = {}

    @app.get("/api/avalanche/observations.geojson", response_model=ObsOut)
    def field_reports(request: Request) -> Response:
        """Field reports in the map's box, the last two weeks: Avalanche Canada's Mountain
        Information Network (hourly, see snowwatch/observations.py) and NWAC's
        observations page (every few hours, see snowwatch/nwac_obs.py), newest first."""
        paths = (settings.obs_path, settings.nwac_obs_path)
        stamps: list[float | None] = []
        for path in paths:
            try:
                stamps.append(path.stat().st_mtime)
            except OSError:
                stamps.append(None)
        if all(t is None for t in stamps):
            raise HTTPException(503, "field reports not fetched yet")
        hit = reports_cache.get("all")
        if hit is None or hit[0] != stamps:
            merged = observations.merge(*(observations.read(p) for p in paths))
            if merged is None:
                raise HTTPException(503, "field reports not fetched yet")
            body = merged.model_dump_json().encode()
            hit = (stamps, body, gzip.compress(body, 6))
            reports_cache["all"] = hit
        headers = {"Cache-Control": "public, max-age=600", "Vary": "Accept-Encoding"}
        if "gzip" in request.headers.get("accept-encoding", ""):
            headers["Content-Encoding"] = "gzip"
            return Response(hit[2], media_type="application/geo+json", headers=headers)
        return Response(hit[1], media_type="application/geo+json", headers=headers)

    # The owner's ATES files as last read: (file listing, JSON, gzipped JSON).
    ates_cache: dict[str, tuple[Any, bytes, bytes]] = {}

    @app.get("/api/overlays/ates.geojson", response_model=AtesOut)
    def ates(request: Request) -> Response:
        """ATES terrain ratings from the files the owner put in data/overlays/ (see
        snowwatch/overlays.py). 404 when there are none, so the map doesn't offer them."""
        k = overlays.key(settings.overlays_dir)
        if not k:
            raise HTTPException(404, "no ATES files on this server")
        hit = ates_cache.get("ates")
        if hit is None or hit[0] != k:
            body = overlays.build(settings.overlays_dir).model_dump_json().encode()
            hit = (k, body, gzip.compress(body, 6))
            ates_cache["ates"] = hit
        headers = {"Cache-Control": "public, max-age=300", "Vary": "Accept-Encoding"}
        if "gzip" in request.headers.get("accept-encoding", ""):
            headers["Content-Encoding"] = "gzip"
            return Response(hit[2], media_type="application/geo+json", headers=headers)
        return Response(hit[1], media_type="application/geo+json", headers=headers)

    @app.get("/api/osm/ski.geojson")
    def ski_map(request: Request) -> Response:
        """Ski runs, lifts, peaks, huts, trailheads, passes, cliffs, glaciers and ski routes
        around the locations (refreshed weekly by the worker, see snowwatch/osm.py)."""
        return json_file(settings.osm_path, request, 3600, "ski map data not fetched yet")

    @app.get("/api/osm/labels.geojson")
    def map_labels(request: Request) -> Response:
        """Rivers, creeks and lakes around the locations, named over imagery
        (refreshed weekly by the worker, see snowwatch/osmlabels.py)."""
        return json_file(settings.osm_labels_path, request, 3600, "map label data not fetched yet")

    @app.get("/api/map/coastline.geojson")
    def coastline(request: Request) -> Response:
        """The world's coasts (Natural Earth 1:50m, config/coastline.geojson), drawn over
        the pressure layer's colours so land and sea show through them."""
        return json_file(
            settings.config_dir / "coastline.geojson", request, 86400, "coastline missing"
        )

    if settings.owner_password and len(settings.owner_password) < MIN_PASSWORD:
        log.error(
            "OWNER_PASSWORD is shorter than %d characters; owner sign-in is off", MIN_PASSWORD
        )
    app.include_router(make_auth_router())
    app.include_router(make_router())
    app.include_router(make_admin_router())
    app.include_router(make_push_router())

    if static is not None and (static / "index.html").exists():
        root = static.resolve()
        fresh = {"Cache-Control": "no-cache"}  # always check for a new version
        forever = {"Cache-Control": "public, max-age=31536000, immutable"}

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            if path.startswith("api/") or path == "api":
                raise HTTPException(status_code=404)
            target = (root / path).resolve()
            if path and target.is_file() and target.is_relative_to(root):
                # File names under _app/immutable carry a content hash.
                headers = forever if path.startswith("_app/immutable/") else fresh
                return FileResponse(target, headers=headers)
            return FileResponse(root / "index.html", headers=fresh)

    return app


def production_app() -> FastAPI:
    """What the server runs (`uvicorn --factory snowwatch.api.app:production_app`):
    the app with JSON-line logging."""
    from snowwatch.logs import setup_logging

    setup_logging()
    return create_app()


app = create_app()
