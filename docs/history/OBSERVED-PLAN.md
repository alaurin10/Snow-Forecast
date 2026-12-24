# Snow Watch: an Observed tab about the resort

> **History.** Moved here on 23 Dec 2026, when the model's past days, snow depth by elevation
> and the older station readers it describes were removed. The Observed tab as it is now:
> [`../OBSERVED-BOARD.md`](../OBSERVED-BOARD.md).

**The tab as it is now: `docs/OBSERVED-BOARD.md` (23 Dec 2026).** The principles and the
station research below still stand, but for two answers found since: NOAA's MADIS snow files
have the depth at the ski areas' own stations, and Sunshine Village's pillow is readable.

**Superseded in part (10 Dec 2026):** `docs/history/OBSERVED-REDESIGN-PLAN.md` plans the tab
around the last few days at the location's own elevations, from one estimate made the
same way everywhere, with stations shown only as themselves. The station research below
still stands. That redesign is built (December 2026).

Status: **milestones 1 and 1b built** (3 Dec 2026): every location finds the weather
stations on its own mountain, in four keyless networks, and the Observed tab leads with
what they measured, by elevation; a snow station off the mountain says so and where it
is. Five of the six seeded locations have at least one; Sunshine has none. The options
beyond stations are under "Beyond weather stations"; milestones 2–4 wait on the owner's
decisions (see "Decisions needed").

## The problem

The use case: *what has it actually done at the resort, at the bottom, the middle and
the top?* The Observed tab answered with one snow station, the location's `snotel`,
picked as the nearest SNOTEL or BC snow pillow. Nearest isn't the same as representative.

Whistler, the week of 24 Nov – 1 Dec 2026, from three sources:

| Source | Where | 24 Nov – 1 Dec | On the ground |
|---|---|---|---|
| BC snow pillow 3A20P (the tab's station) | Callaghan Creek, 1,017 m, 14 km away in another valley | highs 0 to +4 °C; the tab said **"Rain"**, "Rain and snow" | 6–23 cm |
| ECCC climate station 1108906 | Whistler Roundhouse, 1,835 m, on the mountain | **snow every day (41, 31, 8, 2, 0, 4, 9, 2 cm), no rain** | 52 → 101 cm |
| Whistler Blackcomb's snow report, 3 Dec | the resort's own snow plot | 29 cm in 7 days, 11 cm in 24 h | 106 cm base |
| ECCC Whistler – Nesters, 659 m | the valley, by the village | 16 and 33 mm, lows above 0 °C: rain | 0 |

So all of it was true somewhere: it rained in the village and at Callaghan Creek, and it
snowed a metre at the Roundhouse. The tab's error was presenting one station's answer,
from 830 m below Roundhouse, as *the resort's*. Its storm words ("Rain", "Wet storm") came
from that station's own high temperature, and its depth was that station's 20 cm.

How each location's snow station sits against its resort:

| Location | Snow station | Its height | Distance | Bands (base / mid / summit) | On the mountain? |
|---|---|---|---|---|---|
| Whistler | Callaghan Creek | 1,017 m | 14 km, other valley | 675 / 1,850 / 2,182 | no |
| Sunshine | Floe Lake | 2,090 m | 25 km, other side of the divide | 1,658 / 2,160 / 2,730 | no |
| Revelstoke | Mount Revelstoke | 1,850 m | 5 km | 512 / 1,500 / 2,225 | yes, roughly |
| Crystal | Morse Lake | 1,646 m | ~3 km | 1,341 / 1,800 / 2,095 | yes |
| Snoqualmie | Olallie Meadows | 1,222 m | ~6 km | 914 / 1,150 / 1,652 | yes |
| Rainy Pass | Rainy Pass | 1,487 m | at the pass | 1,480 / 1,890 / 2,124 | yes |

## Principles

1. **Say where every number was measured**: the station's name and height on every
   card that shows its numbers.
2. **A station speaks for its own spot and height, nowhere else.** Rain at 1,017 m is
   not rain at the Roundhouse. The tab never stretches a reading to elevations it
   didn't measure.
3. **Measured on the mountain first**, then a snow station that's on the mountain, then
   one that isn't (labelled as such), then the models' estimate (labelled "Estimate", as
   "The snow now" already is).
4. **Missing stays missing.** A day a station hasn't published is a dash, never a zero,
   and nothing is said about days with no record.
5. **No new keys or accounts**, and only sources whose terms allow it (see below).

## Milestone 1: stations on the mountain (built)

- `config/resort-stations.yaml`: weather stations on the mountain, by location and
  band. Network `eccc` for now: Environment and Climate Change Canada's daily climate
  records from MSC GeoMet's OGC API (`api.weather.gc.ca/collections/climate-daily`,
  Open Government Licence – Canada, no key). Whistler lists the Roundhouse (mid) and
  Nesters (base).
