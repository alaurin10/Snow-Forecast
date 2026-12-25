# Snow Watch

Self-hosted snow forecasts for ski resorts and backcountry zones. Snow Watch
compares several weather models side by side and shows a model consensus with
honest uncertainty: what the ensembles allow, where the models disagree, what the
snow stations measured, and the official avalanche rating.

<p>
  <img src="docs/images/overview-phone.png" alt="Overview on a phone: every location's next seven days of snow" width="260">
  <img src="docs/images/location-phone.png" alt="A location on a phone: forecast chart and day list" width="260">
</p>
<img src="docs/images/location-desktop.png" alt="A location on a desktop, dark theme" width="800">

## Features

- **Forecasts at base, mid and summit**: a consensus of GFS, ECMWF, GEM and ICON,
  plus HRRR, NBM and HRDPS for the first 48 h, updated every 3
  hours, or after each model's own update with an Open-Meteo server of your own.
- **Uncertainty you can see**: ensemble ranges, chance-of-snow curves, model
  agreement, outliers flagged, and how the forecast changed over the last runs.
- **Compare**: up to 4 locations on one chart at one band (base, mid or summit), drawn
  like the forecast chart: snow, temperature, wind gusts, cloud, snow level and snow
  ratio, on one plot or a plot each, with the forecast's timeline to pick any 1 to 15
  days, and a board of every metric for each location over those days. Save a set as a group (kept in your
  browser) to open it again later.
- **Overview, calendar and map**: where and when the snow is, storm cycles, a
  radar and forecast precipitation map with ski runs, 3D terrain and what some 2,500
  weather and snow stations read now (tap one for its last five days), and forecast
  snow level, wind, temperature (round the world, adjusted to the height of the terrain),
  ocean temperature (from satellites, as it is or against the average) and sea-level
  pressure (the whole world, with labelled isobars and highs and lows, to about 2
  months) layers. The wind shows gusts near the ground, or the wind low, mid and high
  aloft (about 1,500 m, 3,000 m and the jet stream) round the world to 16 days, with
  arrows and the isobars over it, to read the two together.
- **Air pressure at every elevation**: now at base, mid and summit, and each day's
  average to 16 days, then NOAA's ensemble average to about 5 weeks and its climate
  model to about 2 months.
- **Backcountry**: avalanche danger exactly as published (marked once expired, until the next bulletin), with
  each problem's aspects and elevations drawn; recent observations nearby (NWAC's: what
  people reported, signs of instability and photos); a week of "avalanche weather" day by day
  (new snow, drifting, rain, warming, and how hard the weather pushes on the snowpack,
  labelled as an estimate); where the wind is loading snow; and touring weather (sky,
  ridge wind, refreeze, daylight) in one table. Snow Watch never says whether terrain
  is safe.
- **Confidence**: the answer first. High, medium or low for the next 5 days and days
  6–10, in big bars and a word, with one plain sentence and the likely range; then how
  sure each of the next ten days is. For the curious, folded away and each saying what
  it found: where each model stands, the chance of each amount, how the forecast moved
  over the last runs, and how it has done here.
- **Where the cloud sits against the mountain**: the Cloud chart's detailed view draws
  the cloud from below the base up through the mid and high cloud, darker where it's
  thicker, with a dotted line at each band, so you can see whether the summit is in a
  whiteout, mid-mountain under an overcast or the top above the clouds. From several
  models' pressure-level cloud, and NBM's cloud base in the US. An estimate: a cloud base
  can be off by 1,000 ft (300 m) or more.
