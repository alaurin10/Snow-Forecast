# Architecture

How Snow Watch is put together: the moving parts, where data comes from, how the
forecast is computed, and the rules the code keeps. For running it, see
[`DEPLOYMENT.md`](DEPLOYMENT.md). The original design documents are in
[`history/`](history/).

## Moving parts

```
browser ─► reverse proxy or tunnel (HTTPS) ─► api :8000 (FastAPI: the app + /api)
                                               │ reads; writes only locations, jobs, owner
                                               │ sessions, push subscriptions, spot ensembles
                                             SQLite (WAL) in ./data
                                               ▲ writes
   Open-Meteo, NWS, SNOTEL, BC RFC,  ◄───────── worker (APScheduler: runs, job queue,
   avalanche centers, map sources                avalanche, map frames, backups, cleanup)
                                                 │ forecasts and elevation, when OPEN_METEO_URL is set
   public Open-Meteo data on AWS ◄── openmeteo :8080 (optional, compose profile `openmeteo`)
                                         ▲ serves what lands in its volume
   NOAA (AWS), ECMWF, Environment  ◄── openmeteo-ensembles (optional, profile `ensembles`)
   Canada: ensemble runs
```

| Piece | What it does |
|---|---|
| `api` | `uvicorn --factory snowwatch.api.app:production_app`. Serves the built SvelteKit app and `/api`. Never calls weather services itself, except the Manage page's auto-detect, the map tile cache (which also fetches the Mapterhorn elevation tiles it paints terrain-adjusted snow totals on) and, with a self-hosted Open-Meteo server, forecasts for a tapped point (spots, below) |
| `worker` | `snowwatch worker`. Forecast runs: with a self-hosted Open-Meteo server, each location a few minutes after a model it uses has a new run (at most every 40 min, at least every 3 h; `modelwatch.py` reads each model's `meta.json` every 5 min), otherwise eight a day (every 3 hours). Avalanche checks, the job queue (every 15 s), the map's pictures (radar and nowcast every 6 min, forecast frames to 10 days every 30 min, snow totals to 10 days hourly, with the same by elevation for the terrain-adjusted map), `config/webcams.yaml` where it changed (at start and every 5 min), ski runs from OpenStreetMap (weekly), lookups (weekly), a nightly backup and retention, a weekly VACUUM, and with a self-hosted Open-Meteo server weekly calibration (each model's past bias and skill at every location's snow station, `calibrate.py`; a new location within the hour). Touches a heartbeat file every 30 s |
| `openmeteo` | Optional (compose profile `openmeteo`, used when `OPEN_METEO_URL` is set): Open-Meteo's own server, image pinned by digest and run unmodified. It reads the public Open-Meteo data on AWS as asked and caches it in the `openmeteo-data` volume. It answers every forecast and elevation request from `worker` and `api` (Manage's auto-detect, spots); ensembles stay on the public API unless the downloader below fills its volume. No published port |
| `openmeteo-ensembles` | Optional (compose profile `ensembles`): the same image running `docker/ensembles.sh`, which every 10 minutes downloads each new GEFS, ECMWF ENS and GEPS run (snowfall only, 16 days) from NOAA on AWS, ECMWF and Environment Canada into the `openmeteo-data` volume, where the server serves it at `/v1/ensemble` with no restart. One system at a time, 2 CPUs, a 2 h limit per download; it deletes what the server doesn't need after each run and skips runs below 5 GB free. It writes `ensembles/status.json` (each system's last run, time, size, last error) and `ensembles/disk.log` (a line a day). `worker` and `api` mount the volume read-only at `/openmeteo`; `snowwatch openmeteo status` reads it. The app uses what it downloads only with `OPEN_METEO_ENSEMBLES` (below) |
| `./data` | `snowwatch.db`, `raw/` (6 h of upstream responses, for `snowwatch rebuild`), `backups/`, `precip/`, `maps/` (model grid maps, cached NOAA GRIB messages and GeoMet grids, snow totals as numbers and by elevation, the terrain-adjusted snow tiles drawn so far), `tiles/`, `osm/`, `outlook/` (the sea-level pressure past the forecast: GEFS's ensemble average to 35 days, then CFS's four newest runs averaged to 60, the whole world at 1°, the newest two 00z GEFS runs), `longrange/` (EC46's six weeks and SEAS5's months over the map's box, or the wider `map.long_range_local_region` from a self-hosted server, as tenths, the newest two runs of each kept (`ec46-<YYYYMMDD>.npz`, `seas5-<YYYYMMDD>.npz`); on the public API a SEAS5 run fills a month a day in `seas5-<YYYYMMDD>.part.npz`; `failed-<system>.json` holds a failed run back from a retry for an hour, or six on the public API; `public-day.json` the last day the layer asked the public API; NOAA's NMME, the newest two runs, over that box and `map.long_range_ocean_region` at 1° (`nmme-<YYYYMM>.npz`), CPC's outlooks and heavy-snow risk as 0.1° grids (`cpc-<814|wk34|snow>.npz`) and the ENSO status (`enso.json`)), `avalanche/zones.geojson` (every forecast zone in the map's box, rewritten with each avalanche check), `sat/` (the satellite index, the passes already judged and their grids, cached pass pictures, and each drawn view's tiles) |

Both run from one image (`docker/Dockerfile`: a Node stage builds the app, a
Python 3.13 slim stage runs it, as uid 1000, read-only, with no capabilities).

## Code map

```
backend/snowwatch/
  api/        app.py (routes, headers, static files) auth.py (owner sign-in)
              public.py admin.py push_api.py models.py ratelimit.py
              respcache.py (finished answers, kept until what they're made from changes;
              the ETag of each answer browsers keep, and the 304 when it hasn't changed)
  sources/    one module per upstream: requests and parsing
  analysis/   periods, consensus, hourly, ensemble, slr, ridge, freezing,
              backcountry, clouds (cloud layers), visibility (each band in, below or
              above the cloud, and its word), skiday, flags, build (assembles the
              snapshot)
  locations/  resolve.py (auto-detect for Manage) service.py (the list)
  store/      db.py migrations/*.sql repo.py backup.py retention.py
  maps/       the map's weather pictures: region.py (the box) geomet.py (Environment
              Canada's WMS/WCS) grib.py (NOAA GRIB2 by byte range) palette.py
              blend.py (joins sources as numbers, with no visible seams)
              render.py (frames, index, pruning) totals.py (snow totals to 16 days)
              bins.py terrain_totals.py (snow totals every 250 m of elevation)
              tiles_render.py (those painted on the terrain as tiles, by the api)
              layers.py (snow level, temperature (the region's, and GFS's round the
              world), wind gusts and the wind low, mid and
              high aloft over the region and round the world, snow on the ground,
              observed snowfall, clouds, sea-level pressure, and the long range's
              weeks) seatemp.py (the ocean's temperature, and against the usual, over
              the region and round the world) isobars.py (the pressure's isobars and highs
              and lows, for the map to draw) point.py (tap-for-numbers from the
              pictures' probes)
              sat.py (choosing recent Sentinel-2 views per location, daily VIIRS)
              satrender.py (drawing those views and cutting them into tiles)
              world.py (the radar round the world, and GFS's rain where there is none and
              as its forecast: gfsrain.py)
              sources/ (radar_eccc, rainviewer, hrrr, nbm, rdps_gdps, gfs (days
              11–16), snodas, nohrsc, gibs, geopolar (NOAA's sea temperature and its anomaly))
  outlook.py (the pressure past the forecast: GEFS's ensemble average from 15 to 35
  days, then CFS's four newest runs averaged to 60, kept hourly by the worker;
  analysis/pressure.py makes each band's day by day from it and the forecast)
  longrange.py (ECMWF's 46-day ensemble and seasonal forecast for the map's Long range
  layer: each EC46 run's six weeks, and each SEAS5 run's months past them, from
  Open-Meteo's seasonal API, many points a request: 0.5° over map.long_range_local_region
  (most of North America, taking in the map's box) from a self-hosted server, or 2° over
  the map's box from the public API (EC46 every other run, SEAS5 a month a day), kept as
  an .npz per run by the worker; read for the pictures and for a tap's weeks and months)
  pipeline.py scheduler.py jobs.py http.py (retries, budgets, routing to a
  self-hosted Open-Meteo with the public fallback) cli.py checks.py (check-sources,
  openmeteo status) spots.py (a forecast for any point, built on request)
  fieldreports.py (the field reports and avalanche zones round a location)
  avalanche.py avalanche_zones.py (every zone for the map, treeline bands)
  wx/ (every weather station:
  noaa.py, canada.py, snow.py, madis.py for the snow depth NOAA's API leaves out;
  store.py reads their files for the API; newsnow.py and board.py make the Observed tab's
  board of them) observations.py (Avalanche
  Canada's field reports) nwac_obs.py (NWAC's observations page, read in headless
  Chromium) overlays.py (the owner's ATES files)
  precip.py (re-exports maps/) tiles.py osm.py (runs, huts, glaciers, routes …)
  unofficial.py (the unofficial runs, where their names go, and those OpenStreetMap has too)
  lookups.py push.py verify.py calibrate.py (each model's history and skill at a
  location's snow station)
frontend/src/
  routes/     overview, location/[id], spot (a point's forecast), map, compare, calendar,
              more, status, about, admin
  lib/        api.ts (the client) types.gen.ts (generated) charts/ components/
              (LocationView: the forecast page a location and a spot share)
              recentSpots.ts (the last 10 spots, in the browser)
              backcountry/ confidence/ observed/ manage/ share/ + small helpers
              railui.svelte.ts (the desktop rail folded or open over the full-window map)
              compare.ts (Compare: lining up several locations' steps on one timeline, the
              board's rows, the scales, the comparison's edits, its URL and the groups kept
              in the browser); charts/CompareChart (Together or Stacked),
              components/CompareBoard, CompareAdd, CompareGroups
              charts/marks.ts (bars, lines, ranges and shading), frame.ts (days, their names
              and the window), chart.css, DayRow, ChartControls and FullChart: a chart's
              look and parts, for every .fchart
              charts/ChartKey (the legend over a .fchart's plot: a name per scale, then a
              line of marks), MarkRow (that line, for the smaller charts too), Swatch (the
              marks) and key.ts (their types); share/canvas.ts draws the same legend on
              the share images (chartLegend)
              map/ (the Map page's pieces: style.ts, layers/, Timeline, LayersSheet,
              TerrainControls, AvalancheControls, SatControls, sat.ts, Legend,
              Measure and Profile (measure.ts: lines, GPX, stats); DockItem and DockTabs (the
              controls at the map's foot: one open over a row of tabs); MapPanel, the one
              panel a tap opens, showing Inspector (the spot), StationCard, ReportCard,
              ZoneCard or FeatureCard; features.ts (stations, reports, ATES) and here.ts
              (what a tap landed on, ranked, as the panel's targets);
              avalanche.ts (zones, treeline, problems); terrain/ decodes elevation
              and works out slope, aspect, sun and shade, the wind effect and
              avalanche start zones and runouts in a Web Worker, served to MapLibre as dem:// and
              terrain:// and as one picture for the view)
  service-worker.ts
```

The API's response models (`api/models.py`, `doc.py`) are exported as JSON Schema
(`snowwatch schema`) and turned into TypeScript (`npm run types`); CI fails if
either is out of date, so the two sides can't drift.

## A forecast run

For each active location (`pipeline.run_all`), 20 s apart to stay polite. With a
self-hosted Open-Meteo server there's no pause: four threads fetch locations at once,
and each is built and stored on the run's own thread as its fetch finishes (the
database stays on one thread); queued Manage jobs are served between locations, so
adding a location doesn't wait for the whole run. Manage's "Add from catalog" queues a
`catalog` job per ski area (`jobs.arg` holds its catalog id): the worker resolves it as
auto-detect does, saves it with every suggestion (`locations/from_catalog.py`) and fetches
its first forecast; its first satellite pass follows within 30 minutes
(`Worker.satellite_new`, one location at a time, `sat.refresh(only=…)`).

