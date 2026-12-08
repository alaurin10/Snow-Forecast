"""The North American Multi-Model Ensemble (NMME): the seasonal systems of NOAA, NCAR,
NASA and Environment Canada, each against its own past forecasts, beside ECMWF's SEAS5 on
the Long range layer's months (docs/LONG-RANGE-PLAN.md, "Consensus B").

NOAA's Climate Prediction Center keeps each system's members averaged, once a month (the
run is named for the 8th, and is there a day or two before it), as anomalies against the
system's own re-forecasts, the whole world at 1°, nine months ahead:

  ftp.cpc.ncep.noaa.gov/NMME/realtime_anom/ENSMEAN/<YYYYMM>0800/
      <SYSTEM>.tmp2m.<YYYYMM>.ENSMEAN.anom.nc   2 m temperature against the usual (K)
      <SYSTEM>.prate.<YYYYMM>.ENSMEAN.anom.nc   precipitation against the usual (mm/s)
      <SYSTEM>.prate.<YYYYMM>.ENSMEAN.fcst.nc   precipitation (mm/s), for "% of usual"
      <SYSTEM>.tmpsfc.<YYYYMM>.ENSMEAN.anom.nc  the surface's temperature against the usual
                                                (K): over the sea, the sea's
      <SYSTEM>.tmpsfc.<YYYYMM>.ENSMEAN.fcst.nc  the surface's temperature (K), for sea ice

Free, no key, US public domain (the systems' own terms in THIRD_PARTY_NOTICES.md). The
files are classic netCDF (`CDF\\x01`, 2.3 MB each), read here with NumPy alone. Probed
7 Dec 2026: the December run had CFSv2, CanESM5, GEM5.2-NEMO, CCSM4 and CESM1 (NASA's
GEOS-S2S not yet; GFDL's SPEAR ended in May 2026). NMME.* is the systems' average, not
a system, and is left out.

The worker reads the folder's listings (small HTML pages) to find the newest run and its
systems, fetches what it hasn't got (about 60 MB a month), and keeps the layer's box with the
North Pacific (map.long_range_ocean_region) at 1° as one small file a run
(`data/longrange/nmme-<YYYYMM>.npz`, tenths), read by the Long range layer's months, its
sea temperature, and a tap on the map.
"""

from __future__ import annotations

import contextlib
import io
import logging
import math
import re
import struct
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np

from snowwatch.maps.files import write_atomic

if TYPE_CHECKING:
    from snowwatch.maps.geomet import Net

log = logging.getLogger("snowwatch.nmme")

BASE = "https://ftp.cpc.ncep.noaa.gov/NMME/realtime_anom/ENSMEAN"
DAY = 86400
MIN_SYSTEMS = 3  # fewer than this whole: the run isn't used
KEEP = 2  # runs kept on disk
MISSING = -32768  # stored where there's no value (tenths otherwise)
RETRY_S = 6 * 3600  # after a failed try, wait this long
MISSING_SYSTEM_RETRY_S = DAY  # a run missing a system the listing has: asked again daily
ICE_K = 273.15  # a surface colder than this over the sea is (or may be) ice: no sea temperature
Box = tuple[float, float, float, float]  # south, west, north, east


@dataclass(frozen=True)
class SystemName:
    label: str  # as the app names it
    centre: str  # who runs it


# The systems by their file names. Others the listing shows are used under their file name.
SYSTEMS: dict[str, SystemName] = {
    "CFSv2": SystemName("CFSv2", "NOAA"),
    "CanESM5": SystemName("CanESM5", "Environment Canada"),
    "GEM5.2_NEMO": SystemName("GEM5.2-NEMO", "Environment Canada"),
    "GEM5_NEMO": SystemName("GEM5-NEMO", "Environment Canada"),
    "NCAR_CCSM4": SystemName("CCSM4", "NCAR"),
    "NCAR_CESM1": SystemName("CESM1", "NCAR"),
    "NASA_GEOS5v2": SystemName("GEOS-S2S", "NASA"),
    "GFDL_SPEAR": SystemName("SPEAR", "NOAA GFDL"),
}
NOT_A_SYSTEM = {"NMME"}  # the systems' own average


def label(name: str) -> str:
    s = SYSTEMS.get(name)
    return s.label if s else name


def centre(name: str) -> str:
    s = SYSTEMS.get(name)
    return s.centre if s else ""


