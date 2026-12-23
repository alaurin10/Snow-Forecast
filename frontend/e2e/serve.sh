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
# Made-up snow on the ground at Crystal's elevations (the worker reads SNODAS; ground.py),
# so the Observed tab's Depth column has numbers.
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
# Two snow stations, one field report and one ATES file, so the map's feature layers load
# (the worker fetches the real ones hourly). The second station, east of Rainy Pass, and a
# glacier south of it (the OpenStreetMap file) are there to be tapped (e2e/mappanel.spec.ts).
mkdir -p "$data/stations" "$data/overlays"
cat >"$data/stations/stations.json" <<'JSON'
{"generated_at":"2026-11-04T18:00:00+00:00","errors":[],"stations":[{"id":"908:WA:SNTL","name":"Olallie Meadows","network":"snotel","lat":47.37,"lon":-121.44,"elev_m":1222,"obs_time":"2026-11-04T17:00+00:00","depth_cm":40.6,"change24_cm":15.2,"daily":[{"date":"2026-11-01","depth_cm":10.2},{"date":"2026-11-02","depth_cm":20.3},{"date":"2026-11-03","depth_cm":25.4}],"url":"https://wcc.sc.egov.usda.gov/nwcc/site?sitenum=908"},{"id":"e2e:WA:SNTL","name":"Rainy Pass test station","network":"snotel","lat":48.518,"lon":-120.715,"elev_m":1480,"obs_time":"2026-11-04T17:00+00:00","depth_cm":20.3,"change24_cm":5.1,"daily":[],"url":null}]}
JSON
# Two weather stations north of the pass (clear of the glacier), one with no anemometer.
python3 - "$data/stations/resort.json" <<'PY'
import json, sys
def st(sid, name, lat, wind):
    hours = range(49)
    return {
        "id": sid, "name": name, "network": "Northwest Avalanche Center", "lat": lat, "lon": -120.75,
        "elev_m": 1900, "tz": "America/Los_Angeles", "obs_time": "2026-11-04T17:00+00:00",
        "temp_c": -4.4, "humidity": 91, "wind_kmh": 30 if wind else None,
        "gust_kmh": 55 if wind else None, "wind_dir": 225 if wind else None,
        "hourly": {
            "temp_c": [None if i % 9 == 4 else round(-10 + i / 8, 1) for i in hours],
            "humidity": [90 for _ in hours],
            "wind_kmh": [20 + i % 7 if wind else None for i in hours],
            "gust_kmh": [40 + i % 11 if wind else None for i in hours],
            "wind_dir": [270 if wind else None for _ in hours],
        },
        "url": f"https://www.weather.gov/wrh/timeseries?site={sid}",
    }
json.dump({
    "generated_at": "2026-11-04T18:00:00+00:00", "hours_from": "2026-11-02T18:00+00:00", "errors": [],
    "stations": [st("E2E1", "Test ridge", 48.530, True), st("E2E2", "Test base", 48.542, False)],
}, open(sys.argv[1], "w"))
PY
# And Crystal's, over the Observed tab's five days (its past is 31 Oct to 4 Nov, over the
# end of daylight time): the summit measures everything, the base no wind.
python3 - "$data/stations/resort-days.json" <<'PY'
import json, math, sys
N = 121
def st(sid, name, lat, elev, base, wind):
    temp = [None if i % 11 == 3 else round(base + 4 * math.sin(i / 24 * 6.283), 1) for i in range(N)]
    blow = [round(30 + 20 * math.sin(i / 15)) if wind else None for i in range(N)]
    return {
        "id": sid, "name": name, "network": "Northwest Avalanche Center", "lat": lat, "lon": -121.48,
        "elev_m": elev, "tz": "America/Los_Angeles", "obs_time": "2026-11-04T17:00+00:00",
        "temp_c": base, "humidity": 91, "wind_kmh": 30 if wind else None,
        "gust_kmh": 55 if wind else None, "wind_dir": 225 if wind else None,
        "hourly": {
            "temp_c": temp, "humidity": [70 + i % 30 for i in range(N)], "wind_kmh": blow,
            "gust_kmh": [None if v is None else v + 20 for v in blow],
            "wind_dir": [270 if wind else None] * N,
        },
        "url": f"https://www.weather.gov/wrh/timeseries?site={sid}",
    }
json.dump({
    "generated_at": "2026-11-04T18:00:00+00:00", "hours_from": "2026-10-30T18:00+00:00", "errors": [],
    "stations": [
        st("E2E3", "Crystal Summit", 46.94, 2082, -8.0, True),
        st("E2E4", "Crystal - Campbell Basin", 46.93, 1811, -5.0, False),
        st("E2E5", "Crystal Base", 46.935, 1384, -1.0, False),
    ],
}, open(sys.argv[1], "w"))
PY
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