- **Resort days**: a Powder / Great / Good / Fair / Poor rating with its reasons.
- **Observed**: what the mountain measured over the last five days, to judge conditions
  now. A table of its own weather stations, the highest first, with their new snow, depth
  and temperature, and one large chart of them: new snow by day against what was forecast
  the evening before, or depth or temperature by the hour. Then the summit's wind and gusts,
  and the layers those days left at each station, with any crust. Nearby stations are
  apart, with their distance. Every number is a station's own reading at its own height;
  none is an estimate or adjusted. The snow station's snowpack this season is charted
  against its 1991-2020 median (NRCS's).
- **Works like an app**: installs to the home screen, works offline with the last
  forecast and saved map areas, an optional daily alert briefing for powder days
  and storms.
- **Accessible**: keyboard and screen-reader friendly, light and dark themes,
  imperial or metric units.
- **Simple to run**: two Docker containers and a SQLite file. No accounts, no
  third-party login: one owner password unlocks managing locations.

<img src="docs/images/calendar-desktop.png" alt="The calendar: storm cycles across every location" width="800">

<img src="docs/images/observed-desktop.png" alt="The Observed tab: the mountain's stations in a table and on a chart of new snow by day, the summit's wind, and the layers those days left" width="800">

## Quick start (Docker)

```bash
git clone https://github.com/alaurin10/Snow-Forecast.git && cd Snow-Forecast
```
```bash
cp .env.example .env && mkdir -p data
```

Set `NWS_CONTACT` and `OWNER_PASSWORD` in `.env`, then:

```bash
docker compose up -d --build
```
```bash
docker compose run --rm worker snowwatch init && docker compose run --rm worker snowwatch pull
```

Open http://localhost:8090. For HTTPS, automatic updates, push alerts, backups and
troubleshooting, see [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md).

## Configuration

Everything is set in `.env` ([`.env.example`](.env.example) explains each line):

| Setting | Default | Purpose |
|---|---|---|
| `OWNER_PASSWORD` | empty (Manage off) | Unlocks Manage locations; 12+ characters |
| `NWS_CONTACT` | | Email or URL the US National Weather Service asks for |
| `PUBLIC_URL` | | The site's HTTPS address |
| `TRUSTED_PROXY` | `0` | `1` behind a reverse proxy or Cloudflare, or that proxy's address |
| `MAX_LOCATIONS` | `25` (`50` with `OPEN_METEO_URL`) | Cap on active locations (each uses ~316 public Open-Meteo calls a day, or ~24 with a self-hosted server) |
| `OPEN_METEO_URL` | empty (public API only) | A self-hosted Open-Meteo server for forecasts and elevation, e.g. `http://openmeteo:8080` with `COMPOSE_PROFILES=openmeteo` ([DEPLOYMENT.md](docs/DEPLOYMENT.md) step 5); ensembles stay public |
| `OPEN_METEO_FALLBACK` | `1` | When the self-hosted server fails, retry a saved location's requests on the public API (within the daily budget) |
| `SITE_SPACING_S` | `20` (`0` with `OPEN_METEO_URL`) | Seconds between locations in a run |
| `OPEN_METEO_CACHE_SIZE` | `10GB` | Disk reserved for the self-hosted server's cache, all at once when it starts |
| `ENSEMBLES_MIN_FREE_GB` | `5` | The self-hosted ensemble downloader (`COMPOSE_PROFILES=openmeteo,ensembles`, [DEPLOYMENT.md](docs/DEPLOYMENT.md) "Self-hosted ensembles") skips runs while the disk has less free |
| `OPEN_METEO_ENSEMBLES` | `public` | With `OPEN_METEO_URL`: where ensembles come from. `public` (the public API), `shadow` (public, and each run compares the server's), `local` (the server, for each system whose downloaded run is fresh; the public API for the rest). [DEPLOYMENT.md](docs/DEPLOYMENT.md) "Self-hosted ensembles" |
| `ENSEMBLES_SYSTEMS` | `gefs025 gefs05 ecmwf geps` | Which ensembles the downloader fetches; one left out stays on the public API |
| `OPEN_METEO_DATA_DIR` | `/openmeteo` | Where `worker` and `api` see the server's volume (read-only), for the downloaded ensembles' status |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | empty (alerts off) | Push alerts: `snowwatch push keys` |
| `CONTACT_EMAIL` | `NWS_CONTACT` | Email for push services |
| `HEALTHCHECKS_RUN_URL`, `HEALTHCHECKS_BACKUP_URL` | empty | Optional Healthchecks.io pings |
| `TILES_MAX_MB` | `2000` | Disk cap for the map tile cache |
| `PUSH_MAX_SUBSCRIPTIONS` | `500` | Most devices with alerts on |
| `HAZARD_INDEX` | `on` | The app's own experimental estimates: the map's avalanche start zones and runouts (each browser accepts their warning once) and the Backcountry tab's weather-loading grade; `off` hides both for every visitor, and the map's Avalanche layer then only shows the terrain a bulletin's problems describe |

Forecast models, thresholds and the schedule are in
[`config/forecast.yaml`](config/forecast.yaml); the approximate treeline bands the map's
avalanche layers use are in [`config/treeline.yaml`](config/treeline.yaml); the starting locations are in
[`config/seed-locations.yaml`](config/seed-locations.yaml).

## Development

Needs [uv](https://docs.astral.sh/uv/) and Node.js 24 (it ships npm 11; on Node
22, run `npm install -g npm@11` first).

```bash
cd backend && uv sync && uv run snowwatch init && uv run snowwatch rebuild --from tests/fixtures/live-20261104
```
```bash
cd backend && OWNER_PASSWORD=dev-owner-password uv run uvicorn snowwatch.api.app:app --reload --port 8000
```
```bash
cd frontend && npm install && npm run dev
```

The app is then at http://localhost:5173 (it proxies `/api` to port 8000), with
forecasts rebuilt from saved responses, so no weather API is called. See
[CONTRIBUTING.md](CONTRIBUTING.md) for the checks CI runs and the conventions.

## Command line

Run from `backend/` with `uv run snowwatch …`, or on a server with
`docker compose run --rm worker snowwatch …`:

| Command | What it does |
|---|---|
| `init` | Create or migrate the database and seed the locations |
| `pull [--only ID …] [--ensembles]` | Fetch, analyse and store forecasts now |
| `show ID [--band base\|mid\|summit]` | Print a location's latest forecast as a table |
| `worker [--run-now]` | The scheduler (what the worker container runs) |
| `rebuild [--from FOLDER]` | Rebuild forecasts from cached or saved responses, with no API calls |
| `backup` | Write a database backup and a `locations.yaml` copy now |
| `locations list\|import\|export\|stations\|webcams`, `budget` | Manage the list from the terminal (`webcams` loads `config/webcams.yaml`); estimated Open-Meteo use, public and self-hosted, and today's public calls |
| `openmeteo status` | Check the self-hosted Open-Meteo server: CPU, one request's time, today's fallbacks and public use, each model's latest run |
| `avalanche refresh`, `lookups refresh`, `precip`, `ski-map` | Refresh one kind of data now |
| `map radar\|world\|forecast\|totals\|all` | Redraw one part of the map's pictures now (`precip` is `map all`) |
| `owner logout-all` | End every owner session (after changing the password) |
| `push keys` | Print a new key pair for push alerts |
| `healthcheck worker` | Exit 0 if the worker is alive (its Docker health check) |
| `check-sources [--local] --write ../docs/SOURCES.md` | Probe every upstream source and write a report; `--local` checks the self-hosted Open-Meteo server against the public API |
| `schema --out FILE` | Write the API's JSON Schema (source of the frontend types) |
| `capture-fixtures` | Save today's real responses as test fixtures |

## Documentation

- [docs/DEPLOYMENT.md](docs/DEPLOYMENT.md): running it, updates, backups, troubleshooting.
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md): how it works, the analysis, the security model.
- [docs/SOURCES.md](docs/SOURCES.md): the latest check of every data source.
- [docs/deploy-notes-home.md](docs/deploy-notes-home.md): one real installation, as an example.
- [CHANGELOG.md](CHANGELOG.md), [SECURITY.md](SECURITY.md), [CONTRIBUTING.md](CONTRIBUTING.md).

## Data and licences

Snow Watch's code is under the [MIT licence](LICENSE). The data it shows comes from
Open-Meteo (CC BY 4.0), NOAA/NWS, NRCS SNOTEL, the BC River Forecast Centre (Open
Government Licence – British Columbia), Environment and Climate Change Canada (Open
Government Licence – Canada), RainViewer, avalanche.org,
Avalanche Canada, OpenStreetMap contributors and OpenSkiMap (ODbL), OpenTopoMap
(CC-BY-SA), Esri, and Mapzen terrain tiles on AWS. Each keeps its own terms; see
[THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md). Some, such as Open-Meteo's free
API and the Esri and OpenTopoMap tiles, are for non-commercial use.

Forecasts are estimates and can be badly wrong. Snow Watch is not a substitute
for your local avalanche center.
