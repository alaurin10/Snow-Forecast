"""The past days' daily check (docs/PAST-DAY-PLAN.md, milestone 6)."""

from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta, timezone
from typing import Any

from snowwatch import pastcheck
from snowwatch.stations import MapStation
from snowwatch.store import repo
from tests.helpers import seed
from tests.test_past import station_snapshot


def station(id: str, lat: float, lon: float, elev: float, network: str = "snotel") -> MapStation:
    return MapStation(
        id=id,
        name=id,
        network=network,  # type: ignore[arg-type]
        lat=lat,
        lon=lon,
        elev_m=elev,
        obs_time=None,
        depth_cm=None,
        change24_cm=None,
        daily=[],
    )


def test_a_run_records_its_finished_halves() -> None:
    rows = pastcheck.halves_for(seed()["crystal"], station_snapshot())
    bands = {r["band"] for r in rows}
    assert bands == {"base", "mid", "summit"}
    mid = [r for r in rows if r["band"] == "mid"]
    # 25 Nov 00:00 (the saved answers' first past hour) to 28 Nov 00:00: the halves
    # wholly inside, each 12 hours.
    assert len(mid) == 5 and {r["hours"] for r in mid} == {12}
    # Morse Lake corrected them, so the served water isn't the model's.
    assert any(r["served_mm"] != r["model_mm"] for r in mid)
    assert {r["source"] for r in mid} == {"stn"}


def test_the_checking_station_is_never_the_locations_own() -> None:
    own = station("642:WA:SNTL", 46.906, -121.483, 1646)
    other = station("418:WA:SNTL", 47.019, -121.465, 1771)  # Corral Pass, ~10 km
    bc = station("2A:BC:ASWS", 46.95, -121.48, 1800, "bc")
    got = pastcheck.check_station([own, bc, other], "642:WA:SNTL", 46.935, -121.475, 1800)
    assert got is not None and got.id == "418:WA:SNTL"
    assert pastcheck.check_station([own], "642:WA:SNTL", 46.935, -121.475, 1800) is None


def awdb(start: int, end: int, caught_in: float) -> list[dict[str, Any]]:
    """AWDB's hourly answer: gauge and pillow up `caught_in` over [start, end], depth up."""
    pst = timezone(timedelta(hours=-8))
    vals: dict[str, list[dict[str, Any]]] = {k: [] for k in ("PREC", "WTEQ", "SNWD", "TOBS")}
    for h in range(start - 6 * 3600, end + 6 * 3600 + 1, 3600):
        f = min(1.0, max(0.0, (h - start) / (end - start)))
        stamp = datetime.fromtimestamp(h, pst).strftime("%Y-%m-%d %H:%M")
        vals["PREC"].append({"date": stamp, "value": 10 + caught_in * f})
        vals["WTEQ"].append({"date": stamp, "value": 5 + caught_in * f})
        vals["SNWD"].append({"date": stamp, "value": 30 + round(10 * f)})
        vals["TOBS"].append({"date": stamp, "value": 26.0})
    return [
        {"data": [{"stationElement": {"elementCode": k}, "values": v} for k, v in vals.items()]}
    ]


def test_halves_are_checked_and_summed_up(conn: sqlite3.Connection) -> None:
    loc = seed()["crystal"]
    rows = pastcheck.halves_for(loc, station_snapshot())
    repo.save_past_halves(conn, loc.id, rows)
    first = min(r["half_end"] - r["hours"] * 3600 for r in rows)
    last = max(r["half_end"] for r in rows)
    stations = [station("418:WA:SNTL", 47.019, -121.465, 1771)]
    asked: list[str] = []

    def hours_of(triplet: str, start: int, end: int) -> Any:
        asked.append(triplet)
        return awdb(first, last, 2.0)  # 2 in of water spread over the whole past

    now = datetime.fromtimestamp(last, UTC) + timedelta(hours=6)
    n = pastcheck.check(conn, {loc.id: loc}, stations, hours_of, now)
    assert n > 0 and asked == ["418:WA:SNTL"]  # one request for every band and half
    assert not repo.pending_past_checks(conn, int(now.timestamp()))
    summary = pastcheck.summary(conn, now)
    assert summary and summary[0]["source"] == "stn"
    assert summary[0]["halves"] > 0 and summary[0]["served_mae_mm"] >= 0
    # A later run doesn't overwrite a half already checked.
    repo.save_past_halves(conn, loc.id, [{**rows[0], "served_mm": 999.0}])
    got = conn.execute(
        "SELECT served_mm FROM past_check WHERE band = ? AND half_end = ?",
        (rows[0]["band"], rows[0]["half_end"]),
    ).fetchone()
    assert got["served_mm"] != 999.0
