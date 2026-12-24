"""Weather stations in the western US, from NOAA's public API (api.weather.gov, open data,
no key): ski areas' and avalanche centers' own, and every other station near a ski area.

The stations at Crystal's base, Green Valley, Campbell Basin and summit (and at Alpental,
Alta, Jackson Hole, Mammoth and some 200 other spots) belong to resorts and avalanche
centers. They share their readings with NOAA, whose API serves them with every other
station in the country: highway departments', fire weather, airports', utilities', people's
own. Each names the network it came from, so the resorts' are found by network, and the
rest by where they are: within `SKI_KM` of a ski area or `SPOT_KM` of a saved location. A
station one of them adds turns up by itself.

The API has temperature, humidity and wind. It has no snow depth (`madis` reads that from
NOAA's files, and it's added here), and these stations' precipitation doesn't come through.
SNOTEL's are left out here: `snow` reads them whole.

The worker reads the station lists once a week, state by state (`sites.json`), and every
station's readings every hour. After the first time it asks only for the last few hours and
adds them to what it has. Readings can come in hours late (NWAC's by about three) and the
newest are often blank, so "now" is each value's newest reading, if it's recent. A station
or a state that fails keeps what it had. Many listed stations are long gone, or measure a
river: one with nothing to say is asked again only a day later (`quiet.json`).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from pydantic import BaseModel

from snowwatch.geo import haversine_km
from snowwatch.http import Fetcher, FetchError
from snowwatch.sources.base import Request, fetch
from snowwatch.sources.eccc import nice_name
from snowwatch.sources.nws import BASE
from snowwatch.wx import madis, model
from snowwatch.wx.model import Box, Kind, Reading, Site, StationsNowOut, WeatherStation

log = logging.getLogger("snowwatch.wx.noaa")

SOURCE = "nws-stations"
STATES = ("WA", "OR", "ID", "MT", "WY", "UT", "CO", "CA", "NV", "NM", "AZ")
# NOAA's tag for each ski area's or avalanche center's network: whose stations they are,
# and the mountain to put before their names where the names leave it out ("Chair 1 Top").
NETWORKS: dict[str, tuple[str, str]] = {
    "MesoWest:NWAVAL": ("Northwest Avalanche Center", ""),
    "MesoWest:AVALANCHE": ("Avalanche center", ""),
    "MesoWest:BTAVAL": ("Bridger-Teton Avalanche Center", ""),
    "MesoWest:SHASAVAL": ("Mount Shasta Avalanche Center", ""),
    "MesoWest:GNP": ("Avalanche center", ""),
    "MesoWest:SNOWNET": ("SnowNet", ""),
    "MesoWest:DEERVLY": ("Deer Valley", "Deer Valley"),
    "MesoWest:PCMR": ("Park City Mountain", "Park City"),
    "MesoWest:SNOWBIRD": ("Snowbird", "Snowbird"),
    "MesoWest:TAOS": ("Taos Ski Valley", "Taos"),
    "MesoWest:MAMMOTH": ("Mammoth Mountain", "Mammoth"),
    "MesoWest:TAHOE": ("Palisades Tahoe", ""),
}
# In those networks, but not on a mountain: Salt Lake City's airport and weather office.
NOT_MOUNTAIN = {"SLCBY", "SLCCF", "SLCNW"}
# The others, shown near a ski area or a saved location.
OTHERS: dict[str, tuple[str, Kind]] = {
    "RAWS": ("Fire weather (RAWS)", "weather"),
    "ASOS": ("Airport", "weather"),
    "ASOS-HFM": ("Airport", "weather"),
    "NonFedAWOS": ("Airport", "weather"),
    "HADS": ("NOAA hydrology", "weather"),
    "CoAgMet": ("CoAgMET", "weather"),
    "APRSWXNET": ("Personal station", "home"),
    "ITD": ("Idaho Transportation", "road"),
    "MesoWest:UTAH DOT": ("Utah DOT", "road"),
    "MesoWest:ODOT": ("Oregon DOT", "road"),
    "MesoWest:WA DOT": ("Washington State DOT", "road"),
    "MesoWest:CDOT": ("Colorado DOT", "road"),
    "MesoWest:CALTRANS": ("Caltrans", "road"),
    "MesoWest:MT DOT": ("Montana DOT", "road"),
    "MesoWest:WYDOT": ("Wyoming DOT", "road"),
    "MesoWest:NV DOT": ("Nevada DOT", "road"),
    "MesoWest:NMDOT": ("New Mexico DOT", "road"),
    "MesoWest:AZDOT": ("Arizona DOT", "road"),
    "MesoWest:UPR": ("Union Pacific", "road"),
    "MesoWest:SC-EDISON": ("Southern California Edison", "road"),
    "MesoWest:PGE": ("PG&E", "road"),
    "MesoWest:PACIFICORP": ("PacifiCorp", "road"),
    "MesoWest:NV-ENERGY": ("NV Energy", "road"),
    "MesoWest:LIBERTY": ("Liberty Utilities", "road"),
    "MesoWest:AVISTA": ("Avista", "road"),
    "MesoWest:PSE": ("Puget Sound Energy", "road"),
    "MesoWest:PGN": ("Portland General Electric", "road"),
    "MesoWest:SDGE": ("San Diego Gas & Electric", "road"),
}
# Many come with no network named, resorts' too: told by their ids. Whose, what kind, and
# the mountain to put before the name.
UNTAGGED: tuple[tuple[str, str, Kind, str], ...] = (
    (r"CA[A-Z0-9]{3}", "Colorado Avalanche Information Center", "mountain", ""),
    (r"SOL([A-Z]{2})?", "Solitude", "mountain", ""),
    (r"PCM[A-Z0-9]+", "Park City Mountain", "mountain", "Park City"),
    (r"MTH\d+", "Mammoth Mountain", "mountain", "Mammoth"),
    (r"KW[A-Z]{3}", "Kirkwood", "mountain", "Kirkwood"),
    (r"YC[A-Z]{3}", "Yellowstone Club", "mountain", ""),
    (r"UU[A-Z]{3}", "University of Utah", "mountain", ""),
    (r"OSUSP", "Oregon State University", "mountain", ""),
    (r"SUN\d+", "Northwest Avalanche Center", "mountain", ""),
    (r"VEIA\w+|AVWX\w+", "Airport", "weather", ""),
    (r"A\d{4}|AN\d{3}|ODEQ\w+", "Air quality", "weather", ""),
    (r"\d{3}(ID|NW)|NV\d{3}", "Power company", "road", ""),
    (r"APRS_\w+|XL\d+|[A-Z]\d{4}|AU\d{3}", "Personal station", "home", ""),
)
# Read whole from NRCS (`snow`), or never a reading worth asking for: cooperative
# observers' daily records and reservoirs'.
LEFT_OUT = "MesoWest:SNOTEL"
LEFT_OUT_IDS = ("COOP", "USBR")
SKI_KM = 10.0
SPOT_KM = 15.0
STATION_PAGE = "https://www.weather.gov/wrh/timeseries?site={id}"

SITES_DAYS = 7  # how often a state's station list is read again
MAX_PAGES = 40  # of 500 stations; California has 17
FULL_PAGE = 500  # readings in an answer at most: two days from a station reading every 5 min
READING_PAGES = 5
OVERLAP_H = 8  # asked for again each time: readings come in late
QUIET_H = 24  # a station with nothing to say is asked again this much later
THREADS = 3  # requests under way at once, each still keeping the host's spacing
FIRST_WRITES = 10  # batches between writes the first time
BATCH = 24  # a batch with this many failures in it, half, ends the round: NOAA is down
# NOAA's own verdict on a reading: X failed its checks, B a person called it bad.
BAD_QC = {"X", "B"}
FIELDS = {
    "temp_c": "temperature",
    "humidity": "relativeHumidity",
    "wind_kmh": "windSpeed",
    "gust_kmh": "windGust",
    "wind_dir": "windDirection",
}

Point = tuple[float, float]


class StateSites(BaseModel):
    read_at: datetime
    around: str = ""  # which ski areas and locations it was read for
    sites: list[Site]


class SitesFile(BaseModel):
    states: dict[str, StateSites] = {}


# --- the stations -----------------------------------------------------------------------

# "9,875ft", "7075'", "Base 6200"; not Park City's lift called 9990.
_HEIGHT = re.compile(r"(\s*-\s*|\s+)(\d{1,2},\d{3}\s*(ft\b)?|\d{4,5}')|(?<=Base)\s+\d{4}$")
_DASH = re.compile(r"\s+-\s*|\s*-\s+|(?<=HOLE)-|(?<=VALLEY)-|(?<=^OV)-|(?<=^AM)-")
_SHORT = {"DV": "Deer Valley", "PC": "Park City", "OV": "Palisades", "AM": "Alpine Meadows"}


def station_name(name: str, mountain: str) -> str:
    """'DV - BALD EAGLE' → 'Deer Valley - Bald Eagle': the network's shorthand spelled
    out, capitals settled and the height, which has its own place, dropped."""
    parts = [p.strip() for p in _DASH.sub("\n", _HEIGHT.sub("", name)).split("\n") if p.strip()]
    if len(parts) > 1 and parts[0] in _SHORT:
        parts[0] = "" if _SHORT[parts[0]] == mountain else _SHORT[parts[0]]
    if mountain:
        parts.insert(0, mountain)
    text = " - ".join(p for p in parts if p)
    letters = [c for p in parts[1 if mountain else 0 :] for c in p if c.isalpha()]
    # "BRECKENRIDGE SKI AREA PEAK 8", "FW9179 Horseshoe Bend", "SCE Minaret Rd": the area
    # and the network are said elsewhere.
    text = re.sub(r"\s+SKI (AREA|RESORT)\b(\s+-)?", "", text)
    text = re.sub(r"^([A-Z]W\d{4}|SCE)\s+(?=\S)", "", text)
    if not letters or not all(c.isupper() for c in letters):
        return " ".join(text.split())
    words = [w if any(c.isdigit() for c in w) else nice_name(w) or w for w in text.split()]
    return " ".join(words).replace(" Of ", " of ")


def _who(sid: str, tags: Sequence[str]) -> tuple[str, Kind, str]:
    """A station's network, its kind and the mountain its name leaves out."""
    for t in tags:
        if t in OTHERS:
            return (*OTHERS[t], "")
    for ids, network, kind, mountain in UNTAGGED:
        if re.fullmatch(ids, sid):
            return network, kind, mountain
    return "NOAA", "weather", ""


