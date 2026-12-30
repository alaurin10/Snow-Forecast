# Snow Watch: the Observed tab, a board of what was measured

Built 23 Dec 2026, and redrawn the same day: the first version packed bars, sums, a
temperature strip and its highs and lows into a row a station, and the owner found it hard
to read, above all which number was what. So: one thing at a time, large, on a labelled
scale, and every number beside its own label. The owner's use for the tab: *"see what happened in the past few days, so
I can get an idea of what conditions will be like at a resort or backcountry site."*

## Rules

1. **Measured only.** Every number is a station's own reading, at its own height. Nothing
   is adjusted to another place or height, and nothing is a model's estimate.
2. **On the mountain means on the mountain.** The stations of the locations we know are
   listed by hand in `config/observed-stations.yaml`. For any other location a station is
   on the mountain within 3 km of it and between 100 m below its base and 100 m above its
   summit, if it's a ski area's, an avalanche center's or a snow station. The rest are
   under **Nearby**, with their distance. A map spot has only nearby ones.
3. **Missing is missing.** A dash, never a zero. A sum over hours nobody measured has a
   "+": it's at least that.

## What's on it

- **Last 5 days** (`Board.svelte`): a table, a row a station, the highest first: the last
  24 hours' snow, the five days', the depth and the temperature, each number right under
  its heading and with its unit. Beside it (under it on a phone) one large chart of the
  mountain's stations, a colour each, or of the nearby ones too where it has only one or two
  (`StationChart.svelte`):
  - **New snow**: a bar a station each day, numbered. The forecast is the evening before's,
    at mid-mountain, written over each day that's over, with a dashed line at its height.
    It doesn't set the scale: one far off would flatten what fell.
  - **Depth** and **Temp**: a line a station, hour by hour, with the freezing line.
  - Tap a station (in the table or over the chart) to see it alone: its snow every three
    hours with each day's sum over them, or its highs and lows. Picking an elevation at the
    top of the page shows the station nearest it.
- **Wind** (`WindChart.svelte`): the highest listed station that has it. The strongest gust
  of every three hours as a bar, the wind inside it, arrows the way it blew. Bars, not
  lines: anemometers up there miss hours. Point at either chart and both read that hour.
- **Layers** (`Layers.svelte`): what's left of each day's snow, in the colour of the air it
  fell in, on the older snow, all on one scale. A crust is where the surface thawed and
  froze again.
- **Snowpack** (`SeasonChart.svelte`): the snow station's snow water against its median.

## Stations

| Location | On the mountain | Nearby | Wind |
|---|---|---|---|
| Crystal | Green Valley 1,899 m, Campbell Basin 1,811 m, base 1,384 m | Morse Lake (3.3 km), Chinook Pass (7.6 km) | the summit, 2,082 m |
| Snoqualmie | Alpental's middle 1,326 m and base 945 m, the pass 917 m | Olallie Meadows (5.8 km), East Shed (8.6 km) | Alpental's summit, else Dodge Ridge |
| Rainy Pass | Rainy Pass 1,487 m | Washington Pass (5.9 km), Swamp Creek (6.9 km) | above Washington Pass (6.5 km) |
| Sunshine | the village, 2,213 m | none | none |
| Revelstoke | none | Mount Revelstoke 1,850 m (8.1 km), across the valley; the airport (3.2 km) | none |
| Whistler | none: Roundhouse's daily record had 1 of the last 10 days | Callaghan Creek (13.9 km) and Valley | none |
| Jackson Hole | Rendezvous Bowl 2,936 m, mid-mountain 2,507 m, base 2,015 m | Phillips Bench (10.8 km), Teton Pass (14.8 km) | the summit, 3,148 m, else Raymer |
| Big Sky | Lone Mountain 2,688 m, Andesite 2,697 m | the Yellowstone Club's Timber Station (5.4 km) and base (3.9 km) | Timber Station, 2,865 m, else Andesite |

## How a reading becomes a number (`backend/snowwatch/wx/newsnow.py`)

Tried on ten days of readings from 24 stations, 13–23 Dec 2026.

- **Faults** (`clean`). A sensor that loses the snow reads one number, its farthest or 0,
  in among sound readings or for days. What's kept is the heaviest run of readings that
  each follow from the one before, where a number that keeps coming back weighs less. The
  last sound reading is remembered, so a fault that fills all five days is still known for
  one. Over some 1,100 five-day windows of those readings it never kept a stuck value.
- **New snow** (`gains`): the depth's climbs of 2.5 cm or more (two of a SNOTEL's inches),
  each from its low to its high. Settling doesn't take away from it: Campbell Basin got 32
  in over 19–21 Dec and was 20 in deeper on the 23rd. A climb over up to 12 missing hours is shared among
  them; over more there's no telling when it fell.
- **Rain** (`rain`): what the station's gauge caught while its own thermometer read above
  1 °C and the snow got no deeper. An hour without a temperature takes the last one, up to
  three hours old.
- **Layers** (`layers`): a gain goes on top of its day's layer; a loss settles the new
  layers by their thickness and the old snow a little. They add up to the depth. Two hours
  or more at 0.5 °C, then −1 °C, make a crust. From air temperature alone: it knows nothing
  of sun crusts or wind.

## Rain at the bases: off until NOAA is told

Crystal Base, Alpental Base and Snoqualmie Pass have gauges, in NOAA's MADIS hydrology files
(`wx/madis.py`, `refresh_gauges`). MADIS lets anyone use them (its "full distribution"), and
[asks](https://madis.ncep.noaa.gov/madis_restrictions.shtml) to be told before they go on a
web page. To switch them on:

1. Send this to `NCEP.List.MADIS_Support@noaa.gov` (check "non-commercial" is right):

   > Subject: Notice of web display of MADIS hydrological surface data
   >
   > Hello, I run Snow Watch, a small non-commercial ski weather site. I'd like to show
   > hourly precipitation from the public MADIS LDAD hydro files (madisPublic1) for a few
   > ski-area and avalanche-center stations, such as CMT46, ALP31 and SNO30, on a station
   > chart and a map. The site names NOAA MADIS and each station's network, and carries your
   > disclaimer. Your terms ask that you be notified before mesonet data goes on a web page.
   > Please let me know if you have any concerns.

2. Set `map.base_gauges: true` in `config/forecast.yaml` and restart the worker.

The last day's rain comes with the worker's first hourly round of stations (on a new
server, its second), the five days over the next few. The map's Precip tile gets these
stations' water as well. Turned off again, it goes at the next round.
