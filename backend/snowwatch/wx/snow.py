"""The snow stations with everything they measure: SNOTEL and SNOTEL Lite across the
western US (NRCS's AWDB), BC River Forecast Centre's snow pillows, and Alberta's at
Sunshine Village.

`snowwatch/stations.py` reads the same networks for a week of daily snow depth, which the
past-snow checks use. This reads their hours: depth, the water in the snow, temperature,
precipitation and, where a station has them, wind and humidity.

AWDB answers for the whole network at once, one element a request (its limit is 1,000
station-elements): five days the first time, then the last day or so. BC's are wide files
of everything since 1 October. Alberta's comes from Iowa State's archive of what the US
weather service's satellite collects (public domain). The precipitation gauges report a
running total that flutters; it's turned into water an hour (`per_hour`).
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable, Mapping
from datetime import UTC, datetime, timedelta
from pathlib import Path
from statistics import median
from typing import Any

from snowwatch.http import Fetcher, FetchError
from snowwatch.sources import bc_asws
from snowwatch.sources.base import Request, fetch
from snowwatch.sources.snotel import BASE, IN_TO_CM, SOURCE
from snowwatch.stations import SNOTEL_SITE
from snowwatch.wx import madis, model
from snowwatch.wx.canada import time_zone
from snowwatch.wx.model import Box, Reading, Site, StationsNowOut, WeatherStation

IN_TO_MM = 25.4
MPH_TO_KMH = 1.609344
OVERLAP_H = 24  # asked for again each time: values are corrected within the day
BC_SUFFIX = bc_asws.SUFFIX
SPIKE_CM = 40.0  # depth this far from its neighbours for an hour or two is the sensor's

# AWDB's elements by our names: (°F, inches, mph) → (°C, cm or mm, km/h). PREC is a
# running total.
ELEMENTS = {
    "SNWD": "depth_cm",
    "WTEQ": "swe_mm",
    "PREC": "total_mm",
    "TOBS": "temp_c",
    "RHUM": "humidity",
    "WSPDV": "wind_kmh",
    "WSPDX": "gust_kmh",
    "WDIRV": "wind_dir",
}
SCALE = {
    "SNWD": IN_TO_CM,
    "WTEQ": IN_TO_MM,
    "PREC": IN_TO_MM,
    "WSPDV": MPH_TO_KMH,
    "WSPDX": MPH_TO_KMH,
}
# (network, elements) a request: the first four are at every SNOTEL station; few have the
# rest; SNOTEL Lite is small enough for all at once.
REQUESTS = (
    ("SNTL", "SNWD"),
    ("SNTL", "WTEQ"),
    ("SNTL", "PREC"),
    ("SNTL", "TOBS"),
    ("SNTL", "RHUM,WSPDV,WSPDX,WDIRV"),
    ("SNTLT", ",".join(ELEMENTS)),
)
NETWORK = {"SNTL": "SNOTEL", "SNTLT": "SNOTEL Lite"}
BC_FILES = {"SD": "depth_cm", "SW": "swe_mm", "TA": "temp_c", "PC": "total_mm"}

Values = dict[str, dict[datetime, float]]  # element → its values, UTC
Got = list[tuple[Site, list[Reading]]]

IEM = "https://mesonet.agron.iastate.edu/cgi-bin/request/hads.py"
IEM_SOURCE = "iem-hads"
# Alberta's snow pillows, by hand: the one at Sunshine's village.
ALBERTA = {
    "SUNQ1": Site(
        id="SUNQ1",
        name="Sunshine Village",
        network="Alberta snow pillow",
        kind="snow",
        lat=51.0786,
        lon=-115.78,
        elev_m=2213,
        tz="America/Edmonton",
    )
}
# Its columns by our names: inches, °F.
ALBERTA_COLUMNS = {
    "SDIRGZZ": ("depth_cm", IN_TO_CM),
    "SWIRGZZ": ("swe_mm", IN_TO_MM),
    "PCIRGZZ": ("total_mm", IN_TO_MM),
    "TAIRGZZ": ("temp_c", 0.0),
}


def without_spikes(depth: Mapping[datetime, float]) -> dict[datetime, float]:
    """Snow depth without the odd reading far from those on both sides of it."""
    times = sorted(depth)
    out = {}
    for i, t in enumerate(times):
        around = [depth[x] for x in times[max(0, i - 3) : i + 4]]
        if len(around) < 4 or abs(depth[t] - median(around)) <= SPIKE_CM:
            out[t] = depth[t]
    return out


def per_hour(total: Mapping[datetime, float]) -> dict[datetime, float]:
    """The water of each hour from a gauge's running total: what it rose over the hour. The
    total wavers by a few mm with the temperature, so only a new high counts, taken after a
    median of three; one reset (1 October) or refilled starts again."""
    times = sorted(total)
    if not times:
        return {}
    smooth = [median(total[x] for x in times[max(0, i - 1) : i + 2]) for i in range(len(times))]
    out: dict[datetime, float] = {}
    top = smooth[0]
    limit = model.LIMITS["precip_mm"][1]
    for i in range(1, len(times)):
        rise, gap = smooth[i] - top, times[i] - times[i - 1]
        if rise > limit or rise < -limit:
            top = smooth[i]  # emptied, refilled or reset
            continue
        top = max(top, smooth[i])
        if gap == timedelta(hours=1):
            out[times[i]] = max(rise, 0.0)
    return out


def readings_of(values: Mapping[str, Mapping[datetime, float]]) -> list[Reading]:
    """A station's values by element → its readings by time."""
    got: Values = {k: dict(v) for k, v in values.items() if k != "total_mm"}
    if "depth_cm" in got:
        got["depth_cm"] = without_spikes(got["depth_cm"])
    if "total_mm" in values:
        got["precip_mm"] = per_hour(values["total_mm"])
    rows: dict[datetime, dict[str, float]] = {}
    for k, series in got.items():
        for t, v in series.items():
            if (x := model.valid(k, v)) is not None:
                rows.setdefault(t, {})[k] = x
    return sorted(rows.items())


