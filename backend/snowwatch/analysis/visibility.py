"""How well you'll see at each band, hour by hour: in the cloud, under it or above it, and
what's falling. An estimate, labelled as one.

Where the cloud is: each model's cloud cover at every pressure level over the location
(sources/openmeteo.py, CLOUD_LEVELS; Open-Meteo derives it from the humidity there), and
NBM's cloud base and top where the map has them (maps/cloudpoint.py: calibrated against
what stations observe, to 84 h). Each source says how cloudy each height is, as a share
from 0 (cover under `cloud_from_pct`) to 1 (`cloud_full_pct` or more); the sources are
averaged with their weights (`weights`: the high-resolution models and NBM count for more,
ECMWF, whose levels are ~1,500 m apart through the mountains' heights, for less). That
average at a height is the chance it is in cloud: how much the sources agree.

The page's cross-section is drawn from something else: each height's cloud cover itself,
the sources' weighted mean, from below the base up through the mid and high cloud. Denser
cloud draws darker, so the chart reads as what the mountain will look like.

Then each band's hour gets one of five words, worst first:

- whiteout: in cloud with snow falling, heavy snow anywhere, or blowing snow (strong
  gusts on new, cold snow) while it snows or in cloud;
- flat: in cloud without snow (fog, flat light), moderate snow under the cloud, or
  blowing snow under a clear sky;
- grey: under the cloud with little falling: overcast, but you see the terrain;
- above: cloud below the band and a mostly clear sky above it (a sea of cloud);
- clear: little cloud overhead.

The thresholds are in config/forecast.yaml (`visibility:`). The models' levels are ~500 m
apart and their terrain is smoothed, so a cloud base can be a few hundred metres off: the
page draws the cloud as soft shapes, never as an exact base.
"""

from __future__ import annotations

import bisect
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field

from pydantic import BaseModel

from snowwatch.analysis.clouds import (
    Layers3,
    layers_at,
    model_layers,
    model_profiles,
    sky_cover,
)
from snowwatch.analysis.series import Hourly, PointData
from snowwatch.maps.cloudpoint import CloudAt

CODES = ("clear", "above", "grey", "flat", "whiteout")  # best to worst
LETTER = {"clear": "c", "above": "a", "grey": "g", "flat": "f", "whiteout": "w"}


def tenths(pct: int | None) -> str:
    """A chance (%) as one digit: tenths, "9" for 85% or more; "-" for none."""
    return "-" if pct is None else str(min(9, max(0, int(pct / 10 + 0.5))))


HOUR = 3600
NBM = "nbm"
NBM_REACH_S = 90 * 60  # NBM's frames are 3 h apart: each stands for the hours round it
NBM_UNKNOWN_TOP_M = 300  # past 36 h NBM gives only the base: the cloud it vouches for


class VisibilityConfig(BaseModel):
    # A height's cloud cover (%) where it starts to count as cloud, and where it fully does.
    cloud_from_pct: float = 30
    cloud_full_pct: float = 70
    in_cloud: float = 0.5  # the sources' agreed share that puts a band in cloud
    below_m: float = 1500  # how far below a band to look for a deck it stands above
    overcast_pct: float = 70  # sky cover above a band that makes it overcast
    above_sky_pct: float = 40  # at most this above it, with cloud below: above the clouds
    # Snowfall at the band (cm an hour): light enough to see through, moderate, heavy.
    light_cm_h: float = 0.2
    moderate_cm_h: float = 0.8
    heavy_cm_h: float = 2.0
    # Blowing snow: gusts this strong, with this much new snow in the last 48 h, this cold.
    blowing_gust_kmh: float = 50
    blowing_new_cm: float = 10
    blowing_max_c: float = -2
    # Each source's weight in the agreement (1 for any not listed).
    weights: dict[str, float] = {
        "ecmwf_ifs025": 0.75,
        "ncep_hrrr_conus": 1.5,
        "gem_hrdps_continental": 1.5,
        NBM: 2.0,
    }
    # The cross-section through the mountain's heights: this many heights, from below the
    # base to above the summit; then on up through the mid and high cloud, a height every
    # `upper_step_m` to `top_m` (the models' top level, 300 hPa, is near 9 km).
    rows: int = 22
    below_base_m: float = 300
    above_summit_m: float = 1200
    upper_step_m: float = 500
    top_m: float = 10000


