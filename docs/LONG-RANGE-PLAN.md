# Snow Watch: the long range on the map (ECMWF's weeks and months)

Status: **milestones 1, 2 and 6 built** (Snow and Pattern from EC46; SEAS5's months and the
Temperature, Precipitation and Pressure views, 6 Dec 2026; NMME's models beside SEAS5 on
the months, with CPC's outlooks and the ENSO status in words, 7 Dec 2026; milestone 3
next). Every install gets the layer, the
self-hosted ones at full detail and the public ones at 2° every other day; Snow and
Pattern come first; nothing that needs an account (so no Copernicus C3S). See
"Decisions". Every number and picture here comes from real runs, probed on 5 Dec 2026:
ECMWF's extended-range ensemble (EC46) of 5 Dec, its seasonal ensemble (SEAS5) of 1 Dec,
and NOAA's GEFS of 5 Dec. NOAA's Climate Prediction Center was probed on 7 Dec 2026: see
"NOAA's Climate Prediction Center" (its North American Multi-Model Ensemble stands in
for C3S; its official outlooks are not worth a layer of their own).

## The question

ECMWF's open charts ([charts.ecmwf.int], Range: *Long (Months)* and *Seasonal*) show where
the next weeks and months lean, worldwide. Can Snow Watch gather that data and draw it
on its own map?

**Yes.** The charts themselves can't be laid on the map: they're finished pictures, in
ECMWF's projections and colours. But since 1 October 2025 the data behind them is open
(CC BY 4.0). Open-Meteo keeps it as gridded open data on AWS and serves it by point, the
way Snow Watch already gets its forecasts and ensembles. Your pinned self-hosted
Open-Meteo server already answers for it (tested below), so a whole map costs nothing on
the public API.

[charts.ecmwf.int]: https://charts.ecmwf.int/?facets=%7B%22Range%22%3A%5B%22Long%20%28Months%29%22%2C%22Seasonal%22%5D%7D

What those charts are, from the open-charts API's product list (355 products):

| ECMWF chart family | Model | What it shows |
|---|---|---|
| Sub-seasonal "Weekly mean anomalies": 2 m temperature, precipitation, sea-level pressure, 500 hPa height, winds | EC46 (IFS ensemble, 46 days, 101 members, daily) | each week's average against the usual for that week |
| "Probability of weekly anomaly > 0" | EC46 | the chance a week is warmer, wetter or higher pressure than usual |
| EFI and SOT, sub-seasonal | EC46 | how far the ensemble sits outside its own climate (a week of unusual extremes) |
| Weekly terciles, weather regimes, MJO, stratosphere (10 hPa) | EC46 | indices and regimes, mostly for Europe and the tropics |
| (Experimental) AIFS Sub-seasonal, same families | ECMWF's AI model | the same charts from the machine-learning model |
| Seasonal "standard" anomalies: 2 m temperature, precipitation, sea-level pressure, SST, 850 hPa temperature, 500 hPa height | SEAS5 (51 members, 7 months, monthly) | each month's average against the usual |
| Seasonal skill (ROC, ACC, reliability) | SEAS5 | where the seasonal forecast has done well in the past |

## What the data is, and where (probed 5 Dec 2026)

