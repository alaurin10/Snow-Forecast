# Snow Watch: the Observed tab, redesigned around the last few days

> **History.** Moved here on 23 Dec 2026, when the model's past days, snow depth by elevation
> and the older station readers it describes were removed. The Observed tab as it is now:
> [`../OBSERVED-BOARD.md`](../OBSERVED-BOARD.md).

**Superseded (23 Dec 2026) by `docs/OBSERVED-BOARD.md`.** The tab shows only what stations
measured. The model's past described here (`BandOut.past`, `past_depth`, `ForecastChart`'s
`pastDays`) went with it.

Status: **built** (11 Dec 2026), milestones 1–5, then **reworked twice after review**
(same day):

- **4 days and today.** The past is the blend's own `past_days` 4 (`PAST_DAYS = 4`), so
  the chart's 5-day range covers it; the once-a-day older-days request is gone.
- **The chart is the forecast chart** (`ForecastChart` with `pastDays`): its metric
  cards, plot, readout, key, ranges, timeline and full screen view, over the past. The
  timeline strip runs over the past days and hatches what's still to come.
- **By elevation** is a plain table: each day's snow, its rain under it only on a day it
  rained, then the total and the depth.
- **Station cards**: a plot of what each station measured (new snow with depth, the low
  to high, or the water) over a table of the numbers (Measured, Estimate, Depth).
- **Snowpack against its median**: the snow station's snow water this season beside the
  NRCS 1991-2020 median (`swemedian.py`, daily files the worker gathers monthly). Daily
  snow depth has no published median, so the chart compares snow water.
- **Field reports** left the tab: they're on the Backcountry tab and the map.

Elsewhere the build follows the recommended answer to each decision at the end, with
"estimate there" from the tab's own estimate rather than a request at each station. The
sections below are the plan as written. It supersedes the presentation in
`docs/history/OBSERVED-PLAN.md` (milestones 1–1c) and builds on the past-days work in
`docs/history/PAST-DAY-PLAN.md`.

## The use case

The owner's words (10 Dec 2026): *"All I really want from an Observed tab is to see what
happened in the past few days, so I can get an idea of what conditions will be like at a
resort or backcountry site."*

So the tab answers, for the place and each of its elevations:

1. How much new snow, and when did it fall?
2. Did it rain, or warm above freezing, and did it freeze again after (crusts, wet snow)?
3. How hard did the wind blow, and from where (wind-affected snow, loaded aspects)?
4. Sun or cloud (sun crusts on the sunny aspects)?
5. How deep is the snow now, and how much has that changed?

And it should be as easy to read as the forecast chart.

Two requirements from the owner:

- **The location's own numbers are not made from weather stations.** Stations are sparse
  and rarely at the resort's spot or height, so treating one as the resort adds
  uncertainty and doesn't show what you'd find there.
- **Stations are still there, as themselves.** A way to see what each nearby station
  measured, as an independent source, so the owner can judge for themselves. The app
  doesn't make up numbers from them.

## What's wrong with the tab today

Seen on the fixture build (Crystal and Whistler, phone and desktop) and in the code:

| Problem | Where |
|---|---|
| **Mostly empty.** The grid has 7 days, but the past series behind it covers 2 days and today (`PAST_DAYS = 2`). Four of seven columns are dashes wherever no station reports. | `analysis/past.py`, `observed/grid.ts` |
| **Only snow and rain amounts.** Nothing on temperature, refreezing, wind or sun, so it can't answer questions 2–4. | `WeekGrid.svelte` |
| **Stations stand in for the resort.** A station's record replaces the estimate in its elevation's row ("a measurement always wins"), and the snow station corrects the estimate itself (`past_station: true`). Both are what the owner now asks to stop. | `grid.ts` `bandRow`, `past.py` milestone 2 |
| **A lot of text.** Each row has three lines of words ("No station here · estimate", "No snow or rain this week · 37°F now (estimate)"), a paragraph under the grid, and the off-mountain station's "Where … isn't known. What fell there can differ from the slopes." That goes against the "no info text" rule in `CLAUDE.md`. | `WeekGrid.svelte`, `ObservedTab.svelte`, `mountain.ts` |
| **Ignores the band picker.** Forecast follows Base / Mid / Summit at the top of the page; Observed doesn't. | `ObservedTab.svelte` |
| **Forecast checks aren't "what happened".** "How the forecast did" and the 30-day "measured vs forecast" are verification, which belongs on the Confidence tab. | `ForecastCheck`, `MeasuredVsForecast` |