- The worker fetches each station's last three weeks every run (kept 3 h between runs;
  ECCC publishes a day a day or two after it ends). The snapshot carries them as
  `on_mountain`, base first; each fails on its own.
- The Observed tab:
  - **On the mountain · last 7 days** leads where there are some: per station, highest
    first, the week in a few words ("22 in of snow, no rain"), the snow on the ground and
    a day-by-day strip. A station that measures only precipitation (Nesters) calls a day
    rain or snow only when its temperature stayed on one side of freezing all day,
    otherwise "rain or snow". Its note says which days aren't published yet.
  - The **storm timeline** follows a station on the mountain that measures snow (mid
    first), with a line saying which station and how high. It no longer adds a "Since:
    dry" step for days the station hasn't published.
  - The **snow station's card** checks whether the station is on the mountain: within
    10 km and between 200 m below the base and 200 m above the summit. If not, or if it
    can't be placed at all, its heading becomes "At the nearest snow station" and it
    says where the station is: "Callaghan Creek is 14 km from the resort, 830 m below
    Roundhouse. It can rain there while it snows higher up." Where the resort has
    stations of its own, this card moves below them.

What it didn't do: anything for resorts without an ECCC station on the hill. 1b fixes that.

## Milestone 1b: stations on every mountain (built)

`backend/snowwatch/mountain.py` looks for stations each run, instead of a hand-made list:

| Network | Found through | What a day holds | Real time? |
|---|---|---|---|
| NRCS SNOTEL | the `snotel_stations` lookup table | new snow = next morning's depth gain; precipitation = the gauge's catch; low/high | daily, as of midnight |
| BC snow pillows | the same table (BC rows) | depth gain if the pillow has a depth sensor; water = what the snowpack gained; low/high | hourly CSVs, sliced to days |
| ECCC climate stations (Canada) | `climate-stations` by bbox, active in the last 45 days | an observer's snowfall, rain, snow on the ground, or an automatic station's precipitation; low/high | 1–2 days late |
| NOAA cooperative observers and CoCoRaHS (US) | ACIS `StnMeta` by bbox, reporting snowfall in the last 45 days, SNOTEL skipped | snowfall, depth, precipitation (inches → metric; "T" = 0, "A" totals dropped) | next morning |

- **On the mountain**: within 10 km of the resort and between 200 m below its base and
  200 m above its summit. No elevation, no place: a station that can't be placed never
  counts.
- **Choosing**: up to four, highest first. For each band, the station closest to its
  elevation (within 250 m it's named after the band, otherwise by its elevation alone),
  then the nearest. Two stations within 1.5 km and 50 m of each other (an airport's manual
  and automatic records) count once. `config/resort-stations.yaml` still adds a station by
  hand, always kept.
- **Fetching**: the station lists are kept 24 h, ECCC and ACIS records 3 h, SNOTEL's 6 h;
  the location's own snow station's response is reused, not asked twice. Each station
  fails on its own. The snapshot's `on_mountain` holds each station's `snow_method`
  (`observer` or `sensor`) so the tab can word what it measured.
- **The tab**: where the snow station is itself one of the mountain's stations (Crystal,
  Snoqualmie, Rainy Pass), its card leads (it has hourly detail) and the others follow
  as "More stations on the mountain". Otherwise "On the mountain" leads. A sensor's
  quiet day is "no new snow", never "dry", and its card says depth gain reads low as the
  snow settles. An observer's water on a day with no snowfall is rain; a dusting with
  water is "rain or snow".