@dataclass
class BandWeather:
    """One band's hourly weather the words need (keyed by hour)."""

    elev_m: float
    snow_cm: Hourly  # the headline depth, from the past days through the forecast
    rain_mm: Hourly
    gust_kmh: Hourly
    temp_c: Hourly


@dataclass
class BandVis:
    code: dict[int, str | None] = field(default_factory=dict)
    in_cloud: dict[int, int | None] = field(default_factory=dict)  # chance (%)


@dataclass
class Visibility:
    bands: list[BandVis]
    z_m: list[int]  # the cross-section's heights, lowest first
    cloud: list[list[int]]  # each hour from hours[0]: the cloud cover (%) at each height
    sources: list[str]
    # The same models' own low, mid and high cover (%), their weighted mean, by hour: the
    # chart's cloud layers, so they show the same cloud as the cross-section.
    layers: dict[int, Layers3] = field(default_factory=dict)


class _Source:
    """How cloudy each height is, by one source at one hour."""

    def score(self, z: float) -> float:  # 0..1
        raise NotImplementedError

    def sky_above(self, z: float) -> float:  # cover (%) overhead
        raise NotImplementedError

    def below(self, z: float, reach: float) -> float:  # 0..1: a deck below the band
        raise NotImplementedError

    def density(self, z: float, low_top: float) -> float | None:
        """The cloud cover (%) at a height, for the cross-section; None where the source
        doesn't say (`low_top`: the top of the mountain's own heights)."""
        raise NotImplementedError


def _soft(cover: float, cfg: VisibilityConfig) -> float:
    span = cfg.cloud_full_pct - cfg.cloud_from_pct
    return min(1.0, max(0.0, (cover - cfg.cloud_from_pct) / span))


class _Profile(_Source):
    """A model's cloud cover at its pressure levels, straight-line between them."""

    def __init__(self, prof: list[tuple[float, float]], cfg: VisibilityConfig) -> None:
        prof.sort()
        self.z = [p[0] for p in prof]
        self.c = [p[1] for p in prof]
        self.cfg = cfg
        self.layers = layers_at(prof)

    def cover(self, z: float) -> float:
        zs, cs = self.z, self.c
        if z <= zs[0]:
            return cs[0]
        if z >= zs[-1]:
            return cs[-1]
        j = bisect.bisect_right(zs, z)
        z0, z1, c0, c1 = zs[j - 1], zs[j], cs[j - 1], cs[j]
        return c0 + (c1 - c0) * (z - z0) / (z1 - z0) if z1 > z0 else c1

    def score(self, z: float) -> float:
        return _soft(self.cover(z), self.cfg)

    def density(self, z: float, low_top: float) -> float | None:
        return self.cover(z)

    def sky_above(self, z: float) -> float:
        return float(sky_cover(lay for lay in self.layers if lay[1] > z + 50))

    def below(self, z: float, reach: float) -> float:
        best = 0.0
        step = 100.0
        k = 1
        while k * step <= reach:
            best = max(best, self.score(z - k * step))
            k += 1
        return best