class Around:
    """The ski areas and saved locations whose stations are wanted, in a grid of one
    degree so 20,000 stations are checked quickly."""

    def __init__(self, ski: Sequence[Point] = (), spots: Sequence[Point] = ()) -> None:
        self._grid: dict[tuple[int, int], list[tuple[float, float, float]]] = {}
        for points, km in ((ski, SKI_KM), (spots, SPOT_KM)):
            for lat, lon in points:
                self._grid.setdefault((round(lat), round(lon)), []).append((lat, lon, km))
        self.spots = list(spots)
        # The saved locations say when to read the lists again at once; a ski area added to
        # the catalog can wait for the week's turn.
        text = json.dumps(sorted((round(a, 2), round(b, 2)) for a, b in spots))
        self.key = hashlib.sha256(f"{bool(ski)}{text}".encode()).hexdigest()[:12]

    def has(self, lat: float, lon: float) -> bool:
        return any(
            haversine_km(lat, lon, a, b) <= km
            for i in (-1, 0, 1)
            for j in (-1, 0, 1)
            for a, b, km in self._grid.get((round(lat) + i, round(lon) + j), ())
        )


def parse_sites(page: Any, around: Around | None = None) -> list[Site]:
    """The resorts' and avalanche centers' stations in one page of NOAA's list, and the
    others that are near one of the places in `around`."""
    around = around or Around()
    out = []
    for f in (page.get("features") or []) if isinstance(page, dict) else []:
        try:
            p = f["properties"]
            tags = p.get("dataProviders") or []
            tag = next((t for t in tags if t in NETWORKS), None)
            sid = str(p["stationIdentifier"])
            if sid in NOT_MOUNTAIN or not re.fullmatch(r"[A-Za-z0-9_]{2,24}", sid):
                continue
            lon, lat = (float(x) for x in f["geometry"]["coordinates"][:2])
            if tag is None and (
                LEFT_OUT in tags or sid.startswith(LEFT_OUT_IDS) or not around.has(lat, lon)
            ):
                continue
            elev = (p.get("elevation") or {}).get("value")
            kind: Kind
            if tag is not None:
                (network, mountain), kind = NETWORKS[tag], "mountain"
            else:
                network, kind, mountain = _who(sid, tags)
            out.append(
                Site(
                    id=sid,
                    name=station_name(str(p.get("name") or sid), mountain),
                    network=network,
                    kind=kind,
                    lat=round(lat, 5),
                    lon=round(lon, 5),
                    elev_m=None if elev is None else round(float(elev)),
                    tz=str(p.get("timeZone") or "America/Denver"),
                    url=STATION_PAGE.format(id=sid),
                )
            )
        except (KeyError, TypeError, ValueError):
            continue
    return out