Live, 3 Dec 2026:

| Location (base / mid / summit) | Stations found | Notes |
|---|---|---|
| Crystal (1,341 / 1,800 / 2,095 m) | Corral Pass 1,771 m, Morse Lake 1,646 m (its snow station), Cayuse Pass 1,603 m: all SNOTEL | 36 cm in a week at Morse Lake; nothing at the summit or base |
| Snoqualmie (914 / 1,150 / 1,652 m) | Olallie Meadows 1,222 m (SNOTEL, its snow station), Hyak 777 m (COOP observer) | Hyak, at the base: no snow on the ground, 0.8 in of rain on 1 Dec |
| Rainy Pass (1,480 / 1,890 / 2,124 m) | Rainy Pass 1,487 m (SNOTEL, its snow station) | nothing higher |
| Whistler (675 / 1,850 / 2,182 m) | Whistler Roundhouse 1,835 m, Whistler – Nesters 659 m (ECCC) | as milestone 1, now found without the YAML |
| Revelstoke (512 / 1,500 / 2,225 m) | Mount Revelstoke 1,850 m (BC pillow: snow water and temperature, no depth sensor), Revelstoke A 445 m (ECCC) | 8, 28 and 9 mm of water on days below freezing |
| Sunshine (1,658 / 2,160 / 2,730 m) | none | nothing reporting within 10 km in any keyless network |

## Milestone 1c: the week on one grid (built)

The tab's first card is a grid (`frontend/src/lib/observed/grid.ts`, `WeekGrid.svelte`):
seven dates across the top, ending today, and a row per elevation, highest first.

- **A cell** is the day's new snow, or its rain with the unit, at that elevation. It's
  measured where a station on the mountain stands at that elevation (within 250 m, the
  server's `BAND_M`; an observer before a sensor before a gauge, then the closest in
  height), drawn solid. Otherwise it's the estimate from the band's past hours (the
  models corrected with the snow station, `analysis/past.py`), drawn dashed and marked
  "est". A record always wins over the estimate of the same day; a day the station
  hasn't published yet shows the estimate until it does. With neither, a dash.
- **A station between elevations** gets a row of its own at its height, measured or
  nothing: no estimate is made there.
- **The snow station** joins the grid's stations when it's on the mountain (its
  depth gain and water by day, as a snow sensor), so the grid and its own cards agree.
  Off the mountain, its cards fold under "Nearest snow station: name · height · distance"
  and the reason it may differ.
- **Each row** names who measured it and how (observer, snow sensor, gauge, or "No
  station here · estimate"), totals the week ("about 11 in new", "since Wed" when the
  first days have nothing), gives the snow on the ground with its date, and when it last
  snowed or rained.
- **Gone**: the hour-by-hour chart (no dates, no "now"), the storm timeline, "The snow
  now" and the separate "On the mountain" cards; the grid says each of their things at
  every elevation, with dates.

## Beyond weather stations

Stations on the mountain are the best evidence where they exist: a measurement, at a
known spot and height, that the tab can name. But they're sparse: one or two per
resort, rarely at the summit, and none at Sunshine. Other ways to know what fell, by
whether they need a key or a site's permission:

