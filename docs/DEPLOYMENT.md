# Deploying Snow Watch

Snow Watch runs as two Docker containers on any Linux machine with about 1.5 GB of
free memory and a few GB of disk. It needs outbound internet access (weather
services) and, to be reached from outside your network, HTTPS in front of it: a
reverse proxy (Caddy, nginx, Traefik) or a tunnel (Cloudflare Tunnel, Tailscale
Funnel). Snow Watch needs no login service of its own.

[`deploy-notes-home.md`](deploy-notes-home.md) is one complete example: a mini PC
at home behind Cloudflare Tunnel.

## 1. Get the code and settings

```bash
git clone https://github.com/alaurin10/Snow-Forecast.git /opt/snow-forecast
```
```bash
cd /opt/snow-forecast && cp .env.example .env && mkdir -p data
```

Edit `.env` (every setting is explained in the file):

| Setting | What to put |
|---|---|
| `NWS_CONTACT` | An email or URL. The US National Weather Service asks API users for one; it is sent only to them |
| `OWNER_PASSWORD` | A long password (12+ characters) for Manage locations. Leave empty to manage locations from the command line only |
| `PUBLIC_URL` | The site's address, e.g. `https://snow.example.com` |
| `TRUSTED_PROXY` | The address of the reverse proxy or tunnel in front, as the app sees it (if it's wrong, the `api` log names the right one), or `1` to believe any. Rate limits then see real visitor addresses |
| `CONTACT_EMAIL` | An email for push services (needed only for push alerts) |

The containers run as uid 1000. If that isn't your user, run
`sudo chown 1000:1000 data`.

## 2. Start it

```bash
GIT_COMMIT=$(git rev-parse --short HEAD) docker compose up -d --build
```
```bash
docker compose run --rm worker snowwatch init
```
```bash
docker compose run --rm worker snowwatch lookups refresh
```
```bash
docker compose run --rm worker snowwatch pull
```

`init` creates the database and adds six starting locations
(`config/seed-locations.yaml`). `lookups refresh` loads the ski-area list, snow
stations and avalanche zones that Manage uses. `pull` fetches the first forecasts
(a few minutes: it pauses 20 s between locations, unless forecasts are self-hosted,
step 5). After that the worker runs by
itself: every 3 hours (`schedule.runs_utc`), or with a self-hosted server a few minutes
after each model update (`schedule.refresh: data`).

Check it: `curl -s http://localhost:8090/api/health` should say `"status":"ok"`,
and `http://<host>:8090` shows the app.

## 3. Put HTTPS in front

Point your proxy or tunnel at `http://<host>:8090`. With Caddy, for example:

```
snow.example.com {
	reverse_proxy localhost:8090
}
```

Then set `PUBLIC_URL` and `TRUSTED_PROXY` in `.env` and run
`docker compose up -d`.

In production (`ENV=prod`, which `docker-compose.yml` sets) the owner cookie is
HTTPS-only, so sign in through the HTTPS address, not `http://<host>:8090`.

## 4. Optional extras

**Push alerts** (one briefing a day, at the time each device picks, when there's
news: powder days, storms, lift holds, freezing rain, avalanche danger 4+; through
the browser's own push service, no app to install):

```bash
docker compose run --rm worker snowwatch push keys
```

Paste the two printed lines into `.env` and run `docker compose up -d`. Never
change the keys afterwards: that silently cuts off every subscribed device.
Then, on each device: Settings → Alerts → Turn on alerts, and pick a time. On iPhone and iPad (iOS 16.4
or newer), add the site to the Home Screen first and open it from there.

**Monitoring:**
- Point an uptime checker at `/api/health`. It answers 503 when there is no
  forecast or the last good run is more than 12 hours old, so it catches both
  "down" and "stuck".
- Optionally create two [Healthchecks.io](https://healthchecks.io) checks (forecast
  runs: period 6 h; backups: period 1 day) and put their ping URLs in `.env` as
  `HEALTHCHECKS_RUN_URL` and `HEALTHCHECKS_BACKUP_URL`.
- `docker compose ps` shows both services' health (the worker's is its heartbeat).

**Automatic updates:** `deploy/deploy.sh` fetches `main` and rebuilds when app
files changed. To run it every 5 minutes:

```bash
sudo cp deploy/snowwatch-deploy.service deploy/snowwatch-deploy.timer /etc/systemd/system/
```
```bash
sudo sed -i "s/REPLACE_WITH_YOUR_USER/$USER/" /etc/systemd/system/snowwatch-deploy.service
```
```bash
sudo systemctl daemon-reload && sudo systemctl enable --now snowwatch-deploy.timer
```

Keep that checkout free of local edits (it only fast-forwards). Watch it with
`journalctl -u snowwatch-deploy -f`.

Each run also prunes Docker's build cache to the last day. With `DISK_BUDGET_GB` in
`.env`, it clears all of it whenever Docker's disk passes that many GB used, and trims
the disk after clearing (as root, or with passwordless sudo). Set it on a
VM whose disk is thin-provisioned (Proxmox `local-lvm`, for example) on a pool shared
with other VMs: the VM's own `df` can't show the pool filling, and a full pool freezes
every VM on it. [`deploy-notes-home.md`](deploy-notes-home.md), "The disk pool", has the
budget, a watch for the Proxmox host (`deploy/proxmox/pool-watch.sh`) and the recovery
steps.

## 5. Self-hosted forecasts (optional)

Every forecast comes from [Open-Meteo](https://open-meteo.com/). Its free public API
allows 10,000 weighted calls a day, which caps Snow Watch at 25 locations (each uses
about 316 a day) and keeps runs 3 hours apart with a 20 s pause between locations.
Open-Meteo's server is open source and can run next to Snow Watch: it reads the public
Open-Meteo data on AWS as it's asked for and caches what it reads, so nothing has to be
downloaded up front. With it, forecasts and elevations cost nothing; only ensembles
still use the public API (the public data has no per-member snowfall), about 24 calls
per location a day. That lifts the cap to 50 locations and removes the pause.

It's **opt-in** (the compose profile `openmeteo`), because the server needs a CPU that
an older or virtual machine may not offer. Without it, nothing changes.

**What it needs:**
- A CPU with **AVX2** (x86) or an ARM64 CPU. On a Proxmox VM, set the CPU type to
  `host` (VM → Hardware → Processors → Type); the default type hides AVX2. Check with
  `grep -c avx2 /proc/cpuinfo` (more than 0).
- **Memory:** about 0.2–0.5 GB (the container is capped at 1 GB), plus file cache.
- **Disk:** the cache file, 10 GB by default, reserved on disk **in full as soon as the
  server starts** (`OPEN_METEO_CACHE_SIZE` in `.env` changes it). Check `df -h /` first:
  you need the cache size free plus at least 10 GB to spare for the database, backups,
  map files and image builds. A full disk stops forecast runs from saving. Each location
  needed ~27 MB of cache in testing, so 10 GB is plenty for 50 locations.
- **Bandwidth:** each location's first run reads ~27 MB; after that the server keeps
  its cache fresh. Expect roughly 300–450 GB a month of downloads; check your
  internet plan's data cap.

**Turn it on:** add two lines to `.env`:

```
COMPOSE_PROFILES=openmeteo
OPEN_METEO_URL=http://openmeteo:8080
```

If your `.env` still has `MAX_LOCATIONS=25` from an older `.env.example`, remove it
(with the server the default is 50). Then:

```bash
docker compose up -d
```
```bash
docker compose run --rm worker snowwatch openmeteo status
```

`status` checks the CPU, times one small request to the server, shows today's
self-hosted requests, fallbacks and public calls, and each model's latest run in the
public data; it ends with `OK`. The first run after turning it on is slow (a minute or
two for the first location while the cache fills, then ~30 s each); later runs take a
few seconds per location. The Status page gains a "Self-hosted forecasts" card, and
Manage shows the split budget. The automatic deploy (`deploy/deploy.sh`) handles
everything after that.

**If the server is down,** each saved location's forecast requests are retried on the
public API, while today's public budget has room, and the run still succeeds
(`OPEN_METEO_FALLBACK=0` turns that off). Locations are 20 s apart again while that
lasts, and runs take minutes instead of seconds. The worker logs how many requests fell
back, and the Status page shows them. Ensembles always use the public API, within the budget.

The server listens only on the compose network (no published port); `api` and `worker`
reach it at `http://openmeteo:8080`. It can also run on another machine: point
`OPEN_METEO_URL` there instead (for example a small cloud VM in AWS us-west-2, where the
data lives, reached over Tailscale) and leave `COMPOSE_PROFILES` out.

**Updating the server:** the image is pinned by digest in `docker-compose.yml`, so it
changes only when that line does. Bump it in a pull request of its own: pull the new
image, run it with `OPEN_METEO_URL` set, check
`snowwatch check-sources --local --write ../docs/SOURCES.md` (every model and variable,
and the share of empty values against the public API), then change the digest. The
server is AGPL-3.0; Snow Watch runs it unmodified.

To turn it off again, remove the two lines and run `docker compose up -d --remove-orphans`;
`docker volume rm snowwatch_openmeteo-data` frees the cache's disk.

### Self-hosted ensembles (optional, after the server above)

The public data the server reads has no per-member snowfall, so ensembles (GEFS, ECMWF
ENS and GEPS) still use the public API. The service `openmeteo-ensembles` downloads them
instead: every new run of each, straight from NOAA (on AWS), ECMWF and Environment
Canada, snowfall only, 16 days, into the server's volume. The server serves them at
`/v1/ensemble` as soon as each run lands, with no restart. It uses the image's own
downloaders; `docker/ensembles.sh` decides when.

**Downloading doesn't change what the app uses.** The app keeps asking the public API
for ensembles until `OPEN_METEO_ENSEMBLES` says otherwise (below), so run the downloader
alone for a few days first and watch.

**What it needs** (measured 27 Nov 2026 on a 4-core sandbox, one run of each):

| | Download per run | Time | On disk |
|---|---|---|---|
| GEFS 0.25° to 240 h, 4 runs a day | ~2.2 GB | ~3.5 min | 0.34 GB |
| GEFS 0.5° to 384 h, 4 runs a day | ~1.1 GB | ~3 min | 0.12 GB |
| ECMWF ENS to 360 h (00/12z; 144 h at 06/18z) | ~0.9 GB | ~11.5 min | 0.77 GB |
| GEPS to 384 h, 2 runs a day | 0.25 GB | ~1.5 min | 0.07 GB |

- **Disk:** ~1.3 GB after the first runs, on top of the server's cache, and expected to
  level off around 1.5–2 GB once each file holds its 3 past days. Each system keeps one
  file of members' snowfall that every run rewrites in place; everything else a run
  writes (the downloaders' inputs, ensemble means) is deleted right after it, so nothing
  piles up from run to run. Below 5 GB free (`ENSEMBLES_MIN_FREE_GB` in `.env`) the
  downloader skips runs until space is freed, so the database and forecasts always keep
  room; `openmeteo status` warns under 10 GB. Keep at least 15 GB free before turning it
  on (`df -h /`).
- **Bandwidth:** ~15 GB a day, ~450 GB a month, the same however many locations there
  are.
- **CPU and memory:** capped at 2 CPUs and 1.5 GB (GEFS 0.25° peaked at 0.7 GB), so
  forecast runs and the map's jobs keep their share.

**Turn it on:** add `ensembles` to the profiles in `.env`, then start it:

```
COMPOSE_PROFILES=openmeteo,ensembles
```
```bash
docker compose up -d
```

The first runs download within ~20 minutes. Check with:

```bash
docker compose run --rm worker snowwatch openmeteo status
```

which now lists each system's run, its age, how far ahead it reaches, how long it took,
its size and its last error, plus free disk. `docker compose logs openmeteo-ensembles`
has a line per download. In the volume, `ensembles/disk.log` has a line per day (free
disk, the cache, each system's size) for watching growth, and `ensembles/<system>.log`
the last download's full output:

```bash
docker compose exec openmeteo-ensembles cat /app/data/ensembles/disk.log
```

**If a download fails** it's retried 30 minutes later (an hour after an upstream says
slow down); ECMWF alternates between its own server and its AWS mirror. A download that
hangs is stopped after 2 hours. A stopped downloader costs nothing: each system whose
run gets old falls back to the public API on its own (below).

**Using them: `OPEN_METEO_ENSEMBLES`** in `.env` (needs `OPEN_METEO_URL`):

| Value | Ensembles come from |
|---|---|
| `public` (default) | The public API, on each system's schedule (`schedule.ensemble_runs`) at the budget planner's tier, within the daily limit |
| `shadow` | The public API as with `public`; each time a run asks it, it also asks the server and records how they compare (Status page, "Compared with the public API, last 7 days") |
| `local` | The server, every run, for each system whose downloaded run is fresh (GEFS and ECMWF ENS no older than 14 h, GEPS 26 h) and whose answer has every member and reaches far enough (GEFS and GEPS 360 h ahead, ECMWF 336 h); the public API for the rest, each system on its own |

Switch in steps, after a few days of downloads:

1. `OPEN_METEO_ENSEMBLES=shadow`, then `docker compose up -d`. Leave it about a week.
2. Check the Status page's comparison and run
   `docker compose run --rm worker snowwatch check-ensembles` (each location's forecast
   built with both, and every figure that differs). Switch when, over runs that match
   ("Same run"), the member counts match, the server's reach isn't more than 6 h
   behind, members' 16-day totals differ by under 1 cm on average and 3 cm at most, and
   `check-ensembles` flags nothing over 1 cm. A system that fails can stay public (see
   below).
3. `OPEN_METEO_ENSEMBLES=local`, then `docker compose up -d`. `snowwatch budget` should
   show about 0 public calls a day, the Status page "Self-hosted" for each system.

**When a system can't use the server** (its run is old, the server is down, or an
answer comes back short), in this order:
1. the last ensembles fetched (kept up to 13 h) cover a short outage at no cost;
2. then the public API, on its usual schedule, within the daily limit. If the whole
   server is down, forecasts fall back too, which alone would use more than the daily
   limit at 50 locations, so ensembles (and upper air, clouds, station forecasts) are
   asked for only while the rest of today's runs' forecasts still fit;
3. otherwise the forecast is built without them, as before.

The Status page and `snowwatch openmeteo status` say which systems are on the public
API, why, and since when; the worker logs it once per run.

**Keeping one system public:** if one system fails the checks (most likely ECMWF), keep
`OPEN_METEO_ENSEMBLES=local` and stop downloading it: add
`ENSEMBLES_SYSTEMS=gefs025 gefs05 geps` to `.env` and run `docker compose up -d`. Its
run then goes old and it stays on the public API (about half of today's ensemble calls
for ECMWF).

**Turn it back** (any time, nothing lost): `OPEN_METEO_ENSEMBLES=public`, then
`docker compose up -d`. That's milestone 1 exactly.

**Turn it off:** take `ensembles` out of `COMPOSE_PROFILES` and run
`docker compose up -d --remove-orphans`. The downloaded runs stay in the volume (about
2 GB) until deleted:

```bash
docker run --rm -v snowwatch_openmeteo-data:/d alpine sh -c 'rm -rf /d/ncep_gefs025* /d/ncep_gefs05* /d/ecmwf_ifs025_ensemble* /d/cmc_gem_geps* /d/ensembles'
```

The downloader uses the same pinned image as the server; bump both together.

### Each model's record at your stations (with the server)

With `OPEN_METEO_URL` set, the worker learns how each model has done at every
location's snow station (milestone 5): weekly (Sunday, an hour after the VACUUM), and
for a new location within the hour. The first pass reads five winters of history per
station from the server (a cold season takes up to a minute per model, then it's
cached) and up to 400 day-ahead runs, so it can take an hour or two for many
locations; later weeks only add the new days. To run it now, or to see the table:

```bash
docker compose run --rm worker snowwatch calibrate
```
```bash
docker compose run --rm worker snowwatch calibrate --location crystal --no-fetch
```

The history stays in the database (`obs_history`, `model_history`, `model_skill`; a few
MB at 50 locations).

## Everyday tasks

**Manage locations:** Settings → Manage locations, then sign in with the owner
password. Search the ski-area list for a resort, or drop a trailhead and a high
point on the map for a tour; the app fills in elevations, timezone, snow station
and avalanche zone for you to check. The first forecast appears a minute or two
after saving. From the command line instead:

```bash
docker compose run --rm worker snowwatch locations export /data/locations.yaml
```
```bash
docker compose run --rm worker snowwatch locations import /data/locations.yaml
```

**Change the owner password:** edit `.env`, run `docker compose up -d`, then end
the existing sessions:

```bash
docker compose run --rm worker snowwatch owner logout-all
```

**Webcams:** Manage → Edit a location → Add a webcam, once per camera (up to 12). A
location with webcams gets a Webcams tab. Each webcam has:

- **Name** and **Page link** (required): any `http(s)://` page; "Open site" opens it.
- **Image link** (optional): an `https://` picture that the camera updates. It shows on
  the tab and refreshes every 5 minutes. To get one, right-click the camera's picture on
  its website → *Copy image address* (e.g. `https://www.nps.gov/webcams-mora/mountain.jpg`).
- **Live video link** (optional): plays in the app when someone presses Live. It must
  come from one of these hosts. The form refuses anything else, because the site's
  security policy lets only these players into the page:

  | Host | What to paste | Where to find it |
  |---|---|---|
  | YouTube | `youtube.com/watch?v=…`, `youtu.be/…`, `youtube.com/live/…`, an embed link, or `youtube.com/channel/UC…/live` | The resort's YouTube channel → Live; or "Watch on YouTube" on the player |
  | CamStreamer | `https://camstreamer.com/embed/…` | The player on the resort's page (see below). It plays the resort's YouTube stream and follows it if the stream restarts |
  | Brownrice | `https://player.brownrice.com/embed/NAME` | The player on the resort's page (many Vail Resorts mountains). A picture from `…/snapshot/NAME` is used automatically |
  | Roundshot | `https://NAME.roundshot.com/…` | Open the resort's 360° cam; copy the address |
  | Ozolio | `https://relay.ozolio.com/pub.api?cmd=embed&oid=EMB_…` | The player on the resort's page (e.g. Revelstoke, Palisades Tahoe). A picture is used automatically; the player has its own play button |

  A YouTube or Brownrice camera with no image link shows the host's own picture. Other
  players (or a page full of cameras) can't play inside the app; leave the field empty
  and the camera opens on its own site.

  Finding a player's link on a resort's page: right-click the video → *Inspect*, then look
  for the `<iframe src="…">` around it and copy that address. A YouTube link changes when
  a resort restarts its stream; a CamStreamer link or a channel's `/live` link follows it.

Changes to webcams (or links) start a forecast refresh for that location, so they show a
minute or two after saving.

Many at once: list them by location id in
[`config/webcams.yaml`](../config/webcams.yaml) (the home installation's cameras). The
worker applies the file itself, at start (so after every update) and every 5 minutes:

- A location whose entry is new or changed gets the file's webcams, replacing its own,
  and is refreshed so they show a few minutes later. Nothing else about it changes.
- An entry that hasn't changed since it was applied leaves the location alone, so edits
  on the Manage page stay until that location's entry in the file changes.
- The first time the worker sees an entry for a location that already has other webcams
  (an installation that set them before this existed), it keeps them and says so in the
  log; the entry applies once it changes.
- An id that isn't a location yet waits: add the location on the Manage page and its
  webcams follow within 5 minutes. A bad entry is skipped (logged); the rest still apply.

With automatic updates on, merging a change to the file is all it takes. To apply the
whole file now, own webcams or not (or another file):

```bash
docker compose run --rm worker snowwatch locations webcams [path]
```

That one checks every entry first; one bad link or unknown id and nothing is saved.

**Field photos on the Webcams tab:** below the cameras, a location shows recent photos
from field reports: Avalanche Canada's Mountain Information Network, and, in Washington
and northern Oregon, NWAC's observations (forecasters' and the public's). First those
*near* it: within 20 km, and closer to it than to any of your other locations (so a
photo from Paradise goes to a Paradise location, not to Crystal 24 km away). Then,
folded, the rest from its avalanche forecast zone within 60 km; photos from other zones
aren't shown. A photo opens a full-screen viewer that flips through them all (arrows,
arrow keys or a swipe), each with where, who, when and its caption; Back closes it.
NWAC agreed to its observations page being read; the worker opens nwac.us/observations
in headless Chromium every 3 hours (installed in the image, which grows by about 400 MB;
each visit takes ~10 seconds and ~600 MB of memory, and waits while a forecast run is
going) and keeps where,
when, the zone, who observed (forecaster or public), the photos and their captions, and
a link back, with the observer's summary and signs of instability (cracking, collapsing,
avalanches), which the Backcountry tab shows as recent observations. Names and contact
details aren't kept. The same observations
show on the Observed tab and the map. Turn it off with `nwac_obs: false` under `map:` in
`config/forecast.yaml`; read the page now with:

```bash
docker compose run --rm worker snowwatch map nwac
```

To see how much memory the containers really use (on a VM, the hypervisor's gauge
counts the guest's file cache as used, and the image builds fill that cache):

```bash
docker stats --no-stream
```
```bash
free -m
```

`free`'s *available* column is what is actually left. To split a container's figure into
program memory (`anon`) and file cache (`file`, which is given back when needed):

```bash
docker compose exec worker sh -c 'grep -E "^(anon|file) " /sys/fs/cgroup/memory.stat'
```

The worker runs under a small init (`init: true` in `docker-compose.yml`) that cleans up
Chromium's exited processes. It used to hold ~2 GB of program memory while idle: the C
library kept memory freed by jobs on several threads. The image now sets
`MALLOC_ARENA_MAX=2` and the worker hands freed memory back after every job, so it
should drop back to a few hundred MB between jobs.

**Snow depth method:** snow totals use the temperature-based snow ratio
(`depth_method: slr` in `config/forecast.yaml`). To go back to the models' own 7:1
snowfall, set `depth_method: raw` and restart the worker; the next forecast run (or
`docker compose run --rm worker snowwatch rebuild`, which rebuilds them now from the
cached responses)
switches every total. The trend chart has no step either way, since each run stores
both. Open a location with a snow station → Confidence → Track record here to see
which has been closer.

**Logs:** `docker compose logs -f worker` and `docker compose logs -f api` (one
JSON object per line).

**A forecast in the terminal:** `docker compose run --rm worker snowwatch show crystal`

## Backups and restore

Every night at 10:00 UTC the worker writes `data/backups/snowwatch-YYYYMMDD.db`
and `data/backups/locations-YYYYMMDD.yaml`, keeping 14 of each. Copy `data/backups`
off the machine too. Only the location list and the forecast history are
irreplaceable; forecasts regenerate at the next run.

To restore:

```bash
docker compose stop
```
```bash
cp data/backups/snowwatch-20261120.db data/snowwatch.db && rm -f data/snowwatch.db-wal data/snowwatch.db-shm
```
```bash
docker compose up -d
```

## Rolling back an update

```bash
git log --oneline -5
```
```bash
sudo systemctl stop snowwatch-deploy.timer && git checkout <good-commit> && docker compose up -d --build
```

When the fix is on `main`: `git checkout main && sudo systemctl start snowwatch-deploy.timer`.

If the update applied a database migration (the worker logs "applied database
migrations" when it starts), an
older version may not run on the newer database: restore the backup from before
the update as well (see above).

## Troubleshooting

| Symptom | What to check |
|---|---|
| "The forecast hasn't updated for N hours" | `docker compose ps` (is the worker healthy?) and `docker compose logs worker` |
| `rate limited` in the logs | Open-Meteo's per-minute limit; the worker waits and retries. Fine unless it happens every run |
| Owner sign-in doesn't stick | Sign in through the HTTPS address. If a proxy rewrites the Host header, set `PUBLIC_URL` |
| "Too many wrong passwords" | Wait (the lockout doubles each time, up to an hour) or restart the api container |
| Manage says it's turned off | `OWNER_PASSWORD` is empty or shorter than 12 characters; check `docker compose logs api` |
| Alerts: "aren't set up on the server" | The two `VAPID_…` lines are missing from `.env`, or the containers weren't restarted |
| iPhone: no "Turn on alerts" button | Open Snow Watch from the Home Screen icon, not from Safari (iOS 16.4+) |
| "Send a test" says the push service refused it | Turn alerts off and on again on that device |
| A source shows red on Status | It hasn't succeeded for a day; its last error says why. Most recover at the next run |
| Map: no precipitation | The worker draws the frames every 10 minutes; `docker compose run --rm worker snowwatch precip` builds them now |
| Map: no ski runs | `docker compose run --rm worker snowwatch ski-map` |
| Air pressure stops at 16 days | The worker fetches GEFS's outlook hourly once its 00z run is out (about 05:00 UTC); `docker compose run --rm worker snowwatch map outlook` fetches it now |
| Observed: "No snow station is set" | `docker compose run --rm worker snowwatch locations stations` (after `lookups refresh`) |
| Disk filling up | `docker system df` shows what. `docker builder prune -af` (all unused build cache; without `-a` it only removes dangling entries; the automatic deploy clears what's older than a day) and `docker image prune -f`; lower `TILES_MAX_MB` or `OPEN_METEO_CACHE_SIZE` (then recreate the `openmeteo` container and its volume) |
| `openmeteo` keeps restarting, `Illegal instruction` in `docker compose logs openmeteo` | The CPU has no AVX2. On a VM, set the CPU type to `host`; otherwise remove `COMPOSE_PROFILES` and `OPEN_METEO_URL` from `.env` |
| Status: "Self-hosted forecasts: Not answering" | `docker compose run --rm worker snowwatch openmeteo status`, then `docker compose logs openmeteo`. Runs fall back to the public API meanwhile |
| `cannotCreateFile ... cache.bin, errno 13` | The server's data folder isn't writable: keep the named volume from `docker-compose.yml` rather than a bind mount |
| Worker logs `NumPy ... X86_V2` | Give the VM the host's CPU type (NumPy is pinned below 2.4 to avoid this, but it also speeds up runs) |
