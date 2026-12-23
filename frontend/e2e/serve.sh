#!/usr/bin/env bash
# The API and the built frontend on port 8019, with forecasts rebuilt from the saved
# fixtures (no network), stand-in map tiles, and small files for the map's other layers.
# Used by `npm run e2e` (playwright.config.ts starts it).
set -euo pipefail
here="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
data="$(mktemp -d)"
trap 'rm -rf "$data"' EXIT
cd "$here/../../backend"
export DATA_DIR="$data" STATIC_DIR="$here/../build" OWNER_PASSWORD="e2e-owner-password"
uv run --frozen snowwatch init >/dev/null
# The saved answers with a made-up cloud answer added, so locations have a cloud profile.
uv run --frozen python "$here/clouds_fixture.py" tests/fixtures/live-20261104 "$data/fixtures"
# Made-up snow on the ground at Crystal's elevations (the worker reads SNODAS; ground.py).
mkdir -p "$data/ground"
cat >"$data/ground/loc-crystal.json" <<'JSON'
{"base":[{"date":"2026-10-28","depth_cm":0,"src":"snodas"},{"date":"2026-11-04","depth_cm":8,"src":"snodas"}],"mid":[{"date":"2026-10-28","depth_cm":10,"src":"snodas"},{"date":"2026-11-04","depth_cm":35,"src":"snodas"}],"summit":[{"date":"2026-10-28","depth_cm":30,"src":"snodas"},{"date":"2026-11-04","depth_cm":71,"src":"snodas"}]}
JSON
# A made-up median snow water for Crystal's snow station (the worker gathers NRCS's;
# swemedian.py), so the Observed tab's Snowpack chart draws: rising from Nov to April.
mkdir -p "$data/median"
uv run --frozen python -c '
import json, math, sys
from snowwatch.swemedian import days_of_year
row = {}
for md in days_of_year():
    m, d = int(md[:2]), int(md[3:])
    k = ((m - 10) % 12) * 30.4 + d  # days from 1 Oct
    row[md] = round(max(0.0, 700 * math.sin(math.pi * (k - 30) / 260)), 1) if 30 < k < 290 else 0.0
json.dump({"642:WA:SNTL": row}, open(sys.argv[1], "w"))
' "$data/median/wteq-median.json"
uv run --frozen snowwatch rebuild --from "$data/fixtures" >/dev/null
# No avalanche zones (they come from the network), but the file, so the map's
# avalanche layers load and say there's no zone here.
mkdir -p "$data/avalanche"
echo '{"type":"FeatureCollection","generated_at":null,"features":[]}' >"$data/avalanche/zones.geojson"
# A satellite index with no scenes and no VIIRS day, so the Recent satellite base loads
# without asking the network for tiles.
mkdir -p "$data/sat"
echo '{"generated_at":null,"viirs_date":null,"locations":[]}' >"$data/sat/index.json"
# Two snow stations (the Observed tab's), one field report and one ATES file, so the map's feature layers load
# (the worker fetches the real ones hourly). The second station, east of Rainy Pass, and a
# glacier south of it (the OpenStreetMap file) are there to be tapped (e2e/mappanel.spec.ts).
mkdir -p "$data/stations" "$data/overlays"
cat >"$data/stations/stations.json" <<'JSON'
{"generated_at":"2026-11-04T18:00:00+00:00","errors":[],"stations":[{"id":"908:WA:SNTL","name":"Olallie Meadows","network":"snotel","lat":47.37,"lon":-121.44,"elev_m":1222,"obs_time":"2026-11-04T17:00+00:00","depth_cm":40.6,"change24_cm":15.2,"daily":[{"date":"2026-11-01","depth_cm":10.2},{"date":"2026-11-02","depth_cm":20.3},{"date":"2026-11-03","depth_cm":25.4}],"url":"https://wcc.sc.egov.usda.gov/nwcc/site?sitenum=908"},{"id":"e2e:WA:SNTL","name":"Rainy Pass test station","network":"snotel","lat":48.518,"lon":-120.715,"elev_m":1480,"obs_time":"2026-11-04T17:00+00:00","depth_cm":20.3,"change24_cm":5.1,"daily":[],"url":null}]}
JSON
# The weather stations, as the worker writes them (two files a source). Round Rainy Pass: the
# snow station east of it, and two north of it (clear of the glacier), one with no
# anemometer. And Crystal's, over the Observed tab's five days (its past is 31 Oct to 4 Nov,
# over the end of daylight time): the summit has the wind, the others the snow.
uv run --frozen python "$here/stations_fixture.py" "$data/stations/weather"
# What the app forecast for Crystal the evening before each day that's over (the worker
# keeps it; verify.py), for the Observed tab's Forecast row.
uv run --frozen python -c '
import sqlite3, sys
db = sqlite3.connect(sys.argv[1])
for day, cm in ((1, 9.0), (2, 31.0), (3, 0.6)):
    issued = "2026-10-31" if day == 1 else f"2026-11-{day - 1:02}"
    for source in ("cons", "cons_slr", "cons_col"):
        db.execute(
            "INSERT INTO forecast_daily (location_id, run_id, issued_at, target_date, source, "
            "snow_cm, water_mm) VALUES (?, 1, ?, ?, ?, ?, ?)",
            ("crystal", f"{issued}T20:00:00+00:00", f"2026-11-{day:02}", source, cm, cm),
        )