| Option | What it gives | Coverage | Key or permission? | Verdict |
|---|---|---|---|---|
| **Stations on the mountain** (built) | measured snowfall / depth gain, water, temperature | 5 of 6 locations | none | lead with them |
| **Gridded snow analysis**: NOHRSC SNODAS (US and southern Canada, 1 km, daily) and ECCC CaLDAS (Canada, 2.5 km), both already drawn on the map | snow depth and snow water at each band's own point and elevation, every day, so a change in depth by band | every location, Sunshine included | none (SNODAS via NSIDC, CaLDAS via GeoMet) | **next step**: a third row, labelled "Analysis" (a model blended with stations, not a measurement), especially where there's no station; SNODAS reads low in Canada, so prefer CaLDAS there |
| NOHRSC National Snowfall Analysis | 24 / 48 / 72 h snowfall, gridded from observers and radar | US only, coarse | none | a cross-check for the US resorts |
| Resort webcams with a snow stake | the resort's own plot, as a picture | most resorts (Snow Watch already shows webcams) | none to show; reading the number would need image recognition | show the stake cam beside the stations; don't read it automatically |
| Field reports: NWAC observations, Avalanche Canada's MIN (in use) | what people saw, with photos | wherever someone posted | MIN open; NWAC needs its agreement for the observations page | in use; keep |
| CoCoRaHS and NWS storm reports (IEM) | volunteers' daily snowfall; spotters' storm totals | scattered, mostly valleys | none | CoCoRaHS already comes through ACIS; storm reports add little |
| **Resort snow reports** | the resort's own overnight / 24 h / 7-day snow and base | every resort | the site's terms of use (usually forbid automated reading) | milestone 2, blocked on terms |
| **NWAC's weather stations** | hourly base / mid / summit at Crystal and Alpental | Washington | none through NOAA, with which NWAC shares them (NWAC's own service needs its agreement) | **built** (`wx/noaa.py`, `wx/madis.py`); rain and NWAC's own service not |
| Synoptic / MesoWest | resort and avalanche-program stations | many | API key | ruled out (rule 5) |
| Parks Canada SWOB stations | stations in the national parks (nearest to Sunshine: 10 km) | Rockies | none: ECCC's Data Server End-use Licence v2.1.1 (Aug 2026) covers its partners' data, with attribution | built (`wx/canada.py`) |

## Sources surveyed