class _Nbm(_Source):
    """NBM's low cloud (base, top when known) and the cloud above it."""

    def __init__(self, at: CloudAt, cfg: VisibilityConfig) -> None:
        self.at = at
        self.s = _soft(at.low, cfg) if at.base is not None else 0.0

    def score(self, z: float) -> float:
        a = self.at
        if a.base is None or z < a.base or (a.top is not None and z > a.top):
            return 0.0
        return self.s

    def sky_above(self, z: float) -> float:
        a = self.at
        if a.base is not None and (a.top is None or z <= a.top):
            return 100 * (1 - (1 - a.low / 100) * (1 - a.above / 100))
        return a.above

    def below(self, z: float, reach: float) -> float:
        a = self.at
        if a.base is None or a.top is None or a.top >= z or z - a.top > reach:
            return 0.0
        return self.s

    def density(self, z: float, low_top: float) -> float | None:
        """NBM speaks for the low cloud only: clear below its base (and through the
        mountain's heights when it has none), its cover from base to top (the first few
        hundred metres when the top is unknown), nothing above."""
        a = self.at
        if a.base is None:
            return 0.0 if z <= low_top else None
        if z < a.base:
            return 0.0
        top = a.top if a.top is not None else a.base + NBM_UNKNOWN_TOP_M
        return a.low if z <= top else None


def _profiles(
    clouds: PointData | None, models: Sequence[str], levels: Sequence[int]
) -> dict[str, dict[int, list[tuple[float, float]]]]:
    """Each model's corrected (height, cover) at every level, by hour (clouds.py:
    raised for ice, scaled to the model's own low, mid and high cloud). A response naming
    no model (one model asked: a public-API fallback) is the first model's."""
    out: dict[str, dict[int, list[tuple[float, float]]]] = {}
    for m in _named(clouds, models):
        assert clouds is not None
        by_hour = model_profiles(clouds, m, levels)
        if by_hour:
            out[m] = by_hour
    return out


def _named(clouds: PointData | None, models: Sequence[str]) -> list[str]:
    """The models the clouds response has (the first alone when it names none)."""
    if clouds is None or not models:
        return []
    named = any(key.endswith(f"_{m}") for key in clouds.hourly for m in models)
    return list(models) if named else list(models[:1])


def _mean_layers(
    clouds: PointData | None, models: Sequence[str], cfg: VisibilityConfig
) -> dict[int, Layers3]:
    """The models' own low, mid and high cover, their weighted mean, by hour."""
    if clouds is None:
        return {}
    own = {m: model_layers(clouds, m) for m in _named(clouds, models)}
    out: dict[int, Layers3] = {}
    hours: set[int] = set().union(*own.values()) if own else set()
    for t in hours:
        mean: list[float | None] = []
        for j in range(3):
            got = [
                (cfg.weights.get(m, 1.0), v)
                for m, by in own.items()
                if t in by and (v := by[t][j]) is not None
            ]
            w = sum(x for x, _ in got)
            mean.append(round(sum(x * v for x, v in got) / w) if w else None)
        out[t] = (mean[0], mean[1], mean[2])
    return out


def section_heights(elevs: Sequence[float], cfg: VisibilityConfig) -> list[int]:
    """The cross-section's heights, in whole tens of metres: `rows` evenly spaced from
    below the lowest band to above the highest (the mountain's own heights), then one
    every `upper_step_m` on up to `top_m`."""
    lo = max(0.0, min(elevs) - cfg.below_base_m)
    hi = max(elevs) + cfg.above_summit_m
    n = max(2, cfg.rows)
    out = [int(round((lo + (hi - lo) * k / (n - 1)) / 10) * 10) for k in range(n)]
    z = hi + cfg.upper_step_m
    while z < cfg.top_m - cfg.upper_step_m / 2:
        out.append(int(round(z / 10) * 10))
        z += cfg.upper_step_m
    if cfg.top_m > hi:
        out.append(int(round(cfg.top_m / 10) * 10))
    return out


def low_top(elevs: Sequence[float], cfg: VisibilityConfig) -> float:
    """The top of the mountain's own heights in the cross-section."""
    return max(elevs) + cfg.above_summit_m


def _density(srcs: Sequence[tuple[float, _Source]], z: float, top: float) -> int:
    """The sources' weighted mean cover (%) at a height, of those that say."""
    total = 0.0
    wsum = 0.0
    for w, s in srcs:
        d = s.density(z, top)
        if d is not None:
            total += w * d
            wsum += w
    return round(total / wsum) if wsum else 0


