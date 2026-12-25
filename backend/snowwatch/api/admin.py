"""Owner-only endpoints for the Manage page (see api/auth.py for the owner role)."""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Callable, Iterator
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field

from snowwatch import jobs, overlays
from snowwatch.api.auth import Owner
from snowwatch.budget import ensemble_weight
from snowwatch.budget import plan as budget_plan
from snowwatch.config import get_forecast_config
from snowwatch.ensembles import label, local_systems
from snowwatch.http import Fetcher
from snowwatch.locations import service
from snowwatch.locations.from_catalog import already_added
from snowwatch.locations.resolve import ResolveIn, ResolveOut, resolve
from snowwatch.models import Location
from snowwatch.overlays import OverlayFile
from snowwatch.settings import Settings
from snowwatch.sources.openmeteo import local_daily_weight
from snowwatch.store import repo
from snowwatch.store.db import connect


class CatalogItem(BaseModel):
    id: str
    name: str
    country: str | None
    region: str | None
    lat: float
    lon: float
    min_elev_m: float | None
    max_elev_m: float | None
    website: str | None


class JobOut(BaseModel):
    id: int
    kind: str
    location_id: str | None
    status: str
    created_at: str
    finished_at: str | None
    error: str | None
    arg: str | None = None  # a catalog job's catalog id


class CatalogAddIn(BaseModel):
    """Ski areas to add from the catalog, each resolved and saved by the worker."""

    ids: list[str] = Field(min_length=1, max_length=25)


class CatalogAddOut(BaseModel):
    jobs: list[JobOut]  # one per ski area queued
    skipped: dict[str, str] = {}  # catalog id -> why (unknown, already added)


class SaveOut(BaseModel):
    location: Location
    job_id: int | None


class TierOut(BaseModel):
    n: int
    label: str
    weight: float  # public ensembles a day at this tier, for the active locations


class BudgetOut(BaseModel):
    """Estimated daily Open-Meteo use. `per_location` and `total` count against the public
    daily limit (`budget`): everything without a self-hosted server, only ensembles with
    one (`local_forecasts`)."""

    per_location: dict[str, float]
    total: float
    budget: int
    active: int
    max_locations: int
    local_forecasts: bool
    ensembles_total: float  # public: every system not in ensembles_local
    forecasts_total: float  # self-hosted (free) when local_forecasts, else public
    public_used_today: float  # from the usage ledger, UTC day
    # Ensemble systems the self-hosted server answers now (OPEN_METEO_ENSEMBLES=local,
    # run fresh), free: GEFS, ECMWF ENS, GEPS.
    ensembles_local: list[str] = []
    # The ensemble budget planner (milestone 4): the tier in use for the systems on the
    # public API, what it costs, what's available, and every tier's cost.
    tier: int = 1
    tier_label: str = ""
    tier_fits: bool = True
    ensembles_available: float = 0.0
    tiers: list[TierOut] = []


class LookupStatus(BaseModel):
    ski_areas: int
    snotel_stations: int
    avy_zones: int


def db_rw(request: Request) -> Iterator[sqlite3.Connection]:
    settings: Settings = request.app.state.settings
    conn = connect(settings.database)
    try:
        yield conn
    finally:
        conn.close()


RW = Annotated[sqlite3.Connection, Depends(db_rw)]


def _fetcher(request: Request) -> Fetcher:
    make: Callable[[], Fetcher] = request.app.state.make_fetcher
    return make()