# --- SNOTEL ------------------------------------------------------------------------------


def _sites_request() -> Request:
    return Request(
        "snotel_stations_wx",
        SOURCE,
        f"{BASE}/stations",
        {
            "stationTriplets": ",".join(f"*:*:{n}" for n in NETWORK),
            "returnForecastPointMetadata": "false",
            "returnReservoirMetadata": "false",
            "returnStationElements": "false",
        },
    )


def _data_request(network: str, elements: str, begin: datetime, now: datetime) -> Request:
    """Hourly values. AWDB's times are the stations' own, hours behind UTC: a day's margin
    at the start."""
    return Request(
        "snotel_wx",
        SOURCE,
        f"{BASE}/data",
        {
            "stationTriplets": f"*:*:{network}",
            "elements": elements,
            "duration": "HOURLY",
            "beginDate": f"{(begin - timedelta(hours=12)).date().isoformat()} 00:00",
            "endDate": f"{now.date().isoformat()} 23:59",
        },
    )


def snotel_sites(blob: Any, box: Box) -> dict[str, tuple[Site, timedelta]]:
    """The stations in the box, each with how far its clock is from UTC (standard time, all
    year)."""
    if not isinstance(blob, list):
        raise ValueError("not a station list")
    out = {}
    for s in blob:
        try:
            trip, lat, lon = str(s["stationTriplet"]), float(s["latitude"]), float(s["longitude"])
            network = NETWORK[trip.split(":")[2]]
            if not model.inside(box, lat, lon):
                continue
            offset = float(s.get("dataTimeZone") or -8)
            zones = {-8.0: "America/Los_Angeles", -7.0: "America/Denver"}
            tz = zones.get(offset, "America/Chicago")
            elev = s.get("elevation")
            site = Site(
                id=trip,
                name=str(s.get("name") or trip),
                network=network,
                kind="snow",
                lat=round(lat, 5),
                lon=round(lon, 5),
                elev_m=None if elev is None else round(float(elev) * 0.3048),
                tz="America/Phoenix" if s.get("stateCode") == "AZ" else tz,
                url=SNOTEL_SITE.format(id=trip.split(":")[0]),
            )
            out[trip] = (site, timedelta(hours=offset))
        except (KeyError, IndexError, TypeError, ValueError):
            continue
    return out


