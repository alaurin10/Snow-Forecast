"""One run: fetch every active location, build its snapshot, store it.

A location that fails keeps its last good snapshot; one failing location
never stops the others. Only the blend and multi-model responses are
required; everything else (upper air, ensembles, alerts, SNOTEL) is optional
and a failure there becomes a warning.
"""

from __future__ import annotations

import dataclasses
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from snowwatch import budget, mountain
from snowwatch import ensembles as ens
from snowwatch.analysis.build import build_snapshot
from snowwatch.analysis.flags import flag_key
from snowwatch.analysis.pressure import Outlook
from snowwatch.calibrate import calibration_for
from snowwatch.capture import load_fixture
from snowwatch.config import ForecastConfig
from snowwatch.http import Fetcher, FetchError
from snowwatch.inputs import inputs_from_responses
from snowwatch.locations import service
from snowwatch.models import Location
from snowwatch.modelwatch import runs_for
from snowwatch.sources import acis, bc_asws, eccc, nws, snotel
from snowwatch.sources.base import Request, fetch
from snowwatch.sources.openmeteo import (
    SOURCE,
    blend_request,
    cloud_requests,
    ensemble_request,
    merge_models,
    multimodel_request,
    older_past_request,
    station_past_request,
    station_request,
    upper_air_request,
)
from snowwatch.store import repo

log = logging.getLogger("snowwatch.pipeline")

# The pause between locations while their forecasts fall back to the public API (the
# self-hosted server is down): the public API's per-minute limit needs it.
FALLBACK_SPACING_S = 20.0
# Locations fetched at once when nothing spaces them (a self-hosted server): the server
# answers several requests at once, and building stays on one thread.
RUN_WORKERS = 4


@dataclass
class LocationResult:
    location_id: str
    ok: bool
    errors: list[str] = field(default_factory=list)
    doc_bytes: int = 0


def _try(
    fetcher: Fetcher,
    req: Request,
    key: str | None,
    errors: list[str],
    *,
    label: str | None = None,
    allow_fallback: bool = True,
) -> Any | None:
    """An optional request: its failure becomes a warning."""
    try:
        return fetch(fetcher, req, cache_key=key, optional=True, allow_fallback=allow_fallback)
    except FetchError as e:
        errors.append(f"{label or req.name}: {e}")
        return None


def _cloud(
    fetcher: Fetcher, req: Request, errors: list[str], label: str, allow_fallback: bool
) -> Any | None:
    """One model's clouds. A model only the self-hosted server is asked for is left out
    while the server isn't answering: the map's model falls back alone, as before."""
    if not req.fallback and fetcher.local_skipped:
        return None
    return _try(fetcher, req, None, errors, label=label, allow_fallback=allow_fallback)


def fetch_forecasts(
    fetcher: Fetcher,
    loc: Location,
    cfg: ForecastConfig,
    errors: list[str],
    *,
    cache_prefix: str | None = None,
    allow_fallback: bool = True,
) -> dict[str, Any]:
    """The Open-Meteo forecasts for one place: the blend and the multi-model forecast
    (required: their failure raises FetchError), upper air and clouds (optional: a
    failure is added to `errors`). Saved locations and spots (snowwatch/spots.py) both
    use it; spots never fall back to the public API (`allow_fallback`)."""

    def key(name: str) -> str | None:
        return f"{cache_prefix}/{name}" if cache_prefix else None

    # The richer variable lists (milestone 3) only from a self-hosted server: free there,
    # and the public API keeps today's lean lists. A fallback asks the public API for the
    # same request, which costs more weight but keeps the run whole.
    rich = bool(fetcher.local_url)
    out: dict[str, Any] = {}
    out["blend"] = fetch(
        fetcher,
        blend_request(loc, rich=rich),
        cache_key=key("blend"),
        allow_fallback=allow_fallback,
    )
    out["multi"] = fetch(
        fetcher,
        multimodel_request(loc, cfg.models_for(loc.country), rich=rich),
        cache_key=key("multi"),
        allow_fallback=allow_fallback,
    )
    # The clouds, one request per model, at once and alongside the upper air.
    cloud_reqs = cloud_requests(loc, cfg, rich=rich)
    with ThreadPoolExecutor(
        max_workers=max(1, len(cloud_reqs)), thread_name_prefix="clouds"
    ) as pool:
        cloud_f = {
            m: pool.submit(_cloud, fetcher, r, errors, f"clouds {m}", allow_fallback)
            for m, r in cloud_reqs.items()
        }
        req = upper_air_request(loc, cfg.upper_air_models(loc.country), rich=rich)
        upper = _try(fetcher, req, key("upper"), errors, allow_fallback=allow_fallback)
        if upper is not None:
            out["upper"] = upper
        answers = {m: data for m, f in cloud_f.items() if (data := f.result()) is not None}
    if answers:
        out["clouds"] = merge_models(answers)
        if (k := key("clouds")) is not None:
            fetcher.cache(SOURCE, k, out["clouds"])
    return out


