# Snow Watch: "What happened" plan (yesterday and last night on the Forecast tab)

Status: **proposed** (28 Nov 2026). Nothing built yet; the questions at the end are for
the owner before milestone 2.

## Context

The use case: I'm going to Crystal on Saturday and need to pick skis. I want to see what
actually happened on Friday during the day and Friday night, and then what Saturday will
bring, in one place and as easy to read as the forecast chart.

The questions are:

1. How much new snow fell overnight, and since the last ski day?
2. Was it light and dry, or heavy and wet? Did it rain on it, or freeze after?
3. Was it windy while it fell (wind-packed, scoured)?
4. And what's next today?

**Today.** The Forecast chart and the day by day both start at *now*: everything before
it is invisible. The only number about the past on the Forecast tab is "last 24 h" in
the header (the model's estimate at the band). The Observed tab has the snow station's
numbers, but by the day, over 30 days, and spread over several cards. The owner finds it
hard to read.

**Rules this has to keep** (`docs/REDESIGN.md`, `docs/ARCHITECTURE.md`, `docs/APP-NOTES-PLAN.md`):

- Calm, not a dashboard. One y-axis per chart, no mark outside the plot (tested), works
  at 380 px with a thumb.
- The API serves metric only; units are converted in the browser.
- Data colours mean the same thing everywhere (snow blue, rain green …).
- Controls never move because of their own state or a neighbour's.
- No prose and no AI: rule-based facts only, never a verdict ("bring fat skis").
- Measured and modelled are never mixed up: a measured number says where and at what
  elevation it was measured.

## What data there is (measured for this plan)

Everything in the first three rows is fetched already. None of them needs a new
upstream request.

| Source | What it gives for the past | Already fetched? | Cost |
|---|---|---|---|
| **Model past hours** (the blend, `past_days=3`) | 72 past hours at every band: snow, rain, temperature, wind, gusts, direction, cloud, freezing level. **Modelled**: Open-Meteo stitches its earlier runs, so this is the model's estimate of what happened, not a measurement. | Yes, every run. Used today only for "last 24 h" and the Backcountry tab's 72 h. | 0 calls |
| **SNOTEL hourly** (US) | Today: depth (`SNWD`) and temperature (`TOBS`), last 4 days. AWDB also has hourly snow water (`WTEQ`) and the gauge's total (`PREC`). Checked live for Crystal's station (642:WA:SNTL, Morse Lake, 1,646 m): all four report every hour. **No wind** (most SNOTEL sites have none, Morse Lake included). | Yes, every run, but only `SNWD,TOBS` | 0 calls: add `WTEQ,PREC` to the same request |
| **BC snow pillows** (`bc_asws`) | Hourly depth, snow water and temperature, 46 days. No precipitation gauge, no wind. | Yes, every run | 0 calls |
| **NOHRSC snowfall analysis** (US) | Gridded "snow that fell" over 24/48/72 h from stations and radar, ~4 km, ending at 00 and 12 UTC (4 PM and 4 AM Pacific). Can be read at each band's point. | Yes: the map's layers download it (`maps/layers.py`) and `maps/point.py` already samples it ("observed snowfall") | 0 calls, read from local files |
| **Summit and base telemetry** (NWAC's stations: Crystal Summit, Crystal Base, Green Valley …) | Hourly wind, gusts, temperature, precipitation and depth *on the mountain*. The only source of measured wind. | No | A new source: Synoptic Data (MesoWest) with a free token, or NWAC's own data portal. A separate decision (milestone 4). |

**How the model's past compares with the station** (fixture `live-20261128`, the storm
of 25–26 Nov, Wed 6 PM to Thu 6 PM):

| | Water | New snow | Temperature |
|---|---|---|---|
| Morse Lake station, 1,646 m (measured) | 58 mm (gauge), 51 mm (pillow) | +13 cm depth | about 1 °C |
| Model, mid band 1,800 m (estimated) | 39 mm | 22 cm | about −0.5 °C |

The model had less water and fluffier snow; what fell was dense and wet. That is exactly
the "which skis" question, and the reason the past part of the chart has to show the
measured numbers where there are any and call the model's numbers an estimate.

**Station noise.** Hourly depth jumps by ±1 in (2–3 cm) from hour to hour, and once by 3 in
(Morse Lake, 24 Nov 18:00: 15 → 12 → 15 in). The gauge dips by 0.1 in now and then. So:

- New snow from depth uses a 3-hour running median, and gains under 2 cm aren't called
  new snow (the Observed tab's `NOTABLE_CM`).
- Water uses the larger of the gauge's catch and the pillow's gain, never negative (the
  rule calibration already uses, `calibrate.py`).
- SNOTEL's hourly times are local *standard* time all year; they're turned into the
  location's offset-aware times on the server.

## Where it goes: the Forecast tab (recommended)

Put the past on the **Forecast tab**, in the chart and the day by day, and leave the
Observed tab as the station's detail page for now.

- The flow is "open the location, read the chart". Yesterday belongs just to the left of
  today, in the same visual language, not on another tab.
- The chart and the day by day already speak in day (06–18) and night (18–06) halves.
  "Friday" and "Friday night" are one more cell and one more stretch of chart.
- The Observed tab's problem is its layout, not its data. Cleaning it up is worth doing
  (milestone 5), but it's a separate job, and this feature doesn't need to wait for it.

### 1. The chart: a "Past" zone left of a "Now" line

- The window can start at **06:00 yesterday** (the start of yesterday's day period), so the
  chart reads *Yesterday · Last night · Today · Tomorrow …*. Up to 48 h of past when
  viewed late in the evening; the blend has 72.
- Past steps use the same marks as the forecast (snow bars, rain marks, the temperature
  line, wind) at the **band's own elevation**, drawn muted, behind a thin "Now" line with a
  "Past" label in the zone (like the existing "less certain" zones).
- **Measured, where there's a station**: on the Snow metric, the station's new snow
  as outlined bars beside the estimate; on Temperature, the station's line. Drawn on the
  band nearest the station's elevation (as the Observed tab compares with mid), and always
  labelled with the station and its height, e.g. "Morse Lake · 5,400 ft".
- The readout card for a past step says both: "Estimated at Mid-mountain: 0.8 in" and
  "Measured at Morse Lake (5,400 ft): 1.2 in, 0.5 in water".
- The running total still starts at *now*, so every forecast number stays as it is. The
  past has its own total in the readout ("5 in since yesterday 6 AM").
- The timeline under the chart gets a "Yest." column on the left; tapping it moves the
  window back to 06:00 yesterday.
- **Default**: the 1-, 3- and 5-day ranges open at 06:00 yesterday; 10 and 15 days open at
  now. A setting ("Forecast chart starts: Yesterday morning / Now", kept in the browser
  like the snow-total setting) switches it. *(Question 1 for the owner.)*

### 2. Day by day: a "Yesterday" cell

- Desktop (`PeriodGrid`): a first column, *Yesterday*, with its day and night halves like
  every other cell, tinted as past. Phones (`DayList`): a first row, *Yesterday and last
  night*.
- Each half shows new snow, low and high, strongest gust and the type (snow, mixed, rain),
  measured where there's a station (a small "measured" mark) and estimated otherwise.
- In the morning before a ski day, that cell is the Friday day and Friday night the
  use case asks for.

### 3. One line: "Last night"

- In the header (desktop) and the phone's outlook card ("Next 5 days · Next storm · Now"),
  "last 24 h" becomes **Last night**: new snow (measured where possible), low, and a
  rule-based word for the snow from what was measured:

  | Measured | Word |
  |---|---|
  | water with no depth gain, above +1 °C | rain |
  | depth ÷ water under 8:1, or at or above 0 °C | heavy and wet |
  | 8:1 to 12:1 | medium |
  | over 12:1 and below −3 °C | light and dry |
  | rain or above-freezing hours, then below −2 °C | "then a freeze" added (a fact, not a verdict) |

  Without a station it uses the model's ratio and says "est.". The thresholds match the
  backend's snow-ratio bands (8, 11, 14, 17 to 1) where they can, and are tested as pure
  functions like `observed/read.ts`.

## Backend

**B1. Past hours in the snapshot.** `BandOut.past: HourlyOut | None`: the band's hours
from 06:00 yesterday to now, built from the blend alone (the multi-model forecast has no
past hours, so `temp_lo`/`temp_hi`/`fl_lo`/`fl_hi` are empty). Snow depth uses the
temperature ratio that past hours already get (`depth.from_snowfall`, as `last24_cm`
does). It has the same shape as `hourly`, so the chart's step builder works on it
unchanged. It's a separate field, *not* extra hours at the front of `hourly`, because a
lot of code takes `hourly[0]` to be now (`nowAt`, the windows, the day list, share
cards). About 48 hours × 3 bands, a few KB gzipped. Spots get it too, since they use the
same blend request.

**B2. Station hours.** `snotel.hourly_request` asks for `SNWD,WTEQ,PREC,TOBS` (the same
request). `Snotel.hourly: list[StationHour]` from 06:00 yesterday: time (with offset),
depth (3 h median), snow water, gauge total, temperature. BC fills the same from its
slice (no gauge). And `Snotel.periods: list[ObsPeriod]` for the past day and night halves:
`key`, `new_cm`, `water_mm`, `how` (`depth` or `water`), `tmin_c`, `tmax_c`, `ratio`. Computed
in Python with tests (noise, a missing hour, a pillow-only BC station, a day that rained).
Existing `change24_cm`/`change72_cm` stay as they are.

**B3. NOHRSC at each band (US, milestone 3).** `/api/locations/{id}/nearby` (it already
reads local files) adds `observed_snowfall`: the latest 24 h window at each band's point,
with its end time. It gives the Yesterday cell a second measured number above the
station, and a measured number for locations with no station.

**B4.** Regenerate `api-schema.json` and `types.gen.ts`. No new tables, and retention
doesn't change.

## Frontend

- **F1** `charts/forecast.ts`: `buildSteps` over `past` + `hourly`, with `Step.past` and
  `Step.obs` (`snow`, `water`, `temp` from the station's hours). It starts at 06:00 so
  12-hour steps still line up.
- **F2** `ForecastChart.svelte`: the Past zone and Now line, muted past marks, the station
  overlay, the readout lines, the timeline's "Yest." column, the default start and its
  setting (`prefs.svelte.ts`, Settings page).
- **F3** `PeriodGrid.svelte` / `DayList.svelte`: the Yesterday cell or row.
- **F4** `LocationView.svelte`: "Last night" in the header and the outlook card; the words
  in a pure helper next to `observed/read.ts`.
- The share image (`share/forecastCard.ts`) starts at now as before (unchanged in v1).

## Milestones

1. **Data** (B1, B2, B4): past hours and station hours in the snapshot, no change to the
   UI. Tests: build from `live-20261128` and check Crystal's past against the numbers
   above; the station parsers with noise and gaps.
2. **The chart and the Yesterday cell** (F1–F3). Tests: step building with past hours,
   no mark outside the plot with a Past zone, the 380 px layout, the setting.
3. **Last night and NOHRSC** (F4, B3).
4. **Optional: measured wind and temperature on the mountain.** NWAC's telemetry through
   Synoptic Data (free token, set in `.env`) or NWAC's portal. It adds measured summit
   wind (wind-packed or scoured) and summit temperature. The owner picks the source and
   gets the token *(question 3)*.
5. **Optional: a simpler Observed tab.** The station's last 7 days as a chart in the same
   style (the new hourly station data makes that possible), with the current cards
   folded behind it. Its own short plan once 1–3 are in use.

## Questions for the owner

1. **Default start**: should the 1-, 3- and 5-day ranges open at yesterday morning, with
   a setting to turn it off (recommended)? Or open at now, with the past a tap away on the
   timeline?
2. **Estimated vs measured**: the past part of the chart shows the *model's* estimate at
   the band, with the station's measurement beside it at the station's own elevation.
   Is that clear enough, or would you rather show only measured data in the past (and
   leave the past empty where there's no station)?
3. **Summit telemetry**: is measured wind and temperature on the mountain worth a free
   Synoptic Data token (milestone 4)?
4. **Observed tab**: leave it as it is for now (recommended), or simplify it in the same
   piece of work?

## Verification (every milestone)

- `uv run pytest`, `npm run check`, `npm test`, and the Playwright smoke at phone and
  desktop sizes, as CI runs them (`CONTRIBUTING.md`).
- Rebuild from `tests/fixtures/live-20261128` and look at Crystal at 380 px and on a
  desktop, light and dark: the Past zone, the Yesterday cell and Last night agree with each
  other and with the station's numbers on the Observed tab.
