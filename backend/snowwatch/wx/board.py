"""The Observed tab's board: which stations speak for a place, and their last five days laid
on its clock. Every number is a station's own reading at its own height. Nothing is moved
to another height or place, and nothing is estimated: what nobody measured is None.

A saved location's stations are listed by hand (config/observed-stations.yaml), as being
close on a map doesn't make a station the mountain's. For others the rule is strict: on the
mountain is within `ON_KM` of it and within its lifts' heights. The rest are nearby, shown
as themselves with their distance.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field

from snowwatch.geo import haversine_km
from snowwatch.wx import model, newsnow, store
from snowwatch.wx.model import StationNow, WeatherStation
from snowwatch.wx.newsnow import SnowLayer

DAYS = 5  # today and the four days before it
SLOTS = DAYS * 24

ON_KM = 3.0
BEYOND_M = 100.0  # below the base or above the summit and still on the mountain
NEAR_KM, WIDE_KM = 10.0, 25.0  # nearby; and where there's next to nothing
KM_PER_M = 0.01  # 100 m higher or lower is as bad as a kilometre farther
ON_MAX, NEAR_MAX, NEAR_MIN = 4, 3, 2
TRIED = 10  # of the closest: some turn out to have hardly any readings
SAME_KM, SAME_M = 1.0, 50.0  # closer than both to another nearby: it says the same
ENOUGH = 0.5  # of the hours: a station with fewer isn't worth a row
OWN = ("mountain", "snow")  # the kinds whose snow and wind are a mountain's

Values = list[float | None]


class BoardRefs(BaseModel):
    """A location's stations, listed by hand (config/observed-stations.yaml)."""

    model_config = ConfigDict(extra="forbid")

    mountain: list[str] = []
    nearby: list[str] = []
    wind: list[str] = []  # the first of these that has wind


class BoardStation(BaseModel):
    id: str
    name: str
    network: str
    url: str | None = None
    elev_m: float | None
    km: float  # from the location
    group: Literal["on", "near"]


class BoardRow(BoardStation):
    """A station's snow. One value an hour from the first day's midnight, to the last
    day's end: depth and temperature on the hour, new snow and rain in the hour after it."""

    depth_cm: Values
    new_cm: Values
    temp_c: Values | None = None
    rain_mm: Values | None = None  # None: no gauge
    layers: list[SnowLayer] = []  # what fell in these days and is left, the top first
    old_cm: float | None = None  # the snow under them


class BoardWind(BoardStation):
    wind_kmh: Values
    gust_kmh: Values  # the strongest in the hour after
    wind_dir: Values  # degrees, where it blows from


class BoardForecast(BaseModel):
    """The snow forecast for each day by the last run before it began. None for today,
    which isn't over, and days without one."""

    elev_m: float
    snow_cm: Values


class BoardOut(BaseModel):
    dates: list[str]
    now: int = Field(ge=0, lt=SLOTS)  # the hour the stations were last read
    wind: BoardWind | None = None
    rows: list[BoardRow] = []  # on the mountain, then nearby; the highest first in each
    forecast: BoardForecast | None = None


@dataclass(frozen=True)
class Place:
    """Where the board is for. A spot has no heights: it's all nearby."""

    lat: float
    lon: float
    base_m: float | None = None
    summit_m: float | None = None

    def km(self, s: StationNow) -> float:
        return round(haversine_km(self.lat, self.lon, s.lat, s.lon), 1)


@dataclass(frozen=True)
class Picks:
    on: list[str]
    near: list[str]
    wind: list[str]


# --- which stations ----------------------------------------------------------------------