def make_admin_router() -> APIRouter:
    r = APIRouter(prefix="/api/admin")

    @r.get("/locations", response_model=list[Location])
    def all_locations(_: Owner, conn: RW) -> list[Location]:
        return service.list_locations(conn, include_inactive=True)

    @r.get("/overlays", response_model=list[OverlayFile])
    def list_overlays(request: Request, _: Owner) -> list[OverlayFile]:
        """The ATES files on the map, each with its shapes by rating or why it can't be read."""
        settings: Settings = request.app.state.settings
        return overlays.build(settings.overlays_dir).files

    @r.put("/overlays/{name}", response_model=OverlayFile)
    async def put_overlay(name: str, request: Request, _: Owner) -> OverlayFile:
        """Add or replace an ATES file (the body is the file: KMZ, KML or GeoJSON). It's
        read first and refused, with the reason, if it holds no usable shapes."""
        if not overlays.valid_name(name):
            raise HTTPException(400, "name it like area.kmz, area.kml or area.geojson")
        data = await request.body()
        try:
            got = overlays.read_file(name, data)
        except overlays.BadOverlay as e:
            raise HTTPException(400, f"{name}: {e}") from e
        settings: Settings = request.app.state.settings
        d = settings.overlays_dir
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f".{name}.tmp"
        tmp.write_bytes(data)
        tmp.replace(d / name)
        counts: dict[str, int] = {}
        for f in got:
            counts[f.properties.rating] = counts.get(f.properties.rating, 0) + 1
        return OverlayFile(name=name, bytes=len(data), features=len(got), ratings=counts)

    @r.delete("/overlays/{name}")
    def delete_overlay(name: str, request: Request, _: Owner) -> dict[str, bool]:
        settings: Settings = request.app.state.settings
        if not overlays.valid_name(name) or not (settings.overlays_dir / name).is_file():
            raise HTTPException(404, f"no file {name!r}")
        (settings.overlays_dir / name).unlink()
        return {"ok": True}

    @r.get("/lookups", response_model=LookupStatus)
    def lookups(_: Owner, conn: RW) -> LookupStatus:
        def n(table: str) -> int:
            return int(conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])

        return LookupStatus(
            ski_areas=n("catalog_ski_areas"),
            snotel_stations=n("snotel_stations"),
            avy_zones=n("avy_zones"),
        )

    @r.post("/lookups/refresh", response_model=JobOut)
    def refresh_lookups(_: Owner, conn: RW) -> JobOut:
        return _job(conn, jobs.enqueue(conn, "lookups", None, "owner"))

    @r.get("/catalog/search", response_model=list[CatalogItem])
    def catalog_search(
        _: Owner, conn: RW, q: str = Query(min_length=2, max_length=60)
    ) -> list[CatalogItem]:
        where, params = catalog_query(q)
        rows = conn.execute(
            f"SELECT * FROM catalog_ski_areas WHERE {where} ORDER BY length(name), name LIMIT 20",
            params,
        )
        return [CatalogItem.model_validate(dict(row)) for row in rows]

    @r.post("/locations/catalog", response_model=CatalogAddOut, status_code=202)
    def add_from_catalog(body: CatalogAddIn, request: Request, _: Owner, conn: RW) -> CatalogAddOut:
        """Queue several catalog ski areas; the worker resolves and saves each with every
        auto-detected suggestion, then fetches its forecast (Manage's multi-select)."""
        settings: Settings = request.app.state.settings
        skipped: dict[str, str] = {}
        queued: list[str] = []
        pending = {
            r["arg"]
            for r in conn.execute(
                "SELECT arg FROM jobs WHERE kind = 'catalog' AND status IN ('queued', 'running')"
            )
        }
        for cid in dict.fromkeys(body.ids):
            row = conn.execute("SELECT name FROM catalog_ski_areas WHERE id = ?", (cid,)).fetchone()
            if row is None:
                skipped[cid] = "not in the ski-area list"
            elif (have := already_added(conn, cid)) is not None:
                skipped[cid] = f"already added as {have.name}"
            elif cid in pending:
                skipped[cid] = "already being added"
            else:
                queued.append(cid)
        room = settings.max_locations - service.count_active(conn) - len(pending)
        if len(queued) > room:
            raise HTTPException(
                409,
                f"at most {settings.max_locations} active locations: room for {max(room, 0)} more",
            )
        ids = [jobs.enqueue(conn, "catalog", None, "owner", arg=cid) for cid in queued]
        return CatalogAddOut(jobs=[_job(conn, i) for i in ids], skipped=skipped)

    @r.post("/locations/resolve", response_model=ResolveOut)
    def resolve_location(body: ResolveIn, request: Request, _: Owner, conn: RW) -> ResolveOut:
        with _fetcher(request) as fetcher:
            out = resolve(conn, fetcher, body)
            repo.record_usage(conn, fetcher)
            return out

    @r.post("/locations", response_model=SaveOut, status_code=201)
    def create(loc: Location, request: Request, _: Owner, conn: RW) -> SaveOut:
        if service.get_location(conn, loc.id) is not None:
            raise HTTPException(409, f"a location with id {loc.id!r} already exists")
        loc = loc.model_copy(update={"sort_order": _next_order(conn)})
        _upsert(request, conn, loc, "owner")
        job = jobs.enqueue(conn, "pull", loc.id, "owner") if loc.active else None
        return SaveOut(location=loc, job_id=job)

    @r.put("/locations/order")
    def reorder(ids: list[str], _: Owner, conn: RW) -> dict[str, bool]:
        service.set_order(conn, ids)
        return {"ok": True}

    @r.put("/locations/{location_id}", response_model=SaveOut)
    def update(location_id: str, loc: Location, request: Request, _: Owner, conn: RW) -> SaveOut:
        old = service.get_location(conn, location_id)
        if old is None:
            raise HTTPException(404, f"unknown location {location_id!r}")
        if loc.id != location_id:
            raise HTTPException(400, "the id can't be changed")
        loc = loc.model_copy(update={"sort_order": old.sort_order})
        _upsert(request, conn, loc, "owner")
        # What the forecast is made from or carries (its name, links and webcams travel in
        # it): an edit to any of these shows after a new one.
        shown = [
            *("name", "kind", "region", "country", "tz", "bands", "snotel", "avy"),
            *("active", "links", "webcams"),
        ]
        changed = any(getattr(old, k) != getattr(loc, k) for k in shown)
        job = jobs.enqueue(conn, "pull", loc.id, "owner") if loc.active and changed else None
        return SaveOut(location=loc, job_id=job)

    @r.delete("/locations/{location_id}")
    def archive(location_id: str, _: Owner, conn: RW) -> dict[str, bool]:
        if service.get_location(conn, location_id) is None:
            raise HTTPException(404, f"unknown location {location_id!r}")
        service.archive_location(conn, location_id)
        return {"ok": True}

    @r.post("/locations/{location_id}/refresh", response_model=JobOut)
    def refresh(location_id: str, _: Owner, conn: RW) -> JobOut:
        if service.get_location(conn, location_id) is None:
            raise HTTPException(404, f"unknown location {location_id!r}")
        return _job(conn, jobs.enqueue(conn, "pull", location_id, "owner"))

    @r.get("/jobs/{job_id}", response_model=JobOut)
    def job(job_id: int, _: Owner, conn: RW) -> JobOut:
        return _job(conn, job_id)

    @r.get("/budget", response_model=BudgetOut)
    def budget(request: Request, _: Owner, conn: RW) -> BudgetOut:
        settings: Settings = request.app.state.settings
        cfg = get_forecast_config()
        locs = service.list_locations(conn)
        local_ens = local_systems(settings, cfg.ensembles)
        local = settings.local_open_meteo
        public = [sy for sy in cfg.ensembles if sy not in local_ens]
        plan = budget_plan(
            locs,
            cfg,
            budget=settings.open_meteo_daily_budget,
            public=public,
            local_forecasts=local,
        )
        ens = {loc.id: ensemble_weight([loc], cfg, plan.tier, public) for loc in locs}
        fc = {loc.id: local_daily_weight(loc, cfg) for loc in locs}
        per = {k: round(ens[k] + (0.0 if local else fc[k]), 1) for k in ens}
        return BudgetOut(
            per_location=per,
            total=round(sum(per.values()), 1),
            budget=settings.open_meteo_daily_budget,
            active=len(locs),
            max_locations=settings.max_locations,
            local_forecasts=local,
            ensembles_total=round(sum(ens.values()), 1),
            forecasts_total=round(sum(fc.values()), 1),
            public_used_today=repo.usage_today(conn).public_weight,
            ensembles_local=[label(sy) for sy in local_ens],
            tier=plan.tier.n,
            tier_label=plan.tier.label,
            tier_fits=plan.fits,
            ensembles_available=plan.available,
            tiers=[TierOut(n=t.n, label=t.label, weight=w) for t, w in plan.weights],
        )

    return r


