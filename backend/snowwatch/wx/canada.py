"""Weather stations in BC, Alberta and Saskatchewan, from Environment Canada (ECCC).

Two readers, both open data without a key (Data Server End-use Licence; the partners'
stations are shared under it too, each named as its network):

- ECCC's API has its own stations, the airports', BC Wildfire Service's, BC's farm
  stations and Parks Canada's, all in one request: five days the first time, in pieces,
  then the last few hours each time.
- BC's highway stations (Brandywine, Rogers Pass, the Coquihalla, Allison Pass…) come only
  as a small file a station an hour on ECCC's file server. Each run reads the hours it's
  missing, newest first and no more than `MAX_FILES`, so two days fill in over the first
  runs.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import Iterable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

from snowwatch.http import Fetcher, FetchError
from snowwatch.sources.base import Request, fetch
from snowwatch.sources.eccc import nice_name
from snowwatch.wx import model
from snowwatch.wx.model import Box, Kind, Reading, Site, StationsNowOut

log = logging.getLogger("snowwatch.wx.canada")

SOURCE = "eccc-stations"
ROAD_SOURCE = "eccc-roads"
API = "https://api.weather.gc.ca/collections"
FILES = "https://dd.weather.gc.ca"
WEST = (48.0, -134.0, 60.0, -102.0)  # where to look: the map's box cuts it down

# ECCC's name for whose station it is, in words.
PROVIDERS: dict[str, tuple[str, Kind]] = {
    "MSC": ("Environment Canada", "weather"),
    "NAV CANADA": ("Airport", "weather"),
    "BC-FOR": ("BC Wildfire Service", "weather"),
    "BC-MAF": ("BC Agriculture", "weather"),
    "PC-NRMB": ("Parks Canada", "weather"),
    "AAFC": ("Agriculture Canada", "weather"),
}
ROADS: tuple[str, Kind] = ("BC highways", "road")
ROAD_ID = "BC_TRAN_"

# Our name, and ECCC's for it: the first a station has. Wind over ten minutes, gusts over
# the hour, precipitation in the hour before.
KEYS: dict[str, tuple[str, ...]] = {
    "temp_c": ("air_temp",),
    "humidity": ("rel_hum",),
    "wind_kmh": (
        "avg_wnd_spd_10m_pst10mts",
        "avg_wnd_spd_pst10mts",
        "avg_wnd_spd_10m_pst2mts",
        "avg_wnd_spd_pst1mt",
    ),
    "wind_dir": (
        "avg_wnd_dir_10m_pst10mts",
        "avg_wnd_dir_pst10mts",
        "avg_wnd_dir_10m_pst2mts",
        "avg_wnd_dir_pst1mt",
    ),
    "gust_kmh": ("max_wnd_spd_10m_pst1hr", "max_wnd_spd_pst1hr"),
    "depth_cm": ("avg_snw_dpth_pst5mts", "snw_dpth"),
    "precip_mm": ("pcpn_amt_pst1hr", "rnfl_amt_pst1hr"),
}
UNITS = {"temp_c": "°C", "wind_kmh": "km/h", "gust_kmh": "km/h", "depth_cm": "cm"}
GOOD_QA = 100  # ECCC's verdict on a value: less is suspect or wrong

WINDOW_H = 12  # hours in one request: about 6,000 readings
PAGE = 10_000  # its most in one answer
OVERLAP_H = 6  # asked for again each time: readings come in late

ROAD_HOURS = 48  # how far back the highway stations' files are read
ROAD_LATE_M = 25  # an hour's files are there this long after it
ROAD_RETRY_H = 3  # an hour missing from a station is asked for again this long
MAX_FILES = 600  # a run
THREADS = 4
BATCH = 40
QUIET_H = 24


def time_zone(lat: float, lon: float) -> str:
    """Which clock a place in western Canada keeps, by where it is: near enough for a
    chart's days. BC's south-east (Golden, Kicking Horse, Fernie) keeps Alberta's."""
    if lon > -110:
        return "America/Regina"
    border = -120.0 if lat > 53.8 else -120.0 + (53.8 - lat) * (5.93 / 4.8)
    if lon > border or (lat < 51.6 and lon > -117.2):
        return "America/Edmonton"
    return "America/Vancouver"


