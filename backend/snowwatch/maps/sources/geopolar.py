"""The sea's surface temperature, daily and global at 0.05° (~5 km), from NOAA CoastWatch's
ERDDAP as classic netCDF: as it is (SST), and against the usual (ANOMALY).

SST is NOAA's Geo-polar Blended analysis (Day+Night). It joins the ring of geostationary
satellites (GOES-East and -West, Himawari-9, Meteosat-9 and -10), which look at the same
water every 10 to 15 minutes and so see it between the clouds, with the polar orbiters'
finer passes (VIIRS, AVHRR), and fills what cloud hid all day from the days round it:
every sea has a value every day. One satellite's own hourly picture is 32 MB of HDF5 and
mostly holes under winter cloud.

ANOMALY is NOAA Coral Reef Watch's: its own daily analysis (CoralTemp, made from the same
blend, night-time only) less the day's average over 1991–2020. Sea ice has none.

Probed 23 Dec 2026: the newest analysis was 21 Dec's. The sea only: no lakes, but Puget
Sound, the Strait of Georgia and San Francisco Bay are in it. Land is -327.68. Free, no key
(GHRSST data are free and open). The server reads a whole day's file for any part of it, so
an answer can take a minute to start, and now and then doesn't come: each grid is asked for
once a job, and again the next. The anomaly was 19 Dec's that day (two days behind the
other), and its rows run from the north, the other's from the south.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np

from snowwatch.maps.geomet import Net, iso_ts, ts_iso
from snowwatch.netcdf3 import NetCDF3

log = logging.getLogger("snowwatch.precip")

SERVER = "https://coastwatch.noaa.gov/erddap/griddap"


@dataclass(frozen=True)
class Dataset:
    """One of the server's daily grids."""

    source: str  # its name in a frame's sources
    base: str
    var: str  # °C
    # Plausible values; land's fill value is far below.
    valid: tuple[float, float]
    north_first: bool  # its rows' order, which a request must follow


SST = Dataset("geopolar", f"{SERVER}/noaacwBLENDEDsstDNDaily", "analysed_sst", (-5.0, 45.0), False)
ANOMALY = Dataset(
    "crw",
    f"{SERVER}/noaacrwsstanomalybaselineDaily",
    "sea_surface_temperature_anomaly",
    (-15.0, 15.0),
    True,
)
STEP_DEG = 0.05
EDGE_LAT, EDGE_LON = 89.97, 179.97  # the outermost cells' centres, just inside
TIMEOUT_S = 120


def latest(net: Net, data: Dataset = SST) -> int | None:
    """When the newest analysis is for (Unix seconds); None if the server doesn't say."""
    r = net.get(f"{data.base}.csv?time%5B(last)%5D", timeout=60)
    if r is None:
        return None
    try:
        return iso_ts(r.text.split()[-1])
    except (ValueError, IndexError):
        return None


def fetch(
    net: Net,
    t: int,
    box: tuple[float, float, float, float],
    every: int = 1,
    data: Dataset = SST,
) -> tuple[np.ndarray, np.ndarray, np.ndarray] | None:
    """An analysis over a box (south, west, north, east), every `every`-th cell each way:
    the temperature (°C, NaN on land) and its latitudes and longitudes, or None."""
    south, west, north, east = box
    ends = [max(south, -EDGE_LAT), min(north, EDGE_LAT)]
    first, last = reversed(ends) if data.north_first else ends
    lat = f"%5B({first:.3f}):{every}:({last:.3f})%5D"
    lon = f"%5B({max(west, -EDGE_LON):.3f}):{every}:({min(east, EDGE_LON):.3f})%5D"
    url = f"{data.base}.nc?{data.var}%5B({ts_iso(t)})%5D{lat}{lon}"
    r = net.get(url, tries=1, timeout=TIMEOUT_S)
    if r is None:
        return None
    try:
        doc = NetCDF3(r.content)
        lats = doc.numbers("latitude").astype(np.float64)
        lons = doc.numbers("longitude").astype(np.float64)
        c = doc.numbers(data.var)[0].astype(np.float32)
    except (ValueError, IndexError) as e:
        log.warning("sea temperature unreadable: %s", e)
        return None
    if c.shape != (lats.size, lons.size) or min(c.shape) < 2:
        log.warning("sea temperature: a grid of %s", c.shape)
        return None
    lo, hi = data.valid
    return np.where((c >= lo) & (c <= hi), c, np.nan), lats, lons
