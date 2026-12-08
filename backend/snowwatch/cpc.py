"""NOAA's Climate Prediction Center in words (docs/LONG-RANGE-PLAN.md, "NOAA's Climate
Prediction Center"): its forecasters' 8–14 day and week 3–4 outlooks and its heavy-snow
risk for days 8–14, for a tap on the map in the US, and the El Niño / La Niña status for
the Long range layer's info panel.

Free, no key, US public domain, from ftp.cpc.ncep.noaa.gov and www.cpc.ncep.noaa.gov:

  GIS/us_tempprcpfcst/{814,wk34}{temp,prcp}_latest.kmz
      the chance that temperature, or precipitation, falls in the upper, middle or lower
      third of the 1991–2020 record ("above / near / below normal"; "EC", equal
      chances), as polygons in longitude and latitude, ~300 KB each: the 8–14 day daily
      (US Eastern afternoon), weeks 3–4 on Fridays
  GIS/us_hazards/Snowprob_D8-14_latest.zip
      "slight / moderate / high risk of heavy snow" areas for days 8–14, a shapefile in a
      Lambert conformal projection (metres), a few KB, daily
  products/analysis_monitoring/enso_advisory/ensodisc.shtml
      the monthly ENSO discussion: its alert status ("El Niño Advisory") and synopsis

They cover the US only (the lower 48, Alaska, Hawaii), cut at the border. Each is asked
for at most every CHECK_S with If-Modified-Since, so an unchanged file costs nothing, and
kept as a grid of 0.1° (`data/longrange/cpc-<product>.npz`) or, for ENSO, a small JSON.
Each product fails on its own and keeps what it had.
"""

from __future__ import annotations

import contextlib
import html
import io
import json
import logging
import math
import re
import struct
import zipfile
from dataclasses import dataclass
from datetime import UTC, date, datetime
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

import numpy as np
from PIL import Image, ImageDraw
from pydantic import BaseModel

from snowwatch.maps.files import write_atomic

if TYPE_CHECKING:
    from snowwatch.maps.geomet import Net

log = logging.getLogger("snowwatch.cpc")

GIS = "https://ftp.cpc.ncep.noaa.gov/GIS"
ENSO_URL = "https://www.cpc.ncep.noaa.gov/products/analysis_monitoring/enso_advisory/ensodisc.shtml"
CHECK_S = 3 * 3600  # each product is asked for at most this often
DAY = 86400
# The grid the outlooks are kept on: the US and Alaska at 0.1°.
NORTH, WEST, STEP = 72.0, -180.0, 0.1
ROWS, COLS = 541, 1151  # to 18° N and −65° E
CATS = {"EC": 1, "Below": 2, "Normal": 3, "Above": 4}
CAT_NAMES = {v: k for k, v in CATS.items()}
RISKS = {"slight": 1, "moderate": 2, "high": 3}


@dataclass(frozen=True)
class Outlook:
    key: str  # file names: "814", "wk34"
    label: str  # as the app names it


OUTLOOKS = (Outlook("814", "8–14 days"), Outlook("wk34", "Weeks 3–4"))


def outlook_url(o: Outlook, field: str) -> str:
    return f"{GIS}/us_tempprcpfcst/{o.key}{field}_latest.kmz"


SNOW_URL = f"{GIS}/us_hazards/Snowprob_D8-14_latest.zip"


# ---- Fetching, only when changed --------------------------------------------------------


def _state_path(folder: Path) -> Path:
    return folder / "cpc-state.json"