def _site(sid: str, name: str, network: tuple[str, Kind], at: Iterable[Any]) -> Site:
    lon, lat, *rest = (float(x) for x in at)
    elev = rest[0] if rest else 0.0
    return Site(
        id=sid,
        # "WHISTLER A CS (AUT)": how it's run, not where it is.
        name=nice_name(re.sub(r"(\s*\((AUT|MAN)\)|\s+(R?CS|AUTO))+\s*$", "", name.strip())) or sid,
        network=network[0],
        kind=network[1],
        lat=round(lat, 5),
        lon=round(lon, 5),
        elev_m=round(elev) if elev > 0 else None,  # 0: not given
        tz=time_zone(lat, lon),
    )


# --- the API -----------------------------------------------------------------------------


NEEDED = ("msc_id-value", "stn_nam-value", "date_tm-value", "data_pvdr-value")


def properties(blob: Any) -> str:
    """What to ask for of what the API has just now (its own list): one name it doesn't
    know and it refuses the whole request, and the list follows what stations have sent."""
    has = blob.get("properties") if isinstance(blob, dict) else None
    if not isinstance(has, dict):
        raise ValueError("not a list of properties")
    keys = [f"{k}{end}" for ks in KEYS.values() for k in ks for end in ("", "-qa", "-uom")]
    return ",".join([*NEEDED, *(k for k in keys if k in has)])


def api_request(begin: datetime, end: datetime, offset: int, props: str) -> Request:
    s, w, n, e = WEST
    stamp = "%Y-%m-%dT%H:%M:%SZ"
    return Request(
        "eccc_swob",
        SOURCE,
        f"{API}/swob-realtime/items",
        {
            "f": "json",
            "limit": str(PAGE),
            "offset": str(offset),
            "bbox": f"{w:g},{s:g},{e:g},{n:g}",
            "datetime": f"{begin.strftime(stamp)}/{end.strftime(stamp)}",
            "_is-minutely_obs-value": "false",
            "properties": props,
        },
    )


def _pick(p: dict[str, Any]) -> dict[str, float]:
    """One reading's values, from ECCC's names, checks and units."""
    out: dict[str, float] = {}
    for ours, theirs in KEYS.items():
        for k in theirs:
            if p.get(k) is None or p.get(f"{k}-qa", GOOD_QA) != GOOD_QA:
                continue
            if p.get(f"{k}-uom", UNITS.get(ours)) != UNITS.get(ours, p.get(f"{k}-uom")):
                continue
            if (v := model.valid(ours, p[k])) is not None:
                out[ours] = v
                break
    return out


def parse_api(blob: Any, into: dict[str, tuple[Site, list[Reading]]]) -> int:
    """Add an answer's readings to each station's; how many it had."""
    feats = blob.get("features") if isinstance(blob, dict) else None
    if not isinstance(feats, list):
        raise ValueError("not a list of observations")
    for f in feats:
        try:
            p = f["properties"]
            sid, provider = str(p["msc_id-value"]), str(p["data_pvdr-value"])
            if provider not in PROVIDERS or not re.fullmatch(r"[A-Za-z0-9_-]{2,32}", sid):
                continue
            t = datetime.fromisoformat(p["date_tm-value"]).astimezone(UTC)
            if not (vals := _pick(p)):
                continue
            if sid not in into:
                at = f["geometry"]["coordinates"]
                into[sid] = (_site(sid, str(p["stn_nam-value"]), PROVIDERS[provider], at), [])
            into[sid][1].append((t, vals))
        except (KeyError, TypeError, ValueError):
            continue
    return len(feats)


def _read_api(
    fetcher: Fetcher, begin: datetime, now: datetime
) -> dict[str, tuple[Site, list[Reading]]]:
    out: dict[str, tuple[Site, list[Reading]]] = {}
    url = f"{API}/swob-realtime/queryables"
    props = properties(fetch(fetcher, Request("eccc_swob_names", SOURCE, url, {"f": "json"})))
    while begin < now:
        end = min(begin + timedelta(hours=WINDOW_H), now)
        offset = 0
        while True:
            n = parse_api(fetch(fetcher, api_request(begin, end, offset, props)), out)
            offset += n
            if n < PAGE:
                break
        begin = end
    for _, readings in out.values():
        readings.sort(key=lambda r: r[0])
    return out


