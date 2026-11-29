# Snow Watch: past days on the forecast chart

Status: **planned** (29 Nov 2026), revised after the owner's decisions. Nothing built yet.

## Context

The use case: I'm going to Crystal on Saturday and need to pick skis. I want to see what
the weather actually did on Friday and Friday night, then what Saturday will bring, in
the forecast chart I already read.

**The owner's decisions** (29 Nov):

1. The chart still opens at *now*. The past is something you scroll back to on the
   timeline when you want it. A setting can hide it altogether.
2. One stream of data, not two. Stations aren't always there, nor at the location's
   spot or height, so the app picks and calculates behind the scenes and shows a single
   best estimate. Nothing is drawn twice ("measured" beside "modelled").
3. No new keys or accounts: use what is free and already reachable.
4. The Observed tab stays as it is.
5. Every forecast gets it (saved locations and spots), and it uses the chart's existing
   timeline and wording. No new "last night" terms or cards.

**What that rules out from the first draft:** opening at yesterday by default, the station
overlay and second readout line, the Yesterday cell in the day by day, the "Last night"
header line and its snow words, and Synoptic/NWAC telemetry.

**Rules this keeps** (`docs/REDESIGN.md`, `docs/ARCHITECTURE.md`, `docs/APP-NOTES-PLAN.md`):

- One y-axis per chart, and no mark outside the plot (tested). Works at 380 px.
- The API serves metric only; units are converted in the browser.
- Controls never move because of their own state or a neighbour's.
- The basis of a number is shown somewhere in the app, as the consensus's is. Here that is
  the About card, not the chart.
- **The default view doesn't change**: with the past available but not scrolled to, the
  chart, its scale and every number on the page match today's.

## What the past is made of

| Source | What it gives | Where | Cost |
|---|---|---|---|
| **Model past hours** (the blend, `best_match`, `past_days=3`) | 72 past hours at every band: snow, rain, temperature, wind, gusts, direction, cloud, freezing level. Open-Meteo stitches its earlier runs, so it's the model's estimate of what happened. | Every forecast, saved locations and spots, already fetched every run | 0 calls |
| **Snow station hourly** (SNOTEL) | Depth, snow water (`WTEQ`), the gauge's total (`PREC`), temperature. Today only depth and temperature are asked for. Checked live for Crystal's station (Morse Lake, 1,646 m): all four report hourly. No wind. | US saved locations with a station | 0 calls: two more elements in the same request |
| **Snow station hourly** (BC pillows) | Depth, snow water, temperature. No gauge. | BC saved locations with a station | 0 calls, already in hand |
| **The blend at the station's own spot** | The same model's past at the station's point and height, so the station can be compared like with like | Saved locations with a station | 1 small new request per run (one point, 3 variables, 4 days: weight 1). About 8 a day per location on the public API; free with a self-hosted server |
| NOHRSC snowfall analysis (US) | Gridded 24 h snowfall from stations and radar, ~4 km, already on disk for the map | US, anywhere | 0 calls. **Only if the backtest shows it helps** (milestone 4) |

Measured wind or summit temperature would need a new key, so the past's wind, cloud and
freezing level are the model's.

**Why correct the model at all** (fixture `live-20261128`, the storm of 25–26 Nov, Wed
6 PM to Thu 6 PM):

| | Water | New snow | Temperature |
|---|---|---|---|
| Morse Lake station, 1,646 m (measured) | 58 mm (gauge), 51 mm (pillow) | +13 cm depth | about 1 °C |
| Model, mid band 1,800 m | 39 mm | 22 cm | about −0.5 °C |

The model had a third too little water and was too cold, so it made fluffy snow from a
storm that was dense and wet. For "which skis", that difference is the whole answer.

## How the one stream is made (behind the scenes)

A new pure module, `analysis/past.py`, takes the blend's past hours at each band, the
station's hours, and the blend's past at the station's spot. It returns the corrected
past hours at each band. Each step falls back to the model on its own.

