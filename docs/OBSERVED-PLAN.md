# Snow Watch: an Observed tab about the resort

Status: **milestone 1 built** (3 Dec 2026): weather stations on the mountain, by elevation,
lead the tab where a resort has them (Whistler); a snow station off the mountain says so
and where it is. Milestones 2–4 are research and proposals, waiting on the owner's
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

What it doesn't do yet: real-time numbers (ECCC's daily record is a day or two late),
and anything for resorts without an ECCC station on the hill.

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

### 4. Per-elevation rain or snow everywhere

Where there's no station on the mountain, the storm timeline could split its words by
elevation using the bands' past hours (already corrected with the snow station and an
elevation lapse rate behind the chart). It would be labelled "Estimate", as "The snow
now" is, and it would never replace a measurement.

### Housekeeping found on the way

- Whistler's three bands share one coordinate (50.06, −122.95, by the Roundhouse), so
  "distance from the base" is distance from the Roundhouse. The village is about
  50.116, −122.957. Other seeded locations do the same.
- Sunshine has nothing measured near it: Floe Lake is over the divide. The tab now says
  so; a real fix needs milestone 2 or a Parks Canada / Alberta source.

## Decisions needed

1. **Resort snow reports**: read them (and from which resorts), after checking or asking
   about their terms?
2. **NWAC stations**: ask NWAC for permission, as for the observations page?
3. **Band coordinates**: move each band to its own point (village, mid-station, peak)?