def choose(place: Place, stations: Iterable[StationNow]) -> Picks:
    """The stations for a place nobody has listed any for: more than fit, best first."""
    lo, hi = place.base_m, place.summit_m
    around = [(s, d) for s in stations if s.elev_m is not None and (d := place.km(s)) <= WIDE_KM]

    def on(s: StationNow, d: float) -> bool:
        return (
            lo is not None
            and hi is not None
            and d <= ON_KM
            and s.kind in OWN
            and lo - BEYOND_M <= (s.elev_m or 0) <= hi + BEYOND_M
        )

    def off(s: StationNow, d: float) -> float:
        """How far a station is from speaking for the place, in km."""
        up = 0.0
        if lo is not None and hi is not None:
            m = s.elev_m or 0.0
            up = max(lo - m, m - hi, 0.0)
        return d + up * KM_PER_M

    snow = [(s, d) for s, d in around if s.depth_cm is not None and s.kind in (*OWN, "weather")]
    snow.sort(key=lambda x: off(*x))
    blows = [(s, d) for s, d in around if s.wind_kmh is not None and s.kind in OWN]
    if lo is not None and hi is not None:
        middle = (lo + hi) / 2
        blows = [(s, d) for s, d in blows if (s.elev_m or 0) >= middle]
    blows = [(s, d) for s, d in blows if d <= NEAR_KM]
    blows.sort(key=lambda x: (not on(*x), -(x[0].elev_m or 0)))
    return Picks(
        on=[s.id for s, d in snow if on(s, d)][:TRIED],
        near=[s.id for s, d in snow if not on(s, d)][:TRIED],
        wind=[s.id for s, _ in blows][:TRIED],
    )


def _share(v: Sequence[float | None] | None) -> float:
    return sum(x is not None for x in v) / len(v) if v else 0.0


def _with_snow(got: list[WeatherStation], place: Place) -> list[WeatherStation]:
    """The nearby stations worth a row: the best few close by, and one or two farther off
    where there's hardly any."""
    enough: list[WeatherStation] = []
    for s in got:
        twin = any(
            haversine_km(s.lat, s.lon, x.lat, x.lon) < SAME_KM
            and abs((s.elev_m or 0) - (x.elev_m or 0)) < SAME_M
            for x in enough
        )
        if not twin and _share(s.hourly.depth_cm) >= ENOUGH:
            enough.append(s)
    close = [s for s in enough if place.km(s) <= NEAR_KM][:NEAR_MAX]
    if len(close) >= NEAR_MIN:
        return close
    return [*close, *(s for s in enough if s not in close)][:NEAR_MIN]


# --- their days --------------------------------------------------------------------------


class _Clock:
    """The hours of the files on the place's clock: five days, the last one today."""

    def __init__(self, first: datetime, tz: ZoneInfo) -> None:
        times = [first + timedelta(hours=i) for i in range(model.HOURS + 1)]
        today = times[-1].astimezone(tz).date()
        self._from = today - timedelta(days=DAYS - 1)
        self.dates = [(self._from + timedelta(days=i)).isoformat() for i in range(DAYS)]
        self.on = [self._slot(t, tz) for t in times]  # each reading's hour…
        self.before = [self._slot(t - timedelta(hours=1), tz) for t in times]  # …the one before
        self.now = self.on[-1]

    def _slot(self, t: datetime, tz: ZoneInfo) -> int:
        local = t.astimezone(tz)
        return (local.date() - self._from).days * 24 + local.hour

    def lay(self, v: Sequence[float | None], slots: list[int], *, add: bool = False) -> Values:
        """The readings on the five days' hours. Where the clocks go back, two share one:
        the later, or their sum."""
        out: Values = [None] * SLOTS
        for x, k in zip(v, slots, strict=True):
            if x is not None and 0 <= k < SLOTS:
                out[k] = round(x + (out[k] or 0.0), 2) if add else round(x, 1)
        return out


def _about(s: WeatherStation, place: Place, group: Literal["on", "near"]) -> dict[str, object]:
    return {
        "id": s.id,
        "name": s.name,
        "network": s.network,
        "url": s.url,
        "elev_m": s.elev_m,
        "km": place.km(s),
        "group": group,
    }