## The data: what to build it from

### The principle

**One estimate of the last 7 days at the location's own points and elevations, made the
same way everywhere (resorts, backcountry locations, points tapped on the map) and never
from a station.** Stations get their own section and are shown only as what they measured.

### Sources considered

All are free and need no key, except the ones ruled out at the bottom.

| Source | Gives | Where | At the band's own spot and height? | How far back | Verdict |
|---|---|---|---|---|---|
| **The model's past hours** (Open-Meteo `best_match` with `past_days`: the first hours of each HRRR, HRDPS, ICON and GFS run, stitched together) | every variable: precipitation and its phase, temperature, wet-bulb, wind, gusts, direction, cloud, freezing level | everywhere | **yes**: the band's coordinates and elevation, with temperature moved to the band's height | up to 92 days; the app asks for 3 | **The backbone.** The only source that gives every variable at the band's own spot and height, everywhere. It is also the forecast's own model, so the past runs into the forecast without a seam. Known bias (2025-26 backtest, 72 Washington stations): storm water −28 %, temperature about 1 °C cold, snow or rain right 84 % of the time. |
| NOAA MRMS QPE, 1 h (radar and gauges) | precipitation | US | at its 1 km cell, not at the band's height; radar can't see into many mountain valleys | 72 h kept | **Not used on its own.** Without a station it was further off than the model (bias −21 % against −14 %); it only beat the model when scaled by a station. |
| **NOHRSC SNODAS** (an analysis of station, satellite and model data) | snow depth, snow water | US, 1 km, daily | yes: read from the cells near the location whose ground height matches the band | the whole season (one file a day, ~5 MB) | **Use it for "on the ground".** It's already downloaded for the map, latest day only. |
| **ECCC CaLDAS** | snow depth | Canada, 2.5 km, every 3 h | as SNODAS | through GeoMet | **Use it for "on the ground" in Canada** (SNODAS reads low there). Also already used by the map. |
| NOHRSC snowfall analysis, 24 h | snowfall from observers and radar | US, 4 km | 4 km cells blur heights; in the mountains it falls back on a model | a month of files, at 00 and 12 UTC | **A check, not shown.** Score the past against it on the Status page (the backtest already has `--nohrsc`), but show one number per thing, not two. |
| ECCC CaPA (RDPA 10 km) | precipitation | Canada | no | 6-hour steps | Ruled out by the backtest: drier and further off than the model. |
| NOAA URMA / RTMA | temperature, wind, cloud | US, 2.5 km | moved to the band's height | hours | **Not yet.** It takes in SNOTEL thermometers, which ice up in storms. Revisit with a backtest of snow or rain. |
| ERA5 / ERA5-Land | everything | world, 9–25 km | coarse | 5 days late | Too late and too coarse for "the last few days". |
| Weather stations (SNOTEL, BC snow pillows, ECCC climate, NOAA observers through ACIS) | what each measured at its own spot | sparse | **no**, only their own spot | as published | **Shown as themselves** in the Stations section. Not used to make the location's numbers. |
| Resort snow reports, NWAC's stations | the resort's own plot; base, mid and summit stations | per resort | yes | — | Still blocked on permission (`OBSERVED-PLAN.md` decisions 1–2). |
| Synoptic / MesoWest, Parks Canada | stations | many | no | — | Ruled out: a key, or no permission. |

### Recommendation

1. **The model's past at every band, for 7 days**, every variable. No station correction
   (decision 1). Labelled "Estimate", once per card.