def _state_sites(fetcher: Fetcher, state: str, around: Around) -> list[Site]:
    """Every page of a state's list. The next page's address comes with each one."""
    out: list[Site] = []
    req = Request("nws_sites", SOURCE, f"{BASE}/stations", {"state": state, "limit": "500"})
    for _ in range(MAX_PAGES):
        page = fetch(fetcher, req)
        if not isinstance(page, dict) or not isinstance(page.get("features"), list):
            raise ValueError(f"{state}: not a station list")
        out += parse_sites(page, around)
        nxt = (page.get("pagination") or {}).get("next")
        if not page["features"] or not nxt:
            return out
        if urlsplit(nxt).netloc != urlsplit(BASE).netloc:
            raise ValueError(f"{state}: the next page is on another host")
        req = Request("nws_sites", SOURCE, nxt)
    return out


def sites(
    path: Path, fetcher: Fetcher, now: datetime, errors: list[str], around: Around | None = None
) -> list[Site]:
    """The stations, from the weekly list; a state whose turn has come (or all of them, when
    the saved locations have changed) is read again, and keeps what it had if that fails.
    Ski areas' own first, then the closest to a saved location."""
    around = around or Around()
    try:
        have = SitesFile.model_validate_json(path.read_bytes())
    except (OSError, ValueError):
        have = SitesFile()
    changed = False
    for state in STATES:
        got = have.states.get(state)
        fresh = got is not None and got.around == around.key
        if got and fresh and now - got.read_at < timedelta(days=SITES_DAYS):
            continue
        try:
            have.states[state] = StateSites(
                read_at=now, around=around.key, sites=_state_sites(fetcher, state, around)
            )
            changed = True
        except (FetchError, ValueError, TypeError) as e:
            errors.append(f"station list {state}: {e}")
    if changed:
        model.write_text(path, have.model_dump_json(exclude_none=True))
    out: list[Site] = []
    spots: set[Point] = set()
    every = [s for state in STATES if state in have.states for s in have.states[state].sites]
    every.sort(
        key=lambda s: (
            s.kind != "mountain",
            min((haversine_km(s.lat, s.lon, *p) for p in around.spots), default=0.0),
        )
    )
    for s in every:
        # The same instruments listed twice (Sun Valley's, by the hour and by the minute).
        if (s.lat, s.lon) not in spots:
            spots.add((s.lat, s.lon))
            out.append(s)
    return out


