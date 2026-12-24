"""The worker: scheduled runs, the job queue, backups and housekeeping (APScheduler, UTC)."""

from __future__ import annotations

import ctypes
import functools
import logging
import sqlite3
import threading
import time
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
from apscheduler.events import EVENT_JOB_ERROR, EVENT_JOB_EXECUTED, JobEvent
from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger

from snowwatch import avalanche, avalanche_zones, briefing, jobs, modelwatch, push
from snowwatch.config import ForecastConfig
from snowwatch.http import Fetcher, fetcher_for, prune_raw
from snowwatch.locations import service
from snowwatch.locations.service import list_locations, sync_webcams_yaml
from snowwatch.models import Location
from snowwatch.pipeline import RunMemo, run_all
from snowwatch.settings import Settings
from snowwatch.sources import snotel
from snowwatch.sources.base import fetch
from snowwatch.store import repo, retention
from snowwatch.store.backup import backup, vacuum
from snowwatch.store.db import connect, migrate
from snowwatch.wx.model import Box, StationsNowOut

log = logging.getLogger("snowwatch.worker")
# Past this, retries stop so an upstream outage can't hold the lock for hours. A full
# run of 50 locations from a self-hosted server takes a few minutes (milestone 4), and
# data-driven runs cover a few locations at a time; one-at-a-time runs against the
# public API (20 s apart) take ~10 minutes for 25.
RUN_TIME_BUDGET_S = 20 * 60
# With data-driven refresh, the avalanche forecasts are refreshed after a run at most
# this often (the avalanche_utc checks still run too).
AVALANCHE_EVERY_S = 3 * 3600
# Queued Manage jobs are looked for between a run's locations this often.
JOBS_BETWEEN_S = 10.0
# Push alerts: each device's daily briefing is looked for this often (briefing.py).
BRIEFING_MINUTES = 5


def http_ping(url: str) -> None:
    httpx.get(url, timeout=10)


# How often the worker looks at config/webcams.yaml (it also does at start).
WEBCAMS_SYNC_MINUTES = 5


