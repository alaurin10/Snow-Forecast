"""Our colours for the map's pictures, palette PNGs, and simple compositing.

Keep the ramps in step with frontend/src/lib/radar.ts.
"""

from __future__ import annotations

import io
from collections.abc import Callable

import numpy as np
from PIL import Image

RGB = tuple[int, int, int]

# Lower bound in mm of water per hour (≈ cm of snow per hour for snow), colour.
# Snow is one blue, light to navy; the mix is the charts' purple (--mix), rain green to red.
SNOW = [(0.1, "#c6dbef"), (0.5, "#8fbfe6"), (1, "#4a90d9"), (2, "#2c5fb8"), (3, "#173f8a")]
MIX = [(0.1, "#b893ea"), (1, "#9b6be0")]
RAIN = [
    (0.1, "#a6dba0"),
    (0.5, "#5aae61"),
    (1, "#1b7837"),
    (2.5, "#f4d03f"),
    (5, "#ee8a2a"),
    (10, "#d7301f"),
]
# Snowfall totals: lower bound in cm of snow (the model's water equivalent at 10:1).
# Steps sit on whole inches (1, 3, 6, 9, 12, 18, 24, 36, 48) so both units read cleanly;
# blues for a dusting to a good storm, then violet, magenta and pink for the big ones and
# deep wine for the deepest, as snowfall maps draw them. Each step stands apart from the
# next, colour-blind readers included.
TOTAL = [
    (2.54, "#d6edfb"),
    (7.62, "#86c0f1"),
    (15.24, "#3a89df"),
    (22.86, "#1f4aa8"),
    (30.48, "#a48ce8"),
    (45.72, "#9b1d7e"),
    (60.96, "#e0507f"),
    (91.44, "#f7a8b8"),
    (121.92, "#6e0f3f"),
]
# Snow level: lower bound in metres above sea level, a band every 250 m. "0" also holds
# snow reaching the ground everywhere (GeoMet's codes -1 and -2, NBM's 0).
SNOWLEVEL: list[tuple[float, str]] = [
    (0, "#5b2a86"),
    (250, "#6b44b5"),
    (500, "#4e5fc9"),
    (750, "#3b7dd8"),
    (1000, "#2f9be0"),
    (1250, "#33b4d6"),
    (1500, "#3fc6b8"),
    (1750, "#5ed19a"),
    (2000, "#8fd97a"),
    (2250, "#bfe06a"),
    (2500, "#e6e35c"),
    (2750, "#f6cf4f"),
    (3000, "#f7ad45"),
    (3250, "#f28a3b"),
    (3500, "#e5653a"),
    (3750, "#cf4339"),
    (4000, "#a82f3a"),
]
# The snow level as what falls where: the ground's height above the snow level (m). Rain
# below the band where rain and snow mix, mix across it (±MIX_BAND_M), snow above. The
# same hues as the radar's snow, mix and rain, light to dark so they part without colour.
MIX_BAND_M = 150.0
SNOWLINE: list[tuple[float, str]] = [
    (-1e6, "#9fd49a"),  # rain
    (-MIX_BAND_M, "#9b6be0"),  # mix
    (MIX_BAND_M, "#2c5fb8"),  # snow
]
# Wind (gusts at 10 m, or the free-air wind at ridge level): lower bound in km/h.
WIND: list[tuple[float, str]] = [
    (20, "#d9f0d3"),
    (30, "#acdca5"),
    (40, "#f7e08a"),
    (50, "#f6b94f"),
    (60, "#ef8a3c"),
    (80, "#d9472f"),
    (100, "#a3243f"),
    (120, "#6b1f5c"),
]
# The jet stream (wind at 250 hPa, about 10,000 m): lower bound in km/h, clear below 90.
# Winds up there run two or three times those near the ground, so a ramp of their own,
# in blues and purples so it isn't mistaken for the wind lower down.
JET: list[tuple[float, str]] = [
    (90, "#d4ecf5"),
    (120, "#a3d0e8"),
    (150, "#6fafd9"),
    (180, "#4c86c9"),
    (210, "#5a5cb7"),
    (240, "#7a3fa3"),
    (270, "#9f2c88"),
    (300, "#c8246f"),
]
# Snow on the ground: lower bound in cm, on whole inches (1, 4, 8, 12, 24, 36, 48, 72, 96,
# 120 in).
DEPTH: list[tuple[float, str]] = [
    (2.54, "#e8f4f2"),
    (10.16, "#c3e6e1"),
    (20.32, "#94d3cc"),
    (30.48, "#5fbcb4"),
    (60.96, "#2f9f9a"),
    (91.44, "#1b7f86"),
    (121.92, "#155f78"),
    (182.88, "#1d3f6b"),
    (243.84, "#2c2160"),
    (304.8, "#4b0f55"),
]