class RunMemo:
    """Responses kept between runs (the worker holds one): sources refreshed less often
    than forecasts. SNOTEL's daily values change once a day, so with hourly runs they're
    fetched every `snotel_daily_s` (6 h); its hourly values, NWS alerts and the BC CSV
    are fetched every run."""

    def __init__(
        self,
        *,
        snotel_daily_s: float = 6 * 3600,
        mountain_s: float = 3 * 3600,
        discovery_s: float = 24 * 3600,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.snotel_daily_s = snotel_daily_s
        # Environment Canada's daily records (stations on the mountain): a day's record
        # lands a day or two late, at no fixed hour.
        self.mountain_s = mountain_s
        # The station lists stations on the mountain are found in: they change rarely.
        self.discovery_s = discovery_s
        self.clock = clock
        self._items: dict[str, tuple[float, Any]] = {}
        self._lock = threading.Lock()

    def get(self, key: str, max_age_s: float) -> Any | None:
        with self._lock:
            hit = self._items.get(key)
        if hit is None or self.clock() - hit[0] > max_age_s:
            return None
        return hit[1]

    def put(self, key: str, data: Any) -> None:
        with self._lock:
            self._items[key] = (self.clock(), data)


@dataclass
class _Known:
    """What one location's fetch needs from the database, read on the calling thread."""

    cached: dict[str, Any]  # ensembles by system, no older than ensemble_max_age_h
    station: dict[str, Any] | None  # its snow station's metadata, if known
    fetched: dict[str, datetime] = field(default_factory=dict)  # when each was cached
    nearby: list[dict[str, Any]] = field(default_factory=list)  # SNOTEL / BC rows near it


@dataclass
class _Fetched:
    """One location's responses, plus the database writes they call for (done on the
    calling thread, since fetches run in a pool)."""

    responses: dict[str, Any]
    errors: list[str]
    ensembles: list[tuple[str, Any]] = field(default_factory=list)  # for ensemble_cache
    stations: list[Any] | None = None  # a state's station list, for snotel_stations
    shadow: list[repo.ShadowRow] = field(default_factory=list)


def _known(conn: sqlite3.Connection, loc: Location, cfg: ForecastConfig, now: datetime) -> _Known:
    cached = repo.cached_ensembles(conn, loc.id, now=now, max_age_h=cfg.ensemble_max_age_h)
    station = repo.station_meta(conn, loc.snotel) if loc.snotel else None
    return _Known(
        cached,
        station,
        repo.cached_ensemble_times(conn, loc.id),
        mountain.nearby_rows(conn, loc),
    )


def _station_in(stations: Any, triplet: str) -> dict[str, Any] | None:
    """A station's metadata from a fetched station list, shaped like repo.station_meta."""
    for s in stations or []:
        if s.get("stationTriplet") == triplet and s.get("latitude") is not None:
            return {
                "stationTriplet": triplet,
                "name": s.get("name") or triplet,
                "elevation": s.get("elevation"),
                "latitude": s.get("latitude"),
                "longitude": s.get("longitude"),
            }
    return None


def _fetch_location(
    loc: Location,
    fetcher: Fetcher,
    cfg: ForecastConfig,
    known: _Known,
    *,
    now: datetime,
    ensembles: bool | None,
    bc: Mapping[str, Mapping[str, bc_asws.Series]] | None = None,
    shadow: bool = False,
    memo: RunMemo | None = None,
    tier: budget.Tier = budget.TIERS[0],
) -> _Fetched:
    """Every response one location needs. Touches no database, so it can run in a
    thread; see fetch_responses. `tier`: how the public API's ensembles are asked for
    (bands and runs a day, from the budget planner)."""
    errors: list[str] = []

    def key(name: str) -> str:
        return f"{loc.id}/{name}"

    # Required: blend and multi-model raise.
    got = _Fetched(fetch_forecasts(fetcher, loc, cfg, errors, cache_prefix=loc.id), errors)
    out = got.responses

    cached = known.cached
    for system in cfg.ensembles:
        local = fetcher.local_ensemble(system)
        # The server's answers are free: all three bands. The public API's: the tier's.
        req = ensemble_request(loc, system, bands=local or tier.bands)
        if local and not tier.bands:  # a fallback to the public API asks as the tier does
            req = dataclasses.replace(req, lean=ensemble_request(loc, system, bands=False))
        if ensembles is None:
            public_due = system not in cached or budget.ensemble_due(
                known.fetched.get(system), budget.runs_for(cfg, system, tier), now
            )
        else:
            public_due = ensembles is True or system not in cached
        data = None
        if not public_due and local:
            try:  # free; on a failure the cache below covers it, at no public cost
                data = fetch(
                    fetcher, req, cache_key=key(req.name), optional=True, allow_fallback=False
                )
            except FetchError:
                data = None  # why is in fetcher.ensembles_public, logged once per run
        elif public_due:
            data = _try(fetcher, req, key(req.name), errors)
            if data is not None and shadow and fetcher.ensemble_mode == "shadow":
                got.shadow.append(_shadow(fetcher, loc.id, system, req, data, now))
        if data is not None:
            got.ensembles.append((system, data))
            out[req.name] = data
        elif system in cached:
            out[req.name] = cached[system]

    # The blend's older past days, for the Observed tab's last 7 days: finished days, so
    # asked once a day (the location's date) and kept between runs.
    day = now.astimezone(ZoneInfo(loc.tz)).date() if loc.tz else now.date()
    req = older_past_request(loc, day)
    older = _memoized(
        fetcher, req, "blend_before", f"blend_before/{loc.id}/{day}", 24 * 3600, errors, key, memo
    )
    if older is not None:
        out["blend_before"] = older

    mid = loc.band("mid")
    if loc.country == "US":
        alerts = _try(fetcher, nws.alerts_request(mid.lat, mid.lon), key("nws_alerts"), errors)
        if alerts is not None:
            out["nws_alerts"] = alerts
    station = known.station
    if loc.snotel and bc_asws.is_bc(loc.snotel):
        if bc:
            data = bc_asws.station_slice(
                bc, bc_asws.station_id(loc.snotel), now - timedelta(days=46)
            )
            fetcher.cache(bc_asws.SOURCE, key("bc_asws"), data)
            out["bc_asws"] = data
        else:
            errors.append("bc_asws: no BC snow-pillow data this run")
    elif loc.snotel:
        today = now.date()
        req = snotel.daily_request(loc.snotel, today - timedelta(days=45), today)
        memo_key = f"snotel_daily/{loc.snotel}/{today.isoformat()}"
        daily = memo.get(memo_key, memo.snotel_daily_s) if memo is not None else None
        if daily is not None:
            fetcher.cache(req.source, key("snotel_daily"), daily)  # for `rebuild`
        else:
            daily = _try(fetcher, req, key("snotel_daily"), errors)
            if daily is not None and memo is not None:
                memo.put(memo_key, daily)
        hourly = _try(
            fetcher,
            snotel.hourly_request(loc.snotel, today - timedelta(days=4), today),
            key("snotel_hourly"),
            errors,
        )
        if daily is not None and hourly is not None:
            out["snotel_daily"], out["snotel_hourly"] = daily, hourly
        if station is None:
            state = loc.snotel.split(":")[1]
            stations = _try(
                fetcher, snotel.stations_request(state), key(f"stations_{state}"), errors
            )
            if stations:
                got.stations = stations
                station = _station_in(stations, loc.snotel)
    _fetch_mountain(loc, fetcher, cfg, known, now, out, errors, key, memo, bc)
    if loc.snotel and station:
        lat, lon = station.get("latitude"), station.get("longitude")
        elev_ft = station.get("elevation")
        if lat is not None and lon is not None and elev_ft is not None:
            req = station_request(lat, lon, elev_ft * 0.3048, cfg.models_for(loc.country))
            data = _try(fetcher, req, key("station"), errors)
            if data is not None:
                out["station"] = data
            # The model's past at the station, for correcting the past days (only
            # with `past_station`).
            if cfg.past_station:
                req = station_past_request(lat, lon, elev_ft * 0.3048)
                data = _try(fetcher, req, key("station_past"), errors)
                if data is not None:
                    out["station_past"] = data
    return got


MOUNTAIN_DAYS = 21  # days of each mountain station's record asked for


def _memoized(
    fetcher: Fetcher,
    req: Request,
    name: str,
    memo_key: str,
    max_age_s: float | None,
    errors: list[str],
    key: Callable[[str], str],
    memo: RunMemo | None,
    label: str | None = None,
) -> Any | None:
    """An optional request, kept between runs for `max_age_s`."""
    data = memo.get(memo_key, max_age_s) if memo is not None and max_age_s else None
    if data is not None:
        fetcher.cache(req.source, key(name), data)  # for `rebuild`
        return data
    data = _try(fetcher, req, key(name), errors, label=label or name)
    if data is not None and memo is not None:
        memo.put(memo_key, data)
    return data


def _fetch_mountain(
    loc: Location,
    fetcher: Fetcher,
    cfg: ForecastConfig,
    known: _Known,
    now: datetime,
    out: dict[str, Any],
    errors: list[str],
    key: Callable[[str], str],
    memo: RunMemo | None,
    bc: Mapping[str, Mapping[str, bc_asws.Series]] | None,
) -> None:
    """The weather stations on the mountain (snowwatch/mountain.py): the ones chosen as
    `mtn_index`, and each one's last three weeks as `mtn_<network>_<id>`. Each fails on
    its own."""
    today = now.date()
    since = today - timedelta(days=mountain.ACTIVE_DAYS)
    cands = [mountain.listed(loc, ref) for ref in cfg.mountain_stations.get(loc.id, [])]
    cands += mountain.table_candidates(known.nearby)
    find_s = memo.discovery_s if memo is not None else None
    if loc.country == "CA":
        req = mountain.eccc_stations_request(loc)
        blob = _memoized(
            fetcher, req, "mtn_find", f"eccc_stations/{loc.id}/{today}", find_s, errors, key, memo
        )
        cands += mountain.eccc_candidates(blob, since)
    else:
        req = acis.meta_request(mountain.box(loc), since, today)
        blob = _memoized(
            fetcher, req, "mtn_find", f"acis_meta/{loc.id}/{today}", find_s, errors, key, memo
        )
        cands += mountain.acis_candidates(acis.parse_meta(blob, since))
    picks = mountain.choose(loc, cands)
    index = [c.as_dict() for c in picks]
    fetcher.cache("mountain", key("mtn_index"), index)
    out["mtn_index"] = index
    begin = today - timedelta(days=MOUNTAIN_DAYS)
    for c in picks:
        name = c.key()
        label = f"{name} ({c.name})"
        data: Any | None = None
        if c.id == loc.snotel and ("bc_asws" in out or "snotel_daily" in out):
            data = out.get("bc_asws", out.get("snotel_daily"))  # the snow station's own
        elif c.network == "bc":
            sid = bc_asws.station_id(c.id)
            if bc and any(sid in series for series in bc.values()):
                data = bc_asws.station_slice(bc, sid, now - timedelta(days=MOUNTAIN_DAYS + 1))
                fetcher.cache(bc_asws.SOURCE, key(name), data)
            else:
                errors.append(f"{label}: no BC snow-pillow data this run")
        elif c.network == "snotel":
            req = dataclasses.replace(snotel.daily_request(c.id, begin, today), name=name)
            data = _memoized(
                fetcher,
                req,
                name,
                f"mtn_snotel/{c.id}/{today}",
                memo.snotel_daily_s if memo is not None else None,
                errors,
                key,
                memo,
                label,
            )
        else:
            req = (
                eccc.daily_request(c.id, begin, today)
                if c.network == "eccc"
                else acis.daily_request(c.id, begin, today)
            )
            data = _memoized(
                fetcher,
                req,
                name,
                f"{c.network}_daily/{c.id}/{today}",
                memo.mountain_s if memo is not None else None,
                errors,
                key,
                memo,
                label,
            )
        if data is not None:
            out[name] = data


def _save_fetched(conn: sqlite3.Connection, loc: Location, got: _Fetched, now: datetime) -> None:
    """The database writes a fetch called for."""
    stamp = now.isoformat(timespec="seconds")
    for system, data in got.ensembles:
        repo.put_ensemble(conn, loc.id, system, data, stamp)
    if got.stations:
        repo.save_stations(conn, got.stations)


def fetch_responses(
    conn: sqlite3.Connection,
    loc: Location,
    fetcher: Fetcher,
    cfg: ForecastConfig,
    *,
    now: datetime,
    ensembles: bool | None,
    bc: Mapping[str, Mapping[str, bc_asws.Series]] | None = None,
    shadow: list[repo.ShadowRow] | None = None,
    memo: RunMemo | None = None,
    tier: budget.Tier = budget.TIERS[0],
) -> tuple[dict[str, Any], list[str]]:
    """Every response one location needs, keyed by request name, plus optional-source errors.

    ensembles: True fetches them from the public API now; False reuses the cache (fetching
    only systems with nothing cached); None fetches each system that's missing or whose
    scheduled time (`schedule.ensemble_runs`, at the budget planner's `tier`) has passed
    since it was cached. A system the self-hosted server can answer
    (OPEN_METEO_ENSEMBLES=local, its run fresh) is fetched every run, for free; if the
    server fails, the cache covers it, and the public API only when the public schedule
    would have asked anyway. In shadow mode each public ensemble fetched is also asked of
    the server, compared into `shadow`.
    """
    got = _fetch_location(
        loc,
        fetcher,
        cfg,
        _known(conn, loc, cfg, now),
        now=now,
        ensembles=ensembles,
        bc=bc,
        shadow=shadow is not None,
        memo=memo,
        tier=tier,
    )
    _save_fetched(conn, loc, got, now)
    if shadow is not None:
        shadow.extend(got.shadow)
    return got.responses, got.errors


def _shadow(
    fetcher: Fetcher, loc_id: str, system: str, req: Request, public: Any, now: datetime
) -> repo.ShadowRow:
    """Shadow mode: ask the server the same ensemble question and compare its answer."""
    row = repo.ShadowRow(loc_id, system, now.isoformat(timespec="seconds"))
    run = fetcher.ensemble_run(system) if fetcher.ensemble_run else None
    row.local_run = run.isoformat(timespec="seconds") if run else None
    if system not in fetcher.public_runs:
        fetcher.public_runs[system] = ens.public_run(
            lambda url: fetcher.get_json(url, source="open-meteo-data"), system
        )
    pub = fetcher.public_runs[system]
    row.public_run = pub.isoformat(timespec="seconds") if pub else None
    try:
        local = fetcher.shadow_ensemble(req.url, req.params, source=req.source)
    except FetchError as e:
        row.error = str(e)[:300]
        return row
    c = ens.compare(local, public, now)
    row.members_local, row.members_public = c.members_local, c.members_public
    row.reach_local_h = None if c.reach_local_h is None else round(c.reach_local_h, 1)
    row.reach_public_h = None if c.reach_public_h is None else round(c.reach_public_h, 1)
    row.mean_diff_cm, row.max_diff_cm = c.mean_diff_cm, c.max_diff_cm
    return row


def ensemble_plan(locs: list[Location], fetcher: Fetcher, cfg: ForecastConfig) -> budget.Plan:
    """The budget planner's tier for this run, counting the systems on the public API
    (every system unless the server answers it: OPEN_METEO_ENSEMBLES=local, run fresh)."""
    public = [
        s
        for s in cfg.ensembles
        if not (
            fetcher.ensemble_mode == "local"
            and (fetcher.ensemble_stale is None or fetcher.ensemble_stale(s) is None)
        )
    ]
    return budget.plan(
        locs,
        cfg,
        budget=fetcher.public_budget,
        public=public,
        local_forecasts=bool(fetcher.local_url),
    )


def forecast_reserve(locs: list[Location], cfg: ForecastConfig, now: datetime) -> float:
    """Public weight to keep for the required forecasts (blend and multi-model) of this
    run and the rest of today's (UTC), should they all fall back to the public API."""
    hhmm = now.astimezone(UTC).strftime("%H:%M")
    runs = 1 + sum(t > hhmm for t in cfg.schedule.runs_utc)
    per_run = sum(
        blend_request(loc).weight + multimodel_request(loc, cfg.models_for(loc.country)).weight
        for loc in locs
    )
    return round(runs * per_run, 1)


def _ensemble_sources(conn: sqlite3.Connection, fetcher: Fetcher, cfg: ForecastConfig) -> None:
    """In local mode: record where each system's ensembles came from this run (the
    Status page shows it, and since when), and log the ones on the public API once."""
    if fetcher.ensemble_mode != "local":
        return
    stamp = datetime.now(UTC).isoformat(timespec="seconds")
    public = []
    for system in cfg.ensembles:
        why = fetcher.ensembles_public.get(system)
        if why is None and system not in fetcher.ensembles_local:
            continue  # not asked this run
        repo.update_ensemble_state(conn, system, why is None, why, stamp)
        if why is not None:
            public.append(f"{ens.label(system)} ({why})")
    if public:
        log.warning("ensembles not self-hosted this run: %s", "; ".join(public))


def fetch_bc(
    fetcher: Fetcher, triplets: Iterable[str | None]
) -> dict[str, dict[str, bc_asws.Series]] | None:
    """BC snow-pillow CSVs, fetched once per run for every BC station in use."""
    wanted = {bc_asws.station_id(t) for t in triplets if t and bc_asws.is_bc(t)}
    if not wanted:
        return None
    out: dict[str, dict[str, bc_asws.Series]] = {}
    for el in bc_asws.ELEMENTS:
        req = bc_asws.csv_request(el)
        try:
            text = fetcher.get_text(req.url, source=req.source)
            out[el] = bc_asws.parse_wide_csv(text, wanted)
        except Exception as e:  # snow pillows are extra: never stop the run for them
            log.warning("BC snow pillows %s: %s", el, e)
    return out or None


def run_location(
    conn: sqlite3.Connection,
    loc: Location,
    fetcher: Fetcher,
    cfg: ForecastConfig,
    *,
    run_id: int,
    now: datetime,
    ensembles: bool | None,
    responses: dict[str, Any] | None = None,
    bc: Mapping[str, Mapping[str, bc_asws.Series]] | None = None,
    memo: RunMemo | None = None,
    model_runs: Mapping[str, str | None] | None = None,
    tier: budget.Tier = budget.TIERS[0],
    nbm: NbmClouds | None = None,
) -> LocationResult:
    """Fetch (unless responses are given), build and store one location."""
    try:
        if responses is None:
            shadow: list[repo.ShadowRow] = []
            responses, warnings = fetch_responses(
                conn,
                loc,
                fetcher,
                cfg,
                now=now,
                ensembles=ensembles,
                bc=bc,
                shadow=shadow,
                memo=memo,
                tier=tier,
            )
            if shadow:
                repo.save_shadow(conn, run_id, shadow)
        else:
            warnings = []
    except Exception as e:  # one location (even a database error) must never stop the run
        log.exception("location %s failed", loc.id)
        return LocationResult(loc.id, ok=False, errors=[f"{loc.id}: {type(e).__name__}: {e}"])
    return _build_store(conn, loc, cfg, run_id, now, responses, warnings, model_runs, nbm)


def _past_obs(
    loc: Location, station: Mapping[str, Any] | None, now: datetime
) -> dict[str, dict[int, float]] | None:
    """MRMS at a US location's bands and its snow station, from the worker's files
    (docs/PAST-DAY-PLAN.md, milestone 3); None without them."""
    from snowwatch import pastgrids
    from snowwatch.settings import get_settings

    if loc.country != "US" or not station or station.get("latitude") is None:
        return None
    folder = get_settings().past_dir
    if not folder.exists():
        return None
    now_h = int(now.timestamp()) // 3600 * 3600
    points: dict[str, tuple[float, float]] = {b.band: (b.lat, b.lon) for b in loc.bands}
    points["station"] = (float(station["latitude"]), float(station["longitude"]))
    got = pastgrids.read_points(folder, points, range(now_h - 72 * 3600, now_h + 1, 3600))
    return got if any(got.values()) else None


def _ground(loc: Location) -> dict[str, list[dict[str, Any]]] | None:
    """Snow on the ground at each band by morning, from the worker's file (ground.py)."""
    from snowwatch import ground
    from snowwatch.settings import get_settings

    return ground.read_location(get_settings().ground_dir, loc.id)


def _pressure_outlook(loc: Location) -> Outlook | None:
    """GEFS's ensemble-average pressure at the location past the forecast, from the
    worker's file (snowwatch/outlook.py); None without one."""
    from snowwatch import outlook
    from snowwatch.settings import get_settings

    mid = loc.band("mid")
    return outlook.point(get_settings().outlook_dir, mid.lat, mid.lon)


def _nbm_clouds(loc: Location, now: datetime) -> dict[int, Any] | None:
    """NBM's cloud base and top over the location's middle, from the map's forecast cloud
    frames (maps/cloudpoint.py); None without them."""
    return NbmClouds([loc])(loc, now)


class NbmClouds:
    """NBM's cloud over the middle of every location in a run, read from the map's cloud
    frames once (each frame is unzipped once for all of them, not once per location),
    and read again only when the run passes into a new hour."""

    def __init__(self, locs: Iterable[Location]) -> None:
        self.points = {loc.id: (loc.band("mid").lat, loc.band("mid").lon) for loc in locs}
        self._hour: int | None = None
        self._got: dict[str, dict[int, Any]] = {}

    def __call__(self, loc: Location, now: datetime) -> dict[int, Any] | None:
        from snowwatch.maps import cloudpoint
        from snowwatch.settings import get_settings

        hour = int(now.timestamp()) // 3600 * 3600
        if hour != self._hour or loc.id not in self.points:
            folder = get_settings().precip_dir
            if loc.id not in self.points:
                self.points[loc.id] = (loc.band("mid").lat, loc.band("mid").lon)
            self._hour = hour
            self._got = (
                cloudpoint.read_points(folder, self.points, now=hour)
                if (folder / "index.json").exists()
                else {}
            )
        return self._got.get(loc.id) or None


def _save_past_halves(conn: sqlite3.Connection, loc: Location, snap: Any) -> None:
    """The past halves this run served, for the daily check (milestone 6)."""
    from snowwatch import pastcheck

    try:
        repo.save_past_halves(conn, loc.id, pastcheck.halves_for(loc, snap))
    except (sqlite3.Error, ValueError) as e:  # never the forecast's fault
        log.warning("past halves for %s not saved: %s", loc.id, e)


def _build_store(
    conn: sqlite3.Connection,
    loc: Location,
    cfg: ForecastConfig,
    run_id: int,
    now: datetime,
    responses: dict[str, Any],
    warnings: list[str],
    model_runs: Mapping[str, str | None] | None,
    nbm: NbmClouds | None = None,
) -> LocationResult:
    """Build one location's snapshot from its responses and store it."""
    result = LocationResult(loc.id, ok=False)
    try:
        stations = {}
        if loc.snotel and (meta := repo.station_meta(conn, loc.snotel)):
            stations[loc.snotel] = meta
        inputs = inputs_from_responses(loc, responses, cfg, stations=stations, warnings=warnings)
        inputs.past_obs = _past_obs(loc, stations.get(loc.snotel or ""), now)
        inputs.ground = _ground(loc)
        inputs.pressure_outlook = _pressure_outlook(loc)
        inputs.nbm_clouds = nbm(loc, now) if nbm is not None else _nbm_clouds(loc, now)
        if cfg.calibration != "off":
            inputs.calibration = calibration_for(conn, loc.id)
        snap, records = build_snapshot(loc, inputs, cfg, now, run_id=run_id)
        if model_runs:
            snap.model_runs = runs_for(cfg.models_for(loc.country), model_runs)
        first = repo.record_flags(conn, loc.id, run_id, [(f.type, flag_key(f)) for f in snap.flags])
        for f in snap.flags:
            f.first_run = first.get((f.type, flag_key(f)))
        result.doc_bytes = repo.save_snapshot(conn, loc.id, run_id, snap)
        repo.save_daily(conn, loc.id, run_id, now.isoformat(timespec="seconds"), records)
        if snap.snotel is not None:
            repo.save_obs(conn, loc.id, snap.snotel)
        _save_past_halves(conn, loc, snap)
        if loc.tz is None:
            service.set_tz(conn, loc.id, snap.location.tz)
    except Exception as e:  # one location (even a database error) must never stop the run
        log.exception("location %s failed", loc.id)
        result.errors.append(f"{loc.id}: {type(e).__name__}: {e}")
        return result
    result.ok = True
    result.errors = [f"{loc.id}: {w}" for w in snap.warnings]
    return result


class _FallbackGate:
    """With fetches in a pool: while forecasts fall back to the public API (the server is
    down), locations start FALLBACK_SPACING_S apart, as in a one-at-a-time run."""

    def __init__(self, fetcher: Fetcher, sleep: Callable[[float], None]) -> None:
        self.fetcher = fetcher
        self.sleep = sleep
        self._lock = threading.Lock()
        self._last: float | None = None

    def wait(self) -> None:
        with self._lock:
            now = time.monotonic()
            start = now
            if self.fetcher.forecasts_falling_back and self._last is not None:
                start = max(now, self._last + FALLBACK_SPACING_S)
            self._last = start
        if start > now:
            self.sleep(start - now)


def run_all(
    conn: sqlite3.Connection,
    fetcher: Fetcher,
    cfg: ForecastConfig,
    *,
    kind: str = "full",
    only: Iterable[str] | None = None,
    ensembles: bool | None = None,
    now: datetime | None = None,
    spacing_s: float = 20.0,
    sleep: Callable[[float], None] = time.sleep,
    workers: int = RUN_WORKERS,
    memo: RunMemo | None = None,
    between: Callable[[], None] | None = None,
) -> tuple[int, list[LocationResult]]:
    """Run every active location (or just `only`). Returns the run id and per-location results.

    With no spacing between locations (a self-hosted server), `workers` threads fetch
    locations at once; each is built and stored on this thread as its fetch finishes
    (the database stays on one thread). With spacing (the public API), one at a time.
    `between` is called on this thread after each location (the worker serves queued
    Manage jobs there, so they don't wait for the whole run)."""
    every = service.list_locations(conn)
    locs = every
    if only is not None:
        wanted = set(only)
        locs = [loc for loc in locs if loc.id in wanted]
    ens_plan = ensemble_plan(every, fetcher, cfg)
    if ens_plan.public:
        log.info(
            "public ensembles (%s): tier %d, %s, ~%.0f a day of %.0f available",
            ", ".join(ens.label(s) for s in ens_plan.public),
            ens_plan.tier.n,
            ens_plan.tier.label,
            ens_plan.weight,
            ens_plan.available,
        )
    tier = ens_plan.tier
    run_id = repo.start_run(conn, kind)
    fetcher.public_reserve = forecast_reserve(locs, cfg, now or datetime.now(UTC))
    fetcher.ensembles_local.clear()
    fetcher.ensembles_public.clear()
    fetcher.public_runs.clear()
    inits = {k: r.init_time for k, r in repo.model_runs(conn).items()}
    weight_before = fetcher.total_weight
    fallbacks_before = fetcher.fallbacks
    results: list[LocationResult] = []
    crash: list[str] = []
    nbm = NbmClouds(locs)

    def done(loc: Location, res: LocationResult, t0: float) -> None:
        log.info(
            "location %s %s in %.1fs (%d KB)",
            loc.id,
            "ok" if res.ok else "FAILED",
            time.monotonic() - t0,
            res.doc_bytes // 1024,
        )
        results.append(res)
        if between is not None:
            try:
                between()
            except Exception:
                log.exception("between locations")

    try:
        bc = fetch_bc(
            fetcher,
            [loc.snotel for loc in locs if bc_asws.is_bc(loc.snotel)]
            + [
                t
                for loc in locs
                for t in mountain.bc_on_mountain(loc, mountain.nearby_rows(conn, loc))
            ],
        )
        if spacing_s > 0 or workers <= 1 or len(locs) <= 1:
            fell_back = fetcher.fallbacks
            for i, loc in enumerate(locs):
                if i:
                    public = fetcher.fallbacks > fell_back
                    sleep(max(spacing_s, FALLBACK_SPACING_S) if public else spacing_s)
                    fell_back = fetcher.fallbacks
                t0 = time.monotonic()
                res = run_location(
                    conn,
                    loc,
                    fetcher,
                    cfg,
                    run_id=run_id,
                    now=now or datetime.now(UTC),
                    ensembles=ensembles,
                    bc=bc,
                    memo=memo,
                    model_runs=inits,
                    tier=tier,
                    nbm=nbm,
                )
                done(loc, res, t0)
        else:
            _run_pooled(
                conn,
                locs,
                fetcher,
                cfg,
                run_id,
                now,
                ensembles,
                bc,
                memo,
                inits,
                workers,
                sleep,
                done,
                tier,
                nbm,
            )
    except BaseException as e:  # always close the run, then let the error go on
        crash.append(f"run stopped: {type(e).__name__}: {e}")
        raise
    finally:
        order = {loc.id: i for i, loc in enumerate(locs)}
        results.sort(key=lambda r: order.get(r.location_id, len(order)))
        errors = crash + [e for r in results for e in r.errors]
        n_ok = sum(r.ok for r in results)
        if not crash and n_ok == len(locs):  # includes no locations at all
            status = "ok" if not errors else "partial"
        else:
            status = "partial" if n_ok else "failed"
        repo.finish_run(conn, run_id, status, errors, fetcher.total_weight - weight_before)
        repo.record_usage(conn, fetcher)
        repo.save_source_status(conn, fetcher.sources)
        fetcher.sources.clear()
        _ensemble_sources(conn, fetcher, cfg)
        if fallbacks := fetcher.fallbacks - fallbacks_before:
            log.warning(
                "run %d: %d Open-Meteo requests fell back to the public API", run_id, fallbacks
            )
    return run_id, results


def _run_pooled(
    conn: sqlite3.Connection,
    locs: list[Location],
    fetcher: Fetcher,
    cfg: ForecastConfig,
    run_id: int,
    now: datetime | None,
    ensembles: bool | None,
    bc: Mapping[str, Mapping[str, bc_asws.Series]] | None,
    memo: RunMemo | None,
    inits: Mapping[str, str | None],
    workers: int,
    sleep: Callable[[float], None],
    done: Callable[[Location, LocationResult, float], None],
    tier: budget.Tier,
    nbm: NbmClouds | None = None,
) -> None:
    """Fetch locations in a pool; build and store each here as it arrives.

    Locations go to the pool a few at a time, each with what it needs from the
    database read here just before (the database stays on this thread), so only
    the locations in flight hold their cached ensembles in memory."""
    gate = _FallbackGate(fetcher, sleep)
    started: dict[str, float] = {}

    def job(loc: Location, known: _Known) -> tuple[_Fetched, datetime]:
        gate.wait()
        started[loc.id] = time.monotonic()
        at = now or datetime.now(UTC)
        got = _fetch_location(
            loc,
            fetcher,
            cfg,
            known,
            now=at,
            ensembles=ensembles,
            bc=bc,
            shadow=True,
            memo=memo,
            tier=tier,
        )
        return got, at

    waiting = iter(locs)
    futures: dict[Future[tuple[_Fetched, datetime]], Location] = {}
    with ThreadPoolExecutor(max_workers=workers, thread_name_prefix="fetch") as pool:

        def submit_next() -> None:
            nxt = next(waiting, None)
            if nxt is not None:
                known = _known(conn, nxt, cfg, now or datetime.now(UTC))
                futures[pool.submit(job, nxt, known)] = nxt

        # Twice the threads, so the pool keeps fetching while one is built here.
        for _ in range(2 * workers):
            submit_next()
        while futures:
            ready, _ = wait(futures, return_when=FIRST_COMPLETED)
            for fut in ready:
                loc = futures.pop(fut)
                submit_next()
                try:
                    got, at = fut.result()
                    _save_fetched(conn, loc, got, at)
                    if got.shadow:
                        repo.save_shadow(conn, run_id, got.shadow)
                except Exception as e:  # one location must never stop the run
                    if not isinstance(e, FetchError):
                        log.exception("location %s failed", loc.id)
                    res = LocationResult(
                        loc.id, ok=False, errors=[f"{loc.id}: {type(e).__name__}: {e}"]
                    )
                    done(loc, res, started.get(loc.id, time.monotonic()))
                    continue
                res = _build_store(
                    conn, loc, cfg, run_id, at, got.responses, got.errors, inits, nbm
                )
                done(loc, res, started.get(loc.id, time.monotonic()))


def latest_cached(raw_dir: Path, loc_id: str) -> dict[str, Any]:
    """The newest raw response per request name for one location (for `rebuild`)."""
    out: dict[str, Any] = {}
    for source in raw_dir.iterdir() if raw_dir.exists() else []:
        folder = source / loc_id
        if not folder.is_dir():
            continue
        for name_dir in folder.iterdir():
            files = sorted(name_dir.glob("*.json.gz"))
            if files:
                out[name_dir.name] = load_fixture(files[-1])
    return out
