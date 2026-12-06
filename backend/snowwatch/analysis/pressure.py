"""Air pressure day by day, as far ahead as there is any.

The forecast's days come from the high-resolution blend, which gives the pressure at
each band's own elevation (Open-Meteo works it out from the sea-level pressure for the
requested height and temperature) and at sea level. Past the forecast's 16 days, NOAA's
GEFS ensemble average carries the sea-level pressure on to about 35 days, and NOAA's CFS
(four runs averaged) on to about 60 (snowwatch/outlook.py reads them); each band follows
it at the ratio between the band's pressure and the sea level's over the forecast's last
days, so the line doesn't jump where one meets the other. An average smooths a pattern
out; that far ahead it says only whether higher or lower pressure is favoured, and its
spread says how sure.
"""

from __future__ import annotations

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from zoneinfo import ZoneInfo

from snowwatch.analysis.series import Hourly, PointData, local, r
from snowwatch.doc import PressureDay, PressureOut

# The forecast's last hours set each band's ratio to sea level for the days after it.
RATIO_HOURS = 72
# A forecast day needs this many hours to stand for the day (the last is often partial).
MIN_DAY_HOURS = 12
# The standard atmosphere's sea-level temperature (K), cooling (K a metre) and exponent
# (g / (R × lapse)): the ratio for a band whose forecast has no pressure of its own.
STD_T0_K = 288.15
STD_LAPSE = 0.0065
STD_EXP = 5.25588


@dataclass(frozen=True)
class Outlook:
    """The outlook at a point (snowwatch/outlook.py): sea-level pressure (hPa) and the
    members' standard deviation about it, at each valid time; GEFS's, then from
    `long_from` CFS's."""

    run: int  # the GEFS run's start (Unix seconds)
    times: list[int]
    mean: list[float | None]
    sd: list[float | None]
    long_from: int | None = None  # the first time from CFS; None without any


def standard_ratio(elev_m: float) -> float:
    """The pressure at a height over the pressure at sea level in the standard atmosphere."""
    return float((1 - STD_LAPSE * max(0.0, elev_m) / STD_T0_K) ** STD_EXP)


def band_ratio(sp: Hourly, msl: Hourly, hours: Sequence[int], elev_m: float) -> float:
    """A band's pressure over the sea level's, the mean over `hours`; the standard
    atmosphere's without both."""
    got = [
        a / b for h in hours if (a := sp.get(h)) is not None and (b := msl.get(h)) is not None and b
    ]
    return sum(got) / len(got) if got else standard_ratio(elev_m)


def _mean(xs: Sequence[float]) -> float | None:
    return sum(xs) / len(xs) if xs else None


def pressure_days(
    blends: Sequence[PointData],
    elevs: Sequence[float],
    tz: ZoneInfo,
    today: date,
    outlook: Outlook | None = None,
) -> PressureOut | None:
    """Each local day's mean pressure from today: the forecast's days, then the ensemble
    average's after its last. None when the forecast has no pressure (an older answer)."""
    mid = len(blends) // 2
    msl = blends[mid].get("pressure_msl")
    sps = [b.get("surface_pressure") for b in blends]
    hours = sorted(h for h, v in msl.items() if v is not None and local(h, tz).date() >= today)
    if not hours:
        return None
    by_day: dict[date, list[int]] = defaultdict(list)
    for h in hours:
        by_day[local(h, tz).date()].append(h)
    days: list[PressureDay] = []
    last_day: date | None = None
    for d, hs in sorted(by_day.items()):
        if len(hs) < MIN_DAY_HOURS and d != today:
            continue
        last_day = d
        days.append(
            PressureDay(
                date=d.isoformat(),
                source="forecast",
                msl=r(_mean([v for h in hs if (v := msl.get(h)) is not None])),
                bands=[r(_mean([v for h in hs if (v := sp.get(h)) is not None])) for sp in sps],
            )
        )
    if outlook is None or last_day is None:
        return PressureOut(days=days)
    tail = hours[-RATIO_HOURS:]
    ratios = [
        band_ratio(sp, b.get("pressure_msl"), tail, e)
        for sp, b, e in zip(sps, blends, elevs, strict=True)
    ]
    ahead: dict[date, list[tuple[float, float | None]]] = defaultdict(list)
    long_days: set[date] = set()
    for t, m, s in zip(outlook.times, outlook.mean, outlook.sd, strict=False):
        d = local(t, tz).date()
        if m is not None and d > last_day:
            ahead[d].append((m, s))
            if outlook.long_from is not None and t >= outlook.long_from:
                long_days.add(d)
    for d, vals in sorted(ahead.items()):
        m = sum(v for v, _ in vals) / len(vals)
        sds = [s for _, s in vals if s is not None]
        sd = sum(sds) / len(sds) if sds else None
        lo = None if sd is None else m - sd
        hi = None if sd is None else m + sd
        days.append(
            PressureDay(
                date=d.isoformat(),
                source="long" if d in long_days else "ensemble",
                msl=r(m),
                msl_lo=r(lo),
                msl_hi=r(hi),
                bands=[r(m * k) for k in ratios],
                bands_lo=[r(None if lo is None else lo * k) for k in ratios],
                bands_hi=[r(None if hi is None else hi * k) for k in ratios],
            )
        )
    run = datetime.fromtimestamp(outlook.run, UTC).isoformat(timespec="minutes") if ahead else None
    return PressureOut(days=days, ensemble_run=run)
