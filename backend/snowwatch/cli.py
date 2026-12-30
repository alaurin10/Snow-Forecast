"""`snowwatch` command-line interface."""

from __future__ import annotations

import argparse
import json
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from snowwatch.budget import plan as plan_budget
from snowwatch.config import get_forecast_config
from snowwatch.ensembles import label, local_systems
from snowwatch.http import Fetcher, fetcher_for
from snowwatch.inputs import load_responses
from snowwatch.locations import service
from snowwatch.settings import REPO_ROOT, Settings, get_settings
from snowwatch.sources.openmeteo import daily_weight, local_daily_weight
from snowwatch.store import repo
from snowwatch.store.db import connect, migrate

DEFAULT_SEED = REPO_ROOT / "config" / "seed-locations.yaml"
FIXTURES_DIR = REPO_ROOT / "backend" / "tests" / "fixtures"
# Public answers saved on 4 Nov 2026, for `check-sources --local` when the public API
# won't answer (it often refuses shared addresses with 429).
LIVE_FIXTURES = FIXTURES_DIR / "live-20261104"


def _fetcher(settings: Settings, *, cache: bool = False) -> Fetcher:
    return fetcher_for(settings, raw_dir=settings.raw_dir if cache else None)


def cmd_init(args: argparse.Namespace, settings: Settings) -> int:
    conn = connect(settings.database)
    applied = migrate(conn)
    print(f"database {settings.database}: applied {applied or 'no'} migrations")
    existing = service.list_locations(conn, include_inactive=True, include_archived=True)
    if existing and not args.force_seed:
        print(f"{len(existing)} locations already present; seed skipped (use --force-seed)")
        return 0
    n = service.import_yaml(conn, Path(args.seed), max_locations=settings.max_locations)
    print(f"seeded {n} locations from {args.seed}")
    return 0


def cmd_migrate(args: argparse.Namespace, settings: Settings) -> int:
    applied = migrate(connect(settings.database))
    print(f"applied {applied or 'no'} migrations")
    return 0


def cmd_locations(args: argparse.Namespace, settings: Settings) -> int:
    conn = connect(settings.database)
    migrate(conn)
    if args.action == "list":
        cfg = get_forecast_config()
        for loc in service.list_locations(conn, include_inactive=True):
            elevs = "/".join(f"{b.elev_m:g}" for b in loc.bands)
            state = "active" if loc.active else "paused"
            print(
                f"{loc.id:14s} {loc.kind:11s} {loc.country} {state:6s} {elevs:16s} "
                f"~{daily_weight(loc, cfg):.0f} calls/day  {loc.name}"
            )
    elif args.action == "import":
        n = service.import_yaml(conn, Path(args.path), max_locations=settings.max_locations)
        print(f"imported {n} locations")
    elif args.action == "export":
        text = service.export_yaml(conn)
        if args.path:
            Path(args.path).write_text(text)
        else:
            sys.stdout.write(text)
    elif args.action == "webcams":
        # Each listed location's webcams, then a forecast run so they show on its page.
        from snowwatch import jobs

        path = Path(args.path) if args.path else settings.config_dir / "webcams.yaml"
        counts = service.set_webcams_yaml(conn, path)
        active = {loc.id for loc in service.list_locations(conn)}
        for loc_id, n in counts.items():
            if loc_id in active:
                jobs.enqueue(conn, "pull", loc_id, "webcams")
            print(f"{loc_id:30s} {n} webcam{'' if n == 1 else 's'}")
        print("the worker refreshes these locations in the next minute; they show after that")
    elif args.action == "stations":
        # Fill in the nearest snow station for every location that has none.
        from snowwatch.locations.resolve import has_stations, rank_stations

        for loc in service.list_locations(conn, include_inactive=True):
            if loc.snotel:
                continue
            if not has_stations(conn, loc.country):
                print(f"{loc.id:14s} no station list yet: run `snowwatch lookups refresh` first")
                continue
            mid = loc.band("mid")
            best = rank_stations(conn, mid.lat, mid.lon, mid.elev_m, loc.country, limit=1)
            if not best:
                print(f"{loc.id:14s} no snow station within range")
                continue
            loc.snotel = best[0].triplet
            service.upsert_location(conn, loc, max_locations=settings.max_locations, by="stations")
            print(f"{loc.id:14s} {best[0].triplet}  {best[0].name}, {best[0].distance_km} km")
    return 0