| Source | What it gives | At which resorts | Real time? | Access |
|---|---|---|---|---|
| **ECCC climate-daily** (built) | daily snowfall, rain, snow on the ground, low/high | Whistler Roundhouse 1,835 m; Nesters 659 m; nothing active at Revelstoke (airport only) or Sunshine | 1–2 days late | open data, no key |
| ECCC SWOB real-time | hourly obs from ECCC and partner networks | Nesters, Callaghan Valley; **not** the Roundhouse | yes | open data, no key |
| **Resort snow reports** | overnight / 24 h / 48 h / 7-day new snow, base depth, season total, at the resort's snow plot | every resort; e.g. Whistler Blackcomb's page embeds `FR.snowReportData` (Vail Resorts' site; its other resorts likely share it, not yet checked) | updated each morning (and through the day) | public web page; **terms of use need checking** (usually forbid automated reading) |
| **NWAC weather stations** | hourly temperature, precipitation, snow depth, 24 h snow, wind, at base / mid / summit | Crystal, Alpental/Snoqualmie, Stevens, Baker, and passes | yes, hourly | data through api.snowobs.com with a key built into nwac.us; **needs NWAC's agreement**, as for their observations page |
| BC snow pillows (in use) | hourly depth, snow water, temperature | valleys and plateaus, rarely on a ski hill | yes | open data |
| SNOTEL (in use) | hourly depth, snow water, precipitation, temperature | often near Washington resorts | yes | open data |
| Synoptic / MesoWest | aggregates resort and avalanche-program stations | many | yes | needs an API key (rule 5) |
| Avalanche Canada MIN (in use) | field reports and photos | Canada | as posted | open |

## Next milestones (proposed)

### 2. The resort's own snow report

The single most useful "what can I expect" number: the resort's overnight / 24 h / 7-day
new snow and base depth, measured on its own snow plot every morning. The worker would
read each resort's report hourly and keep every reading, so a history builds up (the
report itself only gives "now"). The tab would lead with it ("Whistler Blackcomb reports
11 cm in 24 h, 29 cm in 7 days, 106 cm base, at 2:01 PM") and show who reported it and
when. One adapter per format (Vail Resorts' `FR.snowReportData` for Whistler, and probably
Vail's other resorts such as Stevens Pass; others per resort), set per location.

**Blocked on:** the owner's call on terms of use. Ask each resort, or its operator, the
way NWAC was asked for its observations page.

### 3. NWAC's stations at the Washington resorts

NWAC runs stations at base, mid and summit at Crystal and Alpental, and at the passes:
hourly snow depth, 24 h snow, precipitation and temperature. That's exactly the low/mid/high
view, in real time. It would be a second `network` in `resort-stations.yaml`.

**Blocked on:** NWAC's agreement to use its station data (its site reads it with a key of
its own; Snow Watch shouldn't use that key without asking).

#### Routes to the resorts' stations, re-probed 20 Dec 2026

Crystal has four NWAC stations. NWAC's site groups them as two areas: *Crystal Mt. Ski
Area* (NWAC dataloggers 28, 29) and *Crystal Mt. – Green Valley & Campbell Basin* (27,
54). NOAA lists them under MesoWest ids:

| Id | Name | Elevation | From the location |
|---|---|---|---|
| CMT46 | Crystal Base | 1,384 m | 0.5 km |
| CCB59 | Crystal – Campbell Basin | 1,811 m | 2.0 km |
| GRN62 | Crystal – Green Valley | 1,899 m | 1.5 km |
| CMT69 | Crystal Summit | 2,082 m | 1.9 km |

| Route | What it gives | Key or permission | Verdict |
|---|---|---|---|
| NWAC: `api.snowobs.com/wx/v1/station/data/{current,timeseries}/` (avalanche.org's station widget, `stations.js`; its sources are `nwac`, `snotel` and `mesowest`) | everything NWAC records, at 33 NWAC areas: Crystal, Alpental, Snoqualmie Pass, Stevens (3 areas), Baker, Mission Ridge, White Pass, Hood Meadows, Timberline, Skibowl, the passes | 401 without the token nwac.us embeds; NWAC's data-portal page says to email forecasters@nwac.us for API access, and that its CSV portal is not for real-time use or scraping | **ask NWAC** for Snow Watch's own access |
| NOAA `api.weather.gov/stations/{id}/observations` (NWAC's stations reach it through MADIS) | hourly, the last 7 days: temperature everywhere; humidity at the base and Green Valley; wind and gusts at the summit. **No snow depth** (the API has no such field) and no precipitation from these stations | none | **built 22 Dec 2026** for the map (`backend/snowwatch/wx/noaa.py`), but no snow. Same fields at Alpental (ALP31/44/55), Stevens (STS40–54, STB48), Mission Ridge (MSR46/52/67), Baker (MTB42), Sunrise, Chinook Pass, Hood Meadows (MHM54/66/73), Timberline (TIM59/70, TPI59), Skibowl (GVT36/50), and outside NWAC at Jackson Hole, Alta, Snowbird, Snowbasin, Deer Valley, Park City, Mammoth, Palisades Tahoe, Taos, Sun Valley and the Yellowstone Club |
| MADIS public surface dump (`madisXmlPublicDir`) | might add snow and precipitation | none for public data; full access by application | inconclusive: answered for KSEA, timed out or 500 for CMT46, CMT69, ALP31, ALP55 |
| **MADIS public snow files** (`madisPublic1/data/LDAD/snow/netCDF`) | hourly snow depth at every one of these stations that measures it | none: Snow is "available without restriction" | **built 23 Dec 2026** (`backend/snowwatch/wx/madis.py`) |
| Synoptic / MesoWest | the same NWAC stations | token; Open Access is for `.edu` accounts only, and showing its data on a map needs Synoptic's written consent | ruled out (rule 5) |
| NWS text products (IEM AFOS: RTPSEW, RR5SEW, SFTSEW, RTPPQR) | — | none | no NWAC stations in them |
| Avalanche Canada: `weather.prod.avalanche.ca/stations` (list) and `avalanche.ca/api/wx-measurements` (the site's own route: 72 h of hourly data for every station, ~5.6 MB; the site also embeds a key for its other API) | 159 stations: BC Ministry of Transportation 107, Parks Canada 30, Avalanche Canada 8, Kananaskis 5, Avalanche Québec 5, Alberta 3, Yukon 1. Hourly snow height, new snow, precipitation, temperature, wind | both answer without a key; Parks Canada's data is "All rights reserved" (see above) | **ask Avalanche Canada** (and Parks Canada) |

What Avalanche Canada's list has near the Canadian locations:

| Location | Station | Elevation | From the location | Measures |
|---|---|---|---|---|
| Sunshine | Lookout (Parks Canada) | 2,640 m | 1.3 km | hourly snow height, precipitation, temperature |
| Sunshine | Sunshine (Parks Canada) | 2,200 m | 0.9 km | not in the feed on 20 Dec |
| Revelstoke | Klotz (Parks Canada) | 1,975 m | 14.7 km | temperature only |
| Whistler | Brandywine (BC MoTI) | 496 m | 12 km | snow height, precipitation, temperature (valley) |

NOAA's API stops at temperature and wind for these stations; their snow depth is in the
MADIS snow files above (found 23 Dec 2026).

**Built 22 Dec 2026:** NOAA's copy, on the map's Stations layer, with the other stations
near ski areas and saved locations, SNOTEL's and BC's pillows' own weather, and Environment
Canada's observations with its partners' (`GET /api/map/weather-stations`;
`docs/SOURCES.md`). And in the Observed tab as **Mountain weather**: up to four stations
on one five-day chart, a row each under it, as themselves; the location's own numbers
aren't made from them. Parks Canada's two stations at Sunshine aren't in Environment
Canada's feed.

**Built 23 Dec 2026:** the snow depth, and Alberta's snow pillow at Sunshine Village through
Iowa State's archive; both lead the Observed tab now (`docs/OBSERVED-BOARD.md`).

### 4. Per-elevation rain or snow everywhere (built as milestone 1c)

Next for the grid: estimates for all seven days (the past hours cover about two today),
anchored to the mountain's own stations where they measure (Nesters' hourly gauge for
Whistler's village, the Roundhouse's ratio for its mid), and a gridded analysis (CaLDAS,
SNODAS) as a third kind of cell where there's no station.

### Housekeeping found on the way

- Whistler's three bands share one coordinate (50.06, −122.95, by the Roundhouse), so
  "distance from the base" is distance from the Roundhouse. The village is about
  50.116, −122.957. Other seeded locations do the same.
- Sunshine has nothing measured near it: Floe Lake is over the divide, and no keyless
  network reports within 10 km. The tab says so; the gridded analysis (CaLDAS) is the
  keyless fix, milestone 2 or a Parks Canada / Alberta source the measured one.

## Decisions needed

1. **Resort snow reports**: read them (and from which resorts), after checking or asking
   about their terms?
2. **NWAC stations**: ask NWAC for permission, as for the observations page? NWAC's
   data-portal page asks for API requests at forecasters@nwac.us (re-probed 20 Dec 2026,
   under milestone 3). Ask Avalanche Canada the same for Sunshine's Lookout station?
3. **Band coordinates**: move each band to its own point (village, mid-station, peak)?
   Discovery measures distance from the band points, so this would sharpen it too.
4. **Gridded analysis by elevation** (SNODAS / CaLDAS): add it as a labelled "Analysis"
   row, at every band, for every location? It's keyless and already fetched for the map.