def _row(s: WeatherStation, place: Place, group: Literal["on", "near"], clock: _Clock) -> BoardRow:
    none: Values = [None] * (model.HOURS + 1)
    depth = newsnow.clean(s.hourly.depth_cm or none)
    temp = s.hourly.temp_c or none
    new = newsnow.gains(depth, temp)
    start = next((i for i, k in enumerate(clock.on) if k >= 0), 0)
    layers, old = newsnow.layers(
        depth[start:],
        [None, *new[start + 1 :]],
        temp[start:],
        [max(0, k) // 24 for k in clock.before[start:]],
    )
    wet = s.hourly.precip_mm
    return BoardRow(
        **_about(s, place, group),
        depth_cm=clock.lay(depth, clock.on),
        new_cm=clock.lay(new, clock.before, add=True),
        temp_c=clock.lay(temp, clock.on) if s.hourly.temp_c else None,
        rain_mm=clock.lay(newsnow.rain(wet, temp, new), clock.before, add=True) if wet else None,
        layers=layers,
        old_cm=old,
    )


def _wind(
    ids: list[str], got: dict[str, WeatherStation], place: Place, on: list[str], clock: _Clock
) -> BoardWind | None:
    """The first with wind in enough of its hours, else the one with the most."""
    has = [s for i in ids if (s := got.get(i)) and _share(s.hourly.wind_kmh) > 0]
    if not has:
        return None
    s = next((s for s in has if _share(s.hourly.wind_kmh) >= ENOUGH), None)
    s = s or max(has, key=lambda s: _share(s.hourly.wind_kmh))
    none: Values = [None] * (model.HOURS + 1)
    group: Literal["on", "near"] = "on" if s.id in on or place.km(s) <= ON_KM else "near"
    return BoardWind(
        **_about(s, place, group),
        wind_kmh=clock.lay(s.hourly.wind_kmh or none, clock.on),
        gust_kmh=clock.lay(s.hourly.gust_kmh or none, clock.before),
        wind_dir=clock.lay(s.hourly.wind_dir or none, clock.on),
    )


def build(
    folder: Path, place: Place, refs: BoardRefs | None = None, tz: str | None = None
) -> BoardOut | None:
    """The board for a place, or None when no station near it measures snow or wind. `tz`:
    its clock; else its nearest station's."""
    listed = refs is not None
    picks = (
        Picks(refs.mountain, refs.nearby, refs.wind)
        if refs is not None
        else choose(place, store.store.stations(folder))
    )
    ids = dict.fromkeys([*picks.on, *picks.near, *picks.wind])
    first, stations = store.on_one_clock(store.read_stations(folder, list(ids)))
    if first is None or not stations:
        return None
    got = {s.id: s for s in stations}
    clock = _Clock(
        datetime.fromisoformat(first).astimezone(UTC),
        ZoneInfo(tz or min(stations, key=place.km).tz),
    )
    # One of the mountain's own whose snow hasn't come in is still a row: a dash for the
    # snow, and its temperature.
    on = [
        s
        for i in picks.on
        if (s := got.get(i)) and _share(s.hourly.depth_cm) + _share(s.hourly.temp_c) > 0
    ]
    near = [s for i in picks.near if (s := got.get(i)) and _share(s.hourly.depth_cm) > 0]
    if not listed:
        on = [s for s in on if _share(s.hourly.depth_cm) >= ENOUGH][:ON_MAX]
        near = _with_snow(near, place)
    on.sort(key=lambda s: -(s.elev_m or 0))
    near.sort(key=lambda s: -(s.elev_m or 0))
    rows = [_row(s, place, "on", clock) for s in on] + [_row(s, place, "near", clock) for s in near]
    wind = _wind(picks.wind, got, place, picks.on, clock)
    if not rows and wind is None:
        return None
    return BoardOut(dates=clock.dates, now=clock.now, wind=wind, rows=rows)


def days_of(board: BoardOut) -> list[date]:
    """The board's days that are over, whose forecast can be held against them."""
    return [date.fromisoformat(d) for d in board.dates[:-1]]
