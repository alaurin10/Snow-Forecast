"""What a station's hourly snow depth says: which readings are the sensor's faults, how much
snow fell, how much of it was rain, and what's left of each day's snow. Pure functions over
one value an hour, None where nothing came in. Nothing here moves a reading to another
place or height: it's the station's own snow.

A depth sensor looks down at the snow from a post. Snow settles while it falls and after,
so how much deeper the snow is than some days ago says less than what fell: Crystal's
Campbell Basin got 32 inches over 19-21 Dec 2026 and was 20 deeper on the 23rd. What fell
is the sum of the climbs (`gains`); what's left of it is worked out hour by hour
(`layers`).
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Sequence
from itertools import pairwise
from statistics import median

from pydantic import BaseModel

Values = Sequence[float | None]

UP_CM, UP_CM_H = 25.0, 5.0  # climbs this much, and this much more an hour, can be snow…
DOWN_CM, DOWN_CM_H = 25.0, 2.0  # …and falls this much can be its settling
BARE_CM = 1.0  # "no snow"…
BARE_FROM_CM = 10.0  # …is only believed from this little (and what melts since)
JUMP_H = 24  # hours apart that make a jump no likelier
SAME_AGAIN = -0.65  # a number read n times weighs n^0.35 in all, not n
KNOWN = 6.0  # what the last sound reading weighs: more than five days of one number
CLIMB_CM = 2.5  # a smaller climb is the sensor's own wavering
FLUTTER = 1.6  # …or one of this many of its steps…
COARSE_CM = 2.54  # …of an inch at most, as SNOTEL's are
MELT_C = 3.0  # no snow piles up in air this warm
RAIN_C = 1.0  # what falls in air warmer than this is rain…
AIR_H = 3  # …by a reading this old at most, where the hour has none
GAP_H = 12  # hours without a reading over which it's still plain when the snow fell

THAW_C, THAW_H = 0.5, 2  # this warm for this long and the surface is wet…
FREEZE_C = -1.0  # …and at this it's frozen: a crust
OLD_SHARE = 0.05  # how readily the old snow settles beside new snow, cm for cm
THIN_CM = 1.3  # a layer thinner than half an inch joins its neighbour


class SnowLayer(BaseModel):
    """Some of what lies on top of the older snow: a day's snow, or a crust."""

    crust: bool = False
    day: int  # the day it fell (or froze), counted from the first
    cm: float = 0.0  # how much of it is left
    temp_c: float | None = None  # how cold it was as it fell


def _jumps(a: float, b: float, hours: int) -> bool:
    """Whether the depth went from `a` to `b` as no snowpack does."""
    h = min(max(hours, 1), JUMP_H)
    if b > a:
        return b - a > UP_CM + UP_CM_H * h
    return a - b > (BARE_FROM_CM if b <= BARE_CM else DOWN_CM) + DOWN_CM_H * h


def clean(depth: Values, good: tuple[int, float] | None = None) -> list[float | None]:
    """The depth without the sensor's faults. A sensor that loses the snow's echo reads one
    number, its farthest or 0, for an hour or for days, in among sound readings (Alpental's
    mid station read 283.5 inches through a storm, Snoqualmie Pass 0 with three feet on the
    ground). What's kept is the heaviest run of readings that each follow from the one
    before, where a number that keeps coming back weighs less than ones that vary.

    `good`: the last reading found sound before now, as its place (negative: before these)
    and depth. It counts for several, so a fault that outlasts it is still known for one,
    until the sensor has read something else, and varied, for some hours."""
    at = [i for i, v in enumerate(depth) if v is not None]
    vals = [v for v in depth if v is not None]
    if not at:
        return list(depth)
    seen = Counter(vals)
    weights = [seen[v] ** SAME_AGAIN for v in vals]
    if good is not None:
        if good[0] < 0:
            at, vals, weights = [good[0], *at], [good[1], *vals], [KNOWN, *weights]
        elif depth[good[0]] is not None:
            weights[at.index(good[0])] += KNOWN
    best: list[float] = []  # the weight of the heaviest run ending at each reading
    before: list[int | None] = []
    for k, v in enumerate(vals):
        w, prev = 0.0, None
        for j in range(k):
            if best[j] > w and not _jumps(vals[j], v, at[k] - at[j]):
                w, prev = best[j], j
        best.append(w + weights[k])
        before.append(prev)
    step: int | None = max(range(len(vals)), key=best.__getitem__)
    keep: set[int] = set()
    while step is not None:
        keep.add(at[step])
        step = before[step]
    return [v if i in keep else None for i, v in enumerate(depth)]


def smooth(depth: Values) -> list[float | None]:
    """Each reading the median of itself and those beside it."""
    out: list[float | None] = []
    for i, v in enumerate(depth):
        near = [x for x in depth[max(0, i - 1) : i + 2] if x is not None]
        out.append(None if v is None else float(median(near)))
    return out


def _step(depth: Values) -> float:
    """The least climb that's snow: more than the sensor's own steps make."""
    got = [v for v in depth if v is not None]
    steps = [abs(b - a) for a, b in pairwise(got) if abs(b - a) > 0.05]
    return max(CLIMB_CM, FLUTTER * min(*steps, COARSE_CM)) if steps else CLIMB_CM


def gains(depth: Values, temp: Values | None = None) -> list[float | None]:
    """The new snow of the hour before each reading: the depth's climbs, hour by hour,
    each from its low to its high. 0 where the snow lay still or settled. A climb over
    missing hours is shared among them; over more than `GAP_H` there's no telling (None)."""
    d = smooth(depth)
    out: list[float | None] = [None] * len(d)
    step = _step(depth)
    known: list[tuple[int, float]] = []
    for i, v in [*enumerate(d), (len(d) + GAP_H, None)]:
        if known and i - known[-1][0] > GAP_H and (v is not None or i >= len(d)):
            _climbs(known, step, temp or [], out)
            known = []
        if v is not None:
            known.append((i, v))
    return out