# --- BC's highway stations -----------------------------------------------------------------


def road_sites(blob: Any) -> list[Site]:
    """BC's highway stations in ECCC's list of its partners' stations."""
    feats = blob.get("features") if isinstance(blob, dict) else None
    if not isinstance(feats, list):
        raise ValueError("not a station list")
    out = []
    for f in feats:
        try:
            sid = str(f["properties"]["msc_id"])
            if re.fullmatch(ROAD_ID + r"[A-Za-z0-9]{1,16}", sid):
                name = str(f["properties"]["name_en"])
                out.append(_site(sid, name, ROADS, f["geometry"]["coordinates"]))
        except (KeyError, TypeError, ValueError):
            continue
    return out


def road_url(sid: str, t: datetime) -> str:
    """A station's file for an hour. The server's folders are by day, twice over."""
    n, day = sid.removeprefix(ROAD_ID), t.strftime("%Y%m%d")
    return (
        f"{FILES}/{day}/WXO-DD/observations/swob-ml/partners/bc-tran/{day}/{n}/"
        f"{t.strftime('%Y-%m-%d-%H00')}-bc-tran-{n}-AUTO-swob.xml"
    )


def parse_road(text: str) -> Reading | None:
    """The one reading in a highway station's file."""
    if "<!ENTITY" in text or "<!DOCTYPE" in text:
        raise ValueError("a file with declarations isn't read")
    try:
        root = ET.fromstring(text.encode())
    except ET.ParseError as e:
        raise ValueError(f"not XML: {e}") from e
    p: dict[str, Any] = {}
    for el in root.iter():
        if not el.tag.endswith("}element"):
            continue
        k, v = el.get("name", ""), el.get("value", "")
        try:
            p[k] = v if k == "date_tm" else float(v)
        except ValueError:
            continue  # "MSNG", or words
        p[f"{k}-uom"] = el.get("uom")
        for q in el:
            if q.get("name") == "qa_summary" and (qa := q.get("value", "")).lstrip("-").isdigit():
                p[f"{k}-qa"] = int(qa)
    if "date_tm" not in p:
        raise ValueError("no time in the file")
    vals = _pick(p)
    return (datetime.fromisoformat(p["date_tm"]).astimezone(UTC), vals) if vals else None


def _state(path: Path) -> tuple[set[str], dict[str, str]]:
    """The hours already read whole, and the stations that had nothing to say, and when."""
    try:
        got = json.loads(path.read_text())
        return set(got["hours"]), dict(got["quiet"])
    except (OSError, ValueError, KeyError, TypeError):
        return set(), {}


