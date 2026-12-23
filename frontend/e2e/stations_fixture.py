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


def storm(depth: float, rate: float) -> Values:
    """Snow depth: a day of snowfall from the 40th hour, a burst a day later, and settling."""
    out: Values = []
    for i in range(N):
        depth += rate if 40 <= i < 60 or 84 <= i < 90 else -0.08
        out.append(round(depth, 1))
    return out


damp: Values = [70 + i % 30 for i in range(N)]
nws = [
    station("E2E1", "Test ridge", 48.530, -120.75, 1900, temp_c=temps(-4), humidity=damp, **wind()),
    station("E2E2", "Test base", 48.542, -120.75, 1200, temp_c=temps(-2), humidity=damp),
    # Crystal's own (config/observed-stations.yaml), over a storm that starts on the second
    # day: more of it higher up, and rain at the base first. The base's sensor loses the
    # snow for a day.
    station("CMT69", "Crystal Summit", 46.94, -121.48, 2082, temp_c=temps(-8), **wind()),
    station(
        "GRN62",
        "Crystal - Green Valley",
        46.94,
        -121.49,
        1899,
        temp_c=temps(-6),
        depth_cm=storm(120, 1.6),
    ),
    station(
        "CCB59",
        "Crystal - Campbell Basin",
        46.93,
        -121.48,
        1811,
        temp_c=temps(-5),
        depth_cm=storm(110, 1.3),
    ),
    station(
        "CMT46",
        "Crystal Base",
        46.935,
        -121.48,
        1384,
        temp_c=[5.0 if i < 50 else v for i, v in enumerate(temps(-3))],
        depth_cm=[None if 80 <= i < 100 else v for i, v in enumerate(storm(60, 0.7))],
    ),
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
snow += [
    station(
        "642:WA:SNTL",
        "Morse Lake",
        46.906,
        -121.483,
        1646,
        "snow",
        "SNOTEL",
        temp_c=[3.0 if i < 45 else v for i, v in enumerate(temps(-4))],
        depth_cm=[2.54 * round((v or 0) / 2.54) for v in storm(90, 1.2)],
        precip_mm=[2.5 if 30 <= i < 60 and i % 3 == 0 else 0.0 for i in range(N)],
    ),
    # Whistler's: off the mountain, down the valley.
    station(
        "3A20P:BC:ASWS",
        "Callaghan Creek",
        50.137,
        -123.112,
        1017,
        "snow",
        "BC snow pillow",
        temp_c=temps(-1),
        depth_cm=storm(30, 0.5),
    ),
]
folder = Path(sys.argv[1])
model.write(folder, "noaa", nws, NOW, [])
model.write(folder, "snow", snow, NOW, [])
