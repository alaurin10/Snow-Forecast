"""A location's cloud layers, hour by hour: where the cloud is above it, for the map's 3D
clouds.

From one model's cloud cover at each pressure level (sources/openmeteo.py, CLOUD_LEVELS)
and the levels' heights: a layer is a run of levels with at least LAYER_MIN cover, its
base and top where the cover crosses LAYER_MIN between levels (straight-line between
them), its cover the most any of its levels has. Layers closer than MERGE_M are one.
At most MAX_LAYERS are kept, the lowest (the ones mountains reach).

It is an approximation: the levels are ~500 m apart through the heights mountains reach,
and a model's cloud at a pressure level is itself derived from the humidity there.

That derived cloud is corrected before use (`model_profiles`):

- **Ice.** Open-Meteo works out a level's cloud from its humidity over liquid water, so
  it misses cold cloud: below freezing, air saturates over ice first (at -5 °C, 96%
  humidity is already saturated over ice), and the low stratus and fog of a cold, moist
  day show as clear. Each level's humidity is taken over ice below freezing, turned into
  a cover with a critical humidity (`RH_CRITICAL`), and the larger of the two covers is
  kept.
- **The model's own cloud.** Each model also gives its low, mid and high cloud (up to
  3 km, 3 to 8 km, above 8 km), from its own cloud scheme. In each of the three the
  levels are scaled so the densest is that cover, so the heights show the same cloud as
  the model's layers, only where in the layer it is.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence

from snowwatch.analysis.series import PointData
from snowwatch.doc import CloudsOut

LAYER_MIN = 15.0  # % cover at a level to count as cloud
MERGE_M = 300.0  # layers closer than this are one
MAX_LAYERS = 3
TOP_MARGIN_M = 300.0  # a layer reaching the highest level ends this far above it
HOUR = 3600
# Open-Meteo's low, mid and high cloud: up to 3 km, 3 to 8 km, above 8 km.
LOW_TOP_M = 3000.0
MID_TOP_M = 8000.0
LAYER_VARS = ("cloud_cover_low", "cloud_cover_mid", "cloud_cover_high")
RH_CRITICAL = 80.0  # humidity (%, over ice below freezing) where a level starts to cloud

Layers3 = tuple[float | None, float | None, float | None]


def model_series(point: PointData, var: str, model: str) -> dict[int, float | None]:
    """A model's variable whether the response named it plainly (one model asked) or with
    the model (several)."""
    return point.hourly.get(f"{var}_{model}") or point.hourly.get(var) or {}


def saturation(rh: float, temp_c: float | None) -> float:
    """Humidity (%) over ice below freezing, over water above (Magnus' formulas)."""
    if temp_c is None or temp_c >= 0:
        return rh
    water = 6.1094 * math.exp(17.625 * temp_c / (temp_c + 243.04))
    ice = 6.1121 * math.exp(22.587 * temp_c / (temp_c + 273.86))
    return rh * water / ice


def rh_cover(sat: float) -> float:
    """A level's cover (%) from its saturation (%): none up to RH_CRITICAL, all at 100%
    (Sundqvist's curve)."""
    if sat <= RH_CRITICAL:
        return 0.0
    return 100 * (1 - math.sqrt((100 - min(sat, 100.0)) / (100 - RH_CRITICAL)))


def corrected(
    levels: Sequence[tuple[float, float, float | None]], layers: Layers3
) -> list[tuple[float, float]]:
    """One model hour's (height, cover) from its levels' (height, cover, saturation) and
    its own low, mid and high cover: the cover raised for ice, then each of the three
    scaled so its densest level is the model's own cover there (cloud the levels don't
    show at all goes to the layer's most humid level)."""
    prof = sorted(levels)
    cov = [max(c, rh_cover(sat)) if sat is not None else c for _, c, sat in prof]
    bounds = ((-math.inf, LOW_TOP_M), (LOW_TOP_M, MID_TOP_M), (MID_TOP_M, math.inf))
    for (lo, hi), own in zip(bounds, layers, strict=True):
        if own is None:
            continue
        idx = [i for i, (z, _, _) in enumerate(prof) if lo <= z < hi]
        if not idx:
            continue
        top = max(cov[i] for i in idx)
        if top > 0:
            for i in idx:
                cov[i] = min(100.0, cov[i] * own / top)
        elif own > 0:
            wet = [(sat, i) for i in idx if (sat := prof[i][2]) is not None]
            if wet:
                cov[max(wet)[1]] = own
    return [(z, c) for (z, _, _), c in zip(prof, cov, strict=True)]


def model_layers(point: PointData, model: str) -> dict[int, Layers3]:
    """A model's own low, mid and high cover (%), by hour."""
    series = [model_series(point, v, model) for v in LAYER_VARS]
    hours = set().union(*series)
    out: dict[int, Layers3] = {}
    for t in hours:
        low, mid, high = (sr.get(t) for sr in series)
        out[t] = (low, mid, high)
    return out


def model_profiles(
    point: PointData, model: str, levels: Iterable[int]
) -> dict[int, list[tuple[float, float]]]:
    """A model's corrected (height, cover) at every level it has, by hour (see the
    module's notes); only hours with two levels or more."""
    lv = list(levels)
    cover = {p: model_series(point, f"cloud_cover_{p}hPa", model) for p in lv}
    height = {p: model_series(point, f"geopotential_height_{p}hPa", model) for p in lv}
    rh = {p: model_series(point, f"relative_humidity_{p}hPa", model) for p in lv}
    temp = {p: model_series(point, f"temperature_{p}hPa", model) for p in lv}
    own = model_layers(point, model)
    hours = set().union(*(cover[p] for p in lv))
    out: dict[int, list[tuple[float, float]]] = {}
    for t in hours:
        prof: list[tuple[float, float, float | None]] = []
        for p in lv:
            z, c = height[p].get(t), cover[p].get(t)
            if z is None or c is None:
                continue
            h = rh[p].get(t)
            prof.append((float(z), float(c), None if h is None else saturation(h, temp[p].get(t))))
        if len(prof) >= 2:
            out[t] = corrected(prof, own.get(t, (None, None, None)))
    return out


def layers_at(levels: list[tuple[float, float]]) -> list[tuple[int, int, int]]:
    """Cloud layers from (height m, cover %) pairs: [(base m, top m, cover %)], lowest first."""
    prof = sorted((z, c) for z, c in levels)
    if len(prof) < 2:
        return []
    out: list[list[float]] = []
    i = 0
    n = len(prof)
    while i < n:
        if prof[i][1] < LAYER_MIN:
            i += 1
            continue
        j = i
        while j + 1 < n and prof[j + 1][1] >= LAYER_MIN:
            j += 1
        z0, c0 = prof[i]
        if i > 0:
            zb, cb = prof[i - 1]
            base = zb + (LAYER_MIN - cb) / (c0 - cb) * (z0 - zb) if c0 > cb else z0
        else:
            base = z0
        z1, c1 = prof[j]
        if j + 1 < n:
            za, ca = prof[j + 1]
            top = z1 + (c1 - LAYER_MIN) / (c1 - ca) * (za - z1) if c1 > ca else z1
        else:
            top = z1 + TOP_MARGIN_M
        cover = max(c for _, c in prof[i : j + 1])
        if out and base - out[-1][1] < MERGE_M:
            out[-1][1] = max(out[-1][1], top)
            out[-1][2] = max(out[-1][2], cover)
        else:
            out.append([base, top, cover])
        i = j + 1
    return [
        (max(0, round(b / 10) * 10), max(0, round(t / 10) * 10), round(min(100.0, c)))
        for b, t, c in out[:MAX_LAYERS]
    ]


def sky_cover(layers: Iterable[tuple[int, int, int]]) -> int:
    """The layers together as one cover (%), as if they were independent."""
    clear = 1.0
    for _, _, c in layers:
        clear *= 1 - c / 100
    return round(100 * (1 - clear))


def cloud_layers(
    point: PointData, model: str, levels: Iterable[int], *, start: int, hours: int
) -> CloudsOut | None:
    """Each hour's layers from `start` (an hour's start, Unix seconds) for `hours`; None
    if the response has no cloud cover at any level."""
    profiles = model_profiles(point, model, levels)
    if not profiles:
        return None
    start -= start % HOUR
    out_layers: list[list[tuple[int, int, int]]] = []
    out_cover: list[int | None] = []
    have = False
    for k in range(hours):
        t = start + k * HOUR
        prof = profiles.get(t, [])
        if len(prof) < 2:
            out_layers.append([])
            out_cover.append(None)
            continue
        have = True
        lays = layers_at(prof)
        out_layers.append(lays)
        out_cover.append(sky_cover(lays))
    if not have:
        return None
    return CloudsOut(model=model, start=start, step_h=1, layers=out_layers, cover=out_cover)