# Temperature: lower bound in °C, a band every 2 °C; the first band also holds anything
# colder, the last anything warmer. Cold runs violet to blue to ice, 0 °C turns to green,
# warm runs yellow to red, so the freezing line stands out.
TEMP: list[tuple[float, str]] = [
    (-30, "#3b0f70"),
    (-28, "#4a1486"),
    (-26, "#5a1f9c"),
    (-24, "#6a2fb0"),
    (-22, "#6a44c0"),
    (-20, "#5c58cc"),
    (-18, "#4d6bd6"),
    (-16, "#3f7fdd"),
    (-14, "#3592e0"),
    (-12, "#33a4e0"),
    (-10, "#3fb4dd"),
    (-8, "#58c3dd"),
    (-6, "#77d0e0"),
    (-4, "#98dce6"),
    (-2, "#c4ecf4"),
    (0, "#a6d96a"),
    (2, "#c4e35f"),
    (4, "#e2ea5a"),
    (6, "#f6e05a"),
    (8, "#f9cd4f"),
    (10, "#f8b545"),
    (12, "#f59c3d"),
    (14, "#f08336"),
    (16, "#e96b32"),
    (18, "#dd5530"),
    (20, "#cc3f2f"),
    (22, "#b52d30"),
    (24, "#9c1f33"),
    (26, "#821637"),
    (28, "#6a1037"),
    (30, "#520b33"),
]


# Sea-level pressure, blended smoothly between these (hPa), as most weather maps colour
# it: deep blue in the lows, pale near the standard 1013 hPa, red in the highs. The
# isobars (every ISOBAR_HPA) and the highs' and lows' labels are drawn by the map itself
# (isobars.py). The map's key (frontend map/weather.ts) has the same stops.
PRESSURE_COLOURS: list[tuple[float, str]] = [
    (960, "#241b5c"),
    (975, "#2c4a94"),
    (990, "#3f7bb5"),
    (1000, "#7fb0cc"),
    (1008, "#bcd6dc"),
    (1013, "#ece6d8"),
    (1018, "#efcfae"),
    (1024, "#e4a383"),
    (1030, "#d06f5c"),
    (1038, "#b23f43"),
    (1048, "#7e1f33"),
]
ISOBAR_HPA = 4.0
# The pressure probes keep the pressure less this (float16 then holds it to ~0.01 hPa).
PRESSURE_REF = 1000.0
# Over land the picture keeps this share of its opacity (0.45 of the layer's 0.55 is
# ~0.25), so the map shows through and land stands apart from the sea under the colours.
PRESSURE_LAND_ALPHA = 0.45
# New ramps go at the end, so the colours already drawn keep their places.
_RAMPS = (SNOW, MIX, RAIN, TOTAL, SNOWLEVEL, WIND, DEPTH, TEMP, SNOWLINE, JET)


def hex_rgb(h: str) -> RGB:
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def ramp_color(ramp: list[tuple[float, str]], value: float) -> RGB | None:
    out = None
    for low, color in ramp:
        if value >= low:
            out = hex_rgb(color)
    return out


# Every colour a frame can hold: index 0 is transparent.
PALETTE: list[RGB] = [(0, 0, 0)] + [hex_rgb(c) for ramp in _RAMPS for _, c in ramp]

# Precipitation type codes, as the compositing uses them.
NONE, SNOW_T, MIX_T, RAIN_T = 0, 1, 2, 3

# Palette index → type code (TOTAL colours carry no type).
_KIND_OF_INDEX = np.zeros(256, np.uint8)
_KIND_OF_INDEX[1 : 1 + len(SNOW)] = SNOW_T
_KIND_OF_INDEX[1 + len(SNOW) : 1 + len(SNOW) + len(MIX)] = MIX_T
_KIND_OF_INDEX[1 + len(SNOW) + len(MIX) : 1 + len(SNOW) + len(MIX) + len(RAIN)] = RAIN_T