2. **Snow on the ground by elevation from the snow analyses**: SNODAS in the US, CaLDAS in
   Canada, read at each band's height. It's the only depth there is at the location's own
   elevations, and it's an analysis of observations, not a station put in the resort's
   place. Where neither covers the location, use the model's snow depth (a self-hosted
   server's `snow_depth`), and show a dash where there's neither.
3. **Stations independently**: what each measured, beside the same estimate made at the
   station's own spot and height ("estimate there"). That shows the owner directly how the
   estimate did nearby this week ("Morse Lake measured 11 in, the estimate there said 14")
   without the app applying it.

**Why not keep the station correction?** The backtest is fair to it. Over 938 storm
halves, a neighbour within 8 km cut the water bias from −28 % to −12 %, and lifted
"within 25 %" from 25 % to 31 %. But the typical error didn't change (9.9 mm both ways), it
adds nothing to temperature, wind or cloud, and it needs a station within 15 km, which
Sunshine and every point on the map without one don't have. It's also exactly what the
owner asked to stop: the resort's numbers made from a station. Its last fix (Dec 2026) was
for snow it made where it rained: a station's snow carried 340 m down to Whistler's
village, and station water added as snow at +3 °C at Snoqualmie's base. With "estimate
there" on each station card,
the bias the correction removed is visible instead of hidden. The code and the backtest stay,
behind `past_station` in `config/forecast.yaml`.

### Backend changes

- **B1. Seven days of past.** `past.PAST_DAYS` goes from 2 to 6 (today and the six days
  before it). The blend keeps `past_days: 3`, so the forecast and its cost are unchanged; the
  older days come from one more request, `older_past_request` (7 to 3 days ago, `start_date`
  and `end_date`), made once a day per location or map point and memoized for the day. It is
  merged in front of the blend's past only for the Observed past (`series.with_older`; the
  blend wins where they overlap). Cost: weight 6 a day per location, about 2 % of the ~316.
  With a self-hosted server, check that it gives HRRR, HRDPS and ICON 7 days back.
- **B2. `past_station: false`** (decision 1). With it go MRMS in the past (used only with a
  station) and the per-run `station_past` request. The Status page's daily check keeps
  scoring the served past against held-out stations; that's how we see the estimate's bias
  without applying it.
- **B3. Snow on the ground at each band, by day.** `BandOut.past_depth: list[DepthDay]`
  (`date`, `depth_cm`, `src`: `snodas` or `caldas`), up to 8 mornings so the tab can show
  the 7-day change. Built in `snowwatch/ground.py`: the worker's hourly `ground` job keeps
  10 days of SNODAS's grid (one 5 MB tar a day from NSIDC) and CaLDAS's (GeoMet WCS: one
  analysis a day from the reference times it still offers, about a day and a half; the
  rest of the week builds up from then on) cropped to the map box as compressed int16 cm, then writes each
  location's bands to `data/ground/loc-<id>.json`, which builds read. A band's depth is the
  median of the ground within 3 km (CaLDAS: 6 km) of the point whose height is within
  150 m of the band's (the nearest tenth in height where none is that close), read from a
  ~100 m terrain patch
  (Mapterhorn tiles at zoom 11, kept on disk): every seeded location puts its three bands
  at one coordinate (decision 5). Spots read the same files. Without them the Ground tile
  at mid falls back to the models' snowpack. Checked live (10 Dec): SNODAS gives Crystal
  32 / 59 / 71 cm base to summit; CaLDAS separates base from mid (Whistler 2 / 106 cm) but
  not mid from summit, its 2.5 km cells being as coarse as that.
- **B4. Stations, independent of the estimate.** Built in the browser from what the app
  already has (`observed/stations.ts`): up to 4 stations, the ones on the mountain
  (`on_mountain`), then the snow station, then the nearest snow stations from `/nearby`.
  For each: name, kind (Observer, SNOTEL, Snow pillow, Climate station), elevation,
  distance, and its days on the chart's 7 dates (new snow, water, depth, low and high; a
  day not published stays empty). **Estimate there** is the location's own estimate read at
  the station's height, between the elevations' (`estimateAt`), for a station within 15 km
  and within 300 m of the elevations: the same numbers the tab shows, so the card says how
  far they were from what the station measured, at no cost in requests. (The plan's
  separate Open-Meteo request at each station's spot, weight +16 a day, wasn't needed for
  that; it can come later if the model's own value at the station's spot is wanted.)
