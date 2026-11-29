# Snow Watch: past days on the forecast chart

Status: **planned** (29 Nov 2026), second revision after the owner's decisions. Nothing
built yet.

## Context

The use case: I'm going to Crystal on Saturday and need to pick skis. I want to see what
the weather **actually did** on Friday and Friday night, then what Saturday will bring,
in the forecast chart I already read.

**The owner's decisions** (29 Nov):

1. The chart still opens at *now*. The past is something you scroll back to on the
   timeline when you want it, and a setting can hide it altogether.
2. One stream of data, not two lines on the chart. The app picks and calculates
   behind the scenes and shows one value per hour.
3. No new keys or accounts.
4. The Observed tab stays as it is.
5. Every forecast gets it (saved locations and points tapped on the map), with the
   chart's existing timeline and wording. Different data per place is fine.
6. **It has to be true to reality.** The point is to report what actually happened
   wherever that's possible. A model's guess goes in only where nothing measured
   exists, and it's never passed off as measured.

**Rules this keeps** (`docs/REDESIGN.md`, `docs/ARCHITECTURE.md`, `docs/APP-NOTES-PLAN.md`):

- One y-axis per chart, and no mark outside the plot (tested). Works at 380 px.
- The API serves metric only; units are converted in the browser.
- Controls never move because of their own state or a neighbour's.
- **The default view doesn't change**: with the past available but not scrolled to, the
  chart, its scale and every number on the page match today's.

## The principle: measurements first, the model last

For each hour of the past, each variable comes from the best source that exists **for
that place**. Each source falls back to the next one on its own:

1. **Measured where you are**: a snow station near enough in distance and height.
2. **An analysis of observations**: gridded products that national weather services make
   from radar, gauges and weather stations, read at each band's own point and height.
3. **The model's estimate**: Open-Meteo's past hours. In the US these come from HRRR,
   which takes in observations every hour, so they're close to an analysis, but they're
   still a model.

Station and analysis are then **combined, not chosen between**. An analysis gets the
pattern right: where it fell and which hours. A station gets the amount right at one spot.
So the analysis at each band is scaled by how far it was off *at the station*.
Weather services make gauge-corrected radar the same way.

The source of each value is never lost. The chart draws one value, and the readout says
quietly where it came from (see "What changes on screen").

## The sources (all free, no keys; measured 28–29 Nov 2026)

| Source | Gives | Where | Size and delay | Status in the app |
|---|---|---|---|---|
| **Snow stations, hourly** (SNOTEL, BC pillows) | Snow water, depth, temperature; SNOTEL also the gauge's precipitation. No wind. | Points across the West | One small request per station; hourly | SNOTEL hourly is fetched every run but only `SNWD,TOBS`; `WTEQ,PREC` added to the same request (checked live: Crystal's station, Morse Lake, reports all four hourly). BC's hourly data is already in hand. The map's station list (`stations.py`) knows every station in the box. |
| **MRMS Multi-Sensor QPE, 1 h, Pass 2** (NOAA) | Precipitation each hour, 1 km, from radar corrected with gauges. In the western mountains, where radar can't see, it falls back to gauges spread by a precipitation climatology (Mountain Mapper). | US | 0.64 MB an hour, about 1 h late | New, from the same bucket as the map's radar (`noaa-mrms-pds`). `coverage.py` already reads MRMS radar quality |
| **URMA / RTMA 2.5 km** (NOAA) | Analysed temperature, dew point, wind, gusts, direction, cloud cover and visibility each hour, from every surface station, plus the grid's own terrain height | US | About 6 MB per field per hour, read by byte range from the `.idx`. RTMA within the hour; URMA (more observations) about 6 h later | New. The map's GRIB tools (`maps/grib.py`, `Net.range`) already read files like these |
| **CaPA** (Environment Canada): HRDPA 2.5 km where GeoMet offers it, else RDPA 10 km | 6 h precipitation from gauges and radar | Canada | A point query per band per 6 h window (GeoMet `GetFeatureInfo`; checked: `RDPA.6F_PR` answers in JSON) | New. GeoMet is already used by the map (`maps/geomet.py`) |
| **NOHRSC snowfall analysis** (NOAA) | 24 h snowfall from observers, stations and radar, ~4 km | US | Already on disk for the map | Used as a check on snow depth (below) |
| **The model's past hours** (the blend, `past_days=3`) | Everything, at every band | Everywhere | Already fetched | The last resort, and the only source of the freezing level |