**1. Is the station usable?** These checks are per period (day 06–18, night 18–06, as the
forecast's periods are):

- The location's own station (`loc.snotel`, which the owner chose for it). Spots and
  locations without one use the model alone.
- At least 80 % of the period's hours reported, and the latest reading no more than 6 h
  old. Hours after the last reading are the model's.
- Depth is smoothed with a 3-hour running median (hourly depth jumps ±1 in, and once 3 in at
  Morse Lake on 24 Nov). The gauge's small dips are ignored, and nothing goes negative.

**2. Correct the water by a ratio, not by copying.** Over each period, compare what
the station measured with what the *same model* said *at the station's spot*:
`k = measured ÷ modelled`. Then scale the band's model water by `k`. Comparing like
with like at the station takes care of the station being lower or higher than the band,
since the ratio carries over and the absolute amount doesn't.

- The measured water is the larger of the gauge's catch and the pillow's gain (the rule
  `calibrate.py` uses). BC has no gauge, so it counts only where the model calls it snow.
- `k` is used only when either side has at least 2 mm, and it's clamped to 0.5–2.
- The weight fades with the band's height difference from the station: full within
  300 m, none beyond 900 m (Crystal: base 305 m away, mid 154 m, summit 449 m). The
  backtest sets these numbers.
- The model missed a storm the station caught (≥ 3 mm measured, under 0.5 mm modelled):
  add the measured water, shaped by the hours the gauge or pillow rose.
- Within a period, the hourly shape stays the model's, scaled to the corrected total.
  This is how the forecast's hourly series already add up to its bars.

**3. Correct the temperature by its bias.** The period's mean of station minus model at
the station's spot is clamped to ±3 °C and added to the band's past temperature, with the
same fade. Then the existing physics re-splits the corrected water into snow and rain and
turns snow water into depth (the same ratio bands, `depth_method`). So a storm the model
had too cold comes out wetter and shallower, as it was at Morse Lake.

**4. Everything else is the model's**: wind, gusts, direction, cloud, freezing level and
visibility. The snow level is the freezing level minus 305 m, the existing fallback
without humidity aloft.

The snapshot records which periods were corrected and by which station (for the About
card and for tests). The chart never shows it.

**Consistency.** The Forecast tab header's "last 24 h" is worked out from the same
corrected past, so the header and the chart agree. The Backcountry tab's 72 h keeps
the model's figure for now. Moving it over would change the loading grade, so that
belongs in its own change.

## What changes on screen

Only the forecast chart, and the Settings and About cards. The day by day, the outlook,
the header, the share image and the Observed tab look the same (the header's
"last 24 h" may show a corrected number).

**The timeline.** It gains the two previous days in front of today, in its existing
format: same columns, same weekday names and daily snow marks ("Thu · Fri · Today ·
Sun …"). "Today" now covers the whole day; its first part is past.

**Opening.** The window opens at *now* as it does today, and a new range starts again
at now. Two days back is one tap on the timeline (or ‹), or a drag. Home goes back to now.

**The chart in the past.** The marks are the same as the forecast's: bars, the
temperature line, wind and cloud, at the band's elevation. Left of now there's a light
veil with a short tick and the word **Past**, in the same style as the existing "less
certain" zones. Nothing else marks it: no second series and no legend.

- The model range bands (temperature, freezing level) and the chance of snow stop at
  now. The past has no spread or chance.
- **Scale**: the y-axis is worked out from the forecast plus whatever past is in view. The
  default view's scale is unchanged; a big past storm only rescales the chart while it's
  on screen.
- **Running total**: when the window starts before now, the "snow so far" line and
  "Snow by then … of …" count from the window's first step (as the "first day shown"
  setting does). From now on it's as today.
- A tap or click on a past step opens nothing (there's no period sheet for the past),
  and the hover readout works as usual.
- The full-screen view and its "All" lanes share the window, so they scroll back too.

**Settings.** A new setting, "Past days on the forecast chart: Show / Hide" (default Show,
kept in the browser like the other chart settings). Hide removes the past columns and
steps, and the chart is exactly today's. With the timeline itself turned off (an
existing setting), there's no way to move the window, so the past isn't reachable.
That's acceptable.

**About card.** One line about the past's basis, in the words the card already uses for
the forecast's basis: "Past days: the model's estimate, corrected with Morse Lake's
measurements (5,400 ft)", or "Past days: the model's estimate" where there's no station.

## Backend

- **B1** `BandOut.past: HourlyOut | None`: from local midnight two days before today up
  to now (at most 72 h, as much as the blend has). It has the same fields as `hourly`, so
  the chart's step builder takes it unchanged. Fields with no past (`temp_lo`/`temp_hi`,
  `fl_lo`/`fl_hi`, `pop`) are null. It's a separate field, not hours added to the front
  of `hourly`, because a lot of code takes `hourly[0]` to be now (`nowAt`, the windows,
  the day list, share cards, push). A few KB gzipped per snapshot. Spots get it from the
  same blend request.