def snotel_values(
    blob: Any, sites: Mapping[str, tuple[Site, timedelta]], into: dict[str, Values]
) -> None:
    """Add an answer's values, metric, to each station's."""
    if not isinstance(blob, list):
        raise ValueError("not station data")
    for st in blob:
        trip = str(st.get("stationTriplet")) if isinstance(st, dict) else ""
        if trip not in sites:
            continue
        offset = sites[trip][1]
        for d in st.get("data") or []:
            code = (d.get("stationElement") or {}).get("elementCode")
            if code not in ELEMENTS:
                continue
            series = into.setdefault(trip, {}).setdefault(ELEMENTS[code], {})
            for v in d.get("values") or []:
                try:
                    x = float(v["value"])
                    local = datetime.strptime(v["date"], "%Y-%m-%d %H:%M")
                except (KeyError, TypeError, ValueError):
                    continue
                if code != "TOBS" and x < 0:
                    continue  # a sensor fault
                x = (x - 32) / 1.8 if code == "TOBS" else x * SCALE.get(code, 1.0)
                series[(local - offset).replace(tzinfo=UTC)] = x


def _read_snotel(
    fetcher: Fetcher, box: Box, begin: datetime, now: datetime, errors: list[str]
) -> Got:
    sites = snotel_sites(fetch(fetcher, _sites_request()), box)
    values: dict[str, Values] = {}
    failed: list[Exception] = []
    for network, elements in REQUESTS:
        try:
            snotel_values(
                fetch(fetcher, _data_request(network, elements, begin, now)), sites, values
            )
        except (FetchError, ValueError, TypeError) as e:
            failed.append(e)
            errors.append(f"snotel {elements}: {e}")
            if len(failed) == 2 and not values:
                break  # it's down: not worth four more waits
    if not values:
        raise failed[0] if failed else ValueError("no values")
    return [(sites[trip][0], readings_of(v)) for trip, v in values.items()]


# --- BC ----------------------------------------------------------------------------------


def _read_bc(fetcher: Fetcher, box: Box, begin: datetime, errors: list[str]) -> Got:
    rows = bc_asws.station_rows(fetch(fetcher, bc_asws.stations_request()))
    sites = {
        bc_asws.station_id(r["triplet"]): Site(
            id=r["triplet"],
            name=str(r["name"]),
            network="BC snow pillow",
            kind="snow",
            lat=round(r["lat"], 5),
            lon=round(r["lon"], 5),
            elev_m=None if r["elev_m"] is None else round(r["elev_m"]),
            tz=time_zone(r["lat"], r["lon"]),
        )
        for r in rows
        if model.inside(box, r["lat"], r["lon"])
    }
    # A few hours more, for the spikes and the gauge's rise to have something before them.
    since = (begin - timedelta(hours=4)).isoformat(timespec="minutes")
    values: dict[str, Values] = {}
    failed: list[Exception] = []
    for file, ours in BC_FILES.items():
        try:
            text = fetcher.get_text(bc_asws.csv_request(file).url, source=bc_asws.SOURCE)
            for sid, series in bc_asws.parse_wide_csv(text, sites).items():
                got = {
                    datetime.fromisoformat(t): v
                    for t, v in series
                    if t >= since and (v >= 0 or file == "TA")
                }
                if got:
                    values.setdefault(sid, {})[ours] = got
        except (FetchError, ValueError) as e:
            failed.append(e)
            errors.append(f"bc-asws {file}: {e}")
    if not values:
        raise failed[0] if failed else ValueError("no values")
    return [(sites[sid], readings_of(v)) for sid, v in values.items()]