def _state(folder: Path) -> dict[str, dict[str, Any]]:
    try:
        d = json.loads(_state_path(folder).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_state(folder: Path, state: dict[str, dict[str, Any]]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(_state_path(folder), json.dumps(state).encode())


def get_if_changed(net: Net, url: str, since: str | None) -> tuple[bytes | None, str | None, bool]:
    """A file's bytes and its Last-Modified, if it changed since `since`: (None, since,
    True) when the server says it hasn't (304), (None, None, False) when it fails."""
    import httpx

    headers = {"If-Modified-Since": since} if since else {}
    for attempt in range(3):
        if attempt:
            net.sleep(2 + 3 * attempt)
        try:
            r = net.client.get(url, headers=headers, timeout=30)
        except httpx.HTTPError as e:
            log.debug("GET %s failed: %s", url, e)
            continue
        if r.status_code == 304:
            return None, since, True
        if r.status_code == 200:
            return r.content, r.headers.get("last-modified"), True
        if r.status_code != 429 and r.status_code < 500:
            return None, None, False
    return None, None, False


# ---- KML outlooks -----------------------------------------------------------------------


@dataclass
class Area:
    """One polygon of an outlook: its category and chance, and its rings (lon, lat)."""

    cat: str  # "Above", "Below", "Normal", "EC"
    prob: int  # %
    issued: str  # the forecast's date, ISO
    start: str
    end: str
    outer: list[np.ndarray]
    holes: list[np.ndarray]


def _us_date(s: str) -> str:
    """ "12/7/2026" → "2026-12-07"."""
    m, d, y = (int(x) for x in s.split("/"))
    return date(y, m, d).isoformat()


def _coords(text: str) -> np.ndarray:
    pts = []
    for tok in text.split():
        parts = tok.split(",")
        if len(parts) >= 2:
            with contextlib.suppress(ValueError):
                pts.append((float(parts[0]), float(parts[1])))
    return np.asarray(pts, np.float64).reshape(-1, 2)


def _cell(block: str, name: str) -> str | None:
    m = re.search(rf"<td>\s*{name}\s*</td>\s*<td>\s*([^<]*?)\s*</td>", block)
    return m.group(1) if m else None


def parse_kml(text: str) -> list[Area]:
    """The areas of one of CPC's outlook KMLs. Read with regular expressions rather than an
    XML parser: the layout is fixed, and a hostile file can't expand entities here."""
    out: list[Area] = []
    for block in re.findall(r"<Placemark\b.*?</Placemark>", text, re.S):
        cat = _cell(block, "Category")
        prob = _cell(block, "Probability")
        issued, start, end = (_cell(block, n) for n in ("Fcst Date", "Start Date", "End Date"))
        if cat not in CATS or prob is None or not (issued and start and end):
            continue
        try:
            p = round(float(prob))
            dates = [_us_date(x) for x in (issued, start, end)]
        except ValueError:
            continue
        outer: list[np.ndarray] = []
        holes: list[np.ndarray] = []
        for poly in re.findall(r"<Polygon>.*?</Polygon>", block, re.S):
            for kind, ring in re.findall(
                r"<(outer|inner)BoundaryIs>.*?<coordinates>(.*?)</coordinates>", poly, re.S
            ):
                pts = _coords(ring)
                if len(pts) >= 3:
                    (outer if kind == "outer" else holes).append(pts)
        if outer:
            out.append(Area(cat, p, dates[0], dates[1], dates[2], outer, holes))
    return out


def _kml_from_kmz(raw: bytes) -> str:
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        names = [n for n in z.namelist() if n.lower().endswith(".kml")]
        if not names:
            raise ValueError("no KML in the KMZ")
        info = z.getinfo(names[0])
        if info.file_size > 20_000_000:
            raise ValueError("the KML is too big")
        return z.read(names[0]).decode("utf-8", "replace")


# ---- The grid ---------------------------------------------------------------------------


def _pixels(ring: np.ndarray) -> list[tuple[float, float]]:
    lon = np.where(ring[:, 0] > 0, ring[:, 0] - 360, ring[:, 0])  # the Aleutians past 180°
    x = (lon - WEST) / STEP
    y = (NORTH - ring[:, 1]) / STEP
    return list(zip(x.tolist(), y.tolist(), strict=True))


def area_mask(outer: list[np.ndarray], holes: list[np.ndarray]) -> np.ndarray:
    """Where an area's rings cover the grid (its holes left out)."""
    im = Image.new("L", (COLS, ROWS), 0)
    d = ImageDraw.Draw(im)
    for ring in outer:
        d.polygon(_pixels(ring), fill=1)
    for ring in holes:
        d.polygon(_pixels(ring), fill=0)
    return np.asarray(im, bool)


def rasterize(areas: list[Area]) -> tuple[np.ndarray, np.ndarray]:
    """Each cell's category (CATS; 0 outside the US) and chance (%), drawn from the least
    likely to the most so an area inside another wins."""
    cat = np.zeros((ROWS, COLS), np.uint8)
    prob = np.zeros((ROWS, COLS), np.uint8)
    for a in sorted(areas, key=lambda a: a.prob):
        m = area_mask(a.outer, a.holes)
        cat[m] = CATS[a.cat]
        prob[m] = min(a.prob, 100)
    return cat, prob


def cell(lat: float, lon: float) -> tuple[int, int] | None:
    i = math.floor((NORTH - lat) / STEP)
    j = math.floor((lon - WEST) / STEP)
    return (i, j) if 0 <= i < ROWS and 0 <= j < COLS else None


# ---- Heavy snow: a shapefile in Lambert conformal metres --------------------------------


def read_dbf(raw: bytes) -> list[dict[str, str]]:
    """A dBASE table's records as text."""
    if len(raw) < 32:
        raise ValueError("not a dBASE file")
    n, header, size = struct.unpack_from("<IHH", raw, 4)
    fields: list[tuple[str, int]] = []
    pos = 32
    while pos + 32 <= header and raw[pos] != 0x0D:
        name = raw[pos : pos + 11].split(b"\x00")[0].decode("latin-1")
        fields.append((name, raw[pos + 16]))
        pos += 32
    out = []
    for r in range(n):
        at = header + r * size
        if at + size > len(raw):
            raise ValueError("records run past the end")
        if raw[at : at + 1] == b"*":  # deleted
            continue
        p = at + 1
        rec: dict[str, str] = {}
        for name, length in fields:
            rec[name] = raw[p : p + length].decode("latin-1").strip()
            p += length
        out.append(rec)
    return out


def read_shp(raw: bytes) -> list[list[np.ndarray]]:
    """A shapefile's polygons (type 5), each as its rings (x, y)."""
    if len(raw) < 100 or struct.unpack_from(">I", raw, 0)[0] != 9994:
        raise ValueError("not a shapefile")
    out: list[list[np.ndarray]] = []
    pos = 100
    while pos + 12 <= len(raw):
        _, words = struct.unpack_from(">II", raw, pos)
        content = pos + 8
        end = content + 2 * words
        if end > len(raw):
            raise ValueError("a record runs past the end")
        (kind,) = struct.unpack_from("<i", raw, content)
        rings: list[np.ndarray] = []
        if kind == 5:
            nparts, npts = struct.unpack_from("<ii", raw, content + 36)
            parts = list(struct.unpack_from(f"<{nparts}i", raw, content + 44))
            at = content + 44 + 4 * nparts
            if at + 16 * npts > end:
                raise ValueError("points run past the record")
            pts = np.frombuffer(raw, "<f8", 2 * npts, at).reshape(npts, 2)
            for a, b in zip(parts, [*parts[1:], npts], strict=True):
                if b - a >= 3:
                    rings.append(pts[a:b].astype(np.float64))
        out.append(rings)
        pos = end
    return out


@dataclass(frozen=True)
class Lambert:
    """A Lambert conformal conic projection (two standard parallels) on GRS 1980."""

    lat1: float
    lat2: float
    lat0: float
    lon0: float
    false_e: float = 0.0
    false_n: float = 0.0
    a: float = 6378137.0
    inv_f: float = 298.257222101

    def _consts(self) -> tuple[float, float, float, float]:
        f = 1 / self.inv_f
        e = math.sqrt(2 * f - f * f)

        def m(p: float) -> float:
            return math.cos(p) / math.sqrt(1 - (e * math.sin(p)) ** 2)

        def t(p: float) -> float:
            s = e * math.sin(p)
            return float(math.tan(math.pi / 4 - p / 2) / ((1 - s) / (1 + s)) ** (e / 2))

        p1, p2, p0 = (math.radians(x) for x in (self.lat1, self.lat2, self.lat0))
        n = (math.log(m(p1)) - math.log(m(p2))) / (math.log(t(p1)) - math.log(t(p2)))
        big_f = m(p1) / (n * t(p1) ** n)
        rho0 = self.a * big_f * t(p0) ** n
        return e, n, big_f, rho0

    def to_lonlat(self, xy: np.ndarray) -> np.ndarray:
        e, n, big_f, rho0 = self._consts()
        x = xy[:, 0] - self.false_e
        y = rho0 - (xy[:, 1] - self.false_n)
        rho = np.sign(n) * np.hypot(x, y)
        theta = np.arctan2(np.sign(n) * x, np.sign(n) * y)
        t = (rho / (self.a * big_f)) ** (1 / n)
        lon = np.degrees(theta / n) + self.lon0
        lat = np.pi / 2 - 2 * np.arctan(t)
        for _ in range(8):
            s = e * np.sin(lat)
            lat = np.pi / 2 - 2 * np.arctan(t * ((1 - s) / (1 + s)) ** (e / 2))
        return np.column_stack([lon, np.degrees(lat)])


def projection(prj: str) -> Lambert | str | None:
    """The projection a .prj names: a Lambert, "lonlat" for plain degrees, or None for
    one not read here."""
    if prj.lstrip().upper().startswith("GEOGCS"):
        return "lonlat"
    if "Lambert_Conformal_Conic" not in prj:
        return None

    def param(name: str) -> float | None:
        m = re.search(rf'PARAMETER\["{name}",\s*(-?[\d.]+)\]', prj, re.I)
        return float(m.group(1)) if m else None

    got = {
        k: param(k)
        for k in (
            "Standard_Parallel_1",
            "Standard_Parallel_2",
            "Latitude_Of_Origin",
            "Central_Meridian",
            "False_Easting",
            "False_Northing",
        )
    }
    if any(v is None for v in got.values()) or "Meter" not in prj:
        return None
    return Lambert(
        got["Standard_Parallel_1"] or 0.0,
        got["Standard_Parallel_2"] or 0.0,
        got["Latitude_Of_Origin"] or 0.0,
        got["Central_Meridian"] or 0.0,
        got["False_Easting"] or 0.0,
        got["False_Northing"] or 0.0,
    )


def _signed_area(ring: np.ndarray) -> float:
    x, y = ring[:, 0], ring[:, 1]
    return float(np.dot(x, np.roll(y, -1)) - np.dot(np.roll(x, -1), y)) / 2


def _dbf_date(s: str) -> str | None:
    try:
        return date(int(s[:4]), int(s[4:6]), int(s[6:8])).isoformat()
    except (ValueError, IndexError):
        return None


@dataclass
class SnowRisk:
    risk: int  # RISKS
    label: str  # as CPC words it
    start: str  # ISO dates
    end: str


def parse_snow(raw: bytes) -> list[tuple[SnowRisk, np.ndarray]]:
    """The heavy-snow risk areas of CPC's zip, each with where it covers the grid. Raises
    ValueError for a zip that can't be read."""
    with zipfile.ZipFile(io.BytesIO(raw)) as z:

        def one(ext: str) -> bytes:
            names = [n for n in z.namelist() if n.lower().endswith(ext)]
            if not names or z.getinfo(names[0]).file_size > 20_000_000:
                raise ValueError(f"no {ext} in the zip")
            return z.read(names[0])

        shapes, records = read_shp(one(".shp")), read_dbf(one(".dbf"))
        proj = projection(one(".prj").decode("latin-1"))
    if proj is None:
        raise ValueError("a projection not read here")
    out = []
    for rings, rec in zip(shapes, records, strict=False):
        label = rec.get("Label", "")
        m = re.search(r"\b(slight|moderate|high)\b", label, re.I)
        start, end = _dbf_date(rec.get("Start_Date", "")), _dbf_date(rec.get("End_Date", ""))
        if not rings or not m or not start or not end:
            continue
        outer: list[np.ndarray] = []
        holes: list[np.ndarray] = []
        for ring in rings:
            # Shapefile rings run clockwise round an area and anticlockwise round a hole.
            (outer if _signed_area(ring) <= 0 else holes).append(
                ring if proj == "lonlat" else proj.to_lonlat(ring)  # type: ignore[union-attr]
            )
        risk = SnowRisk(RISKS[m.group(1).lower()], label, start, end)
        out.append((risk, area_mask(outer, holes)))
    return out


# ---- ENSO -------------------------------------------------------------------------------


class Enso(BaseModel):
    """The ENSO discussion's alert status and synopsis, as CPC words them."""

    status: str  # "El Niño Advisory", "La Niña Watch", "Not Active", …
    synopsis: str
    issued: str | None  # ISO date
    phase: str | None  # "el_nino", "la_nina", or None (neutral, or no alert)


def parse_enso(page: str) -> Enso | None:
    text = html.unescape(re.sub(r"<[^>]+>", " ", page))
    text = re.sub(r"\s+", " ", text)
    status = re.search(r"ENSO Alert System Status:\s*(.+?)\s*Synopsis:", text)
    synopsis = re.search(r"Synopsis:\s*(.+?[.!])(?:\s|$)", text)
    if not status or not synopsis:
        return None
    issued = None
    m = re.search(
        r"(\d{1,2}) (January|February|March|April|May|June|July|August|September|October|"
        r"November|December) (\d{4})",
        text[: status.start()],
    )
    if m:
        with contextlib.suppress(ValueError):
            issued = datetime.strptime(m.group(0), "%d %B %Y").date().isoformat()
    s = status.group(1).strip()
    low = s.lower()
    active = "not active" not in low and ("advisory" in low or "watch" in low)
    phase = None
    if active and "el ni" in low:
        phase = "el_nino"
    elif active and "la ni" in low:
        phase = "la_nina"
    return Enso(status=s[:80], synopsis=synopsis.group(1).strip()[:400], issued=issued, phase=phase)


def load_enso(folder: Path | None) -> Enso | None:
    if folder is None:
        return None
    try:
        return Enso.model_validate_json((folder / "enso.json").read_text())
    except (OSError, ValueError):
        return None


# ---- On disk ----------------------------------------------------------------------------


def _save_npz(path: Path, meta: dict[str, Any], **arrays: np.ndarray) -> None:
    buf = io.BytesIO()
    doc: dict[str, Any] = {"meta": np.str_(json.dumps(meta)), **arrays}
    np.savez_compressed(buf, **doc)
    path.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(path, buf.getvalue())


@lru_cache(maxsize=8)
def _load_npz(path: str, mtime: float) -> tuple[dict[str, Any], dict[str, np.ndarray]] | None:
    try:
        with np.load(path) as z:
            return json.loads(str(z["meta"])), {k: z[k] for k in z.files if k != "meta"}
    except (OSError, ValueError, KeyError) as e:
        log.warning("CPC %s unreadable: %s", path, e)
        return None


def _read(path: Path) -> tuple[dict[str, Any], dict[str, np.ndarray]] | None:
    try:
        return _load_npz(str(path), path.stat().st_mtime)
    except OSError:
        return None


def _refresh_outlook(folder: Path, net: Net, o: Outlook, state: dict[str, Any]) -> bool:
    """Both fields of an outlook, written once both are read; True if written."""
    got: dict[str, list[Area]] = {}
    mods: dict[str, str | None] = {}
    changed = False
    for field_name in ("temp", "prcp"):
        url = outlook_url(o, field_name)
        prev = state.get(field_name)
        raw, modified, ok = get_if_changed(net, url, prev if isinstance(prev, str) else None)
        if not ok:
            log.warning("CPC %s %s failed", o.key, field_name)
            return False
        mods[field_name] = modified
        if raw is None:
            continue
        changed = True
        try:
            got[field_name] = parse_kml(_kml_from_kmz(raw))
        except (ValueError, zipfile.BadZipFile) as e:
            log.warning("CPC %s %s unreadable: %s", o.key, field_name, e)
            return False
    path = folder / f"cpc-{o.key}.npz"
    if not changed and path.exists():
        return False
    if len(got) < 2:  # one changed, the other not: read both again next time
        state.pop("temp", None)
        state.pop("prcp", None)
        return False
    temp, prcp = got["temp"], got["prcp"]
    if not temp or not prcp:
        log.warning("CPC %s: no areas", o.key)
        return False
    t_cat, t_prob = rasterize(temp)
    p_cat, p_prob = rasterize(prcp)
    meta = {
        "issued": temp[0].issued,
        "start": temp[0].start,
        "end": temp[0].end,
        "p_issued": prcp[0].issued,
    }
    _save_npz(path, meta, t_cat=t_cat, t_prob=t_prob, p_cat=p_cat, p_prob=p_prob)
    state.update(mods)
    log.info("CPC %s: issued %s, %s to %s", o.key, meta["issued"], meta["start"], meta["end"])
    return True


def _refresh_snow(folder: Path, net: Net, state: dict[str, Any]) -> bool:
    prev = state.get("modified")
    raw, modified, ok = get_if_changed(net, SNOW_URL, prev if isinstance(prev, str) else None)
    if not ok:
        log.warning("CPC heavy snow failed")
        return False
    path = folder / "cpc-snow.npz"
    if raw is None and path.exists():
        return False
    if raw is None:
        state.pop("modified", None)
        return False
    try:
        areas = parse_snow(raw)
    except (ValueError, zipfile.BadZipFile, struct.error) as e:
        log.warning("CPC heavy snow unreadable: %s", e)
        return False
    grid = np.zeros((ROWS, COLS), np.uint8)
    entries = []
    for k, (risk, mask) in enumerate(sorted(areas, key=lambda a: a[0].risk)):
        grid[mask] = k + 1
        entries.append(risk.__dict__)
    _save_npz(path, {"areas": entries}, grid=grid)
    state["modified"] = modified
    log.info("CPC heavy snow: %d areas", len(entries))
    return True


def _refresh_enso(folder: Path, net: Net) -> bool:
    r = net.get(ENSO_URL)
    if r is None:
        log.warning("CPC ENSO discussion failed")
        return False
    got = parse_enso(r.text)
    if got is None:
        log.warning("CPC ENSO discussion unreadable")
        return False
    folder.mkdir(parents=True, exist_ok=True)
    write_atomic(folder / "enso.json", got.model_dump_json().encode())
    return True


def refresh(folder: Path, net: Net, now: int) -> list[str]:
    """Each product not asked for in the last CHECK_S, if changed: the ones written."""
    state = _state(folder)
    written: list[str] = []
    jobs: list[tuple[str, Any]] = [
        *((o.key, lambda s, o=o: _refresh_outlook(folder, net, o, s)) for o in OUTLOOKS),
        ("snow", lambda s: _refresh_snow(folder, net, s)),
        ("enso", lambda s: _refresh_enso(folder, net)),
    ]
    for name, job in jobs:
        s = state.setdefault(name, {})
        if now - int(s.get("checked", 0)) < CHECK_S:
            continue
        try:
            if job(s):
                written.append(name)
        except Exception:
            log.exception("CPC %s failed", name)
        s["checked"] = now
    _save_state(folder, state)
    return written


# ---- A tap ------------------------------------------------------------------------------


class CpcCall(BaseModel):
    """One of CPC's outlooks at a point: the favoured third and its chance (%)."""

    cat: str  # "above", "below", "normal", "equal" (equal chances)
    prob: int


class CpcOutlook(BaseModel):
    """CPC's 8–14 day or week 3–4 outlook at a point."""

    kind: str  # "814", "wk34"
    label: str
    issued: str  # ISO dates
    start: str
    end: str
    temp: CpcCall | None
    precip: CpcCall | None


class CpcSnow(BaseModel):
    """A heavy-snow risk area over a point."""

    risk: str  # "slight", "moderate", "high"
    start: str
    end: str


class CpcPoint(BaseModel):
    """NOAA's forecasters at a point in the US: their outlooks and heavy-snow risk."""

    outlooks: list[CpcOutlook] = []
    heavy_snow: list[CpcSnow] = []


def _call(cat: np.ndarray, prob: np.ndarray, ij: tuple[int, int]) -> CpcCall | None:
    c = int(cat[ij])
    if c == 0:
        return None
    name = CAT_NAMES[c]
    return CpcCall(cat="equal" if name == "EC" else name.lower(), prob=int(prob[ij]))


def point(folder: Path | None, lat: float, lon: float, now: float) -> CpcPoint | None:
    """CPC's outlooks not yet over and heavy-snow risk at a point; None outside the US or
    without files."""
    if folder is None:
        return None
    ij = cell(lat, lon)
    if ij is None:
        return None
    today = datetime.fromtimestamp(now, UTC).date().isoformat()
    out = CpcPoint()
    for o in OUTLOOKS:
        got = _read(folder / f"cpc-{o.key}.npz")
        if got is None:
            continue
        meta, a = got
        if str(meta.get("end", "")) < today:
            continue
        temp = _call(a["t_cat"], a["t_prob"], ij)
        precip = _call(a["p_cat"], a["p_prob"], ij)
        if temp is None and precip is None:
            continue
        out.outlooks.append(
            CpcOutlook(
                kind=o.key,
                label=o.label,
                issued=str(meta["issued"]),
                start=str(meta["start"]),
                end=str(meta["end"]),
                temp=temp,
                precip=precip,
            )
        )
    snow = _read(folder / "cpc-snow.npz")
    if snow is not None:
        meta, a = snow
        k = int(a["grid"][ij])
        areas = meta.get("areas", [])
        if 0 < k <= len(areas):
            e = areas[k - 1]
            if str(e.get("end", "")) >= today:
                names = {v: n for n, v in RISKS.items()}
                out.heavy_snow.append(
                    CpcSnow(
                        risk=names.get(int(e["risk"]), "slight"), start=e["start"], end=e["end"]
                    )
                )
    return out if out.outlooks or out.heavy_snow else None