def word(
    p_in: float,
    sky: float,
    below: float,
    snow: float,
    rain: float,
    blowing: bool,
    cfg: VisibilityConfig,
) -> str:
    """One hour's word at a band from the chance it's in cloud, the cover overhead (%), the
    chance of a deck below, the snowfall (cm/h), rain (mm/h) and blowing snow."""
    in_cloud = p_in >= cfg.in_cloud
    snowing = snow >= cfg.light_cm_h
    if snow >= cfg.heavy_cm_h:
        return "whiteout"
    if blowing and (snowing or in_cloud):
        return "whiteout"
    if in_cloud:
        return "whiteout" if snowing else "flat"
    if snow >= cfg.moderate_cm_h or blowing:
        return "flat"
    if below >= cfg.in_cloud and sky < cfg.above_sky_pct and not snowing and rain <= 0:
        return "above"
    if sky >= cfg.overcast_pct or snowing or rain > 0.1:
        return "grey"
    return "clear"


def _new_snow(series: Hourly, h: int, hours: int = 48) -> float:
    return sum(series.get(t) or 0.0 for t in range(h - hours * HOUR, h, HOUR))


def visibility(
    bands: Sequence[BandWeather],
    hours: Sequence[int],
    clouds: PointData | None,
    models: Sequence[str],
    levels: Sequence[int],
    nbm: Mapping[int, CloudAt] | None,
    cfg: VisibilityConfig,
    *,
    max_hours: int,
) -> Visibility | None:
    """Each band's word and chance of cloud for every hour any source covers (up to
    `max_hours` from the first), and the cross-section's cloud cover; None with no source
    at all."""
    profiles = _profiles(clouds, models, levels)
    nbm = nbm or {}
    nbm_times = sorted(nbm)
    if not profiles and not nbm_times:
        return None
    z_rows = section_heights([b.elev_m for b in bands], cfg)
    z_low = low_top([b.elev_m for b in bands], cfg)
    out = [BandVis() for _ in bands]
    rows: list[list[int]] = []
    used: set[str] = set()
    last = -1
    for k, h in enumerate(hours[:max_hours]):
        srcs: list[tuple[float, _Source]] = []
        for m, by_hour in profiles.items():
            prof = by_hour.get(h)
            if prof and len(prof) >= 2:
                srcs.append((cfg.weights.get(m, 1.0), _Profile(list(prof), cfg)))
                used.add(m)
        if nbm_times:
            j = bisect.bisect_left(nbm_times, h)
            near = [t for t in nbm_times[max(0, j - 1) : j + 1] if abs(t - h) <= NBM_REACH_S]
            if near:
                t = min(near, key=lambda t: abs(t - h))
                srcs.append((cfg.weights.get(NBM, 1.0), _Nbm(nbm[t], cfg)))
                used.add(NBM)
        if not srcs:
            for bv in out:
                bv.code[h] = None
                bv.in_cloud[h] = None
            rows.append([])
            continue
        last = k
        total = sum(w for w, _ in srcs)
        rows.append([_density(srcs, z, z_low) for z in z_rows])
        for bv, b in zip(out, bands, strict=True):
            z = b.elev_m
            p_in = sum(w * s.score(z) for w, s in srcs) / total
            sky = sum(w * s.sky_above(z) for w, s in srcs) / total
            below = sum(w * s.below(z, cfg.below_m) for w, s in srcs) / total
            snow = b.snow_cm.get(h) or 0.0
            temp = b.temp_c.get(h)
            blowing = (
                (b.gust_kmh.get(h) or 0.0) >= cfg.blowing_gust_kmh
                and temp is not None
                and temp <= cfg.blowing_max_c
                and _new_snow(b.snow_cm, h) >= cfg.blowing_new_cm
            )
            bv.code[h] = word(p_in, sky, below, snow, b.rain_mm.get(h) or 0.0, blowing, cfg)
            bv.in_cloud[h] = round(100 * p_in)
    if last < 0:
        return None
    order = [m for m in [*models, NBM] if m in used]
    return Visibility(out, z_rows, rows[: last + 1], order, _mean_layers(clouds, models, cfg))
