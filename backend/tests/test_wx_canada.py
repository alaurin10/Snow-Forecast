"""Weather stations in western Canada, from Environment Canada (snowwatch/wx/canada.py)."""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx
import pytest

from snowwatch.http import Fetcher
from snowwatch.wx import canada, model, store

NOW = datetime(2026, 12, 20, 22, 40, tzinfo=UTC)
TOP = NOW.replace(minute=0)
BOX = (31.0, -134.0, 57.0, -102.0)


def ob(
    sid: str,
    t: datetime,
    provider: str = "MSC",
    at: tuple[float, ...] = (-122.95, 50.13, 659.0),
    name: str = "WHISTLER - NESTERS",
    **vals: Any,
) -> dict[str, Any]:
    p = {
        "msc_id-value": sid,
        "stn_nam-value": name,
        "date_tm-value": t.strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "data_pvdr-value": provider,
    }
    return {"geometry": {"coordinates": list(at)}, "properties": p | vals}


ROAD = """<?xml version="1.0"?><om:Obs xmlns:om="http://www.opengis.net/om/1.0"
xmlns="http://dms.ec.gc.ca/schema/point-observation/2.0"><elements>
<element name="date_tm" uom="datetime" value="{t}"/>
<element name="stn_elev" uom="m" value="496"/>
<element name="air_temp" uom="°C" value="{temp}">
<qualifier name="qa_summary" value="100"/></element>
<element name="rel_hum" uom="%" value="85"><qualifier name="qa_summary" value="10"/></element>
<element name="snw_dpth" uom="cm" value="41"/>
<element name="pcpn_amt_pst1hr" uom="mm" value="1.2"/>
<element name="avg_wnd_spd_pst10mts" uom="km/h" value="MSNG"/>
</elements></om:Obs>"""


