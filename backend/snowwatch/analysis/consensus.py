"""Period consensus.

While at least `min_models` deterministic models cover a period, the consensus
is their median; in the first periods the short-range models and the
high-resolution blend join that median. When too few models remain, the
ensemble mean takes over. The prototype's last-resort fallback (the median of
whatever is left plus the blend) is kept.

Calibration (docs/OPEN-METEO-PLAN.md, milestone 5): with each model's bias factor and
weight at the location (`Calibration`, learnt from its snow station's past winters by
`snowwatch/calibrate.py`), each model's amounts are scaled by its factor and the median
is weighted. That gives `cons_cal`, scored beside the others, and the headline with
`calibration: apply`.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from itertools import pairwise

from snowwatch.analysis.series import Hourly, median, total

# A seamless model's history is its short-range part (HRRR for GFS in the US, HRDPS for
# GEM), so its longer range is learnt from its global model's.
LONG_RANGE = {
    "gfs_seamless": "gfs_global",
    "gem_seamless": "gem_global",
    "icon_seamless": "icon_global",
}
MONTHS = {"nov_dec": (11, 12), "jan_feb": (1, 2), "mar_apr": (3, 4)}
ALL_MONTHS = "all"


def months_key(month: int) -> str:
    """The part of the winter a month belongs to ("all" outside November–April)."""
    return next((k for k, ms in MONTHS.items() if month in ms), ALL_MONTHS)


def history_key(model: str, short: bool) -> str:
    """Whose record speaks for a model: its own in the short range, else its global
    model's (`LONG_RANGE`)."""
    return model if short else LONG_RANGE.get(model, model)


@dataclass(frozen=True)
class Calibration:
    """Each model's bias factor and weight at a location, keyed (model, months), from its
    snow station's past winters. For a spot (milestone 5): the nearest calibrated
    location's, with its id and distance."""

    skill: Mapping[tuple[str, str], tuple[float, float]]
    station: str | None = None
    station_name: str | None = None
    location_id: str | None = None
    location_name: str | None = None
    km: float | None = None

    def get(self, model: str, short: bool, month: int) -> tuple[float, float]:
        """(factor, weight) for a model at a lead and month: its part of the winter's,
        else its whole winter's, else none (1, 1)."""
        key = history_key(model, short)
        return (
            self.skill.get((key, months_key(month)))
            or self.skill.get((key, ALL_MONTHS))
            or (1.0, 1.0)
        )

    def period(
        self, models: Iterable[str], short: bool, month: int
    ) -> tuple[dict[str, float], dict[str, float]]:
        """Every model's (factors, weights) for a period."""
        got = {m: self.get(m, short, month) for m in models}
        return {m: f for m, (f, _) in got.items()}, {m: w for m, (_, w) in got.items()}


def weighted_median(pairs: Sequence[tuple[float, float]]) -> float | None:
    """The median of (value, weight) pairs, interpolated: each value stands at the middle
    of its share of the total weight, and the result is read halfway along. With equal
    weights it is the plain median (the middle value, or halfway between the middle two),
    and it moves smoothly as weights change, never jumping to a neighbour."""
    items = sorted((v, w) for v, w in pairs if w > 0)
    if not items:
        return None
    total = sum(w for _, w in items)
    half = total / 2
    centres = []
    acc = 0.0
    for v, w in items:
        centres.append((acc + w / 2, v))
        acc += w
    if half <= centres[0][0]:
        return centres[0][1]
    for (c0, v0), (c1, v1) in pairwise(centres):
        if c0 <= half <= c1:
            return v0 + (v1 - v0) * (half - c0) / (c1 - c0)
    return centres[-1][1]


@dataclass
class PeriodConsensus:
    value: float | None
    basis: str | None  # "models" | "ensemble" | None
    nmodels: int
    models: dict[str, float | None] = field(default_factory=dict)
    blend: float | None = None


def blend_total(blend: Hourly | None, hours: Sequence[int]) -> float | None:
    """The prototype treats missing blend hours as zero."""
    if blend is None:
        return None
    return sum(blend.get(h) or 0.0 for h in hours)


def period_consensus(
    hours: Sequence[int],
    models: Mapping[str, Hourly],
    *,
    short_range: Mapping[str, Hourly] | None = None,
    blend: Hourly | None = None,
    early: bool = False,
    ens_mean: float | None = None,
    min_models: int = 3,
    weights: Mapping[str, float] | None = None,
    factors: Mapping[str, float] | None = None,
) -> PeriodConsensus:
    """Consensus for one period.

    models: the global deterministic models (always eligible).
    short_range / blend: join the median only when `early` (the first periods).
    ens_mean: used when fewer than min_models values remain.
    weights, factors: calibration. Each model's total is scaled by its factor and the
    median weighted (the blend and any model without one: 1). `models` in the result
    stay each model's own totals.
    """
    w, f = weights or {}, factors or {}
    sums = {m: total(s, hours) for m, s in models.items()}
    dets = [v * f.get(m, 1.0) for m, v in sums.items() if v is not None]
    weighed = [(v * f.get(m, 1.0), w.get(m, 1.0)) for m, v in sums.items() if v is not None]
    bl = blend_total(blend, hours)
    if early:
        for m, s in (short_range or {}).items():
            v = total(s, hours)
            sums[m] = v
            if v is not None:
                dets.append(v * f.get(m, 1.0))
                weighed.append((v * f.get(m, 1.0), w.get(m, 1.0)))
        if bl is not None:
            dets.append(bl)
            weighed.append((bl, 1.0))
    if len(dets) >= min_models:
        value = median(dets) if weights is None else weighted_median(weighed)
        return PeriodConsensus(value, "models", len(dets), sums, bl)
    if ens_mean is not None:
        return PeriodConsensus(ens_mean, "ensemble", len(dets), sums, bl)
    rest = dets + ([bl] if bl is not None else [])
    if rest:
        return PeriodConsensus(median(rest), "models", len(dets), sums, bl)
    return PeriodConsensus(None, None, 0, sums, bl)