db.commit()
' "$data/snowwatch.db"
cat >"$data/avalanche/observations.geojson" <<'JSON'
{"type":"FeatureCollection","generated_at":"2026-11-04T18:00:00+00:00","days":14,"errors":[],"features":[{"type":"Feature","geometry":{"type":"Point","coordinates":[-117.1,51.3]},"properties":{"id":"c8bc99e4-1b77-11f1-9993-0a58a9feac02","title":"Whumpfing at treeline","time":"2026-11-03T19:00+00:00","region":"Purcells","kinds":["snowpack","quick"],"images":1,"url":"https://avalanche.ca/mountain-information-network/submissions/c8bc99e4-1b77-11f1-9993-0a58a9feac02"}}]}
JSON
cat >"$data/overlays/test-area.geojson" <<'JSON'
{"type":"FeatureCollection","features":[{"type":"Feature","properties":{"name":"Bowl","ATES":"Challenging"},"geometry":{"type":"Polygon","coordinates":[[[-121.45,47.4],[-121.4,47.4],[-121.4,47.43],[-121.45,47.4]]]}}]}
JSON
mkdir -p "$data/osm"
cat >"$data/osm/ski.geojson" <<'JSON'
{"type":"FeatureCollection","features":[{"type":"Feature","geometry":{"type":"Polygon","coordinates":[[[-120.745,48.5],[-120.725,48.5],[-120.725,48.508],[-120.745,48.508],[-120.745,48.5]]]},"properties":{"kind":"glacier","name":"Test Glacier","osm":"w1"}}]}
JSON
# A made-up GEFS pressure outlook, so a spot's air pressure runs on past its 16 days.
uv run --frozen python "$here/outlook_fixture.py" "$data/outlook"
# Precipitation frames at the real size, so the timeline plays (e2e/perf.spec.ts).
uv run --frozen python "$here/precip_fixture.py" "$data/precip"
# A stand-in self-hosted Open-Meteo server answering from the fixtures, so spots (a full
# forecast for any point on the map) can be made with no network; ensembles come from it
# too (their meta.json says they're fresh). Locations' forecasts stay the rebuilt ones.
uv run --frozen python "$here/openmeteo_fixture.py" 8029 "$data/openmeteo" &
fake=$!
trap 'kill "$fake" 2>/dev/null; rm -rf "$data"' EXIT
for _ in $(seq 1 50); do
	curl -s -o /dev/null "http://127.0.0.1:8029/v1/elevation?latitude=50&longitude=-122" && break
	sleep 0.2
done
# A stand-in for the map's tile hosts (base maps, labels, ski runs, GIBS, elevation), so
# no map test waits on a third party's tile server.
uv run --frozen python "$here/tiles_fixture.py" 8039 &
tiles=$!
trap 'kill "$fake" "$tiles" 2>/dev/null; rm -rf "$data"' EXIT
for _ in $(seq 1 50); do
	curl -s -o /dev/null "http://127.0.0.1:8039/otm/0/0/0" && break
	sleep 0.2
done
export OPEN_METEO_URL=http://127.0.0.1:8029 OPEN_METEO_ENSEMBLES=local OPEN_METEO_DATA_DIR="$data/openmeteo"
export TILES_UPSTREAM=http://127.0.0.1:8039
uv run --frozen uvicorn --factory snowwatch.api.app:production_app --port 8019