**When runs happen.** Without a server, or with `schedule.refresh: fixed`, at
`schedule.runs_utc`. With a server (`refresh: data`), `modelwatch.py` reads each model
folder's `static/meta.json` in the public data every 5 minutes into `model_runs`; when a
model's `last_run_availability_time` moves on, the locations using it (the US or Canada
set) run 5 minutes later, so the server has the new data at hand, at most once every
40 minutes per location and at least every 3 hours. Each snapshot records the model
runs it was made from (`model_runs`, "GFS 18z · ECMWF 12z" on the Confidence tab), and
the Status page lists them. SNOTEL's daily values are fetched every 6 h (`RunMemo`);
its hourly values, NWS alerts and the BC CSV every run.

**Ensembles and the budget planner** (milestone 4). Each system is asked at all three
bands in one request (three points, weight × 3), so each band's ensemble range,
exceedance and consensus after 48 h come from its own members; a band without every
system's answer (an old cached mid-only answer, or a lower tier) scales mid's as before
(`_scaled_ens_mean`). A system on the public API is asked again once one of its times in
`schedule.ensemble_runs` has passed (GEFS and ECMWF ENS 4 a day, GEPS 2); systems the
self-hosted server answers are read every run at three bands, free. `budget.py` picks the
richest tier that fits 90 % of the public daily limit less the spots' allowance (or less
the forecasts, without a server): 1. three bands, every run; 2. three bands, 2 runs a day;
3. mid only, every run; 4. mid only, 2 runs a day. It's worked out from the active
locations each run, so adding locations drops a tier; `snowwatch budget` and Manage show
it.