**What's left to the model, and why.** The freezing level has no analysis of
observations that's free. Wind *on the ridges*: URMA's wind is analysed at its 2.5 km
cell's height, and surface stations sit low, so a summit band's wind keeps the model's
ridge wind, while base and mid take URMA's. In Canada temperature, wind and cloud have no
free hourly analysis, so the model gives them (HRDPS's first hours) unless a BC pillow
station gives the temperature.

**Why this matters** (fixture `live-20261128`, the storm of 25–26 Nov, Wed 6 PM to Thu
6 PM):

| | Water | New snow | Temperature |
|---|---|---|---|
| Morse Lake station, 1,646 m (measured) | 58 mm (gauge), 51 mm (pillow) | +13 cm depth | about 1 °C |
| Model, mid band 1,800 m | 39 mm | 22 cm | about −0.5 °C |

The model had a third too little water and was too cold, so it made fluffy snow out of a
storm that was dense and wet.

## What each kind of place gets

| | Precipitation | Temperature, dew point | Wind, gusts | Cloud | Snow depth |
|---|---|---|---|---|---|
| **US, with its own station** (Crystal, Snoqualmie, Rainy Pass …) | MRMS at each band × the station ratio | URMA + the station's bias | URMA (summit: model) | URMA | From water and wet-bulb; checked against the station's depth gain and NOHRSC |
| **US, no station of its own, or a point on the map** | MRMS × the ratio from the nearest usable station (below); else MRMS alone | URMA (+ the nearest station's bias) | URMA (summit: model) | URMA | As above, checked against NOHRSC |
| **Canada, with a BC pillow station** (Whistler …) | CaPA × the station ratio (pillow gain, snow hours only) | Model + the station's bias | Model | Model | As above, checked against the station's depth gain |
| **Canada, no station, or a point** | CaPA | Model | Model | Model | From water and temperature |
| **Outside every analysis** (rare; past each product's edge or outside the map box) | Model | Model | Model | Model | Model |

**Which station counts as "usable".** A saved location's own station first, then any
station from the map's list within 15 km and 500 m of height of the band. A point tapped
on the map finds one this way and fetches its last 3 days (one AWDB request, cached an
hour per station, shared by everyone looking nearby). Its weight fades with the height
difference: full within 300 m, none beyond 900 m. The backtest sets every one of these
numbers.

## How the one stream is made

A new pure module, `analysis/past.py`, takes, for each band and hour: the analyses at the
band's point, the analyses at the station's point, the station's readings, and the model.
It returns one corrected series per band, with the source of every value.

**Precipitation.** Over each period (day 06–18, night 18–06, as the forecast's periods
are), `k = measured at the station ÷ analysis at the station's cell`, clamped to 0.5–2. It
applies only when either side has at least 2 mm. Then each hour of the band's analysis is
multiplied by `k`, faded by height. The measured water is the larger of the gauge's catch
and the pillow's gain (as `calibrate.py` counts it), because gauges catch too little snow
in wind. Where there's no analysis, the base is the model and the same ratio applies. If
the station caught a storm that the base missed (≥ 3 mm against under 0.5 mm), the
measured water is added, shaped by the hours the gauge or pillow rose.

**Temperature.** The analysis at the band is moved from its grid cell's height to the
band's height, using the lapse rate between the model's own bands at that hour (not a
fixed 6.5 °C/km). Then the station's bias over the period (station − analysis at its
cell, clamped ±3 °C) is added, faded by height. Wet-bulb comes from the corrected
temperature and URMA's dew point.

**Snow or rain, and depth.** The existing physics: phase by wet-bulb (`precip_type`),
depth by the temperature ratio bands (`depth_method`). Then two checks against snow
that was actually *measured on the ground*:

- Where the station is within 300 m of the band and its smoothed depth gained 2 cm or
  more in a period, the band's new snow for that period is set to the station's depth
  gain, scaled by the band's water against the station's. Depth on the ground is what
  you ski.
- NOHRSC's 24 h snowfall at the band: if the computed snow is more than twice NOHRSC's
  or less than half, and no station settled it, the period's snow ratio is pulled to
  match NOHRSC within the ratio bands' limits. The backtest decides whether this check
  stays.

**Quality control before anything is used.** A source failing a check drops to the next
for that hour, and nothing is guessed:

- Stations: at least 80 % of the period's hours reported; depth smoothed with a 3-hour
  running median (hourly depth jumps ±1 in, and once 3 in at Morse Lake on 24 Nov);
  gauge dips ignored, nothing negative. If gauge and pillow differ by more than 2× over
  a period with ≥ 5 mm, the station's ratio isn't used for that period. Physical limits
  apply: no more than 25 mm of water an hour, and temperature within −45 to +35 °C.
- MRMS: a cell with low radar quality and no gauge nearby counts as missing (`coverage.py`
  already reads radar quality).
- Everything: hours later than a source's latest data take the next source. Recent
  hours use RTMA until URMA arrives, and the model until MRMS's hour is in.

## Proving it's accurate

Accuracy is measured, not assumed, before shipping and all the time after.

**Before each source ships: a leave-one-out backtest**
(`backend/scripts/backtest_past.py`, like `backtest_split.py`):

- Every SNOTEL and BC station in the WA, OR, ID, MT and BC parts of the map box, over the
  storms of this season and last. For each station, the past is rebuilt at its spot
  **without using it**, from the analyses and the *other* stations. It's scored against
  what the station measured: water and depth gain per period (bias, mean error, and how
  often it's within 25 %), and temperature (mean error).
- It compares the model alone, the analysis alone, analysis × station, and with and
  without the NOHRSC check. It sets the fade, the distances, the clamps and the order of
  sources from the numbers, and records them here.
- **A source ships only where it beats the one below it.** If MRMS doesn't beat the model
  in steep terrain somewhere, it isn't used there. That is the point of measuring first.
- Its history comes from the archives: MRMS and URMA on the same buckets (checked: both have last January),
  SNOTEL's hourly from AWDB, BC's from its archive, and the model's past from the
  self-hosted server's history (as calibration does).

**After it ships: a running check.** Every day the worker scores yesterday's served past
against stations that weren't used to make it (neighbours within 30 km). The Status page
shows each source's recent error, in the style it shows the ensembles' shadow comparison.
A source that gets worse is seen there, and a setting in `config/forecast.yaml` can turn
any source off.

## What changes on screen

Only the forecast chart, Settings, and the About card. The day by day, the outlook, the
share image and the Observed tab stay as they are (the header's "last 24 h" may show a
truer number).

**The timeline.** It gains the two previous days in front of today, in its existing
format: same columns, same weekday names and daily snow marks ("Thu · Fri · Today ·
Sun …"). "Today" now covers the whole day; its first part is past.

**Opening.** The window opens at *now* as it does today, and a new range starts again
at now. Two days back is a tap on the timeline (or ‹), or a drag. Home goes back to now.

**The chart in the past.** The marks are the same as the forecast's, at the band's
elevation. Left of now there's a light veil with a short tick and the word **Past**, in
the same style as the existing "less certain" zones. There's one value per hour, with no
second series and no legend.

- **Where it came from, quietly.** The readout's small note under the value (where
  forecast steps already show their own note) says, for a past step, *Measured nearby*,
  *Observed (radar and stations)* or *Model estimate*. If the step mixes sources, it
  names the lowest one, so the readout never claims more than it has. That's the only
  place it shows.
- The model's range bands (temperature, freezing level) and the chance of snow stop at
  now.
- **Scale**: the y-axis is worked out from the forecast plus whatever past is in view. The
  default view's scale is unchanged; a big past storm only rescales the chart while it's
  on screen.
- **Running total**: when the window starts before now, "snow so far" and "Snow by then …
  of …" count from the window's first step (as the "first day shown" setting does).
- A tap or click on a past step opens nothing (there's no period sheet for the past).
  Full screen and its "All" lanes scroll back too.

**Settings.** "Past days on the forecast chart: Show / Hide" (default Show, kept in the
browser like the other chart settings). Hide makes the chart exactly today's.

**About card.** One line in the card's own style, naming this place's sources. For
example: "Past days: radar and stations (NOAA MRMS, URMA), corrected with Morse Lake's
measurements (5,400 ft)". Or "Past days: the model's estimate; nothing measured reaches
here".

**Consistency.** The header's "last 24 h" comes from the same past. The Backcountry tab's
72 h keeps the model's figure for now: moving it over changes the loading grade, so it
belongs in its own change.

## Backend

- **B1** `BandOut.past: HourlyOut | None` plus `past_src`, the source per hour per
  variable group (water, temperature, wind, cloud), as short codes. It runs from local
  midnight two days before today up to now, at most 72 h. It's a separate field, not
  extra hours at the front of `hourly`, because a lot of code takes `hourly[0]` to be now.
  `Snapshot.past_info` holds the station used and the sources for the About card. Spots
  get the same.
- **B2** SNOTEL hourly asks for `SNWD,WTEQ,PREC,TOBS`. AWDB's hourly times are local
  *standard* time all year and are turned into offset-aware times. BC fills the same
  fields from its slice. A spot's nearest usable station: one AWDB request (or the BC
  CSV in hand), cached an hour per station.
- **B3** A new worker job, `past_grids`, every hour: MRMS QPE 1 h Pass 2 (0.64 MB), and
  RTMA/URMA's `TMP, DPT, WIND, WDIR, GUST, TCDC` plus `HGT` once. It reads only those
  messages by byte range (about 35 MB an hour, ~0.85 GB a day; fewer fields if that's too
  much). Each is sampled onto the map box's grid and kept as compact
  72-hour arrays in `data/past/`, with URMA replacing RTMA hour by hour as it arrives.
  Builds and spots read points from these files, as `/api/spot/nearby` reads local files.
  If the files are missing or stale, the next source is used.
- **B4** CaPA: GeoMet point queries per band and 6 h window, for saved locations in the
  run and for spots at request time (cached per 0.1° cell and window).
- **B5** One small request per location with a station: the model (`best_match`) at the
  station's point, past 3 days. It's the base for the station's ratio where no analysis
  covers it, and counts in `budget.py` (weight 1; free with a self-hosted server).
- **B6** `analysis/past.py` and its tests: noise, gaps, a pillow-only station, rain,
  a station that caught what the analysis missed, a source going stale mid-period, and a
  mixed-source readout.
- **B7** The daily check and its Status page section. Regenerate `api-schema.json` and
  `types.gen.ts`. No new tables except the check's small results table.

## Frontend

- **F1** `charts/forecast.ts`: `buildSteps` over `past` + `hourly`, with `Step.past` and
  `Step.src` (the lowest source in the step). The default window offset is the first step
  at or after now.
- **F2** `ForecastChart.svelte`: the timeline's past columns, the Past veil and tick, the
  source note in the readout, the scale and running-total rules, ‹ at now.
- **F3** `prefs.svelte.ts` and Settings: Show / Hide past days.
- **F4** `LocationView.svelte` About card: the sources line.

## Milestones

1. **The backtest harness and the model's past** (B1, the script's skeleton): the
   model's past in the snapshot with its source marked, no UI change, and the baseline
   numbers (how far the model alone is from the stations) recorded here.
2. **Stations** (B2, B5, B6 for stations): saved locations' own stations and spots'
   nearest ones, scored by the backtest.
3. **US analyses** (B3): MRMS and URMA/RTMA, ratio-scaled by stations, scored.
4. **Canada** (B4): CaPA, scored.
5. **The chart scrolls back** (F1–F4), showing every source that passed. It can move
   earlier, with whatever has passed so far, since the chart doesn't care which source
   a value came from.
6. **The running check** (B7) on the Status page.

Milestones 2–4 each ship only the sources the backtest shows beat the one below them.

## Verification (every milestone)

- `uv run pytest`, `npm run check`, `npm test`, and the Playwright smoke at phone and
  desktop sizes, as CI runs them (`CONTRIBUTING.md`).
- Rebuild from `tests/fixtures/live-20261128`, with saved grids and station hours added
  to the fixture: Crystal's past at mid for 25–26 Nov is within the backtest's error of
  Morse Lake's water, and its new snow matches the station's depth gain, not the model's
  22 cm.
- Look at Crystal, Whistler, and a point with no station (US and Canada), at 380 px and
  on a desktop, light and dark: the chart opens at now, scrolls back two days, the
  readout names each step's source, and with "Hide" the chart is identical to today's.