class Worker:
    """Holds one lock so a scheduled run and queued jobs never overlap."""

    def __init__(
        self, settings: Settings, cfg: ForecastConfig, *, ping: Callable[[str], None] = http_ping
    ) -> None:
        self.settings = settings
        self.cfg = cfg
        self.lock = threading.Lock()
        # The map's pictures are separate files: they don't wait for runs. Each map job
        # skips a turn if its previous one is still going.
        self.map_locks = {
            name: threading.Lock() for name in ("radar", "forecast", "totals", "layers", "wide")
        }
        # A map job asked for while the same one is drawing (new long-range data while the
        # layers draw): the one drawing goes round once more when it's done, rather than
        # the new data waiting for the next round.
        self._redraw: set[str] = set()
        self.sat_lock = threading.Lock()
        self.calib_lock = threading.Lock()
        self.briefing_lock = threading.Lock()
        self._calib_tried: set[str] = set()  # new locations tried since the worker started
        self._nwac_warned = False
        self._ping = ping
        self._webcams_notes: tuple[tuple[str, ...], tuple[tuple[str, str], ...]] = ((), ())
        self.memo = RunMemo()
        self.planner = modelwatch.Planner()
        self._watch_errors: dict[str, str] = {}
        self._avalanche_at = 0.0  # time.monotonic() of the last refresh after a run
        self._jobs_at = 0.0
        conn = connect(settings.database)
        applied = migrate(conn)
        if applied:
            log.info("applied database migrations: %s", ", ".join(applied))
        runs, jobs_failed = retention.recover_interrupted(conn)
        if runs or jobs_failed:
            log.warning("marked %d interrupted runs and %d jobs as failed", runs, jobs_failed)
        self.planner.last_run.update(repo.last_runs(conn))

    @property
    def data_refresh(self) -> bool:
        """Runs follow the models' updates (schedule.refresh: data), only with a server."""
        return self.cfg.schedule.refresh == "data" and self.settings.local_open_meteo

    def heartbeat(self) -> None:
        """Show the scheduler is alive (separate from the run lock, so a long run counts)."""
        path = self.settings.heartbeat_path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()

    def ping(self, url: str) -> None:
        """Tell Healthchecks.io a job succeeded. Never lets a failed ping break the job."""
        if not url:
            return
        try:
            self._ping(url)
        except Exception as e:
            log.warning("healthcheck ping failed: %s", e)

    def _fetcher(self) -> Fetcher:
        return fetcher_for(
            self.settings,
            raw_dir=self.settings.raw_dir,
            # A full run takes ~10 minutes; past this, retries stop so an upstream
            # outage can't hold the lock (and the queue behind it) for hours.
            time_budget_s=RUN_TIME_BUDGET_S,
        )

    def full_run(self, ensembles: bool | None, only: list[str] | None = None) -> None:
        with self.lock, self._fetcher() as fetcher:
            conn = connect(self.settings.database)
            started = datetime.now(UTC)
            run_id, results = run_all(
                conn,
                fetcher,
                self.cfg,
                ensembles=ensembles,
                only=only,
                spacing_s=self.settings.site_spacing_s,
                memo=self.memo,
                between=self._jobs_between,
            )
            self.planner.ran([r.location_id for r in results], started)
            ok = sum(r.ok for r in results)
            if ok:
                self.ping(self.settings.healthchecks_run_url)
            log.info(
                "run %d: %d/%d locations ok, public weight %.0f, %d self-hosted requests "
                "(%.0f s), %d fallbacks",
                run_id,
                ok,
                len(results),
                fetcher.total_weight,
                fetcher.local_requests,
                fetcher.local_seconds,
                fetcher.fallbacks,
            )
            if only is None or time.monotonic() - self._avalanche_at >= AVALANCHE_EVERY_S:
                self._avalanche_at = time.monotonic()
                self._avalanche(conn, fetcher)

    def watch_models(self) -> None:
        """Read each model's latest run (modelwatch), keep it in `model_runs`, and with
        data-driven refresh queue the locations a new run concerns. Never raises."""
        try:
            with self._fetcher() as fetcher:
                runs, errors = modelwatch.read_runs(
                    lambda url: fetcher.get_json(url, source="open-meteo-data")
                )
            if errors != self._watch_errors:  # said once, not every few minutes
                for folder, why in sorted(errors.items()):
                    log.warning("model watcher: %s: %s", folder, why)
                self._watch_errors = errors
            conn = connect(self.settings.database)
            repo.save_model_runs(
                conn,
                {
                    f: (
                        r.init.isoformat(timespec="seconds") if r.init else None,
                        r.available.isoformat(timespec="seconds") if r.available else None,
                    )
                    for f, r in runs.items()
                },
            )
            uses = {
                loc.id: modelwatch.folders_for(self.cfg.models_for(loc.country))
                for loc in list_locations(conn)
            }
            advanced = self.planner.observe(runs, uses, datetime.now(UTC))
            if advanced:
                log.info(
                    "new model runs: %s",
                    ", ".join(f"{f} {runs[f].init:%d %Hz}" for f in advanced if runs[f].init),
                )
        except Exception:
            log.exception("model watcher failed")

    def data_run(self) -> None:
        """With data-driven refresh: run the locations whose time has come (a model they
        use has a new run, at most every 40 min; or 3 h have passed)."""
        if not self.data_refresh:
            return
        now = datetime.now(UTC)
        active = [loc.id for loc in list_locations(connect(self.settings.database))]
        reasons = self.planner.reasons(active)
        due = self.planner.take_due(active, now)
        if not due:
            return
        log.info(
            "data run: %d of %d locations (%s)",
            len(due),
            len(active),
            ", ".join(reasons) or "3 h since the last run",
        )
        self.full_run(ensembles=None, only=due)

    def briefings(self) -> None:
        """Send the push briefings that are due (one a day per device, at its own time).
        Reads the latest forecasts, so it doesn't wait for a run. Never raises."""
        if not push.enabled(self.settings) or not self.briefing_lock.acquire(blocking=False):
            return
        try:
            sent = briefing.run(connect(self.settings.database), self.settings, self.cfg.flags)
            if sent:
                log.info("sent %d push briefings", sent)
        except Exception:
            log.exception("push briefings failed")
        finally:
            self.briefing_lock.release()

    def _avalanche(self, conn: sqlite3.Connection, fetcher: Fetcher) -> None:
        """Avalanche forecasts. A failure is logged and never fails the run."""
        try:
            locs = list_locations(conn)
            memo: avalanche.Memo = {}
            res = avalanche.refresh(conn, fetcher, locs, memo)
            log.info("avalanche forecasts: %d saved, %d errors", res.saved, len(res.errors))
            self._avalanche_zones(fetcher, locs, memo)
            repo.save_source_status(conn, fetcher.sources)
            fetcher.sources.clear()
        except Exception:
            log.exception("avalanche refresh failed")

    def _avalanche_zones(
        self, fetcher: Fetcher, locs: list[Location], memo: avalanche.Memo
    ) -> None:
        """Every forecast zone in the map's box, for the map. Failures are only logged."""
        try:
            box = avalanche_zones.map_box(self.cfg.map.region, locs)
            z = avalanche_zones.refresh_zones(self.settings.zones_path, fetcher, box, memo)
            log.info(
                "avalanche zones: %d US (%d products), %d Canada, %d errors",
                z.us,
                z.products,
                z.ca,
                len(z.errors),
            )
        except Exception:
            log.exception("avalanche zones failed")

    def refresh_avalanche(self) -> None:
        with self.lock, self._fetcher() as fetcher:
            self._avalanche(connect(self.settings.database), fetcher)

    def sync_webcams(self) -> None:
        """Apply config/webcams.yaml where it changed (see sync_webcams_yaml) and refresh
        those locations so their webcams show. Runs at start (after every deploy) and
        every few minutes, which also catches a listed location once it is added."""
        path = self.settings.config_dir / "webcams.yaml"
        conn = connect(self.settings.database)
        try:
            res = sync_webcams_yaml(conn, path)
        except (OSError, ValueError) as e:
            log.error("webcams file not applied: %s", e)
            return
        active = {loc.id for loc in list_locations(conn)}
        for loc_id, n in res.applied.items():
            log.info("webcams for %s set from %s (%d)", loc_id, path.name, n)
            if loc_id in active:
                jobs.enqueue(conn, "pull", loc_id, "webcams")
        for loc_id in res.kept:
            log.info(
                "%s already has its own webcams; kept them (the file's entry applies "
                "once it changes, or now with `snowwatch locations webcams`)",
                loc_id,
            )
        # Waiting and refused entries are said once, not every few minutes.
        notes = (tuple(sorted(res.waiting)), tuple(sorted(res.invalid.items())))
        if notes != self._webcams_notes:
            self._webcams_notes = notes
            if res.waiting:
                log.info(
                    "webcams wait for locations not added yet: %s", ", ".join(sorted(res.waiting))
                )
            for loc_id, why in sorted(res.invalid.items()):
                log.warning("webcams for %s not applied: %s", loc_id, why)

    def process_jobs(self) -> None:
        if not self.lock.acquire(blocking=False):
            return  # a run is in progress: it serves the queue between its locations
        try:
            self._serve_jobs()
        finally:
            self.lock.release()

    def _jobs_between(self) -> None:
        """Between a run's locations (the run holds the lock): serve queued Manage jobs,
        so adding a location doesn't wait for the whole run."""
        if time.monotonic() - self._jobs_at < JOBS_BETWEEN_S:
            return
        self._jobs_at = time.monotonic()
        self._serve_jobs()

    def _serve_jobs(self) -> None:
        """Every queued job, one after another. The caller holds the lock."""
        conn = connect(self.settings.database)
        while (job := jobs.claim_next(conn)) is not None:
            error = None
            try:
                if job["kind"] == "pull" and job["location_id"]:
                    with self._fetcher() as fetcher:
                        _, results = run_all(
                            conn,
                            fetcher,
                            self.cfg,
                            kind="job",
                            only=[job["location_id"]],
                            ensembles=None,
                            spacing_s=0,
                            memo=self.memo,
                        )
                    self.planner.ran([r.location_id for r in results], datetime.now(UTC))
                    failed = [e for r in results if not r.ok for e in r.errors]
                    error = "; ".join(failed) or None
                    with self._fetcher() as fetcher:
                        self._avalanche(conn, fetcher)
                elif job["kind"] == "catalog" and job.get("arg"):
                    error = self._add_from_catalog(conn, job["arg"])
                elif job["kind"] == "lookups":
                    self.refresh_lookups(locked=True)
                else:
                    error = f"unknown job kind {job['kind']!r}"
            except Exception as e:
                log.exception("job %s failed", job["id"])
                error = f"{type(e).__name__}: {e}"
            jobs.finish(conn, job["id"], error=error)

    def _add_from_catalog(self, conn: sqlite3.Connection, catalog_id: str) -> str | None:
        """A queued catalog ski area: resolve and save it, then its first forecast (and
        its satellite pass in the background). Returns the error, if any."""
        from snowwatch.locations.from_catalog import CatalogAddError, add_from_catalog

        try:
            with self._fetcher() as fetcher:
                loc = add_from_catalog(
                    conn, fetcher, catalog_id, max_locations=self.settings.max_locations
                )
                repo.record_usage(conn, fetcher)
        except (CatalogAddError, service.LocationLimitError) as e:
            return str(e)
        log.info("added %s (%s) from the catalog", loc.id, loc.name)
        with self._fetcher() as fetcher:
            _, results = run_all(
                conn,
                fetcher,
                self.cfg,
                kind="job",
                only=[loc.id],
                ensembles=None,
                spacing_s=0,
                memo=self.memo,
            )
        self.planner.ran([loc.id], datetime.now(UTC))
        failed = [e for r in results if not r.ok for e in r.errors]
        return "; ".join(failed) or None

    def nightly(self) -> None:
        with self.lock:
            conn = connect(self.settings.database)
            path = backup(conn, self.settings.backup_dir, today=datetime.now(UTC).date())
            log.info("backup written to %s", path)
            self.ping(self.settings.healthchecks_backup_url)
            self.prune_raw()
            from snowwatch.tiles import prune as prune_tiles

            max_bytes = self.settings.tiles_max_mb * 1_000_000
            removed = prune_tiles(self.settings.tiles_dir, max_bytes=max_bytes)
            log.info("pruned %d cached map tiles", removed)
            avalanche.prune(conn)
            log.info("retention: %s", retention.prune(conn))

    def prune_raw(self) -> None:
        """Raw responses older than http.RAW_KEEP_H (hourly: runs may be hourly)."""
        removed = prune_raw(self.settings.raw_dir)
        if removed:
            log.info("pruned %d cached raw responses", removed)

    def _map_job(self, name: str) -> None:
        """Redraw one part of the map's pictures (only what changed) and update the index.
        If the same part is drawing already, it draws once more when it's done (so what
        just came in isn't missed), and this call returns at once."""
        lock = self.map_locks[name]
        # Asked first, then tried: whoever holds the lock sees the request when it's done.
        self._redraw.add(name)
        while name in self._redraw:
            if not lock.acquire(blocking=False):
                return
            try:
                self._redraw.discard(name)
                self._draw_map(name)
            finally:
                lock.release()

    def _draw_map(self, name: str) -> None:
        from snowwatch.maps.geomet import Net
        from snowwatch.maps.point import PROBE_STEP
        from snowwatch.maps.region import box_region, region_for
        from snowwatch.maps.render import Renderer

        try:
            conn = connect(self.settings.database)
            points = [(b.lat, b.lon) for loc in list_locations(conn) for b in loc.bands[:1]]
            region = region_for(points, self.cfg.map.region, self.cfg.map.width)
            out_dir, work_dir = self.settings.precip_dir, self.settings.map_work_dir
            if name == "wide":
                # The same radar job over the wide box, into a folder of its own.
                if self.cfg.map.wide_region is None:
                    return
                region = box_region(*self.cfg.map.wide_region, self.cfg.map.wide_width)
                out_dir, work_dir = out_dir / "wide", work_dir / "wide"
            probe_step = 1 if name == "wide" else PROBE_STEP
            headers = {"User-Agent": self.settings.user_agent}
            with httpx.Client(headers=headers, follow_redirects=True) as client:
                r = Renderer(
                    out_dir,
                    Net(client),
                    work_dir=work_dir,
                    nbm_cycles=tuple(self.cfg.map.nbm_cycles),
                    slr_bands=self.cfg.slr_bands,
                    probe_step=probe_step,
                    snow_level_offset_m=self.cfg.snow_level_offset_m,
                    outlook_dir=self.settings.outlook_dir,
                    pressure_box=self.cfg.map.pressure_region,
                    ocean_box=self.cfg.map.long_range_ocean_region,
                    land=self.settings.config_dir / "land.geojson",
                    longrange_dir=(
                        self.settings.longrange_dir if self.cfg.map.long_range else None
                    ),
                )
                job = {
                    "radar": r.radar,
                    "wide": r.radar,
                    "forecast": r.forecast,
                    "totals": r.snow_totals,
                    "layers": r.layers,
                }[name]
                index = job(region)
            kinds: dict[str, int] = {}
            for f in index.get("frames", []):
                kinds[f.get("kind", "")] = kinds.get(f.get("kind", ""), 0) + 1
            layers = {k: len(v.get("frames", [])) for k, v in (index.get("layers") or {}).items()}
            log.info(
                "map %s: %s, %d totals, layers %s",
                name,
                kinds,
                len(index.get("totals", [])),
                layers,
            )
        except Exception:
            log.exception("map %s failed", name)

    def radar(self) -> None:
        """Radar and nowcast frames (a new scan every 6 minutes)."""
        self._map_job("radar")

    def wide_radar(self) -> None:
        """Radar and nowcast over most of North America, coarser (beyond the box)."""
        self._map_job("wide")

    def forecast_frames(self) -> None:
        """Forecast frames to 10 days (new model runs hourly or slower)."""
        self._map_job("forecast")

    def totals_fields(self) -> None:
        """Snow totals."""
        self._map_job("totals")

    def weather_layers(self) -> None:
        """Snow level, wind, snow on the ground, observed snowfall, clouds, temperature
        and pressure."""
        self._map_job("layers")

    def precip(self) -> None:
        """All of the map's pictures, one part after another (`snowwatch precip`)."""
        self.radar()
        self.forecast_frames()
        self.totals_fields()
        self.pressure_outlook(redraw=False)  # the pressure layer's days past 16
        self.weather_layers()

    def ski_map(self) -> None:
        """Ski runs, lifts and peaks, and the rivers, creeks and lakes named over imagery,
        from OpenStreetMap: weekly, or when locations change. Each file is kept if its
        fetch fails."""
        from snowwatch import osm, osmlabels

        try:
            conn = connect(self.settings.database)
            points = [(b.lat, b.lon) for loc in list_locations(conn) for b in loc.bands[:1]]
            headers = {"User-Agent": self.settings.user_agent}
            with httpx.Client(headers=headers, follow_redirects=True) as client:
                osm.refresh(self.settings.osm_path, points, client)
                osmlabels.refresh(self.settings.osm_labels_path, points, client)
        except Exception:
            log.exception("ski map data failed")

    def _map_box(self) -> tuple[float, float, float, float]:
        return avalanche_zones.map_box(
            self.cfg.map.region, list_locations(connect(self.settings.database))
        )

    def snow_stations(self) -> None:
        """Every SNOTEL station and BC snow pillow in the map's box, for its stations
        layer. Failures are only logged."""
        from snowwatch import stations

        try:
            with self._fetcher() as fetcher:
                out = stations.refresh(self.settings.stations_path, fetcher, self._map_box())
            n = {"snotel": 0, "bc": 0}
            for st in out.stations:
                n[st.network] += 1
            log.info("snow stations: %d SNOTEL, %d BC, errors %s", n["snotel"], n["bc"], out.errors)
        except Exception:
            log.exception("snow stations failed")

    def _weather_stations(
        self, source: str, read: Callable[[Path, Fetcher, Box], StationsNowOut]
    ) -> None:
        if not self.cfg.map.weather_stations:
            return
        try:
            with self._fetcher() as fetcher:
                out = read(self.settings.weather_stations_dir, fetcher, self._map_box())
            log.info("%s weather stations: %d, errors %s", source, len(out.stations), out.errors)
        except Exception:
            log.exception("%s weather stations failed", source)

    def noaa_stations(self) -> None:
        """Weather stations in the western US: the ski areas' and avalanche centers' own,
        and every other near a ski area or a saved location; first the snow depth of all of
        them and the gauges, which come in files of their own. Failures are only logged."""
        from snowwatch.lookups import ski_area_points
        from snowwatch.wx import madis, model, noaa

        folder = self.settings.weather_stations_dir
        if self.cfg.map.weather_stations:
            try:
                with self._fetcher() as fetcher:
                    got = madis.refresh(folder, fetcher, self._map_box())
                noaa.put_files(folder)
                log.info("snow depth: %d stations", len(got.stations))
            except Exception:
                log.exception("snow depth failed")
            try:
                if self.cfg.map.base_gauges:
                    # The stations found so far: on a new server, none until the next hour.
                    known = model.read_days(folder, "noaa")
                    ids = {
                        s.id
                        for s in (known.stations.values() if known else ())
                        if s.kind == "mountain"
                    }
                    if ids:
                        with self._fetcher() as fetcher:
                            gauges = madis.refresh_gauges(folder, fetcher, ids)
                        noaa.put_files(folder)
                        log.info("gauges: %d stations", len(gauges.stations))
                else:
                    madis.forget_gauges(folder)
            except Exception:
                log.exception("gauges failed")
        conn = connect(self.settings.database)
        spots = [(b.lat, b.lon) for loc in list_locations(conn) for b in loc.bands]
        around = noaa.Around(ski_area_points(conn), spots)
        self._weather_stations("NOAA", lambda d, f, box: noaa.refresh(d, f, box, around))

    def canada_stations(self) -> None:
        """Weather stations in western Canada. Failures are only logged."""
        from snowwatch.wx import canada

        self._weather_stations("Canada", canada.refresh)

    def snow_weather(self) -> None:
        """The snow stations with all they measure. Failures are only logged."""
        from snowwatch.wx import snow

        self._weather_stations("snow", snow.refresh)

    def past_grids(self) -> None:
        """MRMS's hourly precipitation for the past days behind the chart (pastgrids.py):
        the last 72 hours over the map's box, only while a station corrects the past
        (`past_station`; MRMS is used only with one). Failures are only logged."""
        from snowwatch import pastgrids

        if not self.cfg.past_station:
            return

        headers = {"User-Agent": self.settings.user_agent}
        try:
            with httpx.Client(headers=headers, follow_redirects=True, timeout=60) as client:

                def get(url: str) -> bytes | None:
                    try:
                        r = client.get(url)
                    except httpx.HTTPError:
                        return None
                    return r.content if r.status_code == 200 else None

                n = pastgrids.refresh(self.settings.past_dir, self._map_box(), get)
            log.info("past grids: %d new MRMS hours", n)
        except Exception:
            log.exception("past grids failed")

    def ground(self) -> None:
        """Snow on the ground by day (ground.py): SNODAS's and CaLDAS's days not kept yet,
        then every location's bands. Failures are only logged."""
        from snowwatch import ground
        from snowwatch.maps.geomet import Net

        headers = {"User-Agent": self.settings.user_agent}
        try:
            locs = list_locations(connect(self.settings.database))
            with httpx.Client(headers=headers, follow_redirects=True, timeout=60) as client:
                n = ground.refresh(self.settings.ground_dir, self._map_box(), Net(client), locs)
            log.info("ground: %d new days", n)
        except Exception:
            log.exception("ground failed")

    def swe_median(self) -> None:
        """SNOTEL's median snow water by day of the year (swemedian.py): once a month.
        Failures are only logged."""
        from snowwatch import swemedian

        class _Get:
            def __init__(self, client: httpx.Client) -> None:
                self.client = client

            def json(self, url: str) -> Any:
                r = self.client.get(url)
                r.raise_for_status()
                return r.json()

        headers = {"User-Agent": self.settings.user_agent}
        try:
            with httpx.Client(headers=headers, follow_redirects=True, timeout=60) as client:
                if swemedian.refresh(self.settings.median_dir, _Get(client)):
                    log.info("swe median: refreshed")
        except Exception:
            log.exception("swe median failed")

    def pressure_outlook(self, redraw: bool = True) -> None:
        """The pressure past the forecast's 16 days (outlook.py): GEFS's newest 00z run
        and CFS's runs after it, the whole world, once. A new one redraws the map's layers
        at once (`redraw`), so the pressure layer's last weeks don't wait for the next
        round (up to 30 minutes; the worker's first round, at its start, comes before the
        outlook). Failures are only logged."""
        from snowwatch import outlook
        from snowwatch.maps.geomet import Net

        headers = {"User-Agent": self.settings.user_agent}
        try:
            with httpx.Client(headers=headers, follow_redirects=True) as client:
                run = outlook.refresh(
                    self.settings.outlook_dir,
                    outlook.WORLD,
                    Net(client),
                    int(time.time()),
                    cache_dir=self.settings.map_work_dir / "grib",
                )
        except Exception:
            log.exception("pressure outlook failed")
            return
        if run is not None and redraw:
            self.weather_layers()

    def long_range(self) -> None:
        """ECMWF's weeks and months ahead against the usual (longrange.py): EC46's and
        SEAS5's new runs from a self-hosted server, more sparingly from the public API,
        the calls in the usage ledger. A new whole run redraws the map's layers at once.
        Failures are only logged."""
        from snowwatch import longrange

        if not self.cfg.map.long_range:
            return
        try:
            with self._fetcher() as fetcher:
                try:
                    box = self._long_range_box(bool(fetcher.local_url))
                    written = longrange.refresh(
                        self.settings.longrange_dir, box, fetcher, int(time.time())
                    )
                finally:
                    repo.record_usage(connect(self.settings.database), fetcher)
        except Exception:
            log.exception("long range failed")
            return
        if written:
            self.weather_layers()

    def noaa_long_range(self) -> None:
        """NOAA's part of the long range: NMME's seasonal systems beside SEAS5 (nmme.py),
        and CPC's outlooks, heavy-snow risk and ENSO status in words (cpc.py). A new NMME
        run redraws the map's layers at once. Failures are only logged."""
        from snowwatch import cpc, nmme
        from snowwatch.maps.geomet import Net

        if not self.cfg.map.long_range:
            return
        headers = {"User-Agent": self.settings.user_agent}
        folder = self.settings.longrange_dir
        now = int(time.time())
        run = None
        try:
            with httpx.Client(headers=headers, follow_redirects=True) as client:
                net = Net(client)
                box = self._long_range_box(self.settings.local_open_meteo)
                ocean = self.cfg.map.long_range_ocean_region
                if ocean is not None:
                    box = _union(box, ocean)
                try:
                    run = nmme.refresh(folder, box, net, now)
                except Exception:
                    log.exception("NMME failed")
                cpc.refresh(folder, net, now)
        except Exception:
            log.exception("NOAA long range failed")
        if run is not None:
            self.weather_layers()

    def _long_range_box(self, local: bool) -> tuple[float, float, float, float]:
        """The Long range layer's box: the map's, or with a self-hosted server the wider
        map.long_range_local_region taking the map's in too."""
        box = self._map_box()
        wide = self.cfg.map.long_range_local_region
        if not local or wide is None:
            return box
        return _union(box, wide)

    def past_check(self) -> None:
        """Check yesterday's served past days against nearby snow stations (pastcheck.py).
        Failures are only logged."""
        from snowwatch import pastcheck, stations

        try:
            conn = connect(self.settings.database)
            locs = {loc.id: loc for loc in list_locations(conn)}
            got = stations.read(self.settings.stations_path)
            with self._fetcher() as fetcher:

                def hours_of(triplet: str, start: int, end: int) -> Any:
                    a = datetime.fromtimestamp(start, UTC).date()
                    b = datetime.fromtimestamp(end, UTC).date()
                    return fetch(fetcher, snotel.hourly_request(triplet, a, b), optional=True)

                n = pastcheck.check(
                    conn, locs, got.stations if got else [], hours_of, datetime.now(UTC)
                )
            log.info("past check: %d halves measured", n)
        except Exception:
            log.exception("past check failed")

    def observations(self) -> None:
        """Avalanche Canada's field reports in the map's box. Failures are only logged."""
        from snowwatch import observations

        try:
            with self._fetcher() as fetcher:
                out = observations.refresh(
                    self.settings.obs_path, fetcher, self._map_box(), self.cfg.map.obs_days
                )
            log.info("field reports: %d, errors %s", len(out.features), out.errors)
        except Exception:
            log.exception("field reports failed")

    def nwac_observations(self) -> None:
        """Observations from NWAC's observations page, while a location is in its area.
        Failures are only logged."""
        from snowwatch import nwac_obs

        if not self.cfg.map.nwac_obs:
            return
        locs = list_locations(connect(self.settings.database))
        if not any(nwac_obs.in_area(b.lat, b.lon) for loc in locs for b in loc.bands[:1]):
            return
        if not nwac_obs.available():
            if not self._nwac_warned:
                log.info("NWAC observations need Playwright (the scrape extra); skipped")
                self._nwac_warned = True
            return
        # Chromium needs ~600 MB for a few seconds: not while a forecast run needs its own.
        if not self.lock.acquire(blocking=False):
            log.info("NWAC observations wait for the forecast run")
            return
        try:
            out = nwac_obs.refresh(self.settings.nwac_obs_path, self._map_box())
            photos = sum(len(f.properties.photos) for f in out.features)
            log.info(
                "NWAC observations: %d, %d photos, errors %s", len(out.features), photos, out.errors
            )
        except Exception:
            log.exception("NWAC observations failed")
        finally:
            self.lock.release()

    def satellite(self) -> None:
        """The newest clear Sentinel-2 scenes near each location, for the map's recent
        satellite base. Failures are only logged."""
        self._satellite()

    def satellite_new(self) -> None:
        """A location added since the last pass gets its first one now, in the background,
        one at a time (every 30 minutes at most: each takes 4–5 minutes), instead of
        waiting up to `sat_hours` for the next full pass."""
        from snowwatch.maps import sat

        index = sat.read_index(self.settings.sat_dir / "index.json")
        if index is None:
            return  # no full pass yet: it covers everyone
        have = {s.id for s in index.locations}
        locs = list_locations(connect(self.settings.database))
        new = [loc.id for loc in locs if loc.id not in have]
        if new:
            log.info("satellite: first pass for %s", new[0])
            self._satellite(only={new[0]})

    def _satellite(self, only: set[str] | None = None) -> None:
        from snowwatch.maps import sat

        if not self.sat_lock.acquire(blocking=False):
            return
        try:
            mc = self.cfg.map
            locs = list_locations(connect(self.settings.database))
            headers = {"User-Agent": self.settings.user_agent}
            with httpx.Client(headers=headers, follow_redirects=True, timeout=40) as client:
                res = sat.refresh(
                    self.settings.sat_dir,
                    client,
                    locs,
                    days=mc.sat_days,
                    scene_days=mc.sat_scene_days,
                    min_clear=mc.sat_min_clear,
                    max_nodata=mc.sat_max_nodata,
                    keep=mc.sat_keep,
                    wide_km=mc.sat_wide_km,
                    only=only,
                )
            log.info(
                "satellite: %d whole scenes for %d locations (%d passes judged, %d pictures "
                "fetched), %d errors",
                res.scenes,
                res.locations,
                res.checked,
                res.fetched,
                len(res.errors),
            )
            for err in res.errors:
                log.warning("satellite: %s", err)
        except Exception:
            log.exception("satellite scenes failed")
        finally:
            self.sat_lock.release()

    def calibrate(self, only_new: bool = False) -> None:
        """Each location's model history and skill at its snow station (milestone 5):
        weekly for everyone (the new week's days), and every 30 minutes for locations
        that have none yet, so a new location shows its record within the hour. Needs
        the self-hosted server (its history); never holds the run lock (the database
        writes are short). Failures are only logged."""
        from snowwatch import calibrate

        if not self.settings.local_open_meteo or not self.calib_lock.acquire(blocking=False):
            return
        try:
            conn = connect(self.settings.database)
            locs = list_locations(conn)
            if only_new:
                # One at a time, each once per worker start (a station with no history
                # would otherwise be asked again every 30 minutes).
                locs = [
                    loc
                    for loc in calibrate.needs_calibration(conn, locs)
                    if loc.id not in self._calib_tried
                ][:1]
                self._calib_tried.update(loc.id for loc in locs)
            if not locs:
                return
            started = time.monotonic()
            with fetcher_for(self.settings) as fetcher:
                bc = calibrate.BcCache(fetcher)
                for loc in locs:
                    res = calibrate.calibrate_location(conn, fetcher, loc, self.cfg, bc=bc)
                    log.info(
                        "calibrate %s: %d models, %d archive and %d run days fetched, "
                        "%d requests%s",
                        loc.id,
                        len({s.model for s in res.skills if s.n_days}),
                        res.archive_days,
                        res.run_days,
                        res.requests,
                        f", errors: {'; '.join(res.errors[:3])}" if res.errors else "",
                    )
            log.info("calibrated %d locations in %.0f s", len(locs), time.monotonic() - started)
        except Exception:
            log.exception("calibration failed")
        finally:
            self.calib_lock.release()

    def calibrate_new(self) -> None:
        self.calibrate(only_new=True)

    def weekly(self) -> None:
        with self.lock:
            vacuum(connect(self.settings.database))
        self.refresh_lookups()

    def refresh_lookups(self, *, locked: bool = False) -> None:
        """Ski-area catalog, SNOTEL stations and avalanche zones (for the Manage page)."""
        from snowwatch.lookups import refresh

        def run() -> None:
            with self._fetcher() as fetcher:
                refresh(connect(self.settings.database), fetcher)

        if locked:
            run()
        else:
            with self.lock:
                run()