def _climbs(
    known: list[tuple[int, float]], step: float, temp: Values, out: list[float | None]
) -> None:
    """Add the climbs in readings without a long gap to `out`."""
    for i in range(known[0][0] + 1, known[-1][0] + 1):
        out[i] = 0.0

    def climb(a: int, b: int) -> None:
        if known[b][1] - known[a][1] < step - 1e-6:
            return
        top = known[a][1]
        for k in range(a + 1, b + 1):
            if known[k][1] <= top:
                continue
            hours = range(known[k - 1][0] + 1, known[k][0] + 1)
            t = temp[hours[-1]] if hours[-1] < len(temp) else None
            if t is None or t <= MELT_C:
                for i in hours:
                    out[i] = (out[i] or 0.0) + (known[k][1] - top) / len(hours)
            top = known[k][1]

    # A climb runs from its low to its high. Once it's snow (`step` or more), the next one
    # starts from the lowest the snow settled to after it.
    low = high = dip = 0
    for k in range(1, len(known)):
        v = known[k][1]
        if v < known[low][1]:
            climb(low, high)
            low = high = dip = k
        elif dip != high and min(v - known[dip][1], known[high][1] - known[low][1]) >= step:
            climb(low, high)
            low, high, dip = dip, k, k
        elif v >= known[high][1]:
            high = dip = k
        elif v < known[dip][1] or dip == high:
            dip = k
    climb(low, high)


def rain(water: Values, temp: Values, new: Values) -> list[float | None]:
    """The rain of the hour before each reading (mm): what the gauge caught in air too warm
    for snow, by the station's own thermometer, while the snow got no deeper. None where
    the gauge or the thermometer said nothing, unless nothing fell."""
    out: list[float | None] = []
    t, read = None, 0  # the air's last reading, and when it was
    for i, (w, now, n) in enumerate(zip(water, temp, new, strict=True)):
        if now is not None:
            t, read = now, i
        elif i - read > AIR_H:
            t = None
        if w is None or (w > 0 and t is None):
            out.append(None)
        else:
            out.append(w if w > 0 and t is not None and t > RAIN_C and not n else 0.0)
    return out


def layers(
    depth: Values, new: Values, temp: Values, days: Sequence[int]
) -> tuple[list[SnowLayer], float | None]:
    """What lies on the older snow, the top first, and how much older snow there is.
    `days`: which day each reading is of. New snow goes on top. When the snow gets less
    deep, the new layers settle, each by its share, and the old snow a little. A surface
    that thawed and froze again is a crust. The layers and the old snow add up to the
    newest depth."""
    d = smooth(depth)
    first = next((v for v in d if v is not None), None)
    now = next((v for v in reversed(depth) if v is not None), None)
    if first is None or now is None:
        return [], None
    old = first
    stack: list[SnowLayer] = []  # the lowest first
    fell: dict[int, list[tuple[float, float]]] = {}  # by layer: (cm, °C) as it fell
    warm = 0
    last, was = 0, first
    for i, v in enumerate(d):
        t = temp[i] if i < len(temp) else None
        got = new[i] or 0.0
        if v is not None:
            if i - last > GAP_H and v - was >= CLIMB_CM:
                got = v - was  # it fell while there were no readings
            last, was = i, v
        if got > 0:
            if not stack or stack[-1].crust or stack[-1].day != days[i]:
                stack.append(SnowLayer(day=days[i]))
            stack[-1].cm += got
            if t is not None:
                fell.setdefault(id(stack[-1]), []).append((got, t))
            warm = 0
        if t is not None:
            if t >= THAW_C:
                warm += 1
            elif t <= FREEZE_C:
                if warm >= THAW_H and not (stack and stack[-1].crust):
                    stack.append(SnowLayer(crust=True, day=days[i]))
                warm = 0
        if v is not None:
            _settle(stack, old, v)
            old = v - sum(x.cm for x in stack)
    for x in stack:
        if parts := fell.get(id(x)):
            x.temp_c = round(sum(c * t for c, t in parts) / sum(c for c, _ in parts), 1)
    top = _merged(stack)
    total = sum(x.cm for x in top)
    if total > now:  # it can't be more than there is
        for x in top:
            x.cm *= now / total
        total = now
    for x in top:
        x.cm = round(x.cm, 1)
    return list(reversed(top)), round(now - total, 1)


def _settle(stack: list[SnowLayer], old: float, depth: float) -> None:
    """Bring the layers down to a new depth: each gives by its thickness, and the old snow
    under them, much denser, a little (what they don't give is its)."""
    new = sum(x.cm for x in stack)
    down = old + new - depth
    if down <= 0 or new <= 0:
        return
    left = new - down * new / (new + OLD_SHARE * max(old, 0.0))
    for x in stack:
        x.cm *= min(max(left, 0.0), depth) / new


def _merged(stack: list[SnowLayer]) -> list[SnowLayer]:
    """Without layers too thin to draw: each joins the one under it, else the one over it,
    but not through a crust."""
    out: list[SnowLayer] = []
    for x in stack:
        if not x.crust and out and not out[-1].crust and min(x.cm, out[-1].cm) < THIN_CM:
            big = x if x.cm > out[-1].cm else out[-1]
            out[-1] = big.model_copy(update={"cm": x.cm + out[-1].cm})
        elif x.crust or x.cm >= 0.3:
            out.append(x)
    return out