def key(name: str) -> str:
    """A system's short key, for the index's runs: "cfsv2", "gem52nemo"."""
    return "nmme-" + re.sub(r"[^a-z0-9]", "", label(name).lower())


# ---- Classic netCDF ---------------------------------------------------------------------

_NC_TYPES = {1: "i1", 2: "S1", 3: ">i2", 4: ">i4", 5: ">f4", 6: ">f8"}
_NC_SIZES = {1: 1, 2: 1, 3: 2, 4: 4, 5: 4, 6: 8}
_DIM, _VAR, _ATT = 10, 11, 12


class NetCDFError(ValueError):
    pass


@dataclass
class NcVar:
    dims: list[int]
    nc_type: int
    vsize: int
    begin: int
    attrs: dict[str, Any] = field(default_factory=dict)


def read_netcdf(raw: bytes, names: Sequence[str]) -> dict[str, tuple[np.ndarray, dict[str, Any]]]:
    """Variables of a classic (CDF-1) or 64-bit-offset (CDF-2) netCDF file with fixed
    dimensions: each one's values (float64, NaN for its fill or missing value) and its
    attributes. Raises NetCDFError for a file that isn't one, lacks a variable, or holds
    it along a record (unlimited) dimension."""
    if len(raw) < 8 or raw[:3] != b"CDF" or raw[3] not in (1, 2):
        raise NetCDFError("not a classic netCDF file")
    offset64 = raw[3] == 2
    pos = 4

    def u32() -> int:
        nonlocal pos
        if pos + 4 > len(raw):
            raise NetCDFError("the header runs past the end")
        (v,) = struct.unpack_from(">I", raw, pos)
        pos += 4
        return int(v)

    def name() -> str:
        nonlocal pos
        n = u32()
        if pos + n > len(raw):
            raise NetCDFError("a name runs past the end")
        s = raw[pos : pos + n].decode("utf-8", "replace")
        pos += n + (-n % 4)
        return s

    def values(nc_type: int, n: int) -> Any:
        nonlocal pos
        if nc_type not in _NC_TYPES:
            raise NetCDFError(f"unknown type {nc_type}")
        size = _NC_SIZES[nc_type] * n
        if pos + size > len(raw):
            raise NetCDFError("values run past the end")
        chunk = raw[pos : pos + size]
        pos += size + (-size % 4)
        if nc_type == 2:
            return chunk.decode("utf-8", "replace").rstrip("\x00")
        a = np.frombuffer(chunk, _NC_TYPES[nc_type])
        return a[0].item() if n == 1 else a

    def attrs() -> dict[str, Any]:
        tag, n = u32(), u32()
        if tag not in (0, _ATT):
            raise NetCDFError("bad attribute list")
        out: dict[str, Any] = {}
        for _ in range(n):
            k = name()
            t, m = u32(), u32()
            out[k] = values(t, m)
        return out

    u32()  # the number of records: NMME's files have none
    tag, n = u32(), u32()
    if tag not in (0, _DIM):
        raise NetCDFError("bad dimension list")
    dims: list[int] = []
    for _ in range(n):
        name()
        dims.append(u32())
    attrs()  # the file's own
    tag, n = u32(), u32()
    if tag not in (0, _VAR):
        raise NetCDFError("bad variable list")
    variables: dict[str, NcVar] = {}
    for _ in range(n):
        k = name()
        nd = u32()
        ids = [u32() for _ in range(nd)]
        a = attrs()
        t = u32()
        vsize = u32()
        if offset64:
            hi, lo = u32(), u32()
            begin = hi << 32 | lo
        else:
            begin = u32()
        variables[k] = NcVar(ids, t, vsize, begin, a)
    out: dict[str, tuple[np.ndarray, dict[str, Any]]] = {}
    for k in names:
        v = variables.get(k)
        if v is None:
            raise NetCDFError(f"no variable {k}")
        if v.nc_type not in _NC_TYPES or v.nc_type == 2:
            raise NetCDFError(f"{k} isn't numeric")
        if any(dims[d] == 0 for d in v.dims):
            # NMME's files have none; a record variable's layout isn't read here.
            raise NetCDFError(f"{k} has a record dimension")
        shape = [dims[d] for d in v.dims]
        dtype = np.dtype(_NC_TYPES[v.nc_type])
        count = math.prod(shape)
        if v.begin + count * dtype.itemsize > len(raw):
            raise NetCDFError(f"{k} runs past the end")
        data = np.frombuffer(raw, dtype, count, v.begin)
        arr = data.reshape(shape).astype(np.float64)
        for fill_name in ("_FillValue", "missing_value"):
            fill = v.attrs.get(fill_name)
            if isinstance(fill, (int, float)):
                arr[arr == fill] = np.nan
        arr[np.abs(arr) > 1e19] = np.nan  # the usual "no value", 9.999e20
        out[k] = (arr, v.attrs)
    return out