# Palette index → (type code, lower bound, upper bound) of a timeline colour, in mm of water
# an hour; the top step of a ramp has no upper bound (NaN).
RATE_BANDS: dict[int, tuple[int, float, float]] = {}
_i = 1
for _code, _ramp in ((SNOW_T, SNOW), (MIX_T, MIX), (RAIN_T, RAIN)):
    for _j, (_low, _) in enumerate(_ramp):
        _high = _ramp[_j + 1][0] if _j + 1 < len(_ramp) else float("nan")
        RATE_BANDS[_i] = (_code, float(_low), float(_high))
        _i += 1


def kinds_of(indexed: np.ndarray) -> np.ndarray:
    """A palette frame's indices to type codes (snow, mix, rain or none)."""
    out: np.ndarray = _KIND_OF_INDEX[indexed]
    return out


def rgb_mask(img: np.ndarray, color: RGB) -> np.ndarray:
    """Solid pixels of exactly this colour."""
    m: np.ndarray = ((img[..., 3] > 0) & (img[..., 0] == color[0]) & (img[..., 1] == color[1])) & (
        img[..., 2] == color[2]
    )
    return m


def repaint(
    img: np.ndarray, fn: Callable[[int, int, int], RGB | None], min_alpha: int = 24
) -> np.ndarray:
    """Map each distinct colour through `fn`; drop faint and unmapped pixels."""
    out = np.zeros_like(img)
    solid = img[..., 3] >= min_alpha
    if not solid.any():
        return out
    packed = (
        (img[..., 0].astype(np.int32) << 16) | (img[..., 1].astype(np.int32) << 8) | img[..., 2]
    )
    keys, inverse = np.unique(packed[solid], return_inverse=True)
    lut = np.zeros((len(keys), 4), np.uint8)
    for i, k in enumerate(keys.tolist()):
        c = fn((k >> 16) & 255, (k >> 8) & 255, k & 255)
        if c:
            lut[i] = (*c, 255)
    out[solid] = lut[inverse]
    return out


def _paint_ramp(
    out: np.ndarray, values: np.ndarray, where: np.ndarray, ramp: list[tuple[float, str]]
) -> None:
    lows = np.array([low for low, _ in ramp])
    idx = np.digitize(np.nan_to_num(values, nan=-1.0), lows)  # 0 = below the first step
    for i, (_, color) in enumerate(ramp, start=1):
        out[where & (idx == i)] = (*hex_rgb(color), 255)


def paint_typed(rate: np.ndarray, kinds: np.ndarray) -> np.ndarray:
    """Hourly rates (mm of water an hour) and type codes to RGBA on the SNOW, MIX and RAIN
    ramps. Below a ramp's first step, or without a type, is clear."""
    out = np.zeros((*rate.shape, 4), np.uint8)
    for code, ramp in ((SNOW_T, SNOW), (MIX_T, MIX), (RAIN_T, RAIN)):
        _paint_ramp(out, rate, kinds == code, ramp)
    return out


def paint_ramp(values: np.ndarray, ramp: list[tuple[float, str]]) -> np.ndarray:
    """Values to RGBA on a ramp; below its first step, or NaN, is clear."""
    out = np.zeros((*values.shape, 4), np.uint8)
    lows = np.array([low for low, _ in ramp])
    idx = np.digitize(np.nan_to_num(values, nan=-1e9), lows)  # 0 = below the first step
    for i, (_, color) in enumerate(ramp, start=1):
        out[idx == i] = (*hex_rgb(color), 255)
    return out


def _ramp_offset(ramp: list[tuple[float, str]]) -> int:
    """Where a ramp's first colour sits in PALETTE (0 is transparent)."""
    at = 1
    for r in _RAMPS:
        if r is ramp:
            return at
        at += len(r)
    raise ValueError("not one of the palette's ramps")


def index_ramp(values: np.ndarray, ramp: list[tuple[float, str]]) -> np.ndarray:
    """Values straight to palette indices on one of the palette's ramps (0: below its first
    step, or NaN). The same picture as `snap(paint_ramp(values, ramp))`, without matching
    every pixel's colour."""
    lows = np.array([low for low, _ in ramp])
    step = np.digitize(np.nan_to_num(values, nan=-1e9), lows)  # 0 = below the first step
    out: np.ndarray = np.where(step > 0, step + _ramp_offset(ramp) - 1, 0).astype(np.uint8)
    return out