| Source | What | Reach | Grid | Updated | Access |
|---|---|---|---|---|---|
| **EC46 weekly** (Open-Meteo `ecmwf_ec46_weekly`) | Weekly means and anomalies: 2 m temperature (and its 6-hourly max and min), precipitation, **snowfall (water)**, **sea-level pressure**, **10 m and 100 m wind (u, v)**, cloud, sunshine, dew point, snow depth (water), SST, soil temperature, water vapour. **Chances**: anomaly > 0 for temperature, precipitation and pressure; temperature anomaly beyond ±1 and ±2 K; precipitation anomaly above 10 and 20 mm. **EFI and SOT** for temperature and precipitation | 6 weeks, Monday to Sunday (5 Dec run: 7 Dec – 17 Jan) | O320 reduced Gaussian (~36 km) | daily; the 00 UTC run was ready at 20:04 UTC | `/v1/seasonal?models=ecmwf_ec46&weekly=…`, no key |
| **SEAS5 monthly** (`ecmwf_seas5_monthly`) | Monthly means and anomalies: the same weather (no chances), plus sea ice, soil moisture, runoff | 7 months (1 Dec run: Dec – Jun) | O320 | monthly; the 1 Dec run was ready on 5 Dec, 12:06 UTC | `/v1/seasonal?models=ecmwf_seas5&monthly=…`, no key |
| EC46 and SEAS5 members | 50 members each, 6-hourly and daily | 46 days, 7 months | O320 | as above | `/v1/seasonal?…&daily=…` (for a location's own chances) |
| ECMWF's own open-data portal (data.ecmwf.int) | Only the medium range (IFS 0.25° and 0.1°, AIFS); no extended or seasonal | | | | not useful here |
| **Copernicus C3S multi-system seasonal** (Climate Data Store) | Monthly anomalies from up to 9 systems: ECMWF, Met Office, Météo-France, DWD, CMCC (the European ones), NCEP, JMA, ECCC, BoM | 6 months | 1° | monthly, the 6th (ECMWF) and 10th (the rest), 12 UTC | free, but needs a CDS account and API token; not probed |
| Already in Snow Watch: GEFS 35-day ensemble average, CFS (`outlook.py`) | Sea-level pressure only | 35 days, then 60 | 1° | daily | already downloaded |

Units, as served: anomalies of temperature in K (= °C), of precipitation and snowfall in
mm of water over the week or month, of pressure in hPa, of wind in km/h; chances in %;
EFI and SOT unitless. **"Usual" is the model's own climate**: ECMWF re-runs the same
forecast for the past 20 years and compares with that, which takes out the model's own
biases. So `usual = mean − anomaly`, and "% of usual" is `mean / (mean − anomaly)`.

The gridded files and the API agree to the digit: at Whistler's cell (49.88° N, 123.06° W)
both give week anomalies of +3.5, +3.6, +1.6, +2.0, +2.0, +1.5 K for 7 Dec – 17 Jan.

## Getting whole maps

A map needs a field, not a point. Three ways were tried:

1. **Many points per request to Open-Meteo's seasonal API** (recommended). A request
   carries many points: 120 from the public API answered in 1.1 s, and 1,000 at a time
   (by POST) from the self-hosted server.
   - **With the self-hosted server** (`OPEN_METEO_URL`, the home install): the pinned
     image (`sha256:bf94e8b…`) serves `/v1/seasonal` for both `ecmwf_ec46` (weekly)
     and `ecmwf_seas5` (monthly), reading the same AWS files as it does for forecasts.
     Run here: **a 1° grid over the North Pacific and western North America (4,641
     points, 10 fields, 6 weeks) took 141 s and 121 MB of downloads cold, 1.4 s warm**,
     with the server at 24 MB of memory. One new run a day means about 2½ minutes and
     ~120 MB a day. A 0.5° grid costs the same downloads (the files are the same) and
     4× the points.
   - **On the public API** each point counts as a call, times the weeks over two
     (Snow Watch's own `estimate_weight`): 6 weeks ≈ 3 calls a point. The map box
     (`map.region`, 31–57° N, 134–102° W) at 2° is 238 points ≈ 714 a day, or ~360 if
     refreshed every other day (week 3 onwards changes slowly). At 1° it would be
     ~2,670, too much beside 25 locations. SEAS5's months (7 months ≈ 15 calls a point)
     once a month: ~3,600 once, spread over a few days.
2. **Reading Open-Meteo's files directly** with its `omfiles` library: one file per
   field and the whole world in it (9–37 MB for EC46, all 6 weeks; 6–19 MB for SEAS5),
   the fastest route, and how the pictures here were made. But **`omfiles` is GPL-2.0
   only**, and Snow Watch is MIT and keeps Open-Meteo's AGPL code in its own container,
   unmodified. So not inside `api` or `worker` unless the owner chooses that (a
   separate container would also do). Writing our own reader for its compression isn't
   worth it.
3. **The pictures from ECMWF's open-charts API** (PNG and SVG, CC BY 4.0): fixed
   projections, colours and areas. Good as an "ECMWF's own chart" link from the layer's
   info panel, not as a layer.

## Principles

1. **Against the usual, never amounts.** "Snowier than usual", "milder than usual", in
   words and colour. Not inches in week 4: the weekly average of 50 members is a
   pattern, not a storm.
2. **Uncertainty you can see.** Where ECMWF gives a chance (temperature, precipitation,
   pressure), the colour is as strong as the ensemble is sure: faded where its chance
   of above-usual is near 50 %, full where it's near 0 or 100 %.
3. **Say what it is.** Every frame names the model, the run, the week or month, and that
   "usual" is the model's own past 20 years.
4. **The pattern, not the mountain.** The cells are ~36 km. A tap gives the cell's
   numbers in words ("this area"), never a mountain's snow.
5. **Hand over from the forecast.** The 16-day forecast covers weeks 1 and 2 in detail;
   the layer opens at week 3, where the forecast ends, as the Pressure layer hands over
   from GFS to GEFS.
6. **No keys or accounts.** Everything here is open and keyless.

## Design: a "Long range" map layer

One more weather choice, after Pressure: **Long range**. Like Wind's "Gust / Ridge", a
small switch picks the view: **Snow** (default), **Pattern**, **Temperature**,
**Precipitation**, **Pressure**.

**Timeline.** Six weekly stops, then monthly stops: `W1 W2 W3 W4 W5 W6 │ Feb Mar Apr May
Jun`. Each label is the week ("Dec 21–27 · week 3 · ECMWF EC46") or the month ("February
· ECMWF SEAS5"). A SEAS5 month that EC46's weeks cover for more than half is left out
(with the 5 Dec run, December and January), so the slider never shows two answers for
the same days. The frames past week 2 carry the timeline's "less certain" mark, as the
forecast's do past 10 days.

**Pictures.** Drawn by the worker like the Pressure layer's: a box of their own
(western North America and the North Pacific, or the world like `map.pressure_region`),
Mercator rows, listed in the same index, and a probe per frame (anomaly, chance, usual)
for tap-for-numbers. The colours live in `palette.py` and `weather.ts`, kept in step.

**Tap.** "Dec 21–27, this area (ECMWF's 46-day forecast): snowfall about 94 % of usual.
Temperature +0.6 °C, a 71 % chance of milder than usual. Sea-level pressure 3.8 hPa below
usual."

### Snow: snowfall against the usual

The members' average snowfall (water) as % of the usual for that week; land only, and
blank where little snow usually falls (under 3 mm of water a week). The 5 Dec run: a
snowy week of 7 Dec across interior BC and the Columbia Mountains (Revelstoke's cell
203 %, Whistler's 200 %), then near or below usual from week 3, while the Southwest turns
snowier than usual.

<img src="images/long-range-snow.webp" alt="Six weekly maps of western North America: snowfall as % of usual, snowier in blue, less in brown" width="800">

### Pattern: colder or milder, wetter or drier

The creative one, made for skiers. Temperature and precipitation together, in nine
colours: **cold and wet (snowy)** deep blue, colder sky blue, cold and dry purple; wetter
green, drier orange; **wet but mild (a high snow line)** dark green, milder yellow, warm
and dry red. (Until 8 Dec 2026 one step from usual was a lighter shade of the two-step
colour, which made colder, wetter and cold-and-dry hard to tell apart; the eight are now
chosen to be at least 19 apart to the eye and 10 for colour-blind readers, OKLab ×100,
and the key groups them by temperature.) Thresholds:
±0.75 °C and ±15 % of usual precipitation; the colour fades with the ensemble's chances.
It says *why* a week is snowy or not: on 5 Dec, the coast from Washington to Alaska is
teal (wet but mild) every week, interior Canada milder and drier from week 3, and the
Southwest cold and wet from week 4.

<img src="images/long-range-pattern.webp" alt="Six weekly maps: the nine-colour storm pattern, teal wet-but-mild along the Pacific coast, orange milder and drier inland" width="800">

### Temperature and Precipitation

The anomaly in °C (°F) and the precipitation as % of usual, each faded by ECMWF's
chance of above-usual. (The temperature view is drawn by the same script; it isn't
shown here to keep the page short.)

### Pressure: where the storm track leans

Sea-level pressure against the usual, with lines every 2 hPa (dashed below usual), and
arrows for the extra 10 m wind: the flow the anomaly adds. It complements the Pressure
layer, which shows the pressure itself (GFS, then GEFS to 35 days and CFS to 60): that
says where the highs and lows are; this says where pressure is lower or higher than
usual, which is what steers storms week after week. On 5 Dec: a deep low against the
usual over the Gulf of Alaska and Bering Sea in week 2 (−12 hPa), and extra westerly flow
into BC and Washington.

<img src="images/long-range-pressure.webp" alt="Three weekly maps: sea-level pressure anomaly in blue and red with dashed lines and wind arrows" width="800">

### Months: the season

From SEAS5, each month against its usual, for the same views (no chances: SEAS5's monthly
files have none, so no fading). The 1 Dec run favours a milder winter than usual across
Canada and the Northwest (+1 to +3 °C), less snow than usual on the coast from BC to
Washington, and more than usual in the southern Rockies and the Southwest.

<img src="images/long-range-season.webp" alt="January to March: snowfall % of usual (top row) and temperature anomaly (bottom row)" width="800">

## Beyond the map: each location's long range

The same data for a point, as a block on the **Calendar** (which already shows storm
cycles across every location) and a short card on a location's page: six weeks, then the
months, snowfall % of usual as the colour, with the temperature anomaly and its chance.
EC46 once a day (~3 public calls a location) and SEAS5 once a month (~15), or free on
the self-hosted server. Worded as the area's pattern, like the map.

<img src="images/long-range-locations.png" alt="A table: the six starting locations by week and month, cells coloured by snowfall % of usual" width="800">

The members are there too (50 for each model, daily), so a location could get its own
chances ("a 70 % chance of a snowier than usual week") without leaning on ECMWF's maps.

## Gathering the models: a consensus

The app's habit is a consensus with its disagreements shown. Three steps, cheapest first:

**A. ECMWF and NOAA on the pressure, weeks 3–5 (no key, nothing new to download).** The
worker already keeps GEFS's 35-day ensemble average (`data/outlook/`). GEFS has no
"usual" of its own there, but ECMWF gives one: `pressure_msl_mean − pressure_msl_anomaly`
is ECMWF's usual for that week. GEFS's average less that is NOAA's anomaly on the same
footing. Tried on the 5 Dec runs:

| Week | Correlation, NOAA vs ECMWF anomaly | Mean difference | Same sign (both beyond ±1 hPa) | Opposite |
|---|---|---|---|---|
| 3 (21–27 Dec) | 0.88 | +0.4 hPa | 82 % of the map | 3 % |
| 4 (28 Dec – 3 Jan) | 0.68 | +1.3 hPa | 66 % | 10 % |
| 5 (4–10 Jan) | 0.74 | +1.6 hPa | 63 % | 5 % |

Both put a low against the usual over the Gulf of Alaska in each week, NOAA's larger. The
map would show their average where they agree, grey where they split, and each model's
lines:

<img src="images/long-range-consensus.webp" alt="Three weekly maps: where ECMWF and NOAA agree on the pressure anomaly, coloured; where they split, grey; each model's lines drawn" width="800">

Caveats: the two models' own climates differ, which shows as a growing offset (+0.4 to
+1.6 hPa; remove the map-wide mean difference before comparing), and sea-level pressure
over high terrain is extrapolated differently by each model, so NOAA's lines are noisy
over the Rockies (smooth them, or leave land above ~1,500 m out). The same trick puts
CFS's days 36–60 beside SEAS5's months.

**B. The European seasonal models together (not planned: needs an account).**
Copernicus C3S gathers the monthly anomalies of up to nine systems, five of them European
(ECMWF, Met Office, Météo-France, DWD, CMCC), each against its own past forecasts: their
average and how many agree on the sign ("7 of 9 systems: milder than usual") would suit
the month frames. But its Climate Data Store needs an account and a token, and the owner
wants nothing that does (6 Dec 2026). Worth another look if C3S or Open-Meteo ever serve
it without one. **NOAA's NMME does the same job without an account**: four North
American systems beside SEAS5 make five (see "NOAA's Climate Prediction Center").

**C. ECMWF's AI model (watch).** AIFS Sub-seasonal is on ECMWF's charts (marked
experimental) but not in Open-Meteo's data yet. When it is, a second ECMWF opinion for
weeks 1–6, in the same consensus.

## NOAA's Climate Prediction Center (probed 7 Dec 2026)

NOAA's Climate Prediction Center ([cpc.ncep.noaa.gov]) publishes the US's official
outlooks from 6 days to a year ahead, and the data behind several of them. Could they
fit within the Long range layer, or make another layer? Every file below was downloaded
and read on 7 Dec 2026. All of it is free, needs no key and comes from
`ftp.cpc.ncep.noaa.gov` over HTTPS.

[cpc.ncep.noaa.gov]: https://www.cpc.ncep.noaa.gov

### What CPC publishes, and in what form

| Product | What | Reach | Covers | Form | Updated |
|---|---|---|---|---|---|
| **6–10 and 8–14 day outlooks** (`GIS/us_tempprcpfcst/{610,814}{temp,prcp}_latest.zip`) | The chance that temperature, and separately precipitation, falls in the upper, middle or lower third of the 1991–2020 record ("above / near / below normal"), drawn by forecasters | days 6–10, 8–14 | **the US only**: the lower 48 to 49.4° N, Alaska and Hawaii, cut at the border | polygons (shapefile and KML), ~3.3 MB a zip, 12–25 polygons with the coastline in full detail | daily |
| **Week 3–4 outlook** (`wk34{temp,prcp}_latest.zip`) | the same, over two weeks, with "EC" (equal chances) where there's no lean | days 15–28 | the US only | polygons | Fridays (4 Dec issue: 19 Dec – 1 Jan) |
| **Monthly and seasonal outlooks** (`monthupd_*`, `seas{temp,prcp}_latest.zip`) | the same, for next month and for 13 overlapping three-month seasons | to ~13 months | the US only | polygons (13 per zip, 50 MB) | third Thursday (19 Nov), the month updated on its last day (30 Nov) |
| **Hazards outlook** (`GIS/us_hazards/Snowprob_D8-14_latest.zip`, also days 3–7) | areas of "slight / moderate / high risk of heavy snow", and of heat, wind, rain | days 3–7, 8–14 | the US only | a few polygons (~5 KB), **in a Lambert projection in metres**, not degrees | daily (7 Dec: slight risk 15–18 Dec in the East and 17–21 Dec in the West) |
| **NMME** (North American Multi-Model Ensemble; `NMME/realtime_anom/ENSMEAN/<YYYYMM>0800/`, `GIS/nmme/`) | each seasonal model's members averaged, against its own past forecasts (anomalies), for 2 m temperature, precipitation and sea temperature; also tercile chances for all the models together | **9 months** (the Dec run: Dec – Aug) | **the whole world, 1°** | netCDF-3 per model and field (2.3 MB); GeoTIFFs of the models together | monthly, about the 8th (the Dec run was there on 7 Dec) |
| **Teleconnection indices** (`cwlinks/norm.daily.{ao,nao,pna,aao}.*.csv`) | the AO, NAO, PNA and AAO each day since 1950, and GEFS's 31 members' forecast of each | 15 days | indices | CSV | daily |
| **ENSO discussion** | El Niño / La Niña status and outlook, in words | ~9 months | the tropical Pacific | a web page | monthly, second Thursday |

NMME's current systems, from their newest runs on the server: NOAA's **CFSv2**,
Environment Canada's **CanESM5** and **GEM5.2-NEMO** (the two halves of CanSIPS), and
NCAR's **CCSM4** and **CESM1**: five, six with SEAS5. NASA's **GEOS5v2** has a December run
but wasn't in the averaged files on 7 Dec. GFDL's **SPEAR** stops at May 2026. NMME has no snowfall.

The 7 Dec ENSO discussion: an El Niño Advisory, "a strong-to-very strong El Niño likely
through January–March 2027" (Niño-3.4 at +2.5 °C). A strong El Niño is when a seasonal
forecast has the most to go on, so this winter the months are worth more than usual.

### The official outlooks: not a layer of their own

The outlook maps on CPC's home page (6–10 day, 8–14 day, week 3–4, months, seasons)
would add little as a map layer:

1. **They stop at the border.** Whistler, Revelstoke and Banff, three of the six
   starting locations, get nothing. So does most of the Long range layer's box
   (`long_range_local_region` reaches 72° N).
2. **They are drawn from the models the layer already shows.** CPC's forecasters start
   from GEFS, ECMWF's ensembles (EC46 among them), CFS and NMME. Outside the US the map
   would go blank, and inside it would mostly repeat what the layer already shows.
   Checked at the US starting locations against EC46's 7 Dec run:

   | | CPC (issued) | EC46 (7 Dec run) |
   |---|---|---|
   | Crystal, 15–21 Dec | temperature above 50 %, precipitation above 40 % | +2.4 °C (94 % milder), 63 % wetter (week of 14 Dec) |
   | Crystal, 19 Dec – 1 Jan | temperature above 33 %, precipitation EC (4 Dec) | +0.1 and +0.4 °C (59 %, 63 %); 42 %, 30 % wetter |
   | Rainy Pass, 13–17 Dec | temperature above 60 %, precipitation above 50 % | +2.6 °C (95 %), 70 % wetter (week of 14 Dec) |
   | Summit County CO, 19 Dec – 1 Jan | temperature below 33 %, precipitation EC (4 Dec) | −0.9 and −1.1 °C (35 %, 38 % milder) |
   | Tahoe, 19 Dec – 1 Jan | temperature EC, precipitation above 33 % (4 Dec) | −2.0 and −1.2 °C (12 %, 34 %); 50 %, 31 % wetter |

   They say the same thing, and EC46 says more: the size of the anomaly, week by
   week, and snowfall. (The week 3–4 outlook is three days older than EC46's run, which
   explains part of the gap at Tahoe.)
3. **They are coarser.** Each says which third is favoured, in steps of 33, 40, 50, 60,
   70 %, for temperature and precipitation separately. They give no amounts, no size of
   anomaly and no snow. The Pattern view already combines the two, and the Snow view
   says what neither of them can.
4. **The 6–10 and 8–14 day outlooks overlap the 16-day forecast**, which the app
   already shows in detail; the layer opens at week 3 on purpose.

Where they would add something is in words, as a second, human opinion for a US
location: "NOAA's forecasters: a 40 % chance of a milder than usual 19 Dec – 1 Jan".
That would mean a point-in-polygon test on six small files a day, and a line on the
location's long-range card (milestone 3). It is optional, US only, and needs no new
dependency: shapefiles are simple to read, but a reader would be ours to write and test.
The heavy-snow risk areas could go there too ("NOAA: a slight risk of heavy snow,
17–21 Dec"), once reprojected from their Lambert metres.

### NMME: the seasonal consensus, worth adding

NMME is what "B" above wanted from C3S: several seasonal systems, each against its own
past forecasts, gridded, worldwide, and **without an account**. It is on the same footing
as SEAS5 (anomalies against each model's own climate) and on CFS's 1° grid in
`outlook.py`. With SEAS5 that makes five systems: ECMWF's, NOAA's, NCAR's and Canada's
two. The month frames could then say "4 of 5 systems: milder than usual" and turn grey
where they split, as "A" does for the pressure.

The four systems' December runs, against SEAS5's 1 Dec run (Open-Meteo, nearest cell),
in °C and mm over the month:

| | Temperature: CFSv2, CanESM5, GEM5.2, CESM1 (their average) | SEAS5 | Precipitation: the same four (average) | SEAS5 | SEAS5 snowfall |
|---|---|---|---|---|---|
| Crystal, Jan | +1.1 +2.7 +1.2 +1.5 (+1.6) | +1.3 | −6 −10 +26 −36 (−7) | −4 | 94 % of usual |
| Whistler, Jan | +1.2 +2.9 +0.9 +1.0 (+1.5) | +2.1 | −12 −3 +50 −4 (+8) | +24 | 110 % |
| Whistler, Feb | +0.1 +3.2 +0.4 +1.1 (+1.2) | +1.6 | −21 +4 −29 +20 (−7) | +13 | 108 % |
| Revelstoke, Jan | +1.7 +2.3 +1.0 +0.6 (+1.4) | +2.0 | −23 −12 −8 −43 (−22) | −14 | 85 % |
| Banff, Feb | +0.3 +2.6 +0.9 +0.4 (+1.1) | +2.4 | −7 −3 −13 −3 (−6) | −8 | 70 % |
| Tahoe, Feb | −1.2 +0.8 −1.1 −0.6 (−0.5) | −0.4 | +69 +25 +2 +124 (+55) | +61 | 150 % |
| Summit County CO, Feb | −0.6 −1.2 −1.1 −0.7 (−0.9) | −0.2 | +15 +7 −2 +13 (+8) | +1 | 104 % |

What it shows:

- **They agree on the El Niño winter**: milder in the Northwest and BC, drier in
  interior BC and Alberta (all five drier at Revelstoke and Banff), wetter in California
  (Tahoe +55 mm in February on average, SEAS5 +61). That backs SEAS5's months with four
  other systems.
- **One system runs warm**: CanESM5 is 2–3 °C above usual in the Northwest where the
  others are 0–1.5. Shown on its own, that model would mislead; in a consensus it is one
  vote of five, and the map can say so.
- **Precipitation is where they split.** Whistler's January runs from −12 to +50 mm.
  Over the map's box all four agree on the sign of the temperature anomaly (beyond
  ±0.25 °C) on 55 %, 40 % and 58 % of the box for January, February and March, but on
  precipitation (beyond ±0.2 mm a day) on only 39 %, 21 % and 22 %. A consensus view is
  where that uncertainty shows, which suits the app's habit.

Limits: **no snowfall**, so the Snow view stays SEAS5's alone; the consensus belongs on
the Temperature and Precipitation views, and could fade the Pattern view's months
(which have no chances today) by how many systems agree. 1° against SEAS5's 0.5°, the
pattern rather than the mountain, as the layer already says. Once a month.

Cost: the four systems' averaged temperature and precipitation are 8 files of 2.3 MB,
about **19 MB once a month**, the whole world, kept as tenths over the layer's box like
`outlook.py`. No public Open-Meteo calls. The files are classic netCDF-3 (`CDF\x01`),
which a small NumPy reader can parse without a new dependency (scipy, which reads it,
isn't one of ours). The run's months are in `target`, "months since 1960-01": 803 is
December 2026.

Licence: NOAA's data is US public domain; the Canadian systems are Environment and
Climate Change Canada's (Open Government Licence – Canada, credit ECCC) and CESM1's are
NCAR's. Confirm each system's terms, and give its credit in `THIRD_PARTY_NOTICES.md`,
before shipping.

### Smaller pieces, in words

- **ENSO**: one line in the layer's info panel while an El Niño or La Niña is on, from
  CPC's monthly status ("A strong El Niño: El Niño winters usually lean milder and drier
  in the Northwest and BC, wetter in California and the Southwest"). It says why the
  months lean the way they do.
- **Teleconnections** (PNA, AO, NAO): GEFS's 15-day forecasts of each are there per
  member, enough for a small plume. The PNA matters most in the West (a positive PNA
  means a ridge and dry weather). They sit inside the forecast's 16 days, though, and
  would be for the keenest readers. Not now.

### Recommendation

1. **No separate layer for CPC's official outlooks.** They stop at the border, they
   repeat EC46 in coarser terms, and two of the four overlap the forecast.
2. **Add NMME as "Consensus B"** (a new milestone after 4): the month frames'
   Temperature and Precipitation views show the five systems' average and how many agree,
   grey where they split; a tap lists each system.
3. Optional, with the location card (milestone 3): **CPC's call in words** for US
   locations (8–14 day, week 3–4, heavy-snow risk), and the **ENSO line** in the info
   panel. Built ahead of the card, in the map's tap (see milestone 6).

## How far to trust it

- Weeks 3–4 have some skill for temperature, less for precipitation; past week 4, and
  for the months, mostly where something large drives the pattern (El Niño or La Niña, a
  warm ocean). The fading by chance carries part of this; the info panel says the rest.
- ECMWF publishes skill maps for SEAS5 (ROC, ACC; links, not layers).
- Snow Watch's own: keep each run's weekly fields (a small file a run) and, after a
  season, score them against what happened, as `verify.py` and `calibrate.py` do for the
  forecast: "how the long range has done here". Open-Meteo's files can't be used for
  this: each past week keeps only the newest forecast for it (a short lead), not what
  week 3 said.

## Fitting with the pressure and wind work

- The **Pressure** layer stays the view of the pressure itself (GFS → GEFS → CFS); Long
  range's Pressure view is the anomaly. Each frame's info panel links to the other for
  the same days.
- EC46 has the weekly **wind anomaly** at 10 m and 100 m (u, v): "windier than usual"
  weeks, or arrows on the Pressure view as above. Nothing here changes the short-range
  wind layers.
- Reused machinery: the layer's own box and size in the index (`pressure_region`),
  isobars.py's lines and labels (for the anomaly lines), probes, the "less certain" mark.

## Cost

- **Downloads:** with the self-hosted server, ~120 MB a day for 10 EC46 fields at once
  (the server's block cache keeps them), ~60 MB a month for SEAS5. On the public API,
  only the answers (under 1 MB a day).
- **Public calls:** none with the self-hosted server; otherwise as in "Getting whole
  maps" (~360–714 a day for the map at 2°, ~75 a day for 25 locations' cards).
- **Disk:** six weeks and seven months of a few fields at 0.5° over the box, as tenths
  in an `.npz` like `outlook.py`'s: ~0.3 MB for the map's box. With a self-hosted server
  the layer covers a wider box (`map.long_range_local_region`, 15–72° N, 170–50° W:
  about 8 times the points): measured 6 Dec 2026, 1.1 MB for an EC46 run and 0.7 MB for
  a SEAS5 run (two of each kept, ~4 MB), ~18 MB of pictures at 2048 px, and ~4 minutes
  to fetch both runs. The server's block cache is a fixed file
  (`OPEN_METEO_CACHE_SIZE`), so it doesn't grow.
- **CPU:** a grid request and a few dozen pictures a day; small beside the Pressure
  layer.

## Milestones (proposed)

1. **Snow and Pattern from EC46.** `snowwatch/longrange.py` (the grid request, through
   `http.py`'s routing to the self-hosted server and the public budget; an `.npz` per
   run), a `longrange` job in `layers.py`, the layer, its switch, legend, tap and info
   panel. On for every install: with a self-hosted server at 0.5° over the box, daily;
   on the public API at 2° over the map's box every other day, counted in the budget.
   `map.long_range` in forecast.yaml (true by default) to turn it off.
   A canned-response test for the source and its failure paths.
   *Built:* `snowwatch/longrange.py` reads EC46's meta.json, then asks for the run's
   whole weeks (Monday to Sunday, from the first Monday on) in batches of 200 points,
   checking each answer has the points and weeks asked for; a failed run waits an hour
   (six on the public API) before it is tried again, and a self-hosted server that
   fails is not covered by the public API (its 3,445 points would cost ~10,000 calls).
   The public grid over the map's box is 255 points: ~765 calls a fetch, set aside in
   the daily budget as ~380 a day. The pictures are 720 px wide on the region's box,
   one a week for each view (`ls…`/`lp…` WebP), dropped as their week ends; a tap
   reads the file itself (`long_range` in `GET /api/map/point`).
2. **Months from SEAS5**, and the Temperature, Precipitation and Pressure views (with
   the wind arrows).
   *Built:* `longrange.py` now has a spec per system (EC46's weeks, SEAS5's months; the
   same fields, SEAS5's without chances) and EC46 also asks for the 10 m wind's
   anomaly (still 3 calls a point: ten fields). SEAS5's months start at the run's month
   + 2, December's and January's days being EC46's: five for the 1 Dec run (February to
   June). With a self-hosted server they come whole with each run; on the public API a
   month a day, only on a day nothing else of the layer's went there (EC46 every other
   day), into a part file that becomes the run once whole: the 255 public points cost
   ~565 calls for a 31-day month, and the daily reserve is now ~480. The map shows a
   month only if most of its days are neither past nor in EC46's weeks, so the slider
   never has two answers for the same days. Each view's frames are the weeks then the
   months (`lt…`, `lw…`, `lm…` WebP beside `ls…` and `lp…`), a month spanning its days;
   the Pressure view's frames carry their lines (isobars.py every 2 hPa, without the 0
   line or highs and lows) and their wind as a vectors file on the grid itself, to
   tenths of a km/h. On the map the lines below usual are dashed and the labels signed,
   and the arrows start at 1 km/h and reach full size at 8. A tap adds a "Months ahead"
   row. Weeks fade with the members' sureness; months, which have none, are drawn at
   one strength (0.6 of the way). The key moved from beside the slider's switch, where a
   3×3 grid of swatches explained nothing on a phone, to a box at the map's top right
   (`Legend.svelte`, with the terrain key): every colour of the view in words, what
   fainter colours mean, the lines and arrows, folding away to its title.
3. **Each location's long range**: the Calendar block and the location card.
4. **Consensus A**: ECMWF and NOAA on the pressure, weeks 3–5.
5. **Keep and score**: each run's weekly fields kept, scored after a season.
6. **Consensus B from NMME** (built 7 Dec 2026): the month frames' Temperature,
   Precipitation and Pattern views show SEAS5 and NMME's systems together (six in
   December: SEAS5, CFSv2, CanESM5, GEM5.2-NEMO, CCSM4, CESM1). The colour is their
   average, as strong as they agree: the share on the more common side (beyond 0.25 °C,
   or a tenth of a doubling of the usual for rain and snow), fading to clear where they
   split; with fewer than three, SEAS5's own month at its one strength. Snow and
   Pressure stay SEAS5's (NMME has neither). The slider says "6 models · in 2 months",
   the info panel names each, and a tap gives their average and how many lean each way
   (`systems` on each month in `long_range`). `nmme.py` reads the classic netCDF files
   with NumPy alone, monthly, about 35 MB. With it, from CPC (`cpc.py`): its 8–14 day
   and week 3–4 outlooks and heavy-snow risk in words in a tap in the US (`cpc` in
   `GET /api/map/point`), and the El Niño / La Niña status in the layer's info panel
   (`enso` in the index). The worker's `noaa_long_range` job asks hourly, each file with
   If-Modified-Since.
   **Over the ocean** (7 Dec 2026): NMME comes whole-world, so the months' Temp, Precip
   and Pattern reach over `map.long_range_ocean_region` (15° S – 72° N, 180° – 75° W by
   default) at no cost in calls. Past SEAS5's grid NMME's systems carry on alone; SEAS5
   fades out over its last 3° (`SEAS5_FADE_DEG`), so there's no seam. A layer's frames
   share one box (the map draws them on one canvas), so these views' weeks are drawn on
   it too, clear past EC46's grid, at 10 pixels a degree (~1050 × 1200 by default, ~15 KB
   a picture). The new **Sea temp** view (`longsst`) is NMME's `tmpsfc` against the
   usual, its months not yet over: the systems' average, as strong as they agree, on
   LONG_TEMP's colours; land is left clear by the app's coastlines and sea ice where the
   surface's own temperature is below 0 °C. It shows El Niño (+3.7 to +3.9 °C in the
   central Pacific in CFSv2 and CanESM5 for January) and the water off the coast.

## Decisions (6 Dec 2026)

1. **How to get the fields:** many points from Open-Meteo's API (no new dependency; not
   `omfiles`, which is GPL-2.0).
2. **Public installs get the layer too**: at 2° over the map's box, every other day
   (~360 public calls a day; ~480 with SEAS5's months), counted in the budget.
3. **Snow and Pattern first.**
4. **No accounts**, so no C3S consensus; the ECMWF and NOAA pressure check (A) needs
   none.
5. **The layer opens at week 3**, where the forecast ends.

## Licences and credit

ECMWF's data: CC BY 4.0 (credit "ECMWF"). Open-Meteo: CC BY 4.0, and its API's terms
(free for non-commercial use). NMME and CPC: US public domain from NOAA; NMME's systems
are credited to NOAA, NCAR and Environment and Climate Change Canada (ECCC's under its
Open Government Licence – Canada). Each built step adds its line to
`THIRD_PARTY_NOTICES.md`, and the layer's info panel names the source.

## How the pictures were made

A throwaway script, kept out of the repository because it reads Open-Meteo's files with
`omfiles` (GPL-2.0): for each point of a 0.5° grid it takes the nearest O320 cell, as the
API does (checked against the API above), and draws it in Mercator with the app's own
coastline, borders and land (`config/*.geojson`). The NOAA comparison used Snow Watch's
`outlook.py` to fetch GEFS's run. A built layer would draw from the API's answers
instead, the same numbers.
