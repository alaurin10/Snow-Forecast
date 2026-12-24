"""Ensemble statistics: period and window totals, and running totals per system.

The prototype pooled every member that covered a day, so when the ECMWF
ensemble ended a day before GEFS its 15-day band silently switched to GEFS
members only and dipped. Here running totals are computed per system on a
fixed member set, the pooled band covers only the days every system reaches,
and anything past that is a labelled single-system tail.

The likely range is about the forecast the app shows, so its members are fitted to it
(`missed_mountain`, `fit_factors`): the ensembles run on 25-50 km grids, whose smoothed
mountains catch much less snow than the finer models see there.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from snowwatch.analysis.series import Hourly, mean, pct, total


@dataclass
class Stats:
    p10: float | None
    p50: float | None
    p90: float | None
    mean: float | None
    n: int

    def scaled(self, k: float) -> Stats:
        def f(x: float | None) -> float | None:
            return None if x is None else x * k

        return Stats(f(self.p10), f(self.p50), f(self.p90), f(self.mean), self.n)


def member_totals(members: Sequence[Hourly], hours: Sequence[int]) -> list[float]:
    """Totals for the members that cover every hour."""
    return [t for m in members if (t := total(m, hours)) is not None]


def pooled(systems: Mapping[str, Sequence[Hourly]]) -> list[Hourly]:
    return [m for members in systems.values() for m in members]


def stats(values: Sequence[float], min_members: int) -> Stats | None:
    if len(values) < min_members:
        return None
    return Stats(pct(values, 0.1), pct(values, 0.5), pct(values, 0.9), mean(values), len(values))


# A system has missed the mountain when its members' 90th percentile is under this share of
# the driest model's total...
MISSED_SHARE = 0.5
# ...while every model has at least this much snow water (mm).
MISSED_MIN_MM = 5.0
# The members are fitted to the forecast over the periods this many either side...
FIT_REACH = 2
# ...with this much snow water (mm) added to both, so traces barely change them...
FIT_PRIOR_MM = 1.0
# ...and by no more than this.
FIT_RANGE = (0.5, 3.0)


def missed_mountain(
    systems: Mapping[str, Sequence[Hourly]],
    models: Mapping[str, Hourly],
    hours: Sequence[int],
    min_members: int,
) -> set[str]:
    """The systems whose grid misses the mountain: nearly all their members have under half
    the snow of every model, their own included (GEPS had none at Hurricane Ridge in a
    storm GEM gave 50 cm). Never all of them."""
    dry = [t for m in models.values() if (t := total(m, hours)) is not None]
    if len(dry) < 2 or min(dry) < MISSED_MIN_MM:
        return set()
    out = set()
    for s, members in systems.items():
        got = stats(member_totals(members, hours), min_members)
        if got is not None and got.p90 is not None and got.p90 < MISSED_SHARE * min(dry):
            out.add(s)
    kept = sum(len(m) for s, m in systems.items() if s not in out)
    return out if kept >= min_members else set()


def fit_factors(
    forecast: Sequence[float | None], members: Sequence[Sequence[float]]
) -> list[float]:
    """For each period, what to multiply its members by so that they average the forecast,
    from the snow water of the periods around it: a storm the members have a few hours
    earlier or later isn't mistaken for a bigger one."""
    pairs = [
        (f, sum(m) / len(m)) if f is not None and m else None
        for f, m in zip(forecast, members, strict=True)
    ]
    out = []
    for j in range(len(pairs)):
        near = [p for p in pairs[max(0, j - FIT_REACH) : j + FIT_REACH + 1] if p is not None]
        want = sum(f for f, _ in near) + FIT_PRIOR_MM
        have = sum(m for _, m in near) + FIT_PRIOR_MM
        out.append(min(max(want / have, FIT_RANGE[0]), FIT_RANGE[1]))
    return out


def fitted(member: Hourly, factors: Mapping[int, float]) -> Hourly:
    """A member with each hour multiplied by its factor (1 where it has none)."""
    return {h: None if v is None else v * factors.get(h, 1.0) for h, v in member.items()}


def exceedance(values: Sequence[float], threshold: float) -> int | None:
    """Percent of members at or above threshold."""
    if not values:
        return None
    return round(100 * sum(v >= threshold for v in values) / len(values))


@dataclass
class RunningDay:
    systems: dict[str, Stats | None] = field(default_factory=dict)
    pooled: Stats | None = None
    tail: str | None = None  # set once the pooled band has stopped: the system that carries on


def running_totals(
    systems: Mapping[str, Sequence[Hourly]],
    days: Sequence[Sequence[int]],
    *,
    min_members: int = 10,
    tail_preference: Sequence[str] = ("gfs_seamless", "gem_global", "ecmwf_ifs025"),
) -> list[RunningDay]:
    """Cumulative totals day by day.

    Each system keeps the members that cover the first day; it ends on the
    first day any of them stops. Percentiles of a fixed member set's running
    totals can only grow, so no band dips.
    """
    out: list[RunningDay] = []
    fixed = {
        s: [m for m in members if days and total(m, days[0]) is not None]
        for s, members in systems.items()
    }
    cum: dict[str, list[float] | None] = {
        s: [0.0] * len(members) if len(members) >= min_members else None
        for s, members in fixed.items()
    }
    for hours in days:
        day = RunningDay()
        for s, members in fixed.items():
            acc = cum[s]
            if acc is None:
                day.systems[s] = None
                continue
            daily = [total(m, hours) for m in members]
            if any(v is None for v in daily):
                cum[s] = None
                day.systems[s] = None
                continue
            cum[s] = acc = [a + (v or 0.0) for a, v in zip(acc, daily, strict=True)]
            day.systems[s] = stats(acc, min_members)
        live = [s for s in fixed if cum.get(s) is not None]
        if fixed and len(live) == len(fixed):
            day.pooled = stats([v for s in live for v in (cum[s] or [])], min_members)
        else:
            # The pooled band stops here. Name the system whose own band (drawn
            # for every day it covers) carries on, so nothing is spliced.
            day.tail = next((s for s in tail_preference if s in live), None)
        out.append(day)
    return out