def paint_pressure(hpa: np.ndarray) -> np.ndarray:
    """Sea-level pressure (hPa) to RGBA, blended between PRESSURE_COLOURS (held at the
    ends); NaN is clear."""
    lows = [low for low, _ in PRESSURE_COLOURS]
    rgb = np.array([hex_rgb(c) for _, c in PRESSURE_COLOURS], dtype=np.float64)
    v = np.nan_to_num(hpa, nan=lows[0])
    out = np.zeros((*hpa.shape, 4), np.uint8)
    for k in range(3):
        out[..., k] = np.rint(np.interp(v, lows, rgb[:, k])).astype(np.uint8)
    out[..., 3] = np.where(np.isfinite(hpa), 255, 0)
    return out


# ---- The Long range layer: ECMWF's weeks and months against the usual (longrange.py) ------
# Its pictures are WebP with their own alpha, not palette PNGs. The map's key (frontend
# map/longrange.ts) has the same colours.

# Snowfall as % of the usual, blended between these on log2(% / 100): 25 % (-2) to 400 %
# (2), brown for less, blue for more, near white close to usual.
LONG_SNOW: list[tuple[float, str]] = [
    (-2.0, "#7f3b08"),
    (-1.2, "#b35806"),
    (-0.6, "#e0a35a"),
    (-0.2, "#f1e6d4"),
    (0.2, "#e6eef8"),
    (0.6, "#9ecae1"),
    (1.0, "#4f9bd0"),
    (1.4, "#2a5fb0"),
    (2.0, "#3f007d"),
]
LONG_SNOW_ALPHA = 0.9
# The storm pattern: the week colder, near or milder than usual (by PATTERN_T_C) and
# drier, near or wetter (by PATTERN_PRECIP of the usual), nine classes keyed (temperature,
# precipitation), 0 colder / drier, 1 near, 2 milder / wetter. Near both is clear.
PATTERN_T_C = 0.75
PATTERN_PRECIP = 0.15
# Eight hues as far apart as they go: every pair at least 19 apart in OKLab (×100) to
# the eye and 10 under protan and deutan colour blindness (Machado 2009), the colder ones
# blue to purple, the milder ones yellow to red, the wetter ones green.
PATTERN: dict[tuple[int, int], str] = {
    (0, 2): "#2142a2",  # cold and wet: snowy (deep blue)
    (1, 2): "#16ba7a",  # wetter (green)
    (2, 2): "#00785e",  # wet but mild: a high snow line (dark green)
    (0, 1): "#74c5fa",  # colder (sky blue)
    (2, 1): "#eadb35",  # milder (yellow)
    (0, 0): "#9759c3",  # cold and dry (purple)
    (1, 0): "#ec8014",  # drier (orange)
    (2, 0): "#c52321",  # warm and dry (red)
}
# The colour is as strong as the ensemble is sure: this opacity at a 50 % chance of
# above-usual, up to PATTERN_ALPHA_MIN + PATTERN_ALPHA_SPAN at 10 % or 90 % and beyond.
PATTERN_ALPHA_MIN = 0.3
PATTERN_ALPHA_SPAN = 0.62


def sureness(chance: np.ndarray) -> np.ndarray:
    """How sure the members are, 0 (a 50 % chance of above-usual) to 1 (10 % or 90 %)."""
    out: np.ndarray = np.clip(np.abs(np.nan_to_num(chance, nan=50.0) - 50) / 40, 0, 1)
    return out


# A month from several seasonal systems (SEAS5 and NMME's) is as strong as they agree:
# all on the same side of usual is full, half of them or fewer is faint. Where fewer than
# AGREE_MIN_SYSTEMS have a value, MONTH_SURE (as SEAS5 alone).
AGREE_MIN_SYSTEMS = 3