# --- their readings ---------------------------------------------------------------------


def parse_readings(blob: Any) -> list[Reading]:
    """A station's readings, oldest first: each time with the values it has. NOAA gives
    °C, % and km/h whatever the station measures in; a value in anything else is dropped."""
    units = {"temperature": "degC", "relativeHumidity": "percent", "windDirection": "degree"}
    out = []
    feats = blob.get("features") if isinstance(blob, dict) else None
    if not isinstance(feats, list):
        raise ValueError("not a list of observations")
    for f in feats:
        try:
            p = f["properties"]
            t = datetime.fromisoformat(p["timestamp"]).astimezone(UTC)
        except (KeyError, TypeError, ValueError):
            continue
        got: dict[str, float] = {}
        for ours, theirs in FIELDS.items():
            q = p.get(theirs)
            v = q.get("value") if isinstance(q, dict) else None
            if v is None or q.get("qualityControl") in BAD_QC:
                continue
            if units.get(theirs, "km_h-1") not in str(q.get("unitCode")):
                continue
            if (x := model.valid(ours, v)) is not None:
                got[ours] = x
        if got:
            out.append((t, got))
    out.sort(key=lambda r: r[0])
    return out


def _read_station(fetcher: Fetcher, site: Site, since: datetime) -> list[Reading]:
    """A station's readings from `since` on. An answer has the newest 500 at most and the
    address of the ones before; if those fail, the newest are still worth having."""
    req = Request(
        "nws_readings",
        SOURCE,
        f"{BASE}/stations/{site.id}/observations",
        {"start": since.strftime("%Y-%m-%dT%H:%M:%SZ")},
    )
    out: list[Reading] = []
    for page in range(READING_PAGES):
        try:
            blob = fetch(fetcher, req)
            got = parse_readings(blob)
        except (FetchError, ValueError, TypeError):
            if page == 0:
                raise
            break
        out += got
        nxt = (blob.get("pagination") or {}).get("next")
        if len(blob["features"]) < FULL_PAGE or not got or got[0][0] <= since or not nxt:
            break
        if urlsplit(nxt).netloc != urlsplit(BASE).netloc:
            break
        req = Request("nws_readings", SOURCE, nxt)
    return sorted((r for r in out if r[0] >= since), key=lambda r: r[0])


