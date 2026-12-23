"""Weather stations for the e2e server, written as the worker writes them."""

import math
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path

from snowwatch.wx import model

NOW = datetime(2026, 11, 4, 18, 0, tzinfo=UTC)
START = model.first_hour(NOW)
N = model.HOURS + 1
Values = list[float | None]


def station(
    sid: str,
    name: str,
    lat: float,
    lon: float,
    elev: float,
    kind: model.Kind = "mountain",
    network: str = "Northwest Avalanche Center",
    **hourly: Values,
) -> model.WeatherStation:
    site = model.Site(
        id=sid,
        name=name,
        network=network,
        kind=kind,
        lat=lat,
        lon=lon,
        elev_m=elev,
        tz="America/Los_Angeles",
        url=f"https://www.weather.gov/wrh/timeseries?site={sid}",
    )
    rows = []
    for i in range(N):
        got = {k: v[i] for k, v in hourly.items()}
        vals = {k: float(v) for k, v in got.items() if v is not None}
        if vals:
            rows.append((START + timedelta(hours=i), vals))
    s = model.station(site, rows, START - timedelta(hours=1), {}, START, NOW)
    assert s is not None
    return s


def temps(base: float) -> Values:
    out: Values = [round(base + 4 * math.sin(i / 24 * 6.283), 1) for i in range(N)]
    return [None if i % 11 == 3 else v for i, v in enumerate(out)]


def wind() -> dict[str, Values]:
    blow: Values = [round(30 + 20 * math.sin(i / 15)) for i in range(N)]
    return {"wind_kmh": blow, "gust_kmh": [(v or 0) + 20 for v in blow], "wind_dir": [270.0] * N}


damp: Values = [70 + i % 30 for i in range(N)]
nws = [
    station("E2E1", "Test ridge", 48.530, -120.75, 1900, temp_c=temps(-4), humidity=damp, **wind()),
    station("E2E2", "Test base", 48.542, -120.75, 1200, temp_c=temps(-2), humidity=damp),
    station(
        "E2E3", "Crystal Summit", 46.94, -121.48, 2082, temp_c=temps(-8), humidity=damp, **wind()
    ),
    station(
        "E2E4", "Crystal - Campbell Basin", 46.93, -121.48, 1811, temp_c=temps(-5), humidity=damp
    ),
    station("E2E5", "Crystal Base", 46.935, -121.48, 1384, temp_c=temps(-1), humidity=damp),
]
snow = [
    station(
        "e2e:WA:SNTL",
        "Rainy Pass test station",
        48.518,
        -120.715,
        1480,
        "snow",
        "SNOTEL",
        temp_c=temps(-3),
        depth_cm=[round(60 + 40 * max(0, i - 60) / 60, 1) for i in range(N)],
        swe_mm=[round(150 + 40 * max(0, i - 60) / 60) for i in range(N)],
        precip_mm=[2.5 if i > 60 and i % 4 == 0 else 0.0 for i in range(N)],
    ),
    station(
        "908:WA:SNTL",
        "Olallie Meadows",
        47.37,
        -121.44,
        1222,
        "snow",
        "SNOTEL",
        temp_c=temps(-1),
        depth_cm=[40.6] * N,
    ),
]
folder = Path(sys.argv[1])
model.write(folder, "noaa", nws, NOW, [])
model.write(folder, "snow", snow, NOW, [])