def agreement(values: np.ndarray, near: float) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Several systems' values (systems first; 0 = usual): their average, how sure the
    month is (0..1: the share on the more common side beyond `near`, 1/2 or less → 0, all
    → 1), and how many have a value."""
    known = np.isfinite(values)
    n = known.sum(0)
    with np.errstate(invalid="ignore"):
        above = (values >= near).sum(0)
        below = (values <= -near).sum(0)
        share = np.maximum(above, below) / np.maximum(n, 1)
    with np.errstate(invalid="ignore", divide="ignore"):
        mean = np.where(
            n > 0, np.nansum(np.where(known, values, 0.0), 0) / np.maximum(n, 1), np.nan
        )
    sure = np.where(n >= AGREE_MIN_SYSTEMS, np.clip((share - 0.5) / 0.5, 0, 1), MONTH_SURE)
    return mean.astype(np.float32), sure, n


def paint_long_snow(pct: np.ndarray, valid: np.ndarray, land: np.ndarray | None) -> np.ndarray:
    """Snowfall as % of the usual to RGBA on LONG_SNOW. `valid` (0..1) is how much of a
    pixel has a usual worth comparing, which fades the edges where little snow falls;
    `land` (0..1, or None) keeps it to land."""
    stops = [v for v, _ in LONG_SNOW]
    rgb = np.array([hex_rgb(c) for _, c in LONG_SNOW], dtype=np.float64)
    with np.errstate(invalid="ignore", divide="ignore"):
        lr = np.log2(np.clip(np.nan_to_num(pct, nan=100.0), 20, 500) / 100)
    out = np.zeros((*pct.shape, 4), np.uint8)
    for k in range(3):
        out[..., k] = np.rint(np.interp(lr, stops, rgb[:, k])).astype(np.uint8)
    alpha = LONG_SNOW_ALPHA * np.clip((np.nan_to_num(valid) - 0.35) / 0.3, 0, 1)
    if land is not None and land.shape == pct.shape:
        alpha = alpha * np.clip(land * 1.4, 0, 1)
    out[..., 3] = np.rint(np.where(np.isfinite(pct), alpha, 0) * 255).astype(np.uint8)
    return out


def pattern_classes(t_anom: np.ndarray, ratio: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Each pixel's temperature and precipitation class (0, 1, 2) from the temperature
    anomaly (°C) and the precipitation's share of the usual (1 = usual)."""
    tc = np.where(t_anom <= -PATTERN_T_C, 0, np.where(t_anom >= PATTERN_T_C, 2, 1))
    pc = np.where(ratio <= 1 - PATTERN_PRECIP, 0, np.where(ratio >= 1 + PATTERN_PRECIP, 2, 1))
    return tc.astype(np.uint8), pc.astype(np.uint8)


def paint_pattern(
    t_anom: np.ndarray,
    t_chance: np.ndarray | None,
    ratio: np.ndarray,
    p_chance: np.ndarray | None,
    sure: tuple[np.ndarray, np.ndarray] | None = None,
) -> np.ndarray:
    """The storm pattern to RGBA (PATTERN), each class as strong as the members are sure
    of what makes it: the temperature's chance, the precipitation's, or both's average
    (MONTH_SURE without a chance: SEAS5's months). `sure` (temperature's, precipitation's,
    0..1) stands in for the chances: how far several systems agree (`agreement`)."""
    tc, pc = pattern_classes(t_anom, ratio)

    def how_sure(chance: np.ndarray | None) -> np.ndarray:
        return np.full(t_anom.shape, MONTH_SURE) if chance is None else sureness(chance)

    sure_t, sure_p = sure if sure is not None else (how_sure(t_chance), how_sure(p_chance))
    out = np.zeros((*t_anom.shape, 4), np.uint8)
    known = np.isfinite(t_anom) & np.isfinite(ratio)
    for (a, b), colour in PATTERN.items():
        m = known & (tc == a) & (pc == b)
        if not m.any():
            continue
        out[m, :3] = hex_rgb(colour)
        how = sure_p if a == 1 else sure_t if b == 1 else (sure_t + sure_p) / 2
        alpha = PATTERN_ALPHA_MIN + PATTERN_ALPHA_SPAN * how
        out[m, 3] = np.rint(alpha[m] * 255).astype(np.uint8)
    return out