def _hm(text: str) -> tuple[int, int]:
    h, m = text.split(":")
    return int(h), int(m)


def _libc() -> ctypes.CDLL | None:
    try:
        return ctypes.CDLL("libc.so.6")
    except OSError:  # not glibc (macOS in development): nothing to trim
        return None


_LIBC = _libc()


def trim_memory(event: JobEvent | None = None) -> None:
    """Give memory freed by a finished job back to the system. The C library keeps freed
    memory to reuse it, and with jobs on several threads the worker held ~2 GB while idle
    (Nov 2026); the image also sets MALLOC_ARENA_MAX=2 (see docker/Dockerfile). Cheap: a
    few milliseconds."""
    if _LIBC is not None:
        _LIBC.malloc_trim(0)


# The jobs that build grids (map pictures, long range, satellite) peak at 300-600 MB each.
# They share their own small pool, so no more than HEAVY_THREADS build at once; the light
# jobs (heartbeat, model watch, forecast runs, the jobs queue) keep the default pool.
HEAVY_THREADS = 2
HEAVY_JOBS = frozenset(
    {
        "radar",
        "wide_radar",
        "forecast_frames",
        "totals_fields",
        "weather_layers",
        "past_grids",
        "ground",
        "swe_median",
        "pressure_outlook",
        "long_range",
        "noaa_long_range",
        "satellite",
        "satellite_new",
    }
)