# --- Alberta -----------------------------------------------------------------------------


def alberta_values(text: str) -> dict[str, Values]:
    """Each station's values from Iowa State's table: a row every quarter hour, of which
    those on the hour are kept."""
    rows = csv.DictReader(io.StringIO(text))
    if "utc_valid" not in (rows.fieldnames or []):
        raise ValueError("not a table of readings")
    out: dict[str, Values] = {}
    for row in rows:
        sid = str(row.get("station"))
        if sid not in ALBERTA:
            continue
        try:
            t = datetime.fromisoformat(row["utc_valid"]).replace(tzinfo=UTC)
        except ValueError:
            continue
        if t.minute:
            continue
        for column, (ours, scale) in ALBERTA_COLUMNS.items():
            try:
                x = float(row.get(column) or "")
            except ValueError:
                continue
            if ours == "temp_c":
                x = (x - 32) / 1.8
            elif x < 0:
                continue  # a sensor fault
            else:
                x *= scale
            out.setdefault(sid, {}).setdefault(ours, {})[t] = x
    return out


def _read_alberta(fetcher: Fetcher, box: Box, begin: datetime, now: datetime) -> Got:
    sites = {k: s for k, s in ALBERTA.items() if model.inside(box, s.lat, s.lon)}
    if not sites:
        return []
    stamp = "%Y-%m-%dT%H:%MZ"
    text = fetcher.get_text(
        IEM,
        {
            "network": "AB_DCP",
            "stations": ",".join(sites),
            "sts": (begin - timedelta(hours=4)).strftime(stamp),
            "ets": (now + timedelta(hours=1)).strftime(stamp),
            "what": "dl",
            "delim": "comma",
        },
        source=IEM_SOURCE,
    )
    return [(sites[sid], readings_of(v)) for sid, v in alberta_values(text).items() if sid in sites]


# --- all of them -------------------------------------------------------------------------


def _network(sid: str) -> str:
    """Which of the networks here a station is of."""
    return "alberta" if sid in ALBERTA else "bc-asws" if sid.endswith(BC_SUFFIX) else "snotel"


def refresh(
    folder: Path, fetcher: Fetcher, box: Box, now: datetime | None = None
) -> StationsNowOut:
    """Read the networks and write the source's files; one that fails keeps what it had,
    and so does a station that sent nothing."""
    now = now or datetime.now(UTC)
    start = model.first_hour(now)
    prev = model.read_days(folder, "snow")
    before = list(prev.stations.values()) if prev else []
    errors: list[str] = []
    out: list[WeatherStation] = []
    readers: dict[str, Callable[[datetime], Got]] = {
        "snotel": lambda begin: _read_snotel(fetcher, box, begin, now, errors),
        "bc-asws": lambda begin: _read_bc(fetcher, box, begin, errors),
        "alberta": lambda begin: _read_alberta(fetcher, box, begin, now),
    }

    for network, read in readers.items():
        old = [s for s in before if _network(s.id) == network]
        begin = start
        if old:
            last = datetime.fromisoformat(max(s.obs_time for s in old)).replace(minute=0)
            begin = max(start, last - timedelta(hours=OVERLAP_H))
        got: Got = []
        try:
            got = read(begin)
        except (FetchError, ValueError, TypeError, KeyError) as e:
            if not any(x.startswith(network) for x in errors):
                errors.append(f"{network}: {e}")
        new = model.merge(prev, got, begin, now)
        out += new
        ids = {s.id for s in new}
        if prev:
            rest = (model.kept(s, prev.start, start, now) for s in old if s.id not in ids)
            out += [s for s in rest if s]
    # Those whose depth is only in NOAA's files.
    lent = [s for s in out if s.id in madis.SAME_STATION]
    out = [s for s in out if s.id not in madis.SAME_STATION]
    return model.write(folder, "snow", out + madis.with_depth(folder, lent, now), now, errors)