# Temperature against the usual (°C), blended between these: blue colder, red milder, clear
# within LONG_NEAR_T_C of usual and fading in to full strength at twice that.
LONG_TEMP: list[tuple[float, str]] = [
    (-4.0, "#2b2f8c"),
    (-2.5, "#3a6fc0"),
    (-1.2, "#7fb0de"),
    (0.0, "#f2f0ec"),
    (1.2, "#f2a77a"),
    (2.5, "#d6553b"),
    (4.0, "#8c1d2f"),
]
LONG_NEAR_T_C = 0.25
# Rain and snow as % of the usual, blended on log2(% / 100) like LONG_SNOW: brown drier,
# green to blue wetter, clear within LONG_NEAR_PRECIP of usual (log2) and fading in.
LONG_PRECIP: list[tuple[float, str]] = [
    (-2.0, "#7a4a12"),
    (-1.2, "#b07a2a"),
    (-0.5, "#dcc38a"),
    (0.0, "#efece2"),
    (0.5, "#9fd3a5"),
    (1.2, "#3e9e8e"),
    (2.0, "#1f4f8f"),
]
LONG_NEAR_PRECIP = 0.1
# Sea-level pressure against the usual (hPa): blue lower (stormier), red higher, faint
# close to usual. The map draws its lines every LONG_PRESSURE_EVERY hPa over it.
LONG_PRESSURE: list[tuple[float, str]] = [
    (-12.0, "#2a3b8f"),
    (-6.0, "#4f7cc4"),
    (-2.0, "#a9c4e6"),
    (0.0, "#f2f0ec"),
    (2.0, "#ecb9a3"),
    (6.0, "#d06a4f"),
    (12.0, "#8a2433"),
]
LONG_NEAR_HPA = 0.5
LONG_PRESSURE_EVERY = 2
LONG_ALPHA = 0.85
# A month's (SEAS5's) colours don't follow the members' sureness, which it doesn't give:
# they're this sure throughout.
MONTH_SURE = 0.6


def _paint_signed(
    v: np.ndarray, ramp: list[tuple[float, str]], near: float, sure: np.ndarray | None
) -> np.ndarray:
    """A signed field (0 = usual) to RGBA on `ramp`: clear within `near` of 0, fading in
    to full by twice that; as strong as `sure` (0..1, None for MONTH_SURE)."""
    stops = [x for x, _ in ramp]
    rgb = np.array([hex_rgb(c) for _, c in ramp], dtype=np.float64)
    z = np.nan_to_num(v, nan=0.0)
    out = np.zeros((*v.shape, 4), np.uint8)
    for k in range(3):
        out[..., k] = np.rint(np.interp(z, stops, rgb[:, k])).astype(np.uint8)
    strength = np.full(v.shape, MONTH_SURE) if sure is None else np.nan_to_num(sure)
    alpha = LONG_ALPHA * (PATTERN_ALPHA_MIN + (1 - PATTERN_ALPHA_MIN) * strength)
    alpha = alpha * np.clip((np.abs(z) - near) / near, 0, 1)
    out[..., 3] = np.rint(np.where(np.isfinite(v), alpha, 0) * 255).astype(np.uint8)
    return out


def paint_long_temp(t_anom: np.ndarray, sure: np.ndarray | None) -> np.ndarray:
    """Temperature against the usual (°C) to RGBA on LONG_TEMP."""
    return _paint_signed(t_anom, LONG_TEMP, LONG_NEAR_T_C, sure)


def paint_long_sea(
    anom: np.ndarray, sure: np.ndarray | None, land: np.ndarray | None
) -> np.ndarray:
    """The sea's temperature against the usual (°C) to RGBA on LONG_TEMP, as the
    temperature is; `land` (0..1, or None) keeps it to the sea, fading over the coast."""
    out = paint_long_temp(anom, sure)
    if land is not None and land.shape == anom.shape:
        sea = np.clip((0.75 - land) / 0.5, 0, 1)
        out[..., 3] = np.rint(out[..., 3] * sea).astype(np.uint8)
    return out


def paint_long_precip(pct: np.ndarray, sure: np.ndarray | None) -> np.ndarray:
    """Rain and snow as % of the usual to RGBA on LONG_PRECIP; NaN (too little usually
    falls to compare) is clear."""
    with np.errstate(invalid="ignore", divide="ignore"):
        lr = np.log2(np.clip(pct, 20, 500) / 100)
    return _paint_signed(lr, LONG_PRECIP, LONG_NEAR_PRECIP, sure)


def paint_long_pressure(anom: np.ndarray) -> np.ndarray:
    """Sea-level pressure against the usual (hPa) to RGBA on LONG_PRESSURE, at one
    strength: its lines say how sure (they're drawn from the members' mean)."""
    return _paint_signed(anom, LONG_PRESSURE, LONG_NEAR_HPA, np.ones(anom.shape))


def paint_total(cm: np.ndarray) -> np.ndarray:
    """Snow totals (cm) to RGBA on the TOTAL ramp; below the first step is clear."""
    return paint_ramp(cm, TOTAL)


def over(top: np.ndarray | None, bottom: np.ndarray) -> np.ndarray:
    """Opaque-or-clear layering: top's solid pixels replace bottom's."""
    if top is None:
        return bottom
    out = bottom.copy()
    solid = top[..., 3] > 0
    out[solid] = top[solid]
    return out