def _target_months(target: np.ndarray, units: str) -> list[int]:
    """The target months' 1st (00 UTC) from "months since <date>"."""
    m = re.match(r"months since (\d{4})-(\d{2})", units)
    if not m:
        raise NetCDFError(f"target in {units!r}")
    y0, m0 = int(m.group(1)), int(m.group(2))
    out = []
    for v in target.tolist():
        k = round(v)
        y, mo = y0 + (m0 - 1 + k) // 12, (m0 - 1 + k) % 12 + 1
        out.append(int(datetime(y, mo, 1, tzinfo=UTC).timestamp()))
    return out


def read_field(raw: bytes) -> tuple[list[int], np.ndarray, np.ndarray, np.ndarray]:
    """A file's target months (each 1st, 00 UTC), latitudes, longitudes (−180..180, west to
    east) and values (months, rows north to south, columns), in the file's units."""
    got = read_netcdf(raw, ("target", "lat", "lon", "fcst"))
    target, tattrs = got["target"]
    months = _target_months(target, str(tattrs.get("units", "")))
    lats, lons, a = got["lat"][0], got["lon"][0], got["fcst"][0]
    if a.ndim == 4:  # (target, member/ensemble, lat, lon)
        a = a[:, 0]
    if a.shape != (len(months), lats.size, lons.size):
        raise NetCDFError(f"fcst is {a.shape}")
    # 180° as −180°, so a box from the date line east has its first column.
    lons = np.where(lons >= 180, lons - 360, lons)
    order = np.argsort(lons, kind="stable")
    lons, a = lons[order], a[:, :, order]
    if lats.size > 1 and lats[0] < lats[-1]:
        lats, a = lats[::-1], a[:, ::-1]
    return months, lats, lons, a


# ---- A run ------------------------------------------------------------------------------


@dataclass
class Nmme:
    """A run's systems over the box, a month each: rows north to south, columns west to
    east, NaN where missing."""

    run: int  # the run's name, the 8th of its month 00 UTC (Unix seconds)
    starts: np.ndarray  # each month's 1st, 00 UTC
    ends: np.ndarray  # the next month's
    lats: np.ndarray
    lons: np.ndarray
    systems: list[str]  # file names, e.g. "CFSv2"
    t_anom: np.ndarray  # (systems, months, rows, cols): °C against the usual
    precip: np.ndarray  # mm over the month
    precip_anom: np.ndarray  # mm over the month against the usual
    fetched: int = 0
    # The surface's temperature against the usual, °C: the sea's (land and ice are the
    # map's to leave out: NaN where the surface is below freezing). None in an older file.
    sst_anom: np.ndarray | None = None

    def month(self, start: int) -> int | None:
        """The index of the month starting at `start`, or None."""
        hits = np.nonzero(self.starts == start)[0]
        return int(hits[0]) if hits.size else None

    def at(self, start: int, lat: float, lon: float) -> list[dict[str, Any]]:
        """Each system's month at a point, between the grid's points: [] off them."""
        from snowwatch.longrange import _inside, _regrid

        i = self.month(start)
        if i is None or not (_inside(self.lats, lat) and _inside(self.lons, lon)):
            return []
        la, lo = np.array([lat]), np.array([lon])

        def one(a: np.ndarray) -> float | None:
            v = float(_regrid(a.astype(np.float32), self.lats, self.lons, la, lo)[0, 0])
            return round(v, 1) if math.isfinite(v) else None

        out = []
        for s, name in enumerate(self.systems):
            out.append(
                {
                    "system": name,
                    "t_anom": one(self.t_anom[s, i]),
                    "precip": one(self.precip[s, i]),
                    "precip_anom": one(self.precip_anom[s, i]),
                }
            )
        return out


def run_name(run: int) -> str:
    d = datetime.fromtimestamp(run, UTC)
    return f"{d:%Y%m}0800"