def _read_roads(
    fetcher: Fetcher, state: Path, prev: model.Days | None, box: Box, now: datetime
) -> list[tuple[Site, list[Reading]]]:
    blob = fetch(
        fetcher,
        Request(
            "eccc_partners",
            ROAD_SOURCE,
            f"{API}/swob-partner-stations/items",
            {"f": "json", "limit": str(PAGE), "bbox": "-140,48,-114,60"},
        ),
    )
    every = [s for s in road_sites(blob) if model.inside(box, s.lat, s.lon)]
    if not every:
        raise ValueError("no highway stations in the list")
    done, quiet = _state(state)
    again = (now - timedelta(hours=QUIET_H)).isoformat()
    had: dict[str, set[datetime]] = {}
    if prev:
        for sid, was in prev.stations.items():
            if sid.startswith(ROAD_ID):
                had[sid] = set(model.hours_of(was, prev.start))
    last = (now - timedelta(minutes=ROAD_LATE_M)).replace(minute=0, second=0, microsecond=0)
    todo: list[tuple[Site, datetime]] = []
    asked: list[datetime] = []
    for i in range(ROAD_HOURS):
        t = last - timedelta(hours=i)
        late = i < ROAD_RETRY_H
        if not late and t.isoformat() in done:
            continue
        hour = [
            (s, t)
            for s in every
            if t not in had.get(s.id, ()) and (s.id in had or quiet.get(s.id, "") < again)
        ]
        if todo and len(todo) + len(hour) > MAX_FILES:
            break
        todo += hour
        asked.append(t)

    def ask(x: tuple[Site, datetime]) -> Reading | Exception | None:
        try:
            return parse_road(fetcher.get_text(road_url(x[0].id, x[1]), source=ROAD_SOURCE))
        except FetchError as e:
            return None if e.status == 404 else e  # nothing from it that hour
        except ValueError as e:
            return e

    got: dict[str, list[Reading]] = {s.id: [] for s in every}
    failed: set[datetime] = set()
    with ThreadPoolExecutor(THREADS) as pool:
        for i in range(0, len(todo), BATCH):
            batch = todo[i : i + BATCH]
            answers = list(pool.map(ask, batch))
            for (s, t), a in zip(batch, answers, strict=True):
                if isinstance(a, Exception):
                    failed.add(t)
                    log.info("bc highways: %s: %s", s.id, a)
                elif a:
                    got[s.id].append(a)
            if sum(isinstance(a, Exception) for a in answers) * 2 >= len(batch):
                if i == 0:
                    raise next(a for a in answers if isinstance(a, Exception))
                failed |= {t for _, t in todo[i:]}
                break
    first = last - timedelta(hours=ROAD_HOURS)
    done = {h for h in done if h >= first.isoformat()}
    done |= {t.isoformat() for t in asked if t not in failed}
    if last not in failed:
        for s in every:
            if s.id in had or got[s.id]:
                quiet.pop(s.id, None)
            elif quiet.get(s.id, "") < again:
                quiet[s.id] = now.isoformat()
    model.write_text(state, json.dumps({"hours": sorted(done), "quiet": quiet}))
    # With the hours it had: a run may only have filled in some from the day before.
    out = []
    for s in every:
        old = prev.stations.get(s.id) if prev else None
        rows = model.hours_of(old, prev.start) if old and prev else {}
        rows |= dict(got[s.id])
        out.append((s, sorted(rows.items(), key=lambda r: r[0])))
    return out


# --- both --------------------------------------------------------------------------------


def refresh(
    folder: Path, fetcher: Fetcher, box: Box, now: datetime | None = None
) -> StationsNowOut:
    """Read both and write the source's files; the one that fails keeps what it had."""
    now = now or datetime.now(UTC)
    start = model.first_hour(now)
    prev = model.read_days(folder, "canada")
    errors: list[str] = []
    api: list[model.WeatherStation] = []
    roads: list[model.WeatherStation] = []
    before = list(prev.stations.values()) if prev else []

    def stood(road: bool) -> list[model.WeatherStation]:
        if not prev:
            return []
        old = [s for s in before if s.id.startswith(ROAD_ID) == road]
        return [k for s in old if (k := model.kept(s, prev.start, start, now))]

    try:
        begin = start
        # From where the API's own readings end, however long the worker was off.
        times = [s.obs_time for s in before if not s.id.startswith(ROAD_ID)]
        if times:
            last = datetime.fromisoformat(max(times)).replace(minute=0)
            begin = max(start, last - timedelta(hours=OVERLAP_H))
        got = _read_api(fetcher, begin, now)
        inside = [x for x in got.values() if model.inside(box, x[0].lat, x[0].lon)]
        api = model.merge(prev, inside, begin, now)
        ids = {s.id for s in api}
        api += [s for s in stood(road=False) if s.id not in ids]
    except (FetchError, ValueError, TypeError) as e:
        errors.append(f"eccc: {e}")
        api = stood(road=False)
    try:
        read = _read_roads(fetcher, folder / "roads.json", prev, box, now)
        roads = model.merge(prev, read, start - timedelta(hours=1), now)
    except (FetchError, ValueError, TypeError) as e:
        errors.append(f"bc highways: {e}")
        roads = stood(road=True)
    return model.write(folder, "canada", api + roads, now, errors)