def snap(img: np.ndarray, region: object = None) -> np.ndarray:
    """Each pixel to the nearest palette colour (index 0 = clear)."""
    out = np.zeros(img.shape[:2], np.uint8)
    solid = img[..., 3] > 0
    if not solid.any():
        return out
    pal = np.array(PALETTE[1:], np.int32)
    px = img[solid][:, :3].astype(np.int32)
    keys, inverse = np.unique(px, axis=0, return_inverse=True)
    d = ((keys[:, None, :] - pal[None, :, :]) ** 2).sum(-1)
    out[solid] = (d.argmin(1) + 1).astype(np.uint8)[inverse.reshape(-1)]
    return out


def encode(indexed: np.ndarray) -> bytes:
    """A small palette PNG with index 0 transparent."""
    im = Image.fromarray(indexed, "P")
    im.putpalette([v for c in PALETTE for v in c])
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True, transparency=0)
    return buf.getvalue()


def decode_indices(data: bytes) -> np.ndarray | None:
    """A palette PNG, or a fine frame (grayscale, WebP or PNG), we wrote back to its
    indices (None if it isn't one)."""
    try:
        im: Image.Image = Image.open(io.BytesIO(data))
        if im.format == "WEBP" and im.mode == "RGB":
            im = im.convert("L")  # exact for gray: the weights add up to 1
        if im.mode not in ("P", "L"):
            return None
        return np.asarray(im)
    except (OSError, ValueError):
        return None


# ---- Precipitation frames: the fine palette ----------------------------------------
#
# Radar, nowcast and forecast frames are drawn on a palette of their own: each type's
# ramp in many small steps, the colours running smoothly between the ramp's stops (in log
# rate, mixed in OKLab), so the picture reads as continuous rather than banded. The
# lightest rates fade in (each entry carries its own alpha), so echoes have soft edges.
# Still a palette PNG, so files stay small and every index still means a type and a rate
# (probes, taps). The map shows these pictures as they are, flat and in 3D alike.
# Frames drawn this way say so in the index (`palette: "fine"`); older ones use PALETTE.

FINE = "fine"
# mm of water an hour: the lightest drawn. As light as the old six steps' first (radar
# below it is mostly clutter, and GeoMet's nowcast reads ~0.04 over most of its domain,
# which would wash the whole map).
FINE_FROM = 0.1
FINE_SOLID = 0.25  # fully opaque from here
# Type code → (ramp, number of steps, top of the last step). Steps ~16% apart (mix ~30%,
# a short ramp of two colours): smooth to the eye once the map blends neighbouring
# pixels, and half the file of 7% steps.
FINE_RAMPS: list[tuple[int, list[tuple[float, str]], int, float]] = [
    (SNOW_T, SNOW, 36, 6.0),
    (MIX_T, MIX, 20, 6.0),
    (RAIN_T, RAIN, 72, 60.0),
]


def _to_oklab(c: RGB) -> np.ndarray:
    """sRGB to OKLab (Ottosson, 2020): mixing there keeps colours bright and clean, where
    mixing sRGB values passes through muddy shades (dark green to yellow via olive)."""
    lin = np.array([((v / 255 + 0.055) / 1.055) ** 2.4 if v > 10 else v / 255 / 12.92 for v in c])
    m1 = np.array(
        [
            [0.4122214708, 0.5363325363, 0.0514459929],
            [0.2119034982, 0.6806995451, 0.1073969566],
            [0.0883024619, 0.2817188376, 0.6299787005],
        ]
    )
    m2 = np.array(
        [
            [0.2104542553, 0.7936177850, -0.0040720468],
            [1.9779984951, -2.4285922050, 0.4505937099],
            [0.0259040371, 0.7827717662, -0.8086757660],
        ]
    )
    out: np.ndarray = m2 @ np.cbrt(m1 @ lin)
    return out


def _from_oklab(lab: np.ndarray) -> RGB:
    m2 = np.array(
        [
            [1.0, 0.3963377774, 0.2158037573],
            [1.0, -0.1055613458, -0.0638541728],
            [1.0, -0.0894841775, -1.2914855480],
        ]
    )
    m1 = np.array(
        [
            [4.0767416621, -3.3077115913, 0.2309699292],
            [-1.2684380046, 2.6097574011, -0.3413193965],
            [-0.0041960863, -0.7034186147, 1.7076147010],
        ]
    )
    lin = np.clip(m1 @ (m2 @ lab) ** 3, 0, 1)
    srgb = [1.055 * v ** (1 / 2.4) - 0.055 if v > 0.0031308 else 12.92 * v for v in lin]
    return round(srgb[0] * 255), round(srgb[1] * 255), round(srgb[2] * 255)