def cmd_budget(args: argparse.Namespace, settings: Settings) -> int:
    conn = connect(settings.database)
    migrate(conn)
    cfg = get_forecast_config()
    locs = service.list_locations(conn)
    local_ens = local_systems(settings, cfg.ensembles)
    public = [sy for sy in cfg.ensembles if sy not in local_ens]
    ens_plan = plan_budget(
        locs,
        cfg,
        budget=settings.open_meteo_daily_budget,
        public=public,
        local_forecasts=settings.local_open_meteo,
    )
    ens = ens_plan.weight
    fc = sum(local_daily_weight(loc, cfg) for loc in locs)
    budget = settings.open_meteo_daily_budget
    used = repo.usage_today(conn)
    n = len(locs)
    if settings.local_open_meteo:
        print(
            f"{n} of {settings.max_locations} active locations, about {ens:.0f} of {budget} "
            f"daily public Open-Meteo calls ({100 * ens / budget:.0f}%), "
            f"~{ens / n if n else 0:.0f} per location"
        )
        public_ens = [label(sy) for sy in cfg.ensembles if sy not in local_ens]
        print(f"  public API (ensembles: {', '.join(public_ens) or 'none'}): ~{ens:.0f} a day")
        print(f"  self-hosted server ({settings.open_meteo_url}): ~{fc:.0f} a day, free")
        if local_ens:
            names = ", ".join(label(sy) for sy in local_ens)
            print(f"  ensembles: self-hosted ({names}), every run, free")
    else:
        total = ens + fc
        print(
            f"{n} active locations, about {total:.0f} of {budget} daily Open-Meteo calls "
            f"({100 * total / budget:.0f}%)"
        )
        print(f"  forecasts: ~{fc:.0f} a day; ensembles: ~{ens:.0f} a day")
    if public:
        print(
            f"  ensembles tier {ens_plan.tier.n} of 4 ({ens_plan.tier.label}): "
            f"~{ens_plan.weight:.0f} of {ens_plan.available:.0f} a day available "
            f"(90% of {settings.open_meteo_daily_budget} less "
            + (
                f"{cfg.spots.ensemble_allowance} for spots"
                if settings.local_open_meteo
                else "the forecasts"
            )
            + ")"
            + ("" if ens_plan.fits else "; even tier 4 doesn't fit: fewer locations")
        )
    print(
        f"used today (UTC): {used.public_weight:.0f} public calls"
        + (f", {used.fallbacks} fallbacks" if used.fallbacks else "")
        + (f", {used.local_requests} self-hosted requests" if used.local_requests else "")
    )
    return 0