1. **Fetch** (`pipeline.fetch_responses`): Open-Meteo's high-resolution blend and
   multi-model forecasts at base, mid and summit (16 days: today and the next 15), upper-air levels, ensembles at
   base, mid and summit in one request per system (each band its own members; on its
   own schedule per system, cached between, at the budget planner's tier), NWS alerts
   (US), and the snow station.
   Each source fails on its own; only the two Open-Meteo forecasts are required.
2. **Build** (`analysis/build.py`) one snapshot document, described below: 32 day and
   night periods and 16 days of hours, as far as the blend or any global model reaches.
   Past about day 10 (GEM's end) fewer than three models cover a period, so it rests on
   the ensemble mean; days 11–16 get no ski-day rating, and `less_certain_from` marks
   5 and 10 days out for the chart. The air pressure (`analysis/pressure.py`): the
   blend's at each band's own elevation and at sea level, hour by hour
   (`pressure_hpa`, `msl_hpa`) and as each day's mean (`Snapshot.pressure`), then
   GEFS's ensemble average and then CFS's long range from the worker's `outlook/` file
   for the days after, each band at its ratio to sea level over the forecast's last
   three days.
3. **Store**: the gzipped snapshot (newest 24 kept), per-day totals for the trend
   and scorecard (after 48 h thinned to runs 6 h apart plus each local day's last,
   `store/retention.py`), observations, and when each flag was first raised.
4. **After the run**: avalanche forecasts. Push alerts don't follow runs: each
   device gets at most one briefing a day, at the time it picked in its own time
   zone, built then from the latest forecasts of the locations it follows
   (`briefing.py`, a worker job every 5 minutes). `push_told` keeps what each device
   was told as events spanning days, so a storm gets a heads-up when it first shows
   within 5 days, "powder tomorrow" the evening before its first big day, and one
   more message only if it grows a lot; lift holds, freezing rain and avalanche
   danger High or Extreme are told once per spell.

**Self-hosted Open-Meteo** (`OPEN_METEO_URL`; docs/OPEN-METEO-PLAN.md): the request
builders don't change. `http.Fetcher` rewrites `https://api.open-meteo.com/v1/`
(forecasts, elevation) to the server in one place and gives it one try with a 120 s
timeout; `ensemble-api.open-meteo.com` is never rewritten. On a connection error,
timeout or 5xx it retries once on the public URL when `OPEN_METEO_FALLBACK` is on, the
caller allows it, and today's public budget has room; after a connection failure it
skips the server for 5 minutes, so a stopped container costs one failed connection.
`total_weight` counts only requests that reached a public Open-Meteo host. When a run
finishes, its requests go into the usage ledger (`api_usage`: per UTC day and host,
public weight, requests, fallbacks, and the server's requests and seconds), which the
Status page, `snowwatch budget` and the budget check read; with a server configured,
every public Open-Meteo request checks the ledger first. NWS, NRCS AWDB and the BC RFC
get at least 0.5 s between requests now that the pause between locations is gone;
while a run is falling back, locations are 20 s apart again for the public API's
per-minute limit.
With a server, `MAX_LOCATIONS` defaults to 50 and `SITE_SPACING_S` to 0.

**Self-hosted ensembles** (`OPEN_METEO_ENSEMBLES`, milestone 1b): `public` leaves
everything above as it is. With `local`, `Fetcher._route` also rewrites
`ensemble-api.open-meteo.com/v1/ensemble` to the server for a system (the request's
`models`) whose downloaded run is fresh, read from `<folder>/static/meta.json` in the
read-only volume (`snowwatch/ensembles.py`: GEFS and ECMWF ENS 14 h, GEPS 26 h). An
answer missing members or not reaching far enough ahead (GEFS and GEPS 360 h, ECMWF
336 h) counts as a failure. `pipeline.fetch_responses` reads fresh systems every run;
when one fails it takes the cached ensembles (`ensemble_cache`, 13 h) first and the
public API only when the public schedule would have asked anyway (`ensemble_runs`),
each system on its own. While forecasts are falling back too, optional requests
(ensembles, upper air, clouds, station) leave `pipeline.forecast_reserve` (the rest of
today's runs' blend and multi-model requests) in the public budget. Each run records
each system's source in `ensemble_state`, shown on the Status page. With `shadow`, each
public ensemble a run fetches is also asked of the server (`Fetcher.shadow_ensemble`),
and the comparison goes into `ensemble_shadow` (members, reach, member totals' mean and
largest difference, and both runs: the server's from its meta.json, the public data's
from the public bucket's), summarised on the Status page over 7 days, same runs only.
`snowwatch check-ensembles` builds each snapshot with both and lists every field that
differs. Systems served locally cost nothing in the budget (`public_daily_weight`).

## Forecasts anywhere (spots)

With a self-hosted Open-Meteo server, anyone can tap a point in the US or Canada on the
map for the same forecast a saved location has (`GET /api/spot?lat=&lon=`,
`snowwatch/spots.py`, docs/OPEN-METEO-PLAN.md milestone 2). Nothing about it is stored
but its ensembles:

1. **Where**: the point, rounded to ~100 m, must be inside `config/borders.geojson`
   (Natural Earth's US and Canada outlines, simplified; within 3 km counts), which also
   picks the country's short-range models. Outside: 422.
2. **Bands from the terrain**: one `/v1/elevation` request for the point and 24 samples
   on rings 1 and 2.5 km out. Near the highest ground the point is the summit (base the
   lowest, mid 60 % up); near the lowest it's the base; otherwise it's mid. Bands stay
   150 m apart; flat ground gets 300 m below and above. All three share the point.
3. **A transient `Location`** (`spot-<geohash>`, backcountry, time zone from the
   forecast) named after the terrain: the nearest named peak within 0.5 km ("Mount
   Stuart"), else where it is from one within 6 km ("1.2 km NE of Mount Stuart"; the app
   words the distance in the viewer's units from `Snapshot.spot.peak`), else "6 km NE
   of" a saved location within 40 km, else its coordinates. Peaks come from the map's
   OpenStreetMap file and from the label tiles the map draws peak names from
   (`snowwatch/peaks.py` reads their `mountain_peak` layer, zoom 12, the point's tile
   and the eight round it, through the server's tile cache), waited for 3 s at most.
4. **Fetch** with the saved locations' request builders, from the server only: no
   public fallback, so a stopped server means 503. No snow station, SNOTEL or BC data.
   US spots get NWS alerts, kept 10 minutes per 0.1° cell. Every request runs at once
   (a thread pool): the terrain, upper air, clouds and alerts first, then the blend,
   multi-model forecast and ensembles once the bands are known. The multi-model forecast
   and upper air are asked for one model per request and joined (`merge_models`), since
   the server reads one request's models in turn. The API logs each request's time.
5. **Ensembles** (mid band), per system: a nearby spot's from `spot_ensembles` (per
   0.25° cell and 100 m of elevation, 6 h); else the server's while its run is fresh
   (`OPEN_METEO_ENSEMBLES=local`, free); else the public API within the spots' daily
   allowance (`spots.ensemble_allowance`, 2,000 weighted calls, recorded in `api_usage`
   as host `spots`, which counts in the public total). Past it the spot builds without
   them and says so (`Snapshot.spot.ensembles`).
6. **Build** with `inputs_from_responses` and `build_snapshot`, unchanged, plus
   `Snapshot.spot` (the point, which band holds it, how the bands were chosen, the
   ensembles' source, the nearest saved location).

`/api/spot/nearby` gives a spot's Observed and Backcountry extras from local files: the
nearby stations' last five days and field reports (shared with `/locations/{id}/nearby` as
`nearby_at`) and the avalanche zone it's in, with that zone's forecast from the map's
zones file.

A location that fails keeps its last good snapshot. A run always ends `ok`,
`partial` or `failed`; runs and jobs interrupted by a restart are marked failed
when the worker starts. `/api/health` answers 503 when the last good run is
older than `STALE_AFTER_H` (12 h).

## The analysis

- **Periods**: day 06–18 and night 18–06 in the location's time (a night belongs
  to its evening's date); 32 periods, the first may be partial.
- **Consensus** per period: the median of the deterministic models while at least
  three cover it; the short-range models (HRRR, NBM, HRDPS) and the blend join in
  the first 48 h; after that, the ensemble mean. The basis is shown in the app.
- **Hourly series add up to the bars**: the hourly shape comes from the model
  median and is scaled so each period sums to its consensus.
- **Ensembles**: running totals per system (GEFS, ECMWF ENS, GEPS); the pooled
  10–90% band stops where the shortest system ends, so no percentile line dips. The
  likely range is fitted to the forecast it is shown with (`analysis/ensemble.py`): a
  system whose grid misses the mountain (nearly every member under half of every model's
  5-day snow) is left out, the rest are scaled to average the consensus of the periods
  around, and the range always takes in the forecast. The consensus past the models and
  the scorecard's ensemble rows keep every member as it came.
- **Snow depth**: the pipeline works in snow water and turns it into depth once,
  with the headline method (`depth_method` in `config/forecast.yaml`, `slr` since
  Nov 2026): each period's snow water × a ratio from the median temperature of its
  snowing hours (8:1 heavy and wet to 17:1 dry); hours outside the periods (the past
  24–72 h, days past the 20th period) use their own temperature's ratio. With nothing
  snowing, and under `raw`, it is Open-Meteo's fixed 7:1. Every surfaced depth follows
  it: the bars, hourly series and window totals (a window is the sum of its bars), the
  ensemble ranges and member totals, each model's bar, Model agreement's daily rows, the
  past 24 h, the Backcountry storm and loading rose, Plan-a-day, the ski-day rating,
  flags and so push alerts, the overview and Calendar. The snapshot keeps the 7:1
  figures as `*_raw` (and the ratio ones as `*_slr`). The map's snow totals use the same
  ratio bands where the model has no ratio of its own (NBM's `SNOWLR` leads in the US).
- **Trend and scorecard**: every run stores the consensus both ways in
  `forecast_daily` (`cons` at 7:1, `cons_slr` temperature-based); the trend reads the
  headline one, so changing `depth_method` shows no step, and the scorecard scores
  both, marks the headline (`headline` in the response) and says which has been closer.
  Each model's and the ensemble's records stay at their own 7:1.
  The scorecard has two checks. Snow depth: the station's depth gain against each
  source, plus the consensus as settled snow (`cons_settled`, its snow water at
  `verify_settled_ratio`, 8:1), leaving out days the depth can't measure (no snowpack,
  or above freezing all day). Precipitation: the gauge's catch against each source's
  total water (`water_mm`), on every day, bare ground and rain included. Both checks
  also score a forecast for the station's own spot and elevation (`stn_cons`, and
  settled `stn_settled`): each run asks Open-Meteo for every model's snowfall and
  precipitation there, 3 days ahead (`station_request`, about 1.2 calls), and stores
  the models' daily median. The bands don't move; the charts lead with this forecast
  once it has a week of days. SNOTEL dates
  its daily depth, snow water and gauge total by the day they close; the parser moves
  them to the day they open (`snotel.start_of_day`), as the BC stations are read.
- **Bands**: everything is computed at base, mid and summit at each band's own
  coordinates, except the freezing level: one height for the location, found at the
  lowest band (from the model, or from its upper-air levels with the lowest band's
  temperature as the bottom of the column) and shared by every band. The snow level is
  305 m below it, unless a self-hosted Open-Meteo server supplies humidity aloft
  (docs/OPEN-METEO-PLAN.md milestone 3): then it is each model's wet-bulb 0 °C height
  less 150 m (and NBM's own snow level), the median of those (`analysis/snowlevel.py`;
  `snow_level_how` says which per hour). The map's snow level is a different product
  (NBM's in the US, Canada's models' WEonG), so the two can differ.
- **Richer variables** (milestone 3, only from a self-hosted server: the public API
  keeps the lean lists, and a fallback asks it for the lean request): humidity, dew
  point, wet-bulb, radiation, model snow depth and CAPE per model, NBM's snow level and
  chances, GFS/HRRR's freezing-rain flag, ECMWF's precipitation type, and seven pressure
  levels (850–500 hPa) with humidity. From them: precipitation type by surface wet-bulb,
  freezing rain and sleet per hour (a warm layer aloft over sub-freezing air, plus the
  models' flags; the `freezing_rain` flag and push alert), the column snow ratio
  (`depth_method: column`, scored as `cons_col`), ridge wind between the two levels that
  bracket the summit, sun on 35° slopes (`analysis/solar.py`) for the outlook's sun
  factor and the corn window, rime and fog hours, and the models' snowpack. Every field
  is optional: without the data the snapshot is as before. Milestone 3b adds a rain/snow
  split by each band's wet-bulb (the headline since milestone 3c, `physics.snow_split`,
  backtested against SNOTEL by `backend/scripts/backtest_split.py`; the models' own split
  is still scored as `cons_model`), model snow cover for rain on snow, wet snow, fog in the ski-day rating,
  humid refreezes and showery periods.
- **Calibration** (milestone 5, `calibration` in `config/forecast.yaml`): from each
  location's model skill (below), each model's amounts in a period are scaled by its bias
  factor at the station (its own record for the first 48 h, its global model's after:
  `consensus.history_key`; the part of the winter's when it has one) and the median is
  weighted by its weight (`consensus.weighted_median`; the blend weighs 1). Each model's
  own totals (the model bars) are untouched, and the ensemble mean, which takes over past
  ~day 9, isn't calibrated. `score` (the default) stores this as `cons_cal` in
  `forecast_daily`, in the headline's depth with its own water, for the scorecard;
  `apply` makes it the headline at every band (`Snapshot.calibration` says so) while
  `cons`, `cons_slr` and the others keep scoring the uncalibrated consensus. Spots use
  the nearest calibrated location's factors only with `spots.calibration`, within 15 km
  and 300 m of its station. `snowwatch calibrate --report` trains on the earlier seasons
  and tests on the last.
- **Backcountry** (no safety judgement, with two bounded exceptions below): avalanche
  danger exactly as published and hidden once expired (each listed problem's aspects
  and elevations redrawn as a small rose), ridge-height wind, a snow-loading rose,
  warming, rain on snow, refreeze, cloud above treeline, daylight, and a day-by-day
  outlook (`backcountry.outlook`, today and six days on, whole calendar days with the
  high-res model's past days behind them): each day's summit new snow and 72 h total,
  sustained ridge wind and the slopes it loads, rain onto snow and how high it reaches,
  the freezing level, hours of thaw at the summit, warming in 24 h, and the refreeze the
  night before at each band.
  The map's Sun & shade and Wind effect layers are estimates from the shape of the
  terrain (and, for wind, the nearest location's loading rose), labelled as such; they
  describe sun and likely drifting, not stability. Its danger zones are the centers'
  ratings as published, in their colours.
- **Exception one: the map's Avalanche layer.** Experimental, app-computed estimates,
  worked out in the browser for every rated zone in view (four at most), each from its own
  bulletin, today's or tomorrow's:
  - **Start zones**, a score per slope: `(published danger for the band + wind + sun) ×
    slope × match` (`frontend/src/lib/map/terrain/concern.ts`). The match is the listed
    problem that scores highest there, by its published likelihood and largest size;
    wind counts for wind and storm slabs, sun for wet snow. The ground is
    smoothed over 25 m first and the scores over 38 m, so a slope is judged whole; drawn
    in three steps, pale pink to dark crimson, unlike the danger scale's colours. The
    lowest scores aren't drawn.
  - **Runouts** below them (`terrain/runout.ts`), after Flow-Py (D'Amboise and others,
    2022): from start zones of 30–55° that are elevated or more and in a listed problem,
    snow flows down the terrain, losing height at an angle set by the avalanche's size,
    until it has none left. Drawn at two strengths, for the smallest and the largest
    listed size. Worked on a ~25 m grid, whatever the zoom.
  - **What's above** a tapped spot: the start zones whose slides could reach it, found by
    walking the same flow back uphill, and outlined on the map.
  - **A measured line or GPX track**: how much of it is in start zones and in runouts.

  A tap is answered from the picture on screen (`terrain/avygrid.ts`), so the panel and
  the map agree. The numbers are in `config/forecast.yaml` → `terrain:`. The angles by size
  are the app's own estimates, set so sizes 3 to 5 span the longest runouts measured on
  158 Canadian paths (Nixon and McClung, 1993: 27–28° on average, 20° at the least). Trees,
  cornices and features smaller than the grid don't show, and slides can run further.
  The layer is open to every visitor (there are no visitor accounts). Each browser accepts
  a warning before it is first drawn, remembered in that browser; after that the controls
  carry a "beta" tag, and the Inspector shows a spot's every factor. With
  `HAZARD_INDEX=off` the layer only redraws what a bulletin lists (aspects and elevation
  bands, on slopes over 30°), in one colour, with no warning to accept.
- **Exception two: the outlook's weather loading** (`stress` in the code). Each outlook
  day grades four factors 0–3 (new snow, drifting, rain onto snow, warming) on
  rule-of-thumb thresholds
  (`config/forecast.yaml` → `backcountry: outlook_*`, `analysis/backcountry.py`): new
  snow on the day's or the 72 h total, drifting only with recent snow to move, warming
  from a sharp 24 h rise or a summit thaw (held at 1 after a good refreeze, one more
  after none). The day's stress is its strongest factor, one more when two are strong
  together, with a rising / steady / easing trend. It grades the weather, not the
  snowpack, and is never a danger rating: it uses its own words (Little, Some, Strong,
  Very strong) and the Avalanche layer's blue-to-magenta hues, never the danger scale's,
  shows the published danger beside it only for days the bulletin covers, and always
  carries a key under the days: "estimated from the forecast. It isn't a danger rating,
  and it can't see the snowpack itself: buried weak layers stay dangerous through quiet
  weather." The thresholds travel in the snapshot (`backcountry.outlook_steps`) so the key
  can show them in the viewer's units. `HAZARD_INDEX=off` (`hazard_index` in `/api/meta`)
  hides the grade and leaves the facts.
- **Ski-day rating** for resorts: Powder, Great, Good, Fair or Poor, with the
  reasons, from new snow, snow quality, rain, summit gusts, flat light (from the
  visibility below, when there is one) or the summit above the clouds, and temperature.
- **Flags**: powder day, storm incoming, model outlier, low confidence, rain on
  snow, snow-level crossing, wind hold, wind loading, rapid warming, refreeze,
  NWS alert, avalanche danger 4+. Thresholds live in `config/forecast.yaml`.
- **Confidence** (the browser, `frontend/src/lib/confidence.ts`): high, medium or low
  for each window from the ensembles' 10–90% range against the consensus (agreement
  within 5 cm is always high; small totals are judged against 10 cm), falling back to
  the models' lowest and highest when there is no ensemble; how the consensus moved
  between the newest run and the oldest of the last five (about a day, the trend
  taking one run per 6 hours), over the days both cover. With four or more models, one
  that stands far from the rest, while they agree, is named ("three of the four models
  agree; GEM has much less"). The tab rounds its answer to what a forecast can know:
  whole inches from 2 in, whole centimetres.
- **Trend and scorecard**: each run keeps per-day totals; the Confidence tab shows how
  the forecast moved over the last runs (one per 6 hours, so runs that repeat the same
  model data don't flatten it) and each source's track record. The Observed tab's
  Forecast row is what the last run before each day gave it (`verify.day_ahead`).
- **Nearby** (`/api/locations/{id}/nearby`): the field reports within 60 km
  from the last two weeks (Avalanche Canada's and NWAC's), read from the files
  the map's layers use (no upstream calls), for the Backcountry tab and the Webcams tab's
  photos. Its `board` is the Observed tab (`wx/board.py`, docs/OBSERVED-BOARD.md): five
  days, hour by hour on the location's clock, at the stations listed for it in
  `config/observed-stations.yaml`, or found by rule. The photos are grouped: *near* (within 20 km and closer to this location than
  to any other) and *zone* (farther, in the location's avalanche zone: NWAC's zone id, or
  the zone outline from `zones.geojson` that holds the report). Whether there are any, and
  the avalanche center, go in the forecast itself (`fieldreports.py`), so the page knows at
  once if it has a Webcams tab.

### Visibility (`analysis/visibility.py`)

Each hour, for each band, how well you'll see: clear, above the clouds, overcast, flat
light or whiteout. An estimate, labelled as one wherever it's shown.

1. **Where the cloud is.** Each source gives a chance of cloud at any height. A model's
   pressure-level cloud cover (the clouds request, 13 levels from 1000 to 300 hPa, 925
   included) is first corrected (`analysis/clouds.py`, `model_profiles`). Open-Meteo
   derives it from the humidity over liquid water, which misses cold cloud: below
   freezing air saturates over ice first. So on a self-hosted server, where the request
   also carries each level's humidity and temperature, the humidity is taken over ice
   below freezing and turned into a cover (none up to 80%, all at 100%); the larger of the
   two is kept. Then each of the model's own low, mid and high cloud (up to 3 km, 3 to 8
   km, above: from its cloud scheme, in the request too) scales its levels so the densest
   is that cover; cloud the levels don't show at all goes to the layer's most humid level.
   The map's 3D clouds use the same corrected levels. The cover is interpolated in height
   between levels, and turns into a chance
   with a soft step (30% cover counts as no cloud, 70% as sure). In the US, NBM's low
   cloud base and top, read at the mid point from the map's cloud-height frames
   (`maps/cloudpoint.py`), count for the hours within 90 minutes of a frame (to ~84 h;
   tops only to 36 h). The sources are weighted (`visibility.weights`: a global model 1,
   ECMWF 0.75, HRRR and HRDPS 1.5, NBM 2) and averaged: that average is the chance a band
   is in cloud, so the models' agreement is in it (two of three in cloud is ~67%).
   Without a self-hosted server the clouds request has one model, so the chance is that
   model's.
2. **The word.** Heavy snow (2+ cm/h) is a whiteout anywhere, and so is blowing snow
   (gusts of 50+ km/h on 10+ cm of new snow in 48 h, at −2 °C or colder) while it snows
   or in cloud. In cloud (a chance of 50% or more) it's a whiteout with snow falling
   (0.2+ cm/h) and flat light without. Out of the cloud: moderate snow (0.8+ cm/h) or
   blowing snow under a clear sky is flat light; cloud below the band with a clear sky
   above is above the clouds; an overcast above it (70%+), rain or snow is overcast; else
   clear. Thresholds are in `config/forecast.yaml` under `visibility`.
3. **Stored compactly** (`Snapshot.sky`): one letter per band per hour (`c`, `a`, `g`, `f`,
   `w`, `-` for none), the in-cloud chance as a tenths digit, and the cross-section for
   the chart, for the 10 days of the clouds request. The cross-section is the cloud cover
   itself (the sources' weighted mean, not the soft-stepped chance), so it reads as how
   thick the cloud is: at 22 heights from 300 m below the base to 1,200 m above the
   summit, then every 500 m up to 10 km. NBM speaks only for the low cloud there: clear
   below its base, its cover from base to top, nothing above. The chart's low, mid and
   high cloud (its Layers view) are the same models' own layers, weighted alike, for the
   hours the clouds request covers, so the two views show the same cloud; past them, the
   blend's.

The ski-day rating uses it when it's there: a clear day is clear or above the clouds at
mid for half the lift hours, flat light is 3+ lift hours of flat light or whiteout at mid
(`skiday.flat_light_h`), and a summit above the clouds for 3+ lift hours leads the reasons
(`above_clouds`).

## Storage and retention

SQLite in WAL mode; plain SQL migrations in `store/migrations/`, applied in order
and recorded by name. Nightly (`store/retention.py`):

| Data | Kept |
|---|---|
| Snapshots | newest 24 per location |
| `forecast_daily` | everything for 14 days, then the forecasts up to 2 days ahead (what the scorecard uses), for 400 days |
| `runs`, `jobs`, `flag_log` | 90 days (runs still referenced are kept) |
| `obs_daily` | 400 days |
| `map_jobs` (how long the map's heavy jobs waited and ran) | 7 days |
| `obs_history`, `model_history`, `model_skill` | for good (calibration's past winters, by station; rewritten as they're brought up to date) |
| Avalanche forecasts | 30 days |
| Raw responses | 6 h |
| `spot_ensembles` | 6 h (`spots.ensemble_cache_h`), dropped as new ones are written |
| Map tiles | 45 days unused, and at most `TILES_MAX_MB` |
| Backups | 14 nightly copies |

## Learning from history (calibration)

`snowwatch calibrate` and the worker's weekly job (`calibrate.py`, docs/OPEN-METEO-PLAN.md
milestone 5) need the self-hosted server, whose archive answers past seasons. For each
location with a snow station:

1. The station's daily readings since November 2021: SNOTEL's snow water, season
   precipitation and depth (one AWDB request), or BC's daily snow-pillow archive
   (`SW_DailyArchive.csv` and `SW.csv`, fetched once per pass) → `obs_history`.
2. Each model's precipitation and snow water over each of the station's days, at its
   own spot and elevation → `model_history`: a season per request from the server's
   history (the start of each run, stitched; a finished season once, the current one
   from its last days), and day-ahead forecasts from the runs the public data keeps for
   ~3 months (`run=`, lead 14–38 h; preferred where both exist). The seamless models
   are also asked as their global models (`gfs_global`, `gem_global`, `icon_global`),
   since their history is their short-range part.
3. Per model and part of the winter (all, Nov–Dec, Jan–Feb, Mar–Apr): wet-day bias,
   mean absolute error before and after the bias, hit rate on big days, the bias factor
   (pulled toward 1 while the sample is small, clamped 0.6–1.6) and a weight from the
   inverse error (pulled toward equal) → `model_skill`.

The observed water for a day is the larger of the gauge's catch and the pillow's gain;
BC stations have no gauge, so only days a model calls snow count there. Locations
without skill yet are calibrated one at a time every 30 minutes, so a new location
shows its record within the hour. The history is short range, so it shows consistent
bias in amounts, not day-5 skill; the live scorecard stays the judge.

## Security model

- **No accounts.** Forecasts are public and read-only. One owner password
  (`OWNER_PASSWORD`, 12+ characters) unlocks Manage. A sign-in stores a random
  token in an HttpOnly, SameSite=Strict cookie (Secure in production) and its
  SHA-256 in `owner_sessions`; sessions last 30 days and can all be ended with
  `snowwatch owner logout-all`. Wrong passwords lock a client out for longer
  each time, with a global cap. Owner writes must carry this site's `Origin`.
- **Public endpoints are bounded**: push subscriptions must point at a browser
  push service, are capped in size and number, and are rate limited; map tile
  cache misses are rate limited and the cache is capped on disk; the map's
  tap-for-numbers (`/api/map/point`) reads only local files and is rate limited;
  terrain-adjusted snow tiles (`/api/snowtiles/…`) are drawn only for grids the worker
  wrote (16-hex ids), zoom 5–11, from local files and cached Mapterhorn elevation tiles,
  and count against the tile cache's miss limit when not already drawn.
  Forecasts for a tapped point (`/api/spot`, only with a self-hosted Open-Meteo server)
  are the one place the API makes outbound requests for any visitor: to the `openmeteo`
  server, NWS alerts and the public ensemble API. Each built spot is kept for an hour
  (300 at most, per ~100 m); new ones are limited per visitor (8, then one every 15 s),
  to 2 at a time and to about 600 an hour for the whole site, and run in the thread
  pool; cached ones have a lighter limit. The map's early builds (`early=1`, when the
  spot panel opens) have their own small allowance per visitor (none for the signed-in
  owner), never wait for a build slot, and count against the site's hourly cap. Public ensembles for spots stay within a daily
  allowance, and the outline check rejects points outside the US and Canada before any
  request. `/api/spot/nearby` reads local files only.
- **Headers**: a strict Content-Security-Policy (only the hashed start-up script;
  third parties limited to Mapterhorn and AWS elevation tiles, and https images; satellite
  imagery comes through the server's tile cache, which fetches only Sentinel-2 items in its
  own index and a fixed list of GIBS layers), `nosniff`,
  frame denial, a referrer policy, a permissions policy, and HSTS in production.
- **Links** shown to visitors must be http(s); bad upstream links are dropped.
- **The app's estimates** (`HAZARD_INDEX`): when it is off, `GET /api/map/concern`
  answers 404, so the map's Avalanche layer only redraws what the bulletins list, with no
  scoring or runouts, and `/api/meta` says `hazard_index: false`, so the Backcountry tab shows the
  outlook's facts without the weather-loading grade.
- **Privacy**: no analytics; the owner's contact email goes only to NWS, which
  asks for it; viewers' settings and positions stay in their browsers.

See [`../SECURITY.md`](../SECURITY.md) for reporting a problem.

## The app

A SvelteKit single-page app (`adapter-static`), hand-built SVG charts on d3
scales, MapLibre for the map. A service worker caches the app and the last API
answers for offline use (only the last 10 spots), saves map areas on request, shows push
notifications, and waits for the page's "Reload" before switching to a new version. The
page itself has 3 seconds to come from the network, an answer 3.5, before the saved copy is
shown; an error page from a proxy or Cloudflare counts as no answer (`lib/swRace.ts`).

Every page's list of locations is one store, `lib/forecasts.svelte.ts`: `/api/overview` when
the app opens, every 5 minutes while it's in view, and on return. An open location's page
(and Compare) fetches its forecast again when that list has a newer `run_id` for it. The
names are kept in the browser, so on the next visit the pages hold their places while the
numbers load. A row is mid-mountain's and carries its base and summit too (`bands`); the
store hands every page its rows at the chosen elevation (`prefs.band`), so switching asks for
nothing and works offline. The first row also has the next 72 hours of what the sky behind
the pages is drawn from (`sky`).

A location's page and a spot's page are one component, `LocationView`: the route loads
the forecast and passes loaders for the rest (nearby, avalanche, and the trend and scorecard,
which wait until Confidence is opened or its tab pointed at), and a section with no loader
is left out, so a spot shows no trend, scorecard or webcams, and only its own elevation (its
other two bands still feed the Backcountry outlook).
With `/api/meta`'s `local_forecasts`, the map's spot panel offers "Full forecast here"
and a right-click or long press opens one (`/spot?lat=…&lon=…`); the owner can save a
spot as a location from its page (Manage's zone form, with the spot as the mid pin, to
place the low and high points).

The forecast chart's Cloud metric (with `Snapshot.sky`) has a detailed view: one
cross-section from below the base up to 10 km. Up to 800 m above the summit the scale is
close and takes 72% of the height; the sky above is compressed into the rest. The cloud
cover is drawn as smooth shapes (`d3-contour` at 10% steps, stacked faintly, so thicker
cloud is darker) from each hour's heights: a run of equal hours (3-hourly upper air)
counts as one reading at its middle, and a gentle smoothing over a few hours and heights
keeps it from flickering finer than the models can place it. Each band is a dotted line
at its elevation, drawn in pixels on a layer of their own so the dots stay round.
"Detailed" and "Layers" over the plot switch to the three lanes and back
(`prefs.cloudView`). The cloud keeps one shade across the days: the "less certain" veil
is left off this metric, only its tick shows.

Rules the charts keep: one y-axis per chart, marks never outside the plot (tested),
units converted in the browser (the API is metric only), and every chart works at
380 px with a thumb.