- **B2** SNOTEL's hourly request asks for `SNWD,WTEQ,PREC,TOBS`. AWDB's hourly times are
  local *standard* time all year, and are turned into offset-aware times. The parser keeps
  the past 72 h (`Snotel.hourly`) for `past.py`. BC fills the same fields from its slice.
- **B3** `station_past_request`: `best_match` at the station's point and height,
  `past_days=3`, `forecast_days=1`, hourly `precipitation,snowfall,temperature_2m`, cached
  for `rebuild` like the others. It counts in `budget.py`'s forecast weight and leaves
  the reserve when the public budget is tight (as the station request does), and it's
  optional: without it there's no correction.
- **B4** `analysis/past.py` as above, plus `Snapshot.past_info` (start time, station name
  and elevation, corrected period keys per band). `last24_cm` is taken from the corrected
  past.
- **B5** Regenerate `api-schema.json` and `types.gen.ts`. No new tables, and retention
  doesn't change.

## Frontend

- **F1** `charts/forecast.ts`: `buildSteps` over `past` + `hourly`. `Step.past` is set
  for steps before now, and the window's default offset becomes the first step at or after
  now instead of 0.
- **F2** `ForecastChart.svelte`: the timeline's past columns (daily snow from the past
  hours), the Past veil and tick, the scale rule, the running-total rule, ‹ at now.
- **F3** `prefs.svelte.ts` and the Settings page: Show / Hide past days.
- **F4** `LocationView.svelte` About card: the basis line.

## Milestones

1. **Model past in the snapshot** (B1, B5): every forecast, no correction, and no change
   to the UI.
2. **The chart scrolls back** (F1–F3): ships the model's past to every forecast. Tests:
   steps across now; the default window, scale and totals identical to before (a snapshot
   test against today's chart); no mark outside the plot with the Past veil; 380 px; the
   setting; timeline keys and Home.
3. **Station correction** (B2–B4, F4), with a backtest first:
   `backend/scripts/backtest_past.py` corrects a band with its location's station and
   scores the result against *another* nearby station (e.g. Crystal with Morse Lake,
   checked at Corral Pass), raw model against corrected, over this season's storms. It
   sets the fade distances and clamps, and the result is recorded here. If the
   correction doesn't beat the raw model, it doesn't ship.
4. **Maybe: NOHRSC where there's no station** (US). The same backtest decides. NOHRSC's
   4 km grid can be rough in steep terrain, so it ships only if it beats the raw model.

## Verification (every milestone)

- `uv run pytest`, `npm run check`, `npm test`, and the Playwright smoke at phone and
  desktop sizes, as CI runs them (`CONTRIBUTING.md`).
- Rebuild from `tests/fixtures/live-20261128`: Crystal's past at mid for 25–26 Nov
  moves from the model's 39 mm and 22 cm toward the station's water, with less depth.
  Check by eye at 380 px and on a desktop, light and dark: it opens at now, scrolls back
  two days, and with "Hide" it's identical to today.
