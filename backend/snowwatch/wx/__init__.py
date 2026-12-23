"""Every weather and snow station in the map's box, from four kinds of source:

- `noaa`: ski areas' and avalanche centers' own stations, and every other station near a
  ski area or a saved location, through api.weather.gov (temperature, humidity, wind).
- `canada`: Environment Canada's real-time observations, its own and its partners' (Parks
  Canada, BC's forest and highway weather stations; temperature, wind, snow, water).
- `snow`: SNOTEL, SNOTEL Lite and BC's snow pillows (depth, snow water, precipitation,
  temperature, and wind where there's an anemometer).

Each is read hourly on its own, so one that fails leaves the others alone, and each
writes two files (`model.write`): what its stations read now, for the map's dots
(`now-<source>.json`), and their last five days hour by hour (`days-<source>.jsonl`), read
a station at a time (`store`).
"""
