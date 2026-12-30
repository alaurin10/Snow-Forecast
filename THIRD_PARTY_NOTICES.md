# Third-party notices

## Data and map services

Snow Watch fetches and displays data from these services. It is not affiliated
with or endorsed by any of them, and each keeps its own terms; check them before
running a public or commercial installation.

| Source | Used for | Terms |
|---|---|---|
| [Open-Meteo](https://open-meteo.com/) | Forecast models, ensembles, elevation, timezones (from the public API, or from the public data on AWS through a self-hosted Open-Meteo server) | Data CC BY 4.0; the free API is for non-commercial use |
| [ECMWF](https://www.ecmwf.int/en/forecasts/documentation-and-support/extended-range-forecasts) via Open-Meteo | The 46-day ensemble (EC46) and the seasonal forecast (SEAS5) for the map's Long range layer and its weeks and months at a tapped spot: weekly and monthly means, anomalies against the model's climate and (EC46) chances, from Open-Meteo's seasonal API (public, or a self-hosted server reading the same data) | CC BY 4.0; credit ECMWF and Open-Meteo |
| [NOAA's North American Multi-Model Ensemble](https://www.cpc.ncep.noaa.gov/products/NMME/) | The seasonal models beside SEAS5 on the Long range layer's months (and alone over the ocean and for the sea's temperature) and in a tap: NOAA's CFSv2 and GFDL SPEAR, NCAR's CCSM4 and CESM1, NASA's GEOS-S2S and Environment and Climate Change Canada's CanESM5 and GEM5.2-NEMO (CanSIPS), each's members averaged, from CPC | US public domain (NOAA); ECCC's systems under the [Open Government Licence – Canada](https://open.canada.ca/en/open-government-licence-canada); credit NOAA, NCAR, NASA and ECCC |
| [NOAA's Climate Prediction Center](https://www.cpc.ncep.noaa.gov/) | The 8–14 day and week 3–4 outlooks and the heavy-snow risk for days 8–14 in a tap in the US; the El Niño / La Niña status in the Long range layer's info panel | US public domain |
| [NOAA / National Weather Service](https://www.weather.gov/) | Alerts, forecast offices; HRRR, National Blend of Models and GFS forecasts for the map (NOAA Open Data Dissemination on AWS); NOHRSC's SNODAS snow depth (via NSIDC) and National Snowfall Analysis for the map; weather stations' hourly observations for the map | US public domain |
| [Environment and Climate Change Canada](https://eccc-msc.github.io/open-data/) | Radar (North American composite, precipitation type, nowcast), HRDPS, RDPS and GDPS forecasts and snow totals, snow level, wind and CaLDAS snow depth for the map; hourly surface observations from its own and its partners' stations (Parks Canada, British Columbia, Alberta) for the map's stations | [Data Server End-use Licence](https://eccc-msc.github.io/open-data/en/licence/): contains information licenced under the Data Server End-use Licence of Environment and Climate Change Canada |
| [RainViewer](https://www.rainviewer.com/) | Radar round the world on the map, and the backup over North America when Environment Canada's is unavailable | Free API, with credit |
| [NOAA MADIS](https://madis.ncep.noaa.gov/) | Snow depth at ski areas' and avalanche centers' own stations (the Northwest Avalanche Center's among them), on the Observed tab and the map; with `map.base_gauges` on, their rain gauges too | NOAA public distribution: snow data "available without restriction"; gauges full distribution, on a web page once NOAA has been told, with the source named and the disclaimer shown (the About page) |
| [NOAA CoastWatch](https://coastwatch.noaa.gov/) | The sea's temperature on the map: the Geo-polar Blended analysis (NOAA/NESDIS/STAR) of GOES, Himawari, Meteosat and polar satellites, a GHRSST product | Free and open, as US government data and under GHRSST's policy; credit NOAA CoastWatch |
| [NOAA Coral Reef Watch](https://coralreefwatch.noaa.gov/) | The sea's temperature against the usual on the map: the daily global 5 km satellite SST anomaly (CoralTemp, 1991–2020 baseline), via CoastWatch | Free to use without restriction; credit NOAA Coral Reef Watch |
| [Iowa Environmental Mesonet](https://mesonet.agron.iastate.edu/) (Iowa State University) | Alberta's snow pillow at Sunshine Village, on the Observed tab and the map | Public domain; credit appreciated |
| [NRCS SNOTEL](https://www.nrcs.usda.gov/wps/portal/wcc/home/) | US snow stations, with their hourly weather | US public domain |
| [BC River Forecast Centre](https://www2.gov.bc.ca/gov/content/environment/air-land-water/water/drought-flooding-dikes-dams/river-forecast-centre) | BC snow pillows | Open Government Licence – British Columbia |
| [avalanche.org](https://avalanche.org/) | US avalanche forecasts | Each center's terms; shown as published, with a link |
| [Avalanche Canada](https://avalanche.ca/) | Canadian avalanche forecasts | Avalanche Canada's terms; shown as published, with a link |
| [OpenStreetMap](https://www.openstreetmap.org/copyright) via Overpass | Ski runs, lifts, peaks | © OpenStreetMap contributors, ODbL |
| [CalTopo](https://caltopo.com/m/G1KCA0P), public map G1KCA0P | Unofficial runs at Crystal Mountain (`config/unofficial-runs.geojson`) | Its authors'; no licence stated, titled "Crystal FATMAP Rip". Not covered by this repository's licence |
| [CalTopo](https://caltopo.com/m/4151G2K), public map 4151G2K | Unofficial runs at Whistler Blackcomb and along the Spearhead (`config/unofficial-runs.geojson`) | Its authors'; no licence stated. Not covered by this repository's licence |
| CalTopo, public maps [UV93K](https://caltopo.com/m/UV93K), [5D8D](https://caltopo.com/m/5D8D), [N44A](https://caltopo.com/m/N44A), [4APDE](https://caltopo.com/m/4APDE), [J4AD](https://caltopo.com/m/J4AD) and [1C95](https://caltopo.com/m/1C95) | Unofficial runs round Alpental and Snoqualmie Pass (`config/unofficial-runs.geojson`) | Their authors'; no licence stated. Not covered by this repository's licence |
| CalTopo, public maps [P8V8](https://caltopo.com/m/P8V8), [HM87](https://caltopo.com/m/HM87), [4VF1](https://caltopo.com/m/4VF1), [5V29](https://caltopo.com/m/5V29), [0TK5](https://caltopo.com/m/0TK5), [N21P](https://caltopo.com/m/N21P), [PCLQ](https://caltopo.com/m/PCLQ), [27GU](https://caltopo.com/m/27GU) and [78KU](https://caltopo.com/m/78KU) | Unofficial runs at Mount Rainier and next to Crystal Mountain (`config/unofficial-runs.geojson`) | Their authors'; no licence stated. Not covered by this repository's licence |
| CalTopo, public maps [CGG39MU](https://caltopo.com/m/CGG39MU), [4T07](https://caltopo.com/m/4T07), [GV5DUV0](https://caltopo.com/m/GV5DUV0) and [B05A0](https://caltopo.com/m/B05A0) | Unofficial runs at Mount Baker and Mount Shuksan (`config/unofficial-runs.geojson`) | Their authors'; no licence stated. Not covered by this repository's licence |
| CalTopo, public maps [8A1R4](https://caltopo.com/m/8A1R4) and [39J2](https://caltopo.com/m/39J2) | Unofficial runs round Stevens Pass (`config/unofficial-runs.geojson`) | Their authors'; no licence stated. Not covered by this repository's licence |
| CalTopo, public maps [56A2](https://caltopo.com/m/56A2), [KE07](https://caltopo.com/m/KE07), [QPFD](https://caltopo.com/m/QPFD), [MGBJ](https://caltopo.com/m/MGBJ) and [15J6](https://caltopo.com/m/15J6) | Unofficial runs in the North Cascades (`config/unofficial-runs.geojson`) | Their authors'; no licence stated. Not covered by this repository's licence |
| [OpenSkiMap](https://openskimap.org/) | The ski-area list for Manage | © OpenStreetMap contributors, ODbL |
| [OpenTopoMap](https://opentopomap.org/) | Topographic base map (cached by the server) | CC-BY-SA; tile use policy applies |
| [Esri](https://www.esri.com/) | Topographic and satellite base maps (cached by the server) | Esri terms of use |
| [OpenFreeMap](https://openfreemap.org/) ([OpenMapTiles](https://www.openmaptiles.org/) schema) | Place names and state and country lines over satellite imagery; peak names on the map and for naming forecasts anywhere | © OpenMapTiles, © OpenStreetMap contributors, ODbL |
| [Copernicus Sentinel-2](https://dataspace.copernicus.eu/), via [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/) | Recent satellite imagery near each location (cached by the server) | Free and open (Copernicus data policy): "Contains modified Copernicus Sentinel data" |
| [Landsat 8 and 9](https://www.usgs.gov/landsat-missions) (USGS Collection 2 Level-2), via [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/) | Recent satellite imagery near each location, between Sentinel-2's passes (cached by the server) | U.S. public domain; credit requested: "Landsat imagery courtesy of the U.S. Geological Survey" |
| [NASA GIBS](https://earthdata.nasa.gov/gibs) | Daily VIIRS and 30 m HLS satellite imagery (cached by the server); GOES-West GeoColor cloud imagery (NOAA, CIRA) for the map | NASA open data, no restrictions; credit NASA (and NOAA/CIRA for GeoColor) |
| [Mapterhorn](https://mapterhorn.com/attribution/) | Elevation: 3D terrain, hill shading, slope, aspect, contours (from USGS 3DEP, NRCan HRDEM, Copernicus GLO-30 and others) | Open data; each source under its own licence, listed by Mapterhorn |
| [Mapzen terrain tiles on AWS](https://registry.opendata.aws/terrain-tiles/) | Backup elevation | Various open licences, see the registry |
| [MapLibre demo tiles](https://demotiles.maplibre.org/) | Map label fonts (cached by the server) | See the MapLibre project |
| [Natural Earth](https://www.naturalearthdata.com/) | The US and Canada outlines for forecasts anywhere (`config/borders.geojson`, simplified); the coasts over the map's pressure layer and where its colours are lighter over land (`config/coastline.geojson`, `config/land.geojson`, simplified) | Public domain |

## Software

Snow Watch's own code is MIT licensed (see [LICENSE](LICENSE)). It is built on
open-source packages, each under its own licence; the full lists are in
`backend/uv.lock` and `frontend/package-lock.json`. The main ones:

| Package | Licence |
|---|---|
| FastAPI, Pydantic, APScheduler, PyYAML, gribberish | MIT |
| Uvicorn, httpx, NumPy | BSD-3-Clause |
| Pillow | MIT-CMU |
| pywebpush, py-vapid | MPL-2.0 |
| tzdata | Apache-2.0 |
| Svelte, SvelteKit | MIT |
| MapLibre GL JS, maplibre-contour | BSD-3-Clause |
| Leaflet | BSD-2-Clause |
| d3-array, d3-scale, d3-shape, d3-time-format | ISC |
| Inter and Manrope fonts (via Fontsource) | SIL Open Font License 1.1 |

### Optional: the Open-Meteo server

With the compose profile `openmeteo`, Snow Watch also runs
[Open-Meteo's server](https://github.com/open-meteo/open-meteo)
(`ghcr.io/open-meteo/open-meteo`, pinned by digest in `docker-compose.yml`) as a separate
container. It is licensed AGPL-3.0; Snow Watch runs the published image unmodified and
talks to it only over HTTP, so its own code stays MIT. The source of the exact version
is linked from the image's labels (`org.opencontainers.image.revision`). The weather
data it reads is Open-Meteo's, CC BY 4.0, credited above.

With the compose profile `ensembles`, the same image also downloads ensemble forecasts
straight from their publishers into that server:

| Source | Used for | Terms |
|---|---|---|
| [NOAA GEFS](https://registry.opendata.aws/noaa-gefs/) (NOAA Open Data Dissemination on AWS) | GEFS ensemble members; its ensemble-average sea-level pressure to 35 days | US public domain |
| [NOAA CFS](https://registry.opendata.aws/noaa-cfs/) (NOAA Open Data Dissemination on AWS) | Sea-level pressure from 35 to 60 days (four runs averaged) | US public domain |
| [ECMWF open data](https://www.ecmwf.int/en/forecasts/datasets/open-data) | ECMWF ENS ensemble members | CC BY 4.0; credit ECMWF |
| [Environment and Climate Change Canada](https://eccc-msc.github.io/open-data/) | GEPS ensemble members | Open Government Licence – Canada |