- **B5.** Regenerate `api-schema.json` and `types.gen.ts`. Snapshot size: 61 past hours
  per band are 4.6 KB of Crystal's 43.5 KB (gzipped). 7 days come to about 12 KB, so +7.5 KB
  a snapshot. That's fine in the snapshot, which keeps it offline; it could move to its own
  endpoint later if size matters.

## The presentation

Mockup (illustrative numbers, not real data), phone and desktop:

<img src="images/observed-redesign-phone.webp" alt="Mockup of the redesigned Observed tab on a phone" width="300">
<img src="images/observed-redesign-desktop.webp" alt="Mockup of the redesigned Observed tab on a desktop" width="700">

Top to bottom:

### 1. Last 7 days (the chart)

At the band picked at the top of the page, as Forecast is.

- **Four tiles**: new snow in the last **24 h**, **3 days** and **7 days**, and snow **on
  the ground** with its 7-day change. Each has a reserved second line for rain ("0.6″ rain"),
  so a tile never changes height.
- **A readout row** (two lines, fixed height): the read step's time, then snow or rain,
  temperature, wind and gusts with direction, cloud, snow level.
- **Four lanes on one time axis**, because conditions come from the weather together
  (snow, then warmth, then a clear cold night makes a crust; snow with wind makes slabs):
  - **Snow & rain**: 6-hour bars (snow blue, darker for heavy; rain green, on its own
    scale as on the forecast chart) and the running total as a line.
  - **Temperature**: the line, freezing dashed, and the hours above freezing filled.
  - **Wind**: average speed filled, gusts as a line, an arrow every 12 hours for direction.
  - **Sky**: cloud cover hour by hour, sun-coloured when clear in daylight, dark at night.
- **A date row** under the lanes (Thu 3 … Today 9) and a **Now** line. The 7 days are always
  7 full columns, and the rest of today is hatched, so the axis doesn't move with the time
  of day. This is what the last past-days chart lacked (no dates, no now), which is why it
  was taken out.
- One read line through every lane. Tap or drag to move it; it opens at now.

Built as its own component (`observed/PastWeek.svelte`, its data in `observed/week.ts`)
rather than `ForecastChart`'s lanes, whose sizing belongs to the full-screen view. It uses
the forecast chart's colours, units and `niceAxis`. Tiles: 24 h, 3 days, 7 days, Ground.

### 2. By elevation

Every band on the same 7 dates (highest first), plus **Ground** (depth and its change) at
the end:

- A cell is the day's new snow, filled more strongly the more fell (the snow-total blues).
  A day with rain is green with the snow above the rain, and a red dot means it went above
  freezing at that elevation that day.
- Today's cell has a dashed edge (the day isn't over).
- Tapping a cell picks that band and moves the chart's read line to that day.
- Key: Snow · Rain · Above 32°F. Nothing else.

This answers "rain at the base, snow up top" and "a thaw at mid on Monday" in one look.

### 3. Stations

What nearby stations measured, as themselves (B4). One card per station, nearest first:
name, kind (SNOTEL, Observer, Snow pillow, Climate station), elevation, distance and
direction. One switch for every card: **Snow · Temp · Water**.

- **Snow**: bars of measured new snow by day, the depth as a line, and the estimate there
  as outlined bars. The 7-day totals, measured and estimate there, are the card's two big
  numbers.
- **Temp**: each day's low and high, measured and estimate there.
- **Water**: precipitation by day, measured and estimate there.
- A day the station hasn't published is a dash, never a zero.
- The same 7 dates as the chart above, so the two line up by eye.

It never fills a cell of the location's chart or table. It's the context the owner asked
for: how a station did this week, and how far the estimate was from it there.