def _ramp_rgb(ramp: list[tuple[float, str]], value: float) -> RGB:
    """A ramp's colour at `value`, running smoothly (in log value, mixed in OKLab) from stop
    to stop; the first stop's colour below it, the last's above it."""
    lows = [low for low, _ in ramp]
    cols = [hex_rgb(c) for _, c in ramp]
    if value <= lows[0]:
        return cols[0]
    if value >= lows[-1]:
        return cols[-1]
    for i in range(len(lows) - 1):
        if lows[i] <= value < lows[i + 1]:
            f = (np.log(value) - np.log(lows[i])) / (np.log(lows[i + 1]) - np.log(lows[i]))
            a, b = _to_oklab(cols[i]), _to_oklab(cols[i + 1])
            return _from_oklab(a + (b - a) * f)
    return cols[-1]


def _fine_tables() -> tuple[list[RGB], bytes, np.ndarray, np.ndarray, dict[int, tuple[int, int]]]:
    rgb: list[RGB] = [(0, 0, 0)]
    alpha = [0]
    kind = np.zeros(256, np.uint8)
    value = np.full(256, np.nan, np.float32)
    offsets: dict[int, tuple[int, int]] = {}
    for code, ramp, n, top in FINE_RAMPS:
        offsets[code] = (len(rgb), n)
        edges = np.geomspace(FINE_FROM, top, n + 1)
        for i in range(n):
            v = float(np.sqrt(edges[i] * edges[i + 1]))
            kind[len(rgb)] = code
            value[len(rgb)] = v
            rgb.append(_ramp_rgb(ramp, v))
            a = np.clip(np.log(v / FINE_FROM) / np.log(FINE_SOLID / FINE_FROM), 0, 1)
            alpha.append(round(255 * (0.4 + 0.6 * a)))
    rgb += [(0, 0, 0)] * (256 - len(rgb))
    alpha += [0] * (256 - len(alpha))
    return rgb, bytes(alpha), kind, value, offsets


FINE_PALETTE, FINE_ALPHA, FINE_KIND, FINE_VALUE, _FINE_AT = _fine_tables()


def fine_index(amount: np.ndarray, kind: np.ndarray) -> np.ndarray:
    """Rates (mm of water an hour) and type codes to the fine palette's indices; below
    FINE_FROM, NaN, or without a type, clear (0)."""
    out = np.zeros(amount.shape, np.uint8)
    a = np.nan_to_num(amount, nan=0.0)
    for code, _, n, top in FINE_RAMPS:
        sel = (kind == code) & (a >= FINE_FROM)
        if not sel.any():
            continue
        start, _ = _FINE_AT[code]
        step = np.floor(np.log(a[sel] / FINE_FROM) / np.log(top / FINE_FROM) * n)
        out[sel] = (np.clip(step, 0, n - 1) + start).astype(np.uint8)
    return out


def fine_values(indexed: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """A fine-palette frame back to rates (0 where clear) and type codes."""
    return np.nan_to_num(FINE_VALUE[indexed], nan=0.0), FINE_KIND[indexed]


FINE_EXT = "png"


def encode_fine(indexed: np.ndarray) -> bytes:
    """A palette PNG on the fine palette, each entry with its own alpha."""
    im = Image.fromarray(indexed, "P")
    im.putpalette([v for c in FINE_PALETTE for v in c])
    buf = io.BytesIO()
    im.save(buf, "PNG", optimize=True, transparency=FINE_ALPHA)
    return buf.getvalue()


def rate_band(code: int, value: float) -> tuple[int, float, float] | None:
    """A typed rate to its step on the type's ramp: (type, lower bound, upper bound, NaN
    for the top step), as RATE_BANDS gives for PALETTE frames. None below the ramp's first
    step."""
    ramp = {SNOW_T: SNOW, MIX_T: MIX, RAIN_T: RAIN}.get(code)
    if ramp is None or not value >= ramp[0][0]:
        return None
    for j, (low, _) in enumerate(ramp):
        high = ramp[j + 1][0] if j + 1 < len(ramp) else float("nan")
        if not value >= high:  # also true for the top step's NaN
            return code, float(low), high
    return None