def run_from_name(s: str) -> int | None:
    m = re.fullmatch(r"(\d{4})(\d{2})0800", s)
    if not m:
        return None
    try:
        return int(datetime(int(m.group(1)), int(m.group(2)), 8, tzinfo=UTC).timestamp())
    except ValueError:
        return None


def latest_run(net: Net) -> int | None:
    """The newest run's name in the folder's listing, as Unix seconds; None if unread."""
    r = net.get(f"{BASE}/")
    if r is None:
        return None
    runs = [run_from_name(m) for m in re.findall(r'href="(\d{10})/"', r.text)]
    got = [x for x in runs if x is not None]
    return max(got) if got else None


def systems_in(net: Net, run: int) -> list[str] | None:
    """The systems with all three files in a run's listing, in the listing's order; None
    if it can't be read."""
    r = net.get(f"{BASE}/{run_name(run)}/")
    if r is None:
        return None
    ym = run_name(run)[:6]
    files = set(re.findall(r'href="([A-Za-z0-9._-]+\.nc)"', r.text))
    out: list[str] = []
    for f in sorted(files):
        m = re.fullmatch(rf"(.+)\.tmp2m\.{ym}\.ENSMEAN\.anom\.nc", f)
        if not m or m.group(1) in NOT_A_SYSTEM:
            continue
        s = m.group(1)
        if {f"{s}.prate.{ym}.ENSMEAN.anom.nc", f"{s}.prate.{ym}.ENSMEAN.fcst.nc"} <= files:
            out.append(s)
    return out


def file_url(run: int, system: str, var: str, kind: str) -> str:
    ym = run_name(run)[:6]
    return f"{BASE}/{run_name(run)}/{system}.{var}.{ym}.ENSMEAN.{kind}.nc"


def _crop(
    lats: np.ndarray, lons: np.ndarray, a: np.ndarray, box: Box
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The box (and a cell round it, so the edges blend) of a world grid."""
    south, west, north, east = box
    rows = (lats >= south - 1.5) & (lats <= north + 1.5)
    cols = (lons >= west - 1.5) & (lons <= east + 1.5)
    return lats[rows], lons[cols], a[:, rows][:, :, cols]


def _month_end(start: int) -> int:
    d = datetime.fromtimestamp(start, UTC)
    y, m = (d.year + 1, 1) if d.month == 12 else (d.year, d.month + 1)
    return int(datetime(y, m, 1, tzinfo=UTC).timestamp())


def fetch_system(
    net: Net, run: int, system: str, box: Box
) -> tuple[list[int], np.ndarray, np.ndarray, dict[str, np.ndarray]] | None:
    """One system's temperature and precipitation over the box: (months, lats, lons,
    fields in °C and mm over each month); None if a file fails or doesn't fit."""
    grids: dict[str, np.ndarray] = {}
    months: list[int] = []
    lats = lons = np.zeros(0)
    for name, var, kind in (
        ("t_anom", "tmp2m", "anom"),
        ("precip_anom", "prate", "anom"),
        ("precip", "prate", "fcst"),
    ):
        r = net.get(file_url(run, system, var, kind))
        if r is None:
            log.warning("NMME %s %s %s %s failed", run_name(run), system, var, kind)
            return None
        try:
            m, la, lo, a = read_field(r.content)
        except NetCDFError as e:
            log.warning("NMME %s %s %s %s unreadable: %s", run_name(run), system, var, kind, e)
            return None
        if months and (m != months or not np.array_equal(la, lats) or not np.array_equal(lo, lons)):
            log.warning("NMME %s %s: its files differ in grid or months", run_name(run), system)
            return None
        months, lats, lons = m, la, lo
        grids[name] = a
    days = np.array([(_month_end(s) - s) / DAY for s in months])[:, None, None]
    lats_c, lons_c, t = _crop(lats, lons, grids["t_anom"], box)
    _, _, pa = _crop(lats, lons, grids["precip_anom"] * DAY * days, box)
    _, _, p = _crop(lats, lons, grids["precip"] * DAY * days, box)
    if not np.isfinite(t).any():
        log.warning("NMME %s %s came back empty over the box", run_name(run), system)
        return None
    out = {"t_anom": t, "precip_anom": pa, "precip": p}
    sea = _sea(net, run, system, months, lats, lons)
    out["sst_anom"] = _crop(lats, lons, sea, box)[2] if sea is not None else np.full_like(t, np.nan)
    return months, lats_c, lons_c, out