### 4. Field reports

As today (NWAC observations, Avalanche Canada's MIN): what people saw.

### What leaves the tab

| Card | Goes |
|---|---|
| Last 7 days on the mountain (`WeekGrid`) | replaced by 1 and 2 |
| What happened, its week strip (`WhatHappened`, `WeekStrip`) | replaced by 1 |
| The snow station's 30 days (`SnowpackDetail`) | becomes a station card's own view (a tap opens it) |
| How the forecast did, measured vs forecast (`ForecastCheck`, `MeasuredVsForecast`) | to the Confidence tab, beside "How it has done here" (decision 4) |
| Model snowpack (`ModelSnowpack`) | into Ground (B3), as the fallback |
| Snow by elevation, the station table (`NearbyStations`, `ElevationProfile`) | into Stations |
| The off-mountain station's fold and its sentences (`mountain.ts` `stationFit` notes) | gone: every station is now shown only as itself |

### Design rules (`CLAUDE.md`)

- **Nothing jumps.** The tiles, readout, lanes, date row, table cells and station cards all
  have fixed sizes. The chart is always 7 columns, whatever the time of day. Switching
  band, station view or the read position changes content in place. A station with no data
  keeps its card's height. Tested with Playwright bounding boxes across every band, every
  station view, read positions in the past and at now, early and late in the day, and a
  location with no stations (Sunshine).
- **No info text.** Labels of a word or two: "Last 7 days", "Estimate", "By elevation",
  "Stations", "Measured", "Estimate there", "Snow · Rain · Above 32°F". No notes or
  explanations. An empty state is a dash or a hidden section, not a sentence.

## Milestones

1. **Seven days of past** (B1, B2): config, `past.py`, the blend and spot requests, tests
   (a full 7 days, a gap in the model's past, a spot). No UI change yet: the current grid
   fills its 7 columns. Check the Status page's running check afterwards.
2. **The chart** (section 1): tiles, readout, lanes, date row, band picker. `WhatHappened`
   and `WeekStrip` go.
3. **By elevation and Ground** (section 2, B3): the table, SNODAS and CaLDAS by band.
   `WeekGrid` and `ModelSnowpack` go.
4. **Stations** (section 3, B4): the endpoint, the cards with their switch, estimate there.
   `NearbyStations` and the off-mountain fold go; the forecast checks move to Confidence.
5. **Finish**: README's Observed paragraph, CHANGELOG, `OBSERVED-PLAN.md` status, new
   screenshots in `docs/images`.

Each is its own pull request, and each leaves the tab working.

## Verification

- `uv run pytest`, `npm run check`, `npm test` and the Playwright suite, as CI runs them.
- A fixture with 7 days of past (`snowwatch capture-fixtures` after B1) for Crystal,
  Whistler and Sunshine, so tests and e2e see a full week.
- The no-jump measurements above, at 380 px and on a desktop, light and dark.
- By eye on the live server: Crystal (SNOTEL around it), Whistler (Canada: CaLDAS, ECCC
  stations), Sunshine (no stations), and a point on the map in the backcountry.

## Decisions needed

1. **The station correction**: turn it off for the location's numbers (recommended: the
   owner's requirement; stations become a truly independent check), or keep it (storm
   water bias −12 % instead of −28 %, typical error the same)?
2. **How far back**: 7 days (recommended), 5, or 10? Every extra day adds about 1.3 % to a
   location's public API use and 1.5 KB to its snapshot.
3. **The chart**: four stacked lanes (recommended: conditions come from the weather
   together), or the forecast chart's one-metric-at-a-time cards?
4. **The forecast checks**: move them to the Confidence tab (recommended), or drop them?
5. **Each band at its own point** (village, mid-station, summit): it would make the model's
   precipitation differ by elevation where the grid resolves it, and help the snow analyses.
   It changes the forecast too, so it's a separate change (recommended, later).
6. **Estimate there on station cards**: +16 weighted calls a day per location on the public
   API (free self-hosted). Include it (recommended), or show stations' measurements alone?
