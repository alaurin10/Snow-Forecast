# Snow Watch: past days on the forecast chart

> **History.** Moved here on 23 Dec 2026, when the model's past days, snow depth by elevation
> and the older station readers it describes were removed. The Observed tab as it is now:
> [`../OBSERVED-BOARD.md`](../OBSERVED-BOARD.md).

Status: **built** (29 Nov 2026): every milestone, each source shipped only where the
backtest showed it beat the one below (see "Results"): the model's past, corrected with
a snow station (saved locations' own, map points' nearest), with MRMS as the base in the
US; CaPA and URMA scored or weighed and not used; the chart goes back two days; a daily
check on the Status page. The snow ratio stays as it is (the owner's call; see "New snow
against NOHRSC").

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
| **US, with its own station** (Crystal, Snoqualmie, Rainy Pass …) | MRMS at each band × the station ratio | URMA + the station's bias | URMA (summit: model) | URMA | From water and wet-bulb; checked against NOHRSC |
| **US, no station of its own, or a point on the map** | MRMS × the ratio from the nearest usable station (below); else MRMS alone | URMA (+ the nearest station's bias) | URMA (summit: model) | URMA | As above, checked against NOHRSC |
| **Canada, with a BC pillow station** (Whistler …) | CaPA × the station ratio (pillow gain, snow hours only) | Model + the station's bias | Model | Model | From water and wet-bulb |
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

**Precipitation.** `k = measured at the station ÷ the base at the station's cell` over the
72 hours ending with each half (day 06–18, night 18–06, as the forecast's periods are),
or the half alone where 72 hours can't be read; clamped to 0.5–2. It applies to a half
only when either side has at least 2 mm in it. Then each hour of the band's base is
multiplied by `k`, faded by height. The measured water is the larger of the gauge's catch
and the pillow's gain (as `calibrate.py` counts it), because gauges catch too little snow
in wind. The base is the analysis where there is one, else the model. If the station
caught a storm that the base missed (≥ 3 mm against under 0.5 mm), the measured water is
added, shaped by the hours the gauge or pillow rose. *(Built for the model as the base;
the 72-hour window and the rest set by the backtest.)*

**Temperature.** Where there's an analysis (milestone 3), it is moved from its grid cell's
height to the band's height, using the lapse rate between the model's own bands at that
hour (not a fixed 6.5 °C/km), and checked against an independent station before it ships:
URMA takes in the SNOTEL thermometers below, so it can repeat their faults. **A snow
station's thermometer is never used to warm or cool the bands** (see the next paragraph).

**Snow or rain: from the station's snowpack.** SNOTEL thermometers ice up in storms. On
27 Nov 2026 Morse Lake's read +0.6 to +1.4 °C all day, with no day-night swing, while 7.6 cm
of light snow (about 15:1) piled up on 5 mm of water. The first version of this correction
carried that "+1.6 °C" to every band and turned Crystal's base to rain; the owner skied
there the next day on snow at the base and light snow above. So, per half, with at least
5 mm of water at the station:

- its depth rose 2 cm or more: it **snowed** there. If the model at the station had it
  warmer than 0 °C over the wet hours, the model is cooled to 0 °C, and the bands by as
  much (faded by height). Never warmed.
- its depth didn't rise and the pillow kept under half of what the gauge caught, with the
  thermometer not clearly cold (median above −0.5 °C; an iced one reads near 0, so a cold
  reading is believed): it **rained** there, and the model is warmed to +2 °C at most as far
  as needed. Never cooled.
- otherwise the model's temperature stays.

Snow at the station says nothing about a band well below it, nor rain about a band well
above it: the snow line can be in between. So the cooling reaches only bands at or above
the station (no more than 100 m below), and the warming only bands at or below it. The
first version carried the cooling down too: on 3 Dec 2026 Callaghan Creek's snow (1,017 m)
put Whistler's village (675 m) at −0.7 °C and gave it 2–3 in of "heavy new snow", while
Nesters, in the village, read +0.1 to +0.3 °C and recorded rain. Five of the six seeded
locations have a band below their snow station that this reached.

Water the station adds where the model had none (a storm the base missed) falls as the
band's temperature says (snow at +0.5 °C or colder), not all as snow: on 1 Dec 2026 it gave
Snoqualmie's base 3 in of snow at +3 to +4 °C, where Hyak's observer measured 0.8 in of
rain. Where the model gives no humidity (the public API's lean answer), the re-split takes
95 % (it's precipitating) rather than keeping the model's split. A snow station more than
15 km from the resort corrects nothing (Sunshine's, Floe Lake, is 26 km away over the
Continental Divide), as a point tapped on the map already used only one within 15 km.

Where the station measured enough to trust the ratio (5 mm of water and 5 cm of depth,
beyond AWDB's 0.1 in and 1 in steps), bands at or above the station get snow **at least
that light**: it's colder up there, and settling only makes the station's ratio read low.
Bands below it keep their own ratio.

**Snow or rain, and depth.** The existing physics: phase by wet-bulb from the temperature
(`snow_fraction`), depth by the temperature ratio bands (`depth_method`), as the
forecast's, with the floor above.

- *Dropped after the backtest:* setting the band's new snow to the station's depth gain.
  A deep snowpack settles a few cm a half, which hides new snow from a depth sensor:
  across 72 Washington stations in 2025-26, snowy halves gained only about 0.5 cm of
  depth per mm of water, and in the cold the median gain was zero. Following it would
  report too little new snow, and it didn't improve the scores.
- NOHRSC's 24 h snowfall at the band, which includes observers' snow-board reports: if
  the computed snow is more than twice NOHRSC's or less than half, and no station settled
  it, the period's snow ratio is pulled to match NOHRSC within the ratio bands' limits.
  Milestone 3's backtest decides whether this check stays; it is also the independent
  check on new snow that depth gain can't be.

**Quality control before anything is used.** A source failing a check drops to the next
for that hour, and nothing is guessed:

- Stations: at least 80 % of the period's hours reported; depth smoothed with a 3-hour
  running median (hourly depth jumps ±1 in, and once 3 in at Morse Lake on 24 Nov);
  gauge dips ignored, nothing negative. Gauge and pillow can differ a lot for good reasons
  (rain runs past the pillow: Morse Lake, 26 Nov 2026, gauge 36 mm and pillow 18 mm;
  gauges undercatch windy snow), so the larger counts. But a gauge that rose while the
  pillow kept under a quarter of it, the depth didn't rise and the air was clearly cold
  is drift (its fluid shrinks and swells with the cold: Morse Lake, the clear night of
  27-28 Nov 2026, +0.2 in at −4 °C), and only the pillow counts. Physical limits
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

## Results

`scripts/backtest_past.py --state WA --begin 2025-12-01 --end 2026-03-31` (29 Nov 2026):
72 Washington SNOTEL stations above 900 m, last winter, scored by day and night half.
The model's past comes from Open-Meteo's archive of past runs (the same data
`past_days` returns). *Close* is within 25 % or 2 mm / 2 cm. AWDB reports water in 0.1 in
(2.5 mm) steps, so small halves are partly rounding; storm halves (station ≥ 10 mm) show
the error that matters.

**Milestone 1, the model alone (the baseline).**

| | Halves | Bias | Typical error | Close |
|---|---|---|---|---|
| Water, every wet half | 9,639 | −43 % | 4.5 mm | 20 % |
| Water, storm halves | 1,980 | −31 % | 8.8 mm | 25 % |
| New snow (vs depth gain) | 2,729 | +11 % | 5.0 cm | 19 % |
| Temperature (hours) | | −1.0 °C | 1.9 °C | |

The model's past is too dry at almost every station, and a degree too cold. At high
stations its new snow is often twice the depth gain; at low ones, too little.

**Milestone 2, corrected with a station (leave-one-out).** Each station's past is
corrected with its nearest *other* station, then scored against the station itself. The
model is scored on the same stations, so the rows compare like with like. A neighbour
within 8 km stands in for a location's own station, which is usually closer (Crystal's
Morse Lake: 4 km).

| Neighbour within | | Storm water: bias, error, close | All water: bias | Temperature: bias, error | New snow: error, close |
|---|---|---|---|---|---|
| 8 km (524 storm halves) | model | −27 %, 9.1 mm, 27 % | −36 % | −0.5, 1.6 °C | 4.6 cm, 21 % |
| | **corrected** | **−14 %, 8.5 mm, 34 %** | **−18 %** | **0.0, 1.5 °C** | 4.8 cm, 17 % |
| 15 km (1,085 storm halves) | model | −30 %, 8.9 mm, 25 % | −40 % | −0.8, 1.8 °C | 4.8 cm, 20 % |
| | **corrected** | **−15 %, 8.6 mm, 30 %** | **−20 %** | **−0.3, 1.7 °C** | 5.3 cm, 15 % |

- **Shipped** (`past_station: true`): water beats the model alone. The ratio window (12,
  24, 48 or 72 h) changed little; 72 h is the steadiest.
- **The temperature rows above don't stand.** They score a correction *toward* SNOTEL
  thermometers *against* SNOTEL thermometers, which share the same fault (they ice up in
  storms), so "better" was circular. That correction is gone (see "Snow or rain: from the
  station's snowpack"); the rerun below scores snow or rain against the snowpack instead.
- **New snow scores worse against depth gain**, because more water means more snow while
  depth gain reads low on a settling snowpack (see "Snow or rain, and depth"). The snow
  comes from the water and the temperature, which both improved. Milestone 3 checks new
  snow independently against NOHRSC.
- What's left is mostly timing and spread *within* a half: a station 8 km away doesn't
  see the same showers. That's what the analyses (MRMS's hourly radar and gauges at the
  band's own point) are for in milestone 3.

**Rerun after the owner's day at Crystal** (29 Nov 2026): the thermometer no longer
corrects anything, snow or rain comes from the snowpack, gauge drift is left out and the
disagreement check is gone (so more halves count: 10,613 wet halves). *Phase* is how often
the past had snow or rain where the held-out station's snowpack showed which.

| Neighbour within 8 km | Storm water: halves, bias, error, close | Phase: halves, right | New snow vs depth gain: bias, error, close |
|---|---|---|---|
| model | 938, −28 %, 9.9 mm, 25 % | 531, 84 % | +17 %, 4.6 cm, 21 % |
| **corrected** | 938, **−12 %**, 9.9 mm, **31 %** | 585, 84 % | +79 %, 5.3 cm, 17 % |

- Water stays the gain. Snow or rain is even: a station 8 km away mostly agrees with the
  model already, and the snowpack rule steps in only where it doesn't.
- The light-snow floor almost never applies here (switched off, the table doesn't move);
  the new-snow score falls because the corrected water is about 20 % more and nothing now
  warms it into rain. Depth gain reads low on a settling snowpack, so it can't say whether
  that snow is right; NOHRSC's snowfall analysis, with observers' snow boards, is the
  check in milestone 3. Until then the past's new snow is the least certain number in it.
- Crystal, live through 28 Nov 18:00 with Morse Lake: the 27th's day half gives 3.6 cm at
  the base (and 1 mm of rain), 8.4 cm at mid and 7.8 cm on top at about 15:1; the night and
  the 28th are dry. That matches the owner's day there; the first version had the base
  as rain and invented 4 cm of rain-warmed "snow" overnight from gauge drift.

**New snow against NOHRSC** (29 Nov 2026; `--nohrsc`, 24 h ending 12 UTC, 120 days):

| | Days | Bias | Typical error | Close |
|---|---|---|---|---|
| model (stations paired within 8 km) | 718 | +12 % | 5.6 cm | 37 % |
| corrected with the neighbour | 881 | +66 % | 7.8 cm | 25 % |
| the station's own depth gain | 1,861 | −18 % | 5.7 cm | 19 % |

And snow per mm of the station's measured water, by the model's temperature while wet:
NOHRSC gives 0.7 cm/mm from −10 to −2 °C and 0.5 from −2 to 0 °C (5–7:1); depth gain gave
0.4–0.5. The app's ratio bands give 1.1–1.7 (11–17:1).

- Both measures point the same way: against *measured* water, Washington's snow came out
  5–7:1 last winter, not 11–17:1. The model alone looks right against NOHRSC because its
  water is about 30 % short and its ratios too fluffy, and the two cancel; correcting the
  water alone breaks that.
- Neither is a clean truth. Depth gain reads low on a settling snowpack (−18 % against
  NOHRSC here). NOHRSC fills sparse mountain observations from a model's snowfall, so it
  carries some of the model's dryness.
- So water and snow-or-rain are verified, and how deep the snow lies is not. It isn't
  changed here, because the same ratios make the forecast's snow too: calibrating them is
  a decision for the forecast as a whole (the scorecard compares `slr` with the settled
  8:1), put to the owner.
- **Decided (29 Nov 2026): the ratios stay as they are.** The owner, who skis these
  mountains, finds the app's snow totals accurate enough and not twice too deep; both
  measures above have known faults, so they don't outweigh that. The NOHRSC comparison
  stays in the backtest (`--nohrsc`) to look at again if totals ever seem off.

**Milestone 3: MRMS** (29 Nov 2026; `--mrms 20 --ratio-window 12`: the 20 stormiest days
of last winter, 480 hourly files, stations paired within 8 km, the same 443 storm halves
for every row):

| | Water bias | Typical error | Close | Snow or rain right |
|---|---|---|---|---|
| model | −14 % | 10.2 mm | 37 % | 86 % |
| model + neighbour station | −2 % | 9.4 mm | 48 % | 88 % |
| MRMS alone | −21 % | 10.9 mm | 42 % | 87 % |
| **MRMS + neighbour station** | −3 % | **8.1 mm** | **52 %** | 88 % |

- **Shipped where there's a station**: MRMS's hours at the bands, scaled by the station
  (ratio over the half, as scored), split into snow and rain as before
  (`snowwatch/pastgrids.py`; the worker keeps 72 h over the map's box, a few tens of MB).
  The radar places the showers; the station sets the amount.
- **Not shipped alone**: without a station it's drier than the model on average, so map
  points and locations without a station keep the model. MRMS corrects its radar with
  gauges, some of which may be these SNOTEL stations, so its scores may flatter it a little.
- **URMA not shipped (yet)**: it takes in the same SNOTEL thermometers that ice up in
  storms (at Morse Lake on 27 Nov 2026 it read the iced sensor's +1 °C), and the only fair
  check, snow or rain against held-out snowpacks, needs about 6 GB of its files for one
  winter. Until that's done, temperatures in the past stay the model's (moved only by the
  snowpack's evidence).

**Milestone 4: CaPA** (29 Nov 2026; `--bc`: 67 BC pillow stations in 48.5–52.5° N,
126–116° W, this water year's hours, 15 Oct to 27 Nov 2026; CaPA's 10 km RDPA 6 h totals
over the box by WCS, spread over each window's hours as the model spread its own water;
neighbours within 25 km, as BC's stations are sparse; the same 79 storm halves per row).
BC's pillows have no gauge, so the truth is the pillow's gain on snowy halves.

| | Water bias | Typical error | Close |
|---|---|---|---|
| model | −16 % | 8.4 mm | 32 % |
| model + neighbour station | −14 % | 8.3 mm | 33 % |
| CaPA alone | −43 % | 10.0 mm | 23 % |
| CaPA + neighbour station | −22 % | 9.8 mm | 23 % |

- **Not shipped**: CaPA is drier than the model and further off, alone or scaled. Canadian
  locations keep the model, corrected by their own pillow station. Worth running again
  once the season has more storms (`--bc --begin <water year start>`).
- Only the 10 km RDPA is on GeoMet (2012 to now, every 6 h); the 2.5 km HRDPA isn't.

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

1. ✅ **The backtest harness and the model's past** (B1, the script): the model's past in
   the snapshot with its source marked, no UI change, and the baseline numbers recorded
   under "Results".
2. ✅ **Stations** (B2, B5, B6 for stations): saved locations' own stations, scored by the
   backtest and switched on; map points borrow the nearest SNOTEL station within 15 km
   and 500 m of their mid band (`spots.past_station`; its hours cached an hour per
   station). BC's pillows are read by the worker, not the API, so Canadian points wait
   for CaPA (milestone 4).
3. **US analyses** (B3): ✅ MRMS, scaled by a station, scored and shipped; URMA/RTMA not
   yet (see "Results").
4. **Canada** (B4): ✅ CaPA scored, and not shipped: it didn't beat the model (see
   "Results").
5. ✅ **The chart scrolls back** (F1–F4), showing every source that passed. *Moved after the
   owner tried it (29 Nov 2026): two past days on the forecast chart's timeline made it
   too cramped and hard to read. The forecast chart is as before; the Observed tab opens
   with its own chart in the same style, the past two days and the rest of today
   (`ForecastChart pastDays`, 3-hour steps, no range picker or timeline), and the Settings
   switch is gone.* It can move
   earlier, with whatever has passed so far, since the chart doesn't care which source
   a value came from.
6. ✅ **The running check** (B7) on the Status page: each run records its finished past
   halves per band (`past_check`: the water served, the model's alone, the source); once
   a day (17:23 UTC) the worker checks those 3 h old or more against the nearest other
   SNOTEL station within 30 km and 500 m of the band (one AWDB request per station), and
   the Status page shows the last 14 days by source. The snapshot's `past_src.model_mm`
   keeps what the model alone said, hour by hour.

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