class HeavyTimes:
    """How long each heavy job waited for one of the HEAVY_THREADS and how long it ran,
    logged as it finishes: with two threads, radar (every 6 minutes) can wait behind a
    slow build, and this shows how often and how long."""

    def __init__(self) -> None:
        self._started: dict[str, float] = {}
        self.last: dict[str, tuple[float, float]] = {}  # job id: (waited s, ran s)

    def wrap(self, job_id: str, func: Callable[..., Any]) -> Callable[..., Any]:
        @functools.wraps(func)
        def run(*args: Any, **kw: Any) -> Any:
            self._started[job_id] = time.time()
            return func(*args, **kw)

        return run

    def finished(self, event: JobEvent) -> None:
        started = self._started.pop(event.job_id, None)
        due = getattr(event, "scheduled_run_time", None)
        if started is None or due is None:
            return
        waited = max(0.0, started - due.timestamp())
        ran = time.time() - started
        self.last[event.job_id] = (waited, ran)
        log.info("%s waited %.0f s for a heavy thread and ran %.0f s", event.job_id, waited, ran)


def build_scheduler(worker: Worker, times: HeavyTimes | None = None) -> BlockingScheduler:
    cfg = worker.cfg.schedule
    sched = BlockingScheduler(
        timezone=UTC,
        executors={
            "default": ThreadPoolExecutor(10),
            "heavy": ThreadPoolExecutor(HEAVY_THREADS),
        },
    )
    opts = {"max_instances": 1, "coalesce": True, "misfire_grace_time": 1800}
    times = times or HeavyTimes()

    def add(func: Callable[..., Any], trigger: Any, *, id: str, **kw: Any) -> None:
        if id in HEAVY_JOBS:
            sched.add_job(times.wrap(id, func), trigger, id=id, executor="heavy", **kw)
        else:
            sched.add_job(func, trigger, id=id, executor="default", **kw)

    # The model watcher runs either way: the Status page and snapshots show each model's
    # run, and spots expire on it. Only data-driven refresh starts runs from it.
    add(
        worker.watch_models,
        IntervalTrigger(minutes=modelwatch.WATCH_MINUTES),
        id="watch_models",
        next_run_time=datetime.now(UTC),
        **opts,
    )
    if worker.data_refresh:
        add(
            worker.data_run,
            IntervalTrigger(minutes=1),
            id="data_run",
            next_run_time=datetime.now(UTC) + timedelta(seconds=30),
            **opts,
        )
    else:
        for t in cfg.runs_utc:
            h, m = _hm(t)
            add(
                worker.full_run,
                CronTrigger(hour=h, minute=m, timezone=UTC),
                # Each ensemble system follows its own schedule.ensemble_runs.
                kwargs={"ensembles": None},
                id=f"run-{t}",
                **opts,
            )
    add(worker.prune_raw, IntervalTrigger(hours=1), id="prune_raw", **opts)
    # The past days' check, once a day, when yesterday's halves and their station hours
    # are in (docs/PAST-DAY-PLAN.md, milestone 6).
    add(worker.past_check, CronTrigger(hour=17, minute=23, timezone=UTC), id="past_check", **opts)
    for t in cfg.avalanche_utc:
        h, m = _hm(t)
        add(
            worker.refresh_avalanche,
            CronTrigger(hour=h, minute=m, timezone=UTC),
            id=f"avalanche-{t}",
            **opts,
        )
    add(worker.process_jobs, IntervalTrigger(seconds=15), id="jobs", **opts)
    add(worker.briefings, IntervalTrigger(minutes=BRIEFING_MINUTES), id="briefings", **opts)
    add(
        worker.heartbeat,
        IntervalTrigger(seconds=30),
        id="heartbeat",
        next_run_time=datetime.now(UTC),
        **opts,
    )
    add(
        worker.sync_webcams,
        IntervalTrigger(minutes=WEBCAMS_SYNC_MINUTES),
        id="webcams",
        next_run_time=datetime.now(UTC),
        **opts,
    )
    # Checks hourly; only fetches when the file is a week old or the locations changed.
    add(
        worker.ski_map,
        IntervalTrigger(hours=1),
        id="ski_map",
        next_run_time=datetime.now(UTC),
        **opts,
    )
    # The map's pictures: radar scans arrive every 6 minutes, model runs hourly or slower.
    mc = worker.cfg.map
    # The wide radar starts a few minutes later, so it doesn't add its memory to the
    # others' first (slowest) builds.
    for job, minutes, name, delay in (
        (worker.radar, mc.radar_minutes, "radar", 0),
        (worker.wide_radar, mc.wide_minutes, "wide_radar", 3),
        (worker.forecast_frames, mc.forecast_minutes, "forecast_frames", 0),
        (worker.totals_fields, mc.totals_minutes, "totals_fields", 0),
        (worker.weather_layers, mc.layers_minutes, "weather_layers", 0),
    ):
        add(
            job,
            IntervalTrigger(minutes=minutes),
            id=name,
            next_run_time=datetime.now(UTC) + timedelta(minutes=delay),
            **opts,
        )
    # NWAC's page starts a few minutes in, after the map's first (heaviest) builds.
    for job, minutes, name, delay in (
        (worker.snow_stations, mc.stations_minutes, "snow_stations", 0),
        (worker.noaa_stations, 60, "noaa_stations", 1),
        (worker.canada_stations, 60, "canada_stations", 1),
        (worker.snow_weather, 60, "snow_weather", 2),
        (worker.past_grids, 60, "past_grids", 3),
        (worker.ground, 60, "ground", 5),
        (worker.swe_median, 24 * 60, "swe_median", 7),
        (worker.pressure_outlook, 60, "pressure_outlook", 2),
        (worker.long_range, 60, "long_range", 4),
        (worker.noaa_long_range, 60, "noaa_long_range", 6),
        (worker.observations, mc.obs_minutes, "observations", 0),
        (worker.nwac_observations, mc.nwac_obs_minutes, "nwac_observations", 8),
    ):
        add(
            job,
            IntervalTrigger(minutes=minutes),
            id=name,
            next_run_time=datetime.now(UTC) + timedelta(minutes=delay),
            **opts,
        )
    add(
        worker.satellite,
        IntervalTrigger(hours=mc.sat_hours),
        id="satellite",
        next_run_time=datetime.now(UTC),
        **opts,
    )
    # A new location's first pass, between the full ones: at most two an hour.
    add(
        worker.satellite_new,
        IntervalTrigger(minutes=30),
        id="satellite_new",
        next_run_time=datetime.now(UTC) + timedelta(minutes=10),
        **opts,
    )
    h, m = _hm(cfg.backup_utc)
    add(worker.nightly, CronTrigger(hour=h, minute=m, timezone=UTC), id="nightly", **opts)
    add(
        worker.weekly,
        CronTrigger(day_of_week=cfg.vacuum_weekday, hour=h, minute=(m + 30) % 60, timezone=UTC),
        id="weekly",
        **opts,
    )
    # Calibration (milestone 5): weekly, an hour after the vacuum; new locations sooner.
    add(
        worker.calibrate,
        CronTrigger(
            day_of_week=cfg.vacuum_weekday, hour=(h + 1) % 24, minute=(m + 30) % 60, timezone=UTC
        ),
        id="calibrate",
        **opts,
    )
    add(
        worker.calibrate_new,
        IntervalTrigger(minutes=30),
        id="calibrate_new",
        next_run_time=datetime.now(UTC) + timedelta(minutes=15),
        **opts,
    )
    sched.add_listener(trim_memory, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)
    sched.add_listener(times.finished, EVENT_JOB_EXECUTED | EVENT_JOB_ERROR)
    return sched


def _union(
    a: tuple[float, float, float, float], b: tuple[float, float, float, float]
) -> tuple[float, float, float, float]:
    """The box (south, west, north, east) taking in both."""
    return (min(a[0], b[0]), min(a[1], b[1]), max(a[2], b[2]), max(a[3], b[3]))