def cmd_capture(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.capture import capture_fixtures

    locs = service.load_yaml(Path(args.seed))
    if args.only:
        locs = [loc for loc in locs if loc.id in args.only]
    out = Path(args.out) if args.out else FIXTURES_DIR / f"live-{date.today():%Y%m%d}"
    # From a self-hosted server: no public fallback, so a slow (cold) answer fails rather
    # than being replaced by the public API's leaner lists in fixtures meant as the server's.
    with fetcher_for(settings, fallback=False, local_retry_after_s=0) as fetcher:
        meta = capture_fixtures(locs, fetcher, out, get_forecast_config(), spacing_s=args.spacing)
    print(f"saved {len(meta['requests'])} responses to {out}; {len(meta['errors'])} errors")
    return 1 if meta["errors"] else 0


def cmd_check_sources(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.checks import build_local_report, build_report, keep_section, merge_section

    locs = service.load_yaml(Path(args.seed))
    cfg = get_forecast_config()
    if args.local:
        if not settings.local_open_meteo:
            print("set OPEN_METEO_URL to the self-hosted server first", file=sys.stderr)
            return 2
        # The server with no fallback (a failure must show), and the public API plainly.
        with (
            fetcher_for(settings, fallback=False, public_used=None, local_retry_after_s=0) as local,
            Fetcher(user_agent=settings.user_agent, tries=1) as public,
        ):
            report = build_local_report(local, public, locs, cfg, fixtures=LIVE_FIXTURES)
    else:
        with Fetcher(
            user_agent=settings.user_agent, contact_user_agent=settings.contact_user_agent
        ) as fetcher:
            report = build_report(fetcher, locs, cfg)
    if args.write:
        path = Path(args.write)
        old = path.read_text() if path.exists() else ""
        # Each check rewrites only its own part of the file.
        path.write_text(merge_section(old, report) if args.local else keep_section(old, report))
        print(f"wrote {args.write}")
    else:
        sys.stdout.write(report)
    return 0


def cmd_check_ensembles(args: argparse.Namespace, settings: Settings) -> int:
    """`check-ensembles`: whole snapshots with self-hosted against public ensembles."""
    from snowwatch.checks import check_ensembles

    if not settings.local_open_meteo:
        print("set OPEN_METEO_URL to the self-hosted server first", file=sys.stderr)
        return 2
    conn = connect(settings.database)
    migrate(conn)
    locs = service.list_locations(conn)
    if args.only:
        locs = [loc for loc in locs if loc.id in args.only]
    # Forecasts as configured; ensembles from the public API (within today's budget),
    # and from the server through shadow_ensemble.
    with fetcher_for(settings, ensemble_mode="public") as fetcher:
        try:
            ok, report = check_ensembles(fetcher, locs, get_forecast_config())
        finally:
            repo.record_usage(conn, fetcher)
    sys.stdout.write(report)
    if args.write:
        Path(args.write).write_text(report)
        print(f"wrote {args.write}")
    return 0 if ok else 1


def cmd_openmeteo(args: argparse.Namespace, settings: Settings) -> int:
    """`openmeteo status`: is the self-hosted server usable, and how has today gone."""
    from snowwatch.checks import openmeteo_status
    from snowwatch.ensembles import status_lines

    usage = repo.Usage()
    sources: dict[str, tuple[bool, str | None, str]] = {}
    if settings.database.exists():
        conn = connect(settings.database)
        migrate(conn)
        usage = repo.usage_today(conn)
        if settings.ensemble_mode == "local":
            states = repo.ensemble_states(conn)
            sources = {k: (v.local, v.reason, v.since) for k, v in states.items()}
    with fetcher_for(settings, tries=1, fallback=False) as fetcher:
        ok, lines = openmeteo_status(
            settings.open_meteo_url,
            settings.open_meteo_fallback,
            settings.open_meteo_daily_budget,
            usage,
            fetcher,
            ensembles=status_lines(
                settings.open_meteo_data_dir,
                fallback_dir=settings.data_dir,
                mode=settings.ensemble_mode if settings.local_open_meteo else None,
                sources=sources,
            ),
        )
    print("\n".join(lines))
    return 0 if ok else 1


def cmd_pull(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.pipeline import run_all

    conn = connect(settings.database)
    migrate(conn)
    with _fetcher(settings, cache=True) as fetcher:
        run_id, results = run_all(
            conn,
            fetcher,
            get_forecast_config(),
            kind="manual",
            only=args.only or None,
            ensembles=args.ensembles,
            spacing_s=settings.site_spacing_s if args.spacing is None else args.spacing,
        )
        weight = fetcher.total_weight
        limited = fetcher.rate_limited
    for r in results:
        print(f"{r.location_id:14s} {'ok' if r.ok else 'FAILED'} {r.doc_bytes / 1024:5.1f} KB")
        for e in r.errors:
            print(f"    {e}")
    print(f"run {run_id}: {sum(r.ok for r in results)}/{len(results)} ok, ~{weight:.0f} calls")
    if limited:
        print(f"rate limited {limited} times by an upstream API (65 s wait each)")
    return 0 if results and all(r.ok for r in results) else 1


def cmd_worker(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.scheduler import Worker, build_scheduler

    worker = Worker(settings, get_forecast_config())
    if args.run_now:
        worker.full_run(ensembles=True)
    build_scheduler(worker).start()
    return 0


def cmd_precip(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.scheduler import Worker

    Worker(settings, get_forecast_config()).precip()
    return 0


def cmd_map(args: argparse.Namespace, settings: Settings) -> int:
    """Redraw one part of the map's pictures now (`all` is the same as `precip`; `layers` is
    snow level, wind, snow on the ground, observed snowfall, clouds, temperature and
    pressure), look for new satellite scenes (`sat`), or fetch a source's
    weather stations (`noaa-stations`, `canada-stations`,
    `snow-weather`), Avalanche Canada's field reports (`obs`), NWAC's observations (`nwac`)
    or GEFS's pressure outlook past 16 days (`outlook`)."""
    from snowwatch.scheduler import Worker

    w = Worker(settings, get_forecast_config())
    jobs = {
        "radar": w.radar,
        "wide": w.wide_radar,
        "world": w.world_radar,
        "forecast": w.forecast_frames,
        "totals": w.totals_fields,
        "layers": w.weather_layers,
        "sat": w.satellite,
        "noaa-stations": w.noaa_stations,
        "canada-stations": w.canada_stations,
        "snow-weather": w.snow_weather,
        "obs": w.observations,
        "nwac": w.nwac_observations,
        "outlook": w.pressure_outlook,
        "noaa": w.noaa_long_range,
        "all": w.precip,
    }
    jobs[args.part]()
    return 0


def cmd_ski_map(args: argparse.Namespace, settings: Settings) -> int:
    """Fetch the map's ski runs, lifts and peaks, and the rivers, creeks and lakes named
    over imagery, from OpenStreetMap now, and the unofficial runs from CalTopo."""
    import httpx

    from snowwatch import caltopo, osm, osmlabels

    maps = get_forecast_config().map.caltopo_maps
    conn = connect(settings.database)
    points = [(b.lat, b.lon) for loc in service.list_locations(conn) for b in loc.bands[:1]]
    headers = {"User-Agent": settings.user_agent}
    with httpx.Client(headers=headers, follow_redirects=True) as client:
        lines = caltopo.refresh(settings.caltopo_path, maps, client, force=True)
        wrote = osm.refresh(settings.osm_path, points, client, force=True)
        wrote_labels = osmlabels.refresh(settings.osm_labels_path, points, client, force=True)
    files = [(settings.osm_path, wrote), (settings.osm_labels_path, wrote_labels)]
    if maps:
        files.append((settings.caltopo_path, lines))
    for path, ok in files:
        if not ok:
            print(f"no new {path.name}: the fetch failed (see the warnings above)")
            continue
        kinds: dict[str, int] = {}
        for f in json.loads(path.read_text())["features"]:
            k = f["properties"]["kind"]
            kinds[k] = kinds.get(k, 0) + 1
        print(f"wrote {path}: " + ", ".join(f"{n} {k}s" for k, n in sorted(kinds.items())))
    return 0 if all(ok for _, ok in files) else 1


def cmd_rebuild(args: argparse.Namespace, settings: Settings) -> int:
    """Rebuild snapshots without calling any API: from the raw cache or a fixture folder."""
    from snowwatch.pipeline import latest_cached, run_location
    from snowwatch.store import repo

    conn = connect(settings.database)
    migrate(conn)
    cfg = get_forecast_config()
    run_id = repo.start_run(conn, "rebuild")
    errors: list[str] = []
    now = None
    if args.source:
        meta = json.loads((Path(args.source) / "meta.json").read_text())
        now = datetime.fromisoformat(meta["captured_at"])
    with _fetcher(settings) as fetcher:
        for loc in service.list_locations(conn):
            if args.source:
                responses = load_responses(Path(args.source) / loc.id)
            else:
                responses = latest_cached(settings.raw_dir, loc.id)
            if not responses:
                errors.append(f"{loc.id}: nothing cached")
                continue
            res = run_location(
                conn,
                loc,
                fetcher,
                cfg,
                run_id=run_id,
                now=now or datetime.now(UTC),
                ensembles=False,
                responses=responses,
            )
            print(f"{loc.id:14s} {'ok' if res.ok else 'FAILED'}")
            errors += res.errors
    repo.finish_run(conn, run_id, "partial" if errors else "ok", errors, 0.0)
    return 0


def cmd_backup(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.store.backup import backup

    path = backup(connect(settings.database), settings.backup_dir, today=date.today())
    print(f"wrote {path}")
    return 0


def cmd_show(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.show import render
    from snowwatch.store import repo

    conn = connect(settings.database)
    snap = repo.latest_snapshot(conn, args.id)
    if snap is None:
        print(f"no snapshot for {args.id}; run `snowwatch pull` first", file=sys.stderr)
        return 1
    sys.stdout.write(render(snap, band=args.band))
    return 0


def cmd_calibrate(args: argparse.Namespace, settings: Settings) -> int:
    """Each location's model history and skill at its snow station (milestone 5)."""
    from snowwatch import calibrate

    conn = connect(settings.database)
    migrate(conn)
    cfg = get_forecast_config()
    locs = service.list_locations(conn)
    if args.location:
        locs = [loc for loc in locs if loc.id in args.location]
        if not locs:
            print(f"no active location {', '.join(args.location)}", file=sys.stderr)
            return 1
    if args.report:
        for loc in locs:
            print(calibrate.format_report(calibrate.report(conn, loc, cfg)))
        return 0
    fetch = not args.no_fetch
    if fetch and not settings.local_open_meteo:
        print(
            "model history comes from a self-hosted Open-Meteo server: set OPEN_METEO_URL "
            "(or use --no-fetch to work out skill from what's stored)",
            file=sys.stderr,
        )
        return 2
    failed = 0
    with _fetcher(settings) as fetcher:
        bc = calibrate.BcCache(fetcher)
        for loc in locs:
            res = calibrate.calibrate_location(
                conn, fetcher, loc, cfg, bc=bc, fetch=fetch, runs=not args.no_runs
            )
            print(calibrate.format_skill(res))
            failed += bool(res.errors) and not res.skills
    return 1 if failed else 0


def cmd_lookups(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.lookups import refresh

    conn = connect(settings.database)
    migrate(conn)
    with _fetcher(settings) as fetcher:
        out = refresh(conn, fetcher)
        repo.save_source_status(conn, fetcher.sources)
    for k, v in out.items():
        print(f"{k:16s} {v}")
    return 1 if any(isinstance(v, str) for v in out.values()) else 0


def cmd_avalanche(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.avalanche import Memo, refresh, views
    from snowwatch.avalanche_zones import map_box, refresh_zones
    from snowwatch.config import load_forecast_config
    from snowwatch.locations.service import list_locations

    conn = connect(settings.database)
    migrate(conn)
    locs = list_locations(conn)
    cfg = load_forecast_config(settings.config_dir / "forecast.yaml")
    with _fetcher(settings) as fetcher:
        memo: Memo = {}
        out = refresh(conn, fetcher, locs, memo)
        zones = refresh_zones(settings.zones_path, fetcher, map_box(cfg.map.region, locs), memo)
        repo.save_source_status(conn, fetcher.sources)
    print(
        f"map zones: {zones.us} US ({zones.products} products), {zones.ca} Canada"
        f" -> {settings.zones_path}"
    )
    out.errors.extend(zones.errors)
    for loc_id, v in views(conn, {loc.id: loc.tz or "UTC" for loc in locs}).items():
        doc = v.doc
        where = f"{doc.center_id} · {doc.zone}" if doc else "-"
        print(f"{loc_id:14s} {v.status:10s} {v.today_max or '-'!s:3s} {where}")
    for err in out.errors:
        print(f"error: {err}", file=sys.stderr)
    return 1 if out.errors else 0


def cmd_push(args: argparse.Namespace, settings: Settings) -> int:
    from snowwatch.push import generate_keys

    public, private = generate_keys()
    print("# Web Push keys for push alerts. Add both lines to .env, then restart:")
    print("#   docker compose up -d")
    print(f"VAPID_PUBLIC_KEY={public}")
    print(f"VAPID_PRIVATE_KEY={private}")
    return 0


def cmd_schema(args: argparse.Namespace, settings: Settings) -> int:
    """JSON Schema of every API response, for the generated TypeScript types."""
    from snowwatch.api.models import ApiTypes

    schema = ApiTypes.model_json_schema()

    def strip_field_titles(node: object) -> None:
        # Pydantic titles every field; the TypeScript generator would turn
        # each into its own alias. Keep titles only on the model definitions.
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "properties" and isinstance(value, dict):
                    for prop in value.values():
                        if isinstance(prop, dict):
                            prop.pop("title", None)
                strip_field_titles(value)
        elif isinstance(node, list):
            for item in node:
                strip_field_titles(item)

    strip_field_titles(schema)
    text = json.dumps(schema, indent=2, sort_keys=True) + "\n"
    if args.out:
        Path(args.out).write_text(text)
    else:
        sys.stdout.write(text)
    return 0


def cmd_healthcheck(args: argparse.Namespace, settings: Settings) -> int:
    """Exit 0 if the worker's scheduler touched its heartbeat in the last 3 minutes."""
    import time

    path = settings.heartbeat_path
    age = time.time() - path.stat().st_mtime if path.exists() else None
    if age is None or age > 180:
        print(f"worker heartbeat {'missing' if age is None else f'{age:.0f} s old'}")
        return 1
    return 0


def cmd_owner(args: argparse.Namespace, settings: Settings) -> int:
    """Owner sign-in: `logout-all` ends every session (do it after changing the password)."""
    from snowwatch.api.auth import logout_all

    conn = connect(settings.database)
    migrate(conn)
    n = logout_all(conn)
    print(f"ended {n} owner session{'s' if n != 1 else ''}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="snowwatch", description="Snow Watch pipeline and tools")
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("init", help="create or migrate the database and seed locations")
    s.add_argument("--seed", default=str(DEFAULT_SEED))
    s.add_argument("--force-seed", action="store_true", help="re-import the seed file")
    s.set_defaults(func=cmd_init)

    s = sub.add_parser("migrate", help="apply database migrations")
    s.set_defaults(func=cmd_migrate)

    s = sub.add_parser(
        "locations",
        help=(
            "list, import or export locations; `stations` fills in missing snow stations;"
            " `webcams` sets webcams from a file (default: config/webcams.yaml)"
        ),
    )
    s.add_argument("action", choices=["list", "import", "export", "stations", "webcams"])
    s.add_argument("path", nargs="?", help="YAML file for import/export/webcams")
    s.set_defaults(func=cmd_locations)

    s = sub.add_parser("budget", help="estimated daily Open-Meteo usage")
    s.set_defaults(func=cmd_budget)

    s = sub.add_parser("capture-fixtures", help="save real responses as test fixtures")
    s.add_argument("--seed", default=str(DEFAULT_SEED))
    s.add_argument("--out", help="output folder (default backend/tests/fixtures/live-DATE)")
    s.add_argument("--only", nargs="*", help="location ids")
    s.add_argument("--spacing", type=float, default=20.0, help="seconds between locations")
    s.set_defaults(func=cmd_capture)

    s = sub.add_parser(
        "calibrate",
        help="each model's past bias and skill at every location's snow station",
    )
    s.add_argument("--location", nargs="*", help="location ids (default: every active one)")
    s.add_argument(
        "--no-fetch", action="store_true", help="work out skill from the stored history only"
    )
    s.add_argument("--no-runs", action="store_true", help="skip the day-ahead model runs")
    s.add_argument(
        "--report",
        action="store_true",
        help="from the stored history: train on earlier seasons, test on the last one",
    )
    s.set_defaults(func=cmd_calibrate)

    s = sub.add_parser("check-sources", help="probe every upstream source and report")
    s.add_argument("--seed", default=str(DEFAULT_SEED))
    s.add_argument("--write", help="write the report here (e.g. docs/SOURCES.md)")
    s.add_argument(
        "--local",
        action="store_true",
        help="check the self-hosted Open-Meteo server (OPEN_METEO_URL) against the public API",
    )
    s.set_defaults(func=cmd_check_sources)

    s = sub.add_parser(
        "check-ensembles",
        help="build each location's snapshot with the server's ensembles and the public "
        "API's, and list every field that differs",
    )
    s.add_argument("--only", nargs="*", help="location ids (default: every active one)")
    s.add_argument("--write", help="also write the report to this file")
    s.set_defaults(func=cmd_check_ensembles)

    s = sub.add_parser("openmeteo", help="the self-hosted Open-Meteo server: `openmeteo status`")
    s.add_argument("action", choices=["status"])
    s.set_defaults(func=cmd_openmeteo)

    s = sub.add_parser("pull", help="fetch, analyse and store forecasts now")
    s.add_argument("--only", nargs="*", help="location ids")
    ens = s.add_mutually_exclusive_group()
    ens.add_argument("--ensembles", dest="ensembles", action="store_const", const=True)
    ens.add_argument("--no-ensembles", dest="ensembles", action="store_const", const=False)
    s.add_argument("--spacing", type=float, help="seconds between locations")
    s.set_defaults(func=cmd_pull, ensembles=None)

    s = sub.add_parser("worker", help="run the scheduler (runs, job queue, backups)")
    s.add_argument("--run-now", action="store_true", help="do a full run before waiting")
    s.set_defaults(func=cmd_worker)

    s = sub.add_parser("rebuild", help="rebuild snapshots from cached or saved responses")
    s.add_argument("--from", dest="source", help="a fixture folder instead of the raw cache")
    s.set_defaults(func=cmd_rebuild)

    s = sub.add_parser("backup", help="write a database backup now")
    s.set_defaults(func=cmd_backup)

    s = sub.add_parser("show", help="print a location's latest forecast as a table")
    s.add_argument("id")
    s.add_argument("--band", choices=["base", "mid", "summit"], default="mid")
    s.set_defaults(func=cmd_show)

    s = sub.add_parser("lookups", help="refresh the ski-area catalog, SNOTEL stations and zones")
    s.add_argument("action", choices=["refresh"])
    s.set_defaults(func=cmd_lookups)

    s = sub.add_parser("precip", help="draw the map's precipitation frames now")
    s.set_defaults(func=cmd_precip)

    s = sub.add_parser("map", help="redraw one part of the map's pictures now")
    s.add_argument(
        "part",
        choices=[
            "radar",
            "wide",
            "world",
            "forecast",
            "totals",
            "layers",
            "sat",
            "noaa-stations",
            "canada-stations",
            "snow-weather",
            "obs",
            "nwac",
            "outlook",
            "noaa",
            "all",
        ],
    )
    s.set_defaults(func=cmd_map)

    s = sub.add_parser("ski-map", help="fetch the map's ski runs, lifts and peaks now")
    s.set_defaults(func=cmd_ski_map)

    s = sub.add_parser(
        "avalanche", help="fetch the avalanche forecasts for every location and the map's zones"
    )
    s.add_argument("action", choices=["refresh"])
    s.set_defaults(func=cmd_avalanche)

    s = sub.add_parser("push", help="push alerts: `push keys` prints a new VAPID key pair")
    s.add_argument("action", choices=["keys"])
    s.set_defaults(func=cmd_push)

    s = sub.add_parser("healthcheck", help="exit 0 if the worker is alive (Docker health check)")
    s.add_argument("what", choices=["worker"])
    s.set_defaults(func=cmd_healthcheck)

    s = sub.add_parser("owner", help="owner sign-in: `owner logout-all` ends every session")
    s.add_argument("action", choices=["logout-all"])
    s.set_defaults(func=cmd_owner)

    s = sub.add_parser("schema", help="write the API's JSON Schema (for frontend types)")
    s.add_argument("--out", help="file to write (default stdout)")
    s.set_defaults(func=cmd_schema)

    return p


def main(argv: list[str] | None = None) -> int:
    from snowwatch.logs import setup_logging

    args = build_parser().parse_args(argv)
    # The worker's logs go to `docker compose logs` as JSON lines; commands typed in a
    # terminal get plain lines.
    setup_logging(json_lines=args.command == "worker")
    if args.command == "locations" and args.action == "import" and not args.path:
        print("locations import needs a YAML path", file=sys.stderr)
        return 2
    return int(args.func(args, get_settings()))


if __name__ == "__main__":
    raise SystemExit(main())