def _quiet(path: Path) -> dict[str, str]:
    try:
        got = json.loads(path.read_text())
        return {str(k): str(v) for k, v in got.items()}
    except (OSError, ValueError, AttributeError):
        return {}


def _with_files(
    folder: Path, stations: list[WeatherStation], now: datetime
) -> list[WeatherStation]:
    """The stations with what NOAA has in files of its own: snow depth and gauges."""
    return madis.with_gauges(folder, madis.with_depth(folder, stations, now), now)


def put_files(folder: Path, now: datetime | None = None) -> None:
    """The stations as last read, with the snow depth and the gauges as just read: reading
    them all again takes a quarter of an hour, and the snow needn't wait for it."""
    now = now or datetime.now(UTC)
    prev = model.read_days(folder, "noaa")
    if prev is None:
        return
    start = model.first_hour(now)
    stations = [
        s for old in prev.stations.values() if (s := model.kept(old, prev.start, start, now))
    ]
    model.write(folder, "noaa", _with_files(folder, stations, now), now, prev.errors)


def refresh(
    folder: Path,
    fetcher: Fetcher,
    box: Box,
    around: Around | None = None,
    now: datetime | None = None,
) -> StationsNowOut:
    """Read every station and write the source's files. A few minutes: a request a station,
    spaced out as NOAA asks."""
    now = now or datetime.now(UTC)
    start = model.first_hour(now)
    errors: list[str] = []
    prev = model.read_days(folder, "noaa")
    was = prev.start if prev else start
    before = prev.stations if prev else {}
    quiet = _quiet(folder / "quiet.json")
    asked_since = (now - timedelta(hours=QUIET_H)).isoformat()

    def since(old: WeatherStation | None) -> datetime:
        """From when to ask: its last reading, less the time readings take to come in."""
        if old is None:
            return start
        last = datetime.fromisoformat(old.obs_time).replace(minute=0, second=0, microsecond=0)
        return max(start, last - timedelta(hours=OVERLAP_H))

    def ask(site: Site) -> list[Reading] | Exception:
        try:
            return _read_station(fetcher, site, since(before.get(site.id)))
        except FetchError as e:
            # A station NOAA doesn't know any more isn't a failure.
            return [] if e.status == 404 else e
        except (ValueError, TypeError) as e:
            return e

    wanted = [
        s
        for s in sites(folder / "sites.json", fetcher, now, errors, around)
        if model.inside(box, s.lat, s.lon)
    ]
    todo = [s for s in wanted if s.id in before or quiet.get(s.id, "") < asked_since]
    got: dict[str, list[Reading] | Exception] = {}

    def written() -> StationsNowOut:
        """Write what there is: the stations read, and the others as they were."""
        out: list[WeatherStation] = []
        silent: dict[str, str] = {}
        failed = 0
        for site in wanted:
            old, answer = before.get(site.id), got.get(site.id)
            s = None
            if isinstance(answer, list):
                hours = model.hours_of(old, was) if old else {}
                s = model.station(site, answer, since(old), hours, start, now)
            elif site.id in asked:
                failed += 1
                log.info("noaa stations: %s: %s", site.id, answer or "not asked")
            # Nothing new, or no answer: what it last sent stands until it's a day old.
            if s or (old and (s := model.kept(old, was, start, now))):
                out.append(s)
            elif isinstance(answer, list):
                silent[site.id] = now.isoformat()
            elif site.id in quiet:
                silent[site.id] = quiet[site.id]
        told = [*errors, f"{failed} stations not read"] if failed else errors
        out = _with_files(folder, out, now)
        model.write_text(folder / "quiet.json", json.dumps(silent))
        return model.write(folder, "noaa", out, now, told)

    asked = {s.id for s in todo}
    with ThreadPoolExecutor(THREADS) as pool:
        for i in range(0, len(todo), BATCH):
            batch = todo[i : i + BATCH]
            answers = list(pool.map(ask, batch))
            got.update(zip((s.id for s in batch), answers, strict=True))
            if sum(isinstance(a, Exception) for a in answers) * 2 >= len(batch) > 1:
                break
            # The first time takes a quarter of an hour: the ski areas' own come first, and
            # needn't wait for the rest.
            if prev is None and i // BATCH % FIRST_WRITES == FIRST_WRITES - 1:
                written()
    return written()