def _sea(
    net: Net, run: int, system: str, months: list[int], lats: np.ndarray, lons: np.ndarray
) -> np.ndarray | None:
    """A system's surface temperature against the usual (°C), NaN where the surface is
    below freezing (sea ice); None if its files fail or don't match its others (it then
    has no sea temperature, but keeps its place)."""
    got: dict[str, np.ndarray] = {}
    for kind in ("anom", "fcst"):
        r = net.get(file_url(run, system, "tmpsfc", kind))
        if r is None:
            log.warning("NMME %s %s tmpsfc %s failed", run_name(run), system, kind)
            return None
        try:
            m, la, lo, a = read_field(r.content)
        except NetCDFError as e:
            log.warning("NMME %s %s tmpsfc %s unreadable: %s", run_name(run), system, kind, e)
            return None
        if m != months or not np.array_equal(la, lats) or not np.array_equal(lo, lons):
            log.warning("NMME %s %s: tmpsfc differs in grid or months", run_name(run), system)
            return None
        got[kind] = a
    with np.errstate(invalid="ignore"):
        out: np.ndarray = np.where(got["fcst"] >= ICE_K, got["anom"], np.nan)
    return out


def fetch(
    net: Net, run: int, systems: Sequence[str], box: Box, now: int, have: Nmme | None = None
) -> Nmme | None:
    """A run's systems over the box, keeping those `have` already holds for the same run
    and box; None with fewer than MIN_SYSTEMS whole."""
    got: dict[str, tuple[list[int], np.ndarray, np.ndarray, dict[str, np.ndarray]]] = {}
    if have is not None and have.run == run:
        for s, name in enumerate(have.systems):
            if name in systems:
                got[name] = (
                    have.starts.tolist(),
                    have.lats,
                    have.lons,
                    {
                        "t_anom": have.t_anom[s],
                        "precip_anom": have.precip_anom[s],
                        "precip": have.precip[s],
                        "sst_anom": have.sst_anom[s]
                        if have.sst_anom is not None
                        else np.full_like(have.t_anom[s], np.nan),
                    },
                )
    for name in systems:
        if name in got:
            continue
        one = fetch_system(net, run, name, box)
        if one is not None:
            got[name] = one
    if not got:
        return None
    # The months and grid most systems share.
    first = next(iter(got.values()))
    months, lats, lons = first[0], first[1], first[2]
    kept = [
        n
        for n in systems
        if n in got
        and got[n][0] == months
        and np.array_equal(got[n][1], lats)
        and np.array_equal(got[n][2], lons)
    ]
    if len(kept) < MIN_SYSTEMS:
        log.warning("NMME %s: only %d systems whole", run_name(run), len(kept))
        return None

    def stack(f: str) -> np.ndarray:
        return np.stack([got[n][3][f] for n in kept]).astype(np.float32)

    return Nmme(
        run=run,
        starts=np.asarray(months, np.int64),
        ends=np.asarray([_month_end(s) for s in months], np.int64),
        lats=lats.astype(np.float64),
        lons=lons.astype(np.float64),
        systems=kept,
        t_anom=stack("t_anom"),
        precip=stack("precip"),
        precip_anom=stack("precip_anom"),
        fetched=now,
        sst_anom=stack("sst_anom"),
    )


# ---- On disk ----------------------------------------------------------------------------


def path_for(folder: Path, run: int) -> Path:
    return folder / f"nmme-{datetime.fromtimestamp(run, UTC):%Y%m}.npz"


def _tenths(a: np.ndarray) -> np.ndarray:
    out = np.where(np.isfinite(a), np.round(a * 10), MISSING)
    return out.clip(MISSING, 32767).astype(np.int16)


def save(path: Path, n: Nmme) -> None:
    doc: dict[str, Any] = {
        "run": np.int64(n.run),
        "starts": n.starts.astype(np.int64),
        "ends": n.ends.astype(np.int64),
        "lats": n.lats.astype(np.float32),
        "lons": n.lons.astype(np.float32),
        "systems": np.array(n.systems),
        "fetched": np.int64(n.fetched),
        "t_anom": _tenths(n.t_anom),
        "precip": _tenths(n.precip),
        "precip_anom": _tenths(n.precip_anom),
    }
    if n.sst_anom is not None:
        doc["sst_anom"] = _tenths(n.sst_anom)
    buf = io.BytesIO()
    np.savez_compressed(buf, **doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, buf.getvalue())