class Eccc:
    """A stand-in for ECCC's API and its file server."""

    def __init__(self) -> None:
        self.obs: list[dict[str, Any]] = []
        self.roads: dict[str, set[datetime]] = {}  # station number → the hours it has
        self.down: set[str] = set()
        self.spans: list[str] = []
        self.files: list[str] = []

    def __call__(self, req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.url.host == "dd.weather.gc.ca":
            self.files.append(path)
            m = re.search(r"/(\d+)/(\d{4}-\d\d-\d\d)-(\d\d)00-bc-tran-(\d+)-AUTO-swob.xml$", path)
            assert m and m[1] == m[4]
            t = datetime.fromisoformat(f"{m[2]}T{m[3]}:00+00:00")
            assert f"/{t:%Y%m%d}/WXO-DD/" in path
            if "files" in self.down:
                return httpx.Response(500)
            if t not in self.roads.get(m[1], ()):
                return httpx.Response(404)
            text = ROAD.format(t=t.strftime("%Y-%m-%dT%H:%M:%S.000Z"), temp=-t.hour / 10)
            return httpx.Response(200, text=text, headers={"content-type": "application/xml"})
        if "partner-stations" in path:
            feats = [
                {
                    "geometry": {"coordinates": [-123.118, 50.054, 496.0]},
                    "properties": {"msc_id": f"BC_TRAN_{n}", "name_en": "BRANDYWINE"},
                }
                for n in self.roads
            ]
            other = {"geometry": {"coordinates": [0, 0]}, "properties": {"msc_id": "BC_WMB_1"}}
            return httpx.Response(200, json={"features": [*feats, other]})
        if "api" in self.down:
            return httpx.Response(500)
        if path.endswith("/queryables"):
            names = ["air_temp", "air_temp-qa", "air_temp-uom", "snw_dpth", "rel_hum"]
            return httpx.Response(200, json={"properties": {n: {} for n in names}})
        self.spans.append(req.url.params["datetime"])
        self.props = req.url.params["properties"]
        a, b = (datetime.fromisoformat(x) for x in self.spans[-1].split("/"))
        feats = [
            f
            for f in self.obs
            if a <= datetime.fromisoformat(f["properties"]["date_tm-value"]) <= b
        ]
        return httpx.Response(200, json={"features": feats})


def run(eccc: Eccc, tmp: Path, now: datetime = NOW) -> model.StationsNowOut:
    with Fetcher(
        user_agent="t", transport=httpx.MockTransport(eccc), tries=1, host_spacing={}
    ) as f:
        return canada.refresh(tmp, f, BOX, now)


def hourly(tmp: Path, sid: str) -> model.StationSeries:
    got = store.read_station(tmp, sid)
    assert got is not None
    return got.station.hourly


def test_a_stations_values_are_checked_and_named(tmp_path: Path) -> None:
    eccc = Eccc()
    eccc.roads = {"11091": {TOP}}
    eccc.obs = [
        ob("1048899", TOP, air_temp=-2.34, snw_dpth=57, **{"air_temp-uom": "°C"}),
        ob("1048899", TOP - timedelta(hours=1), air_temp=-30, **{"air_temp-qa": 10}),
        ob("PC-X", TOP, "PC-NRMB", (-118.2, 51.0, 0.0), "CARIBOU CORNER (AUT)", rel_hum=101),
        ob("HYDRO", TOP, "BC-HYDRO", air_temp=1),  # not one of those read
        ob("NOTHING", TOP),
        ob("FAR", TOP, at=(-130.0, 58.0, 10.0), air_temp=1),  # outside the box
    ]
    out = run(eccc, tmp_path)
    assert out.errors == []
    by = {s.id: s for s in out.stations}
    assert sorted(by) == ["1048899", "BC_TRAN_11091", "PC-X"]
    w = by["1048899"]
    assert (w.name, w.network, w.kind) == ("Whistler - Nesters", "Environment Canada", "weather")
    assert (w.temp_c, w.depth_cm, w.elev_m, w.wind_kmh) == (-2.3, 57, 659, None)
    assert hourly(tmp_path, "1048899").temp_c == [*[None] * 120, -2.3]
    p = by["PC-X"]
    assert (p.name, p.network, p.elev_m, p.humidity) == (
        "Caribou Corner",
        "Parks Canada",
        None,
        100,
    )
    # Only what the API says it has is asked for.
    assert "snw_dpth" in eccc.props and "pcpn_amt_pst1hr" not in eccc.props


def test_five_days_at_first_then_the_last_hours(tmp_path: Path) -> None:
    eccc = Eccc()
    eccc.obs = [ob("A1", TOP - timedelta(hours=i), air_temp=-i / 10) for i in range(100)]
    eccc.roads = {"1": set()}
    run(eccc, tmp_path)
    assert len(eccc.spans) == 11 and eccc.spans[0].startswith("2026-12-15T22:00:00Z")
    eccc.spans.clear()
    eccc.obs = [ob("A1", TOP + timedelta(hours=1), air_temp=3)]
    run(eccc, tmp_path, NOW + timedelta(hours=1))
    assert [s.split("/")[0] for s in eccc.spans] == ["2026-12-20T16:00:00Z"]
    temps = hourly(tmp_path, "A1").temp_c or []
    assert temps[-3:] == [-0.1, 0, 3] and temps[20] == -9.9 and temps[19] is None


def test_highway_files_fill_in_backwards(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(canada, "MAX_FILES", 10)
    eccc = Eccc()
    eccc.roads = {"1": {TOP - timedelta(hours=i) for i in range(1, 60)}, "2": set()}
    out = run(eccc, tmp_path)
    (s,) = out.stations
    # The value it calls suspect and the missing one are left out.
    assert (s.temp_c, s.humidity, s.depth_cm, s.wind_kmh) == (-2.1, None, 41, None)
    assert (s.id, s.name, s.network, s.kind) == ("BC_TRAN_1", "Brandywine", "BC highways", "road")
    assert len(eccc.files) == 10
    had = [v for v in hourly(tmp_path, "BC_TRAN_1").precip_mm or [] if v is not None]
    assert had == [1.2] * 4
    # An hour on: the new hour, the one that hadn't come, and further back. The station that
    # had nothing to say isn't asked again today.
    eccc.files.clear()
    eccc.roads["1"] |= {TOP, TOP + timedelta(hours=1)}
    run(eccc, tmp_path, NOW + timedelta(hours=1))
    assert len(eccc.files) == 10 and not any("/2/" in f for f in eccc.files)
    temps = hourly(tmp_path, "BC_TRAN_1").temp_c or []
    assert sum(v is not None for v in temps) == 14
    assert temps[-2:] == [-2.2, -2.3]
    # Two days back at most, however often it runs.
    for h in range(2, 9):
        run(eccc, tmp_path, NOW + timedelta(hours=h))
    temps = hourly(tmp_path, "BC_TRAN_1").temp_c or []
    assert sum(v is not None for v in temps) <= canada.ROAD_HOURS + 8


def test_each_keeps_what_it_had_when_it_fails(tmp_path: Path) -> None:
    eccc = Eccc()
    eccc.obs = [ob("A1", TOP, air_temp=-4)]
    eccc.roads = {"1": {TOP}}
    run(eccc, tmp_path)
    eccc.down = {"api"}
    eccc.roads["1"].add(TOP + timedelta(hours=1))
    out = run(eccc, tmp_path, NOW + timedelta(hours=1))
    assert {s.id: s.temp_c for s in out.stations} == {"A1": -4, "BC_TRAN_1": -2.3}
    assert len(out.errors) == 1 and out.errors[0].startswith("eccc")
    eccc.down = {"files"}
    out = run(eccc, tmp_path, NOW + timedelta(hours=2))
    assert {s.id: s.temp_c for s in out.stations} == {"A1": -4, "BC_TRAN_1": -2.3}
    assert len(out.errors) == 1 and out.errors[0].startswith("bc highways")
    # A day later neither has anything left to say.
    eccc.down = {"api", "files"}
    assert run(eccc, tmp_path, NOW + timedelta(hours=30)).stations == []


def test_a_highway_file_that_isnt_one() -> None:
    for text in ("", "<html>", '<!DOCTYPE x [<!ENTITY a "b">]><x/>', "<x/>"):
        with pytest.raises(ValueError):
            canada.parse_road(text)


@pytest.mark.parametrize(
    ("lat", "lon", "tz"),
    [
        (50.1, -122.9, "America/Vancouver"),  # Whistler
        (51.0, -118.2, "America/Vancouver"),  # Revelstoke
        (51.3, -117.0, "America/Edmonton"),  # Golden
        (49.5, -115.8, "America/Edmonton"),  # Cranbrook
        (51.1, -115.8, "America/Edmonton"),  # Sunshine
        (54.4, -124.3, "America/Vancouver"),  # Fort St James
        (52.9, -118.1, "America/Edmonton"),  # Jasper
        (50.4, -104.7, "America/Regina"),
    ],
)
def test_time_zones(lat: float, lon: float, tz: str) -> None:
    assert canada.time_zone(lat, lon) == tz