SYNONYMS = {
    "mt": ("mt", "mount"),
    "mount": ("mount", "mt"),
    "st": ("st", "saint"),
    "saint": ("saint", "st"),
}
NORMALISED_NAME = "REPLACE(REPLACE(LOWER(name), '.', ''), '-', ' ')"


def catalog_query(q: str) -> tuple[str, list[str]]:
    """Every word must appear in the name, ignoring case and punctuation
    ("mt baker" finds "Mt Baker"; "mount hood" finds "Mt. Hood Meadows")."""
    words = re.findall(r"[a-z0-9]+", q.lower()) or [""]
    clauses, params = [], []
    for w in words:
        alts = SYNONYMS.get(w, (w,))
        clauses.append("(" + " OR ".join(f"{NORMALISED_NAME} LIKE ?" for _ in alts) + ")")
        params += [f"%{a}%" for a in alts]
    return " AND ".join(clauses), params


def _next_order(conn: sqlite3.Connection) -> int:
    row = conn.execute("SELECT COALESCE(MAX(sort_order), -1) + 1 FROM locations").fetchone()
    return int(row[0])


def _upsert(request: Request, conn: sqlite3.Connection, loc: Location, by: str | None) -> None:
    settings: Settings = request.app.state.settings
    try:
        service.upsert_location(conn, loc, max_locations=settings.max_locations, by=by)
    except service.LocationLimitError as e:
        raise HTTPException(409, str(e)) from e


def _job(conn: sqlite3.Connection, job_id: int) -> JobOut:
    row: Any = conn.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()
    if row is None:
        raise HTTPException(404, f"no job {job_id}")
    return JobOut.model_validate(dict(row))