def _runs(folder: Path) -> list[Path]:
    name = re.compile(r"nmme-\d{6}\.npz")
    return sorted(p for p in folder.glob("nmme-*.npz") if name.fullmatch(p.name))


def load(folder: Path | None) -> Nmme | None:
    """The newest run kept, or None."""
    if folder is None:
        return None
    runs = _runs(folder)
    if not runs:
        return None
    try:
        return _load(str(runs[-1]), runs[-1].stat().st_mtime)
    except OSError:
        return None


@lru_cache(maxsize=2)
def _load(path: str, mtime: float) -> Nmme | None:
    def back(a: np.ndarray) -> np.ndarray:
        return np.where(a == MISSING, np.nan, a / 10.0).astype(np.float32)

    try:
        with np.load(path) as z:
            return Nmme(
                run=int(z["run"]),
                starts=z["starts"].astype(np.int64),
                ends=z["ends"].astype(np.int64),
                lats=z["lats"].astype(np.float64),
                lons=z["lons"].astype(np.float64),
                systems=[str(s) for s in z["systems"].tolist()],
                t_anom=back(z["t_anom"]),
                precip=back(z["precip"]),
                precip_anom=back(z["precip_anom"]),
                fetched=int(z["fetched"]),
                sst_anom=back(z["sst_anom"]) if "sst_anom" in z.files else None,
            )
    except (OSError, ValueError, KeyError) as e:
        log.warning("NMME %s unreadable: %s", path, e)
        return None


def _prune(folder: Path) -> None:
    for old in _runs(folder)[:-KEEP]:
        with contextlib.suppress(OSError):
            old.unlink()


def _state_path(folder: Path) -> Path:
    return folder / "nmme-tried.json"


def _tried(folder: Path) -> dict[str, int]:
    import json

    try:
        d = json.loads(_state_path(folder).read_text())
        return {"run": int(d["run"]), "at": int(d["at"]), "ok": int(d.get("ok", 0))}
    except (OSError, ValueError, KeyError, TypeError):
        return {}


def _note_try(folder: Path, run: int, now: int, ok: bool) -> None:
    import json

    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(_state_path(folder), json.dumps({"run": run, "at": now, "ok": int(ok)}).encode())


def _same_box(have: Nmme, box: Box) -> bool:
    south, west, north, east = box
    return bool(
        have.lats.size
        and have.lons.size
        and have.lats.min() <= south
        and have.lats.max() >= north
        and have.lons.min() <= west
        and have.lons.max() >= east
        and have.lats.min() >= south - 2
        and have.lats.max() <= north + 2
        and have.lons.min() >= west - 2
        and have.lons.max() <= east + 2
    )


def refresh(folder: Path, box: Box, net: Net, now: int) -> int | None:
    """Fetch the newest run over the box when there's one newer than the file's, the box
    changed, or the listing has a system the file lacks (asked again at most daily; after
    a failure, at most every RETRY_S). Returns the run written, or None."""
    run = latest_run(net)
    if run is None:
        log.warning("NMME: the runs' listing failed")
        return None
    have = load(folder)
    tried = _tried(folder)
    if tried.get("run") == run and not tried.get("ok") and now - tried["at"] < RETRY_S:
        return None
    if have is not None and have.run > run:
        return None
    # An older file without the sea's temperature is fetched again, whole.
    same = (
        have is not None and have.run == run and _same_box(have, box) and have.sst_anom is not None
    )
    if same and tried.get("run") == run and now - tried.get("at", 0) < MISSING_SYSTEM_RETRY_S:
        return None
    systems = systems_in(net, run)
    if systems is None:
        log.warning("NMME %s: its listing failed", run_name(run))
        return None
    if same and have is not None and set(systems) <= set(have.systems):
        _note_try(folder, run, now, True)
        return None
    got = fetch(net, run, systems, box, now, have if same else None)
    _note_try(folder, run, now, got is not None)
    if got is None:
        return None
    save(path_for(folder, run), got)
    _prune(folder)
    log.info(
        "NMME %s: %s, %d months, %d × %d at 1°",
        run_name(run),
        ", ".join(label(s) for s in got.systems),
        got.starts.size,
        got.lats.size,
        got.lons.size,
    )
    return run
