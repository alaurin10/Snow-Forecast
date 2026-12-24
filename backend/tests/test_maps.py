"""The map package: the West box, ECCC radar typing, the index v2 merge, and GRIB helpers."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from typing import Any

import httpx
import numpy as np
import pytest

from snowwatch.maps import grib
from snowwatch.maps.geomet import CODE_RATE, CODE_STEPS, Net, code_rates, code_sld, ts_iso
from snowwatch.maps.palette import (
    FINE_ALPHA,
    FINE_FROM,
    FINE_PALETTE,
    FINE_RAMPS,
    MIX,
    MIX_T,
    NONE,
    RAIN,
    RAIN_T,
    SNOW,
    SNOW_T,
    decode_indices,
    encode,
    encode_fine,
    fine_index,
    fine_values,
    hex_rgb,
    kinds_of,
    rate_band,
    snap,
)
from snowwatch.maps.region import WEST, box_region, region_for, spread
from snowwatch.maps.render import RETIRE_S, FrameOut, Renderer, TotalOut
from snowwatch.maps.smooth import blur, soften
from snowwatch.maps.sources import radar_eccc as rx

FIXTURES = Path(__file__).parent / "fixtures" / "grib"
CSNOW = FIXTURES / "hrrr_20261110t14z_f01_csnow.grib2"
IDX = FIXTURES / "hrrr_20261110t14z_f01_excerpt.idx"

rain = [hex_rgb(c) for _, c in RAIN]
snow = [hex_rgb(c) for _, c in SNOW]
mix = [hex_rgb(c) for _, c in MIX]


# ---- The region --------------------------------------------------------------------


def test_fixed_west_box() -> None:
    r = region_for([(50.1, -122.9), (39.6, -106.0)], WEST, 1700)
    (south, west), (north, east) = r.bounds
    assert (south, west, north, east) == (31.0, -134.0, 57.0, -102.0)
    assert r.width == 1700 and 1900 < r.height < 2000  # about 1.5 km a pixel


def test_box_widens_for_a_location_outside() -> None:
    r = region_for([(61.2, -149.9)], WEST, 1700)  # Anchorage
    (south, west), (north, east) = r.bounds
    assert north >= 62.2 and west <= -150.9 and south == 31.0 and east == -102.0
    assert r.height <= 2400


def test_spread_fills_gaps_nearby_only() -> None:
    a = np.zeros((1, 9), np.uint8)
    a[0, 0] = 2
    out = spread(a, 3)
    assert out[0, :4].tolist() == [2, 2, 2, 2] and out[0, 5:].tolist() == [0, 0, 0, 0]
    b = np.full((3, 3), -1, np.int32)
    b[1, 1] = 7
    assert (spread(b, 2, empty=-1) == 7).all()


def test_palette_indices_carry_the_type() -> None:
    img = np.zeros((1, 4, 4), np.uint8)
    img[0, 0] = (*snow[3], 255)
    img[0, 1] = (*mix[1], 255)
    img[0, 2] = (*rain[5], 255)
    idx = decode_indices(encode(snap(img)))
    assert idx is not None
    assert kinds_of(idx)[0].tolist() == [SNOW_T, MIX_T, RAIN_T, 0]
    assert decode_indices(b"not a png") is None


# ---- ECCC radar typing ---------------------------------------------------------------


def code_of(rate: float) -> int:
    """The code geomet.code_sld draws `rate` in."""
    return int(np.argmin(np.abs(CODE_RATE[1 : CODE_STEPS + 1] - rate))) + 1


def coded(h: int, w: int, rate: float) -> np.ndarray:
    """A picture drawn with geomet.code_sld: `rate` everywhere."""
    return rgba(h, w, (code_of(rate), 0, 0))


def rgba(h: int, w: int, color: tuple[int, int, int] | None = None) -> np.ndarray:
    out = np.zeros((h, w, 4), np.uint8)
    if color:
        out[...] = (*color, 255)
    return out


def test_type_picture_classified_by_legend_colour() -> None:
    img = rgba(1, 6)
    for i, c in enumerate(["#7fe0ec", "#c46dd3", "#9bfe9b", "#fe1e0d", "#ffc107", "#123456"]):
        img[0, i] = (*hex_rgb(c), 255)
    codes = rx.classify_types(img)
    assert codes is not None
    # snow, mixed, rain, freezing rain → mix, hail → rain, not a legend colour → none
    assert codes[0].tolist() == [SNOW_T, MIX_T, RAIN_T, MIX_T, RAIN_T, 0]
    assert rx.classify_types(None) is None


def test_fine_palette_runs_smoothly_and_reads_back() -> None:
    rate = np.geomspace(0.01, 80, 400).astype(np.float32)[None, :]
    for code, _, n, top in FINE_RAMPS:
        idx = fine_index(rate, np.full(rate.shape, code, np.uint8))
        value, kind = fine_values(idx)
        drawn = rate >= FINE_FROM
        assert (idx[~drawn] == 0).all() and (kind[drawn] == code).all()
        # Each rate comes back within its step (half a step either way of its middle) up
        # to the ramp's top: ~8% for snow and rain, ~14% for mix.
        half = np.sqrt((top / FINE_FROM) ** (1 / n))
        within = drawn & (rate <= top)
        ratio = value[within] / rate[within]
        assert (ratio <= half * 1.001).all() and (ratio >= 1 / half / 1.001).all()
        # Steps rise one at a time: no jumps in colour.
        steps = np.diff(idx[drawn].astype(int))
        assert set(steps.tolist()) <= {0, 1}
    # Light rates fade in; from FINE_SOLID they're solid.
    alpha = FINE_ALPHA
    light = fine_index(np.array([[0.12]], np.float32), np.array([[RAIN_T]], np.uint8))[0, 0]
    solid = fine_index(np.array([[0.5]], np.float32), np.array([[RAIN_T]], np.uint8))[0, 0]
    assert 0 < alpha[light] < 255 and alpha[solid] == 255 and alpha[0] == 0
    # A ramp's stops keep their colours.
    at_stop = fine_index(np.array([[2.5]], np.float32), np.array([[RAIN_T]], np.uint8))[0, 0]
    assert max(abs(a - b) for a, b in zip(FINE_PALETTE[at_stop], rain[3], strict=True)) < 20
    # Encoded as a palette PNG with per-entry alpha, it decodes to the same indices.
    img = encode_fine(fine_index(rate, np.full(rate.shape, RAIN_T, np.uint8)))
    back = decode_indices(img)
    assert (
        back is not None and (back == fine_index(rate, np.full(rate.shape, RAIN_T, np.uint8))).all()
    )


def test_rate_band_matches_the_ramp_steps() -> None:
    assert rate_band(RAIN_T, 0.05) is None  # too light to call wet (or to draw)
    assert rate_band(RAIN_T, 0.3) == (RAIN_T, 0.1, 0.5)
    band = rate_band(RAIN_T, 20)
    assert band is not None and band[:2] == (RAIN_T, 10.0) and np.isnan(band[2])
    assert rate_band(SNOW_T, 1.5) == (SNOW_T, 1.0, 2.0)
    assert rate_band(NONE, 1.0) is None


def test_soften_smooths_steps_and_keeps_the_amount() -> None:
    # 2-pixel blocks (a 3 km model copied from its nearest cell), snow left, rain right.
    blocks = np.repeat(
        np.repeat(np.linspace(0.2, 2, 25, dtype=np.float32).reshape(5, 5), 4, 0), 4, 1
    )
    kind = np.full(blocks.shape, SNOW_T, np.uint8)
    kind[:, 10:] = RAIN_T
    out, k = soften(blocks, kind, 1.2)
    assert np.abs(np.diff(out, axis=1)).max() < np.abs(np.diff(blocks, axis=1)).max()
    assert abs(float(out.mean()) - float(blocks.mean())) < 0.02 * float(blocks.mean())
    assert (k[:, :8] == SNOW_T).all() and (k[:, 12:] == RAIN_T).all()
    # No data stays no data, and doesn't drag its neighbours down.
    holes = blocks.copy()
    holes[:, :4] = np.nan
    out, _ = soften(holes, kind, 1.2)
    assert np.isnan(out[:, :4]).all() and float(out[:, 4].min()) >= 0.2 * 0.95
    # Dry stays dry far from any echo; an echo's edge fades.
    dot = np.zeros((40, 40), np.float32)
    dot[20, 20] = 5
    out, k = soften(dot, np.where(dot > 0, RAIN_T, NONE).astype(np.uint8), 1.0)
    assert out[0, 0] == 0 and k[0, 0] == NONE and 0 < out[20, 22] < out[20, 21] < out[20, 20]
    assert blur(np.zeros((3, 3), np.float32), 1.0).sum() == 0


def test_code_sld_round_trips_rates() -> None:
    sld = code_sld(rx.RRAI)
    assert sld.count("<ColorMapEntry") == CODE_STEPS + 1 and 'color="#010000"' in sld
    for rate in (0.03, 0.1, 0.5, 2.5, 20.0):
        got = code_rates(coded(1, 1, rate))
        assert got is not None and abs(float(got[0, 0]) - rate) <= 0.06 * rate
    clear = code_rates(rgba(1, 1))
    assert clear is not None and float(clear[0, 0]) == 0
    assert code_rates(None) is None


def test_compose_types_each_echo() -> None:
    h, w = 1, 40
    rain_rate = np.full((h, w), 0.5, np.float32)  # 0.5 mm/h everywhere…
    rain_rate[0, 2] = 2.5  # …2.5 mm/h here
    snow_rate = np.full((h, w), 1.2, np.float32)
    types = np.zeros((h, w), np.uint8)
    types[0, 0] = SNOW_T
    types[0, 1:3] = MIX_T
    types[0, 3] = RAIN_T
    # 4…11: untyped but near the rain pixel; 30+: far from any typed pixel (the pixel at 3
    # is 27 away from 30, beyond even the wider search).
    fallback = np.zeros((h, w), np.uint8)
    fallback[0, 30:35] = SNOW_T
    out = rx.compose(rain_rate, snow_rate, types, fallback)
    assert out is not None
    amount, kind = out
    assert (kind[0, 0], amount[0, 0]) == (SNOW_T, np.float32(1.2))  # snow: the snow rate
    assert (kind[0, 1], amount[0, 1]) == (MIX_T, np.float32(0.5))  # mixed: the rain rate
    assert (kind[0, 2], amount[0, 2]) == (MIX_T, np.float32(2.5))
    assert (kind[0, 3], amount[0, 3]) == (RAIN_T, np.float32(0.5))
    assert kind[0, 6] == RAIN_T  # nearest radar type within reach
    assert (kind[0, 32], amount[0, 32]) == (SNOW_T, np.float32(1.2))  # the forecast's type
    # No radar type within ~12 km and a dry forecast: a radar type within ~24 km.
    assert kind[0, 15] == RAIN_T
    # Nothing types it (no radar type near, a dry forecast): clutter, not drawn.
    assert (kind[0, 25], amount[0, 25]) == (NONE, np.float32(0))
    assert (kind[0, 38], amount[0, 38]) == (NONE, np.float32(0))
    # Without a type picture at all, an echo is rain rather than nothing.
    none = rx.compose(rain_rate, snow_rate, None, None)
    assert none is not None and (none[1] == RAIN_T).all()


def test_compose_without_pictures() -> None:
    assert rx.compose(None, None, None) is None
    snow_rate = np.full((1, 2), 0.2, np.float32)
    only = rx.compose(None, snow_rate, np.full((1, 2), SNOW_T, np.uint8))
    assert only is not None and only[1][0, 0] == SNOW_T and only[0][0, 0] == np.float32(0.2)
    # Mixed where only the snow picture has echo: the snow rate.
    mixed = rx.compose(None, snow_rate, np.full((1, 2), MIX_T, np.uint8))
    assert mixed is not None and mixed[0][0, 1] == np.float32(0.2)


def test_radar_times_sit_on_the_clock() -> None:
    latest = 1_800_000_000 - 1_800_000_000 % 360  # a 6-minute scan
    scans = list(range(latest - 4 * 3600, latest + 1, 360))
    picked = rx.radar_times(scans)
    assert picked[-1] == latest and picked[0] >= latest - 3 * 3600
    old = [t for t in picked if t < latest - 30 * 60]
    assert old and all(t % 720 == 0 for t in old)
    assert [t for t in scans if t >= latest - 30 * 60] == [t for t in picked if t not in old]
    assert rx.radar_times([]) == []


def test_type_time_takes_the_scan_or_one_before() -> None:
    assert rx.type_time(1000, [400, 640, 1000]) == 1000
    assert rx.type_time(1000, [400, 640]) == 640
    assert rx.type_time(1000, [100]) is None


# ---- A radar render with a fake GeoMet -------------------------------------------------


class GeoMet(Net):
    """Answers the radar layers' capabilities and draws flat pictures for each layer."""

    def __init__(self, latest: int, *, up: bool = True) -> None:
        self.latest = latest
        self.up = up
        self.maps: list[str] = []

    def get(self, url: str, params: dict[str, str] | None = None, tries: int = 3) -> Any:
        if not self.up or not params or params.get("request") != "GetCapabilities":
            return None
        layer = params["layer"]
        t = self.latest
        if layer == rx.RRAI:
            text = f'<Dimension name="time" default="x">{ts_iso(t - 3 * 3600)}/{ts_iso(t)}/PT6M<'
        elif layer == rx.TYPE:
            start, end = ts_iso(t - 3 * 3600), ts_iso(t - 360)
            text = f'<Dimension name="time" default="x">{start}/{end}/PT6M<'
        elif layer == rx.NOW_RAIN:
            ref = t - 360
            text = (
                f'<Dimension name="time" default="x">{ts_iso(ref)}/{ts_iso(ref + 72 * 60)}/PT6M<'
                f'<Dimension name="reference_time" default="{ts_iso(ref)}">x<'
            )
        else:
            return None
        return type("R", (), {"text": text})()

    def json(self, url: str, params: dict[str, str] | None = None) -> Any:
        return None

    def image(
        self, url: str, params: dict[str, str] | None = None, tries: int = 3
    ) -> np.ndarray | None:
        assert params is not None
        self.maps.append(params["layers"])
        h, w = int(params["height"]), int(params["width"])
        layer = params["layers"]
        if layer in (rx.RRAI, rx.NOW_RAIN):
            return coded(h, w, 1.5)
        if layer in (rx.RSNO, rx.NOW_SNOW):
            return coded(h, w, 0.7)
        if layer == rx.TYPE:  # snow in the top half, rain below
            out = rgba(h, w, hex_rgb("#9bfe9b"))
            out[: h // 2] = (*hex_rgb("#7fe0ec"), 255)
            return out
        return None


def small_region() -> Any:
    return box_region(45, -125, 50, -115, 40)


def test_radar_render_types_frames_and_adds_a_nowcast(tmp_path: Path) -> None:
    latest = 1_800_000_000 - 1_800_000_000 % 360
    net = GeoMet(latest)
    region = small_region()
    ix = Renderer(tmp_path, net, now=lambda: latest + 60).radar(region)
    radar = [f for f in ix["frames"] if f["kind"] == "radar"]
    nowcast = [f for f in ix["frames"] if f["kind"] == "nowcast"]
    assert ix["now"] == latest == radar[-1]["t"]
    assert all(f["past"] and f["span_h"] == 0 for f in radar)
    assert radar[0]["src"] == {"north": "radar-eccc", "south": "radar-eccc"}
    # Every 12 minutes from the nowcast's start, after the latest scan, to 72 minutes.
    assert [f["t"] - (latest - 360) for f in nowcast] == [720, 1440, 2160, 2880, 3600, 4320]
    assert all(not f["past"] for f in nowcast) and nowcast[0]["file"].startswith("n")

    assert {f["palette"] for f in ix["frames"]} == {"fine"}
    # Coloured pictures (a palette PNG), as the map shows them flat and in 3D.
    assert (tmp_path / radar[-1]["file"]).read_bytes()[:4] == b"\x89PNG"
    idx = decode_indices((tmp_path / radar[-1]["file"]).read_bytes())
    assert idx is not None
    value, kind = fine_values(idx)
    # Typed snow takes the snow rate, typed rain the rain rate (each within the code's and
    # the palette's steps).
    assert kind[2, 20] == SNOW_T and abs(float(value[2, 20]) - 0.7) < 0.1
    assert kind[-2, 20] == RAIN_T and abs(float(value[-2, 20]) - 1.5) < 0.2

    # Nothing new: nothing redrawn.
    before = len(net.maps)
    again = Renderer(tmp_path, net, now=lambda: latest + 60).radar(region)
    assert len(net.maps) == before
    assert [f["file"] for f in again["frames"]] == [f["file"] for f in ix["frames"]]


def test_rainviewer_stands_in_when_geomet_radar_is_down(tmp_path: Path) -> None:
    class Down(GeoMet):
        def json(self, url: str, params: dict[str, str] | None = None) -> Any:
            return {"host": "https://rv.example", "radar": {"past": [{"time": 5, "path": "/p"}]}}

        def image(
            self, url: str, params: dict[str, str] | None = None, tries: int = 3
        ) -> np.ndarray | None:
            return rgba(256, 256, (0x00, 0x77, 0xAA))  # RainViewer's 25 dBZ rain

    ix = Renderer(tmp_path, Down(0, up=False)).radar(small_region())
    assert [f["src"]["north"] for f in ix["frames"]] == ["rainviewer"]


# ---- The index: each job replaces only its own part -----------------------------------


def frame(t: int, kind: str, file: str, region_key: str) -> FrameOut:
    return FrameOut(t, kind == "radar", file, f"{kind}|{t}|{region_key}", "", kind, 1, {})


def test_parts_merge_and_old_files_linger(tmp_path: Path) -> None:
    region = small_region()
    r = Renderer(tmp_path, Net(httpx.Client()), now=lambda: 2000)
    for name in ("r1-aaaaaaaaaaaa.png", "f2-bbbbbbbbbbbb.png", "f3-cccccccccccc.png"):
        (tmp_path / name).write_bytes(b"x")
    r._commit(region, {"radar"}, [frame(1000, "radar", "r1-aaaaaaaaaaaa.png", region.key)])
    ix = r._commit(
        region,
        {"forecast"},
        [
            # Over: it ended more than an hour before "now".
            frame(-2700, "forecast", "f2-bbbbbbbbbbbb.png", region.key),
            frame(4600, "forecast", "f3-cccccccccccc.png", region.key),
        ],
    )
    assert [(f["kind"], f["t"]) for f in ix["frames"]] == [("radar", 1000), ("forecast", 4600)]
    ix = r._commit(region, set(), None, [TotalOut(24, 0, 1, "t24-dddddddddddd.png", "k")])
    assert len(ix["frames"]) == 2 and ix["totals"][0]["source"] == "hrdps"

    # A file that left the index stays a while, then goes.
    old = time.time() - RETIRE_S - 60
    os.utime(tmp_path / "f2-bbbbbbbbbbbb.png", (old, old))
    r._commit(region, {"forecast"}, [])
    assert (tmp_path / "f2-bbbbbbbbbbbb.png").exists() is False
    assert (tmp_path / "f3-cccccccccccc.png").exists()  # just left: kept for now
    os.utime(tmp_path / "f3-cccccccccccc.png", (old, old))
    r._commit(region, {"forecast"}, [])
    assert not (tmp_path / "f3-cccccccccccc.png").exists()
    assert (tmp_path / "r1-aaaaaaaaaaaa.png").exists()


def test_a_new_region_drops_the_other_parts(tmp_path: Path) -> None:
    a, b = small_region(), box_region(40, -120, 45, -110, 40)
    r = Renderer(tmp_path, Net(httpx.Client()), now=lambda: 0)
    r._commit(a, {"forecast"}, [frame(4600, "forecast", "f1-aaaaaaaaaaaa.png", a.key)])
    ix = r._commit(b, {"radar"}, [frame(1000, "radar", "r1-aaaaaaaaaaaa.png", b.key)])
    assert [f["kind"] for f in ix["frames"]] == ["radar"] and ix["region"] == b.key


def test_reads_an_index_written_before_v2(tmp_path: Path) -> None:
    region = small_region()
    v1 = {
        "region": region.key,  # not in v1, but lets the frames count as this region's
        "frames": [
            {"t": 1, "past": True, "file": "r1.png", "key": "k1", "south": ""},
            {"t": 9, "past": False, "file": "f9.png", "key": "k9", "south": "hrrr"},
        ],
    }
    (tmp_path / "index.json").write_text(json.dumps(v1))
    r = Renderer(tmp_path, Net(httpx.Client()))
    frames = r._frames_of(r._read(), region)
    assert [f.kind for f in frames] == ["radar", "forecast"]
    (tmp_path / "index.json").write_text("not json")
    assert r._read() == {}


def test_forecast_keeps_its_frames_when_geomet_is_silent(tmp_path: Path) -> None:
    region = small_region()
    r = Renderer(tmp_path, GeoMet(0, up=False), now=lambda: 0)
    (tmp_path / "f9-aaaaaaaaaaaa.png").write_bytes(b"x")
    r._commit(region, {"forecast"}, [frame(9000, "forecast", "f9-aaaaaaaaaaaa.png", region.key)])
    assert len(r.forecast(region)["frames"]) == 1
    assert r.snow_totals(region)["frames"]  # no totals either: index untouched


# ---- GRIB ---------------------------------------------------------------------------


def test_parse_idx_and_find() -> None:
    entries = grib.parse_idx(IDX.read_text() + "junk line\n")
    csnow = grib.find(entries, r":CSNOW:surface:")
    assert csnow is not None and csnow.start == 57974213 and csnow.end == 57979935
    assert csnow.line == ":CSNOW:surface:1 hour fcst:"
    assert entries[-1].end is None
    assert grib.find(entries, r":ASNOW:") is None


class Files(Net):
    """A web server with one GRIB file and its index, answering range requests."""

    def __init__(self, body: bytes, idx: str) -> None:
        self.body, self.idx = body, idx

    def get(self, url: str, params: dict[str, str] | None = None, tries: int = 3) -> Any:
        return type("R", (), {"text": self.idx})() if url.endswith(".idx") else None

    def range(self, url: str, start: int, end: int | None, tries: int = 3) -> bytes | None:
        return self.body[start : None if end is None else end + 1]


def test_fetch_message_by_byte_range() -> None:
    msg = CSNOW.read_bytes()
    body = b"\0" * 100 + msg + b"\0" * 50
    idx = "1:0:d=2026111014:XX:surface:anl:\n2:100:d=2026111014:CSNOW:surface:1 hour fcst:\n"
    idx += f"3:{100 + len(msg)}:d=2026111014:CRAIN:surface:1 hour fcst:\n"
    net = Files(body, idx)
    assert grib.fetch_message(net, "https://x/f.grib2", r":CSNOW:") == msg
    assert grib.fetch_message(net, "https://x/f.grib2", r":ASNOW:") is None
    assert grib.fetch_message(net, "https://x/f.grib2", r":XX:") is None  # not GRIB bytes


def test_net_range_accepts_only_partial_content() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path == "/ok":
            assert req.headers["Range"] == "bytes=10-19"
            return httpx.Response(206, content=b"0123456789")
        if req.url.path == "/whole":
            return httpx.Response(200, content=b"x" * 1000)
        return httpx.Response(404)

    net = Net(httpx.Client(transport=httpx.MockTransport(handler)), sleep=lambda s: None)
    assert net.range("https://h/ok", 10, 19) == b"0123456789"
    assert net.range("https://h/whole", 10, 19) is None
    assert net.range("https://h/missing", 0, None) is None


def test_decode_and_resample_real_hrrr(tmp_path: Path) -> None:
    values, md = grib.decode(CSNOW.read_bytes())
    assert values.shape == (1059, 1799) and values.dtype == np.float32
    assert md.var_abbrev == "CSNOW" and set(np.unique(values)) <= {0.0, 1.0}
    region = box_region(44, -124, 50, -114, 300)
    imap = grib.index_map(md, region, tmp_path)
    assert imap.shape == (region.height, region.width) and (imap >= 0).all()
    # Each pixel's source cell is the grid point under it (HRRR is 3 km; a pixel ~2.6 km).
    lat, lon = md.latlng()
    lons, lats = region.lonlats()
    for i, j in [(5, 5), (region.height // 2, 150), (region.height - 3, 290)]:
        k = imap[i, j]
        assert abs(lat[k] - lats[i]) < 0.04 and abs(lon[k] - lons[j]) < 0.05
    assert list(tmp_path.glob("*.npy"))  # cached…
    assert (grib.index_map(md, region, tmp_path) == imap).all()  # …and read back
    out = grib.resample(values, imap)
    assert out.shape == imap.shape and np.isfinite(out).all()
    # Off the HRRR grid (mid-Pacific): no source cells.
    far = grib.index_map(md, box_region(10, -170, 15, -160, 20))
    assert (far == -1).all() and np.isnan(grib.resample(values, far)).all()


def test_config_has_the_map_box() -> None:
    from snowwatch.config import MapConfig
    from tests.helpers import config

    assert config().map.region == WEST and config().map.width == 1700
    with pytest.raises(ValueError):
        MapConfig(region=(50, -100, 40, -120))


# ---- The worker's three map jobs ----------------------------------------------------


def test_worker_runs_map_parts_and_survives_failures(
    settings: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    from snowwatch import cli
    from snowwatch.scheduler import Worker, build_scheduler
    from tests.helpers import config

    calls: list[tuple[str, int]] = []

    def radar(self: Renderer, region: Any) -> dict[str, Any]:
        calls.append(("radar", region.width))
        return {"frames": [{"kind": "radar"}], "totals": []}

    def broken(self: Renderer, region: Any) -> dict[str, Any]:
        raise RuntimeError("GeoMet fell over")

    def layers(self: Renderer, region: Any) -> dict[str, Any]:
        # The real job draws every weather layer from the network (minutes): only that
        # the worker runs it is tested here (test_layers.py tests the drawing).
        calls.append(("layers", region.width))
        return {"frames": [], "totals": [], "layers": {"snowlevel": {"frames": []}}}

    monkeypatch.setattr(Renderer, "radar", radar)
    monkeypatch.setattr(Renderer, "forecast", broken)
    monkeypatch.setattr(Renderer, "snow_totals", lambda self, region: {})
    monkeypatch.setattr(Renderer, "layers", layers)
    # Its own job, which would download NOAA's outlook (test_pressure.py tests it).
    monkeypatch.setattr(Worker, "pressure_outlook", lambda self, redraw=True: None)
    w = Worker(settings, config())
    w.precip()  # the forecast's failure is logged, not raised, and the rest still run
    assert calls == [("radar", 1700), ("layers", 1700)]
    w.map_locks["radar"].acquire()
    w.radar()  # still running from last time: skip
    assert len(calls) == 2
    w.map_locks["radar"].release()

    ids = {j.id for j in build_scheduler(w).get_jobs()}
    assert {"radar", "forecast_frames", "totals_fields"} <= ids and "precip" not in ids

    monkeypatch.setattr(cli, "get_settings", lambda: settings)
    assert cli.main(["map", "radar"]) == 0 and calls[-1] == ("radar", 1700)
    assert cli.main(["precip"]) == 0
    assert calls[-2:] == [("radar", 1700), ("layers", 1700)] and len(calls) == 5


# ---- Frames as numbers (dataframe.py) and the timeline's order ----------------------------


def test_data_frame_round_trip_and_type_fill() -> None:
    from snowwatch.maps import dataframe as df

    h, w = 41, 62  # neither divides by 4
    amount = np.zeros((h, w), np.float32)
    kind = np.zeros((h, w), np.uint8)
    amount[4:12, 6:20], kind[4:12, 6:20] = 2.0, SNOW_T  # snow in the north-west
    amount[28:36, 40:58], kind[28:36, 40:58] = 0.3, RAIN_T  # rain in the south-east
    amount[20, 30] = np.nan
    for ds in (1, 2, 4):
        frame = df.decode(df.encode(amount, kind, ds))
        assert frame is not None and frame.ds == ds
        assert frame.rate.shape == (-(-h // ds), -(-w // ds))
        assert frame.snow.shape == frame.mix.shape == (-(-h // 4), -(-w // 4))
        rate, snow, mix = df.on_grid(frame, h, w)
        # Rates within a code's step (6%), well inside each area.
        assert abs(float(rate[8, 12]) - 2.0) < 0.13 and abs(float(rate[32, 50]) - 0.3) < 0.02
        assert float(rate[20, 5]) == 0.0
        # Types are carried across the dry ground between: snow round the snow, rain round
        # the rain, never "no type".
        assert float(snow[8, 12]) > 0.95 and float(snow[2, 2]) > 0.9
        assert float(snow[32, 50]) < 0.05 and float(snow[39, 60]) < 0.1
        assert float(mix.max()) == 0.0
    # Codes: dry is 0, the lightest rate kept is code 1, the top of the scale 127.
    codes = df.rate_codes(np.array([0.0, 0.049, 0.05, 0.1, 100.0, 500.0, np.nan], np.float32))
    assert codes.tolist() == [0, 0, 1, 12, 127, 127, 0]
    assert df.code_rates(np.array([0, 1, 127])).tolist() == pytest.approx([0, 0.05, 100], rel=1e-4)
    # A dry, untyped frame is all rain-coloured nothing; rubbish isn't a frame.
    empty = df.decode(df.encode(np.zeros((8, 8), np.float32), np.zeros((8, 8), np.uint8)))
    assert empty is not None and not empty.rate.any() and not empty.snow.any()
    assert df.decode(b"nonsense") is None
    assert df.kinds_from_shares(np.array([200, 10, 90]), np.array([20, 20, 120])).tolist() == [
        SNOW_T,
        RAIN_T,
        MIX_T,
    ]


def test_timeline_keeps_the_model_out_of_the_nowcast(tmp_path: Path) -> None:
    region = small_region()
    r = Renderer(tmp_path, Net(httpx.Client()), now=lambda: 0)
    hour = 3600
    names = ["r1", "n2", "n3", "f4", "f5", "f6"]
    for n in names:
        (tmp_path / f"{n}-aaaaaaaaaaaa.png").write_bytes(b"x")
    radar = [
        frame(10 * hour, "radar", "r1-aaaaaaaaaaaa.png", region.key),
        FrameOut(10 * hour + 720, False, "n2-aaaaaaaaaaaa.png", "n2", "", "nowcast", 0),
        FrameOut(10 * hour + 4320, False, "n3-aaaaaaaaaaaa.png", "n3", "", "nowcast", 0),
    ]
    r._commit(region, {"radar", "nowcast"}, radar)
    ix = r._commit(
        region,
        {"forecast"},
        [
            # The hour ending 11:00 stands for 10:30, the one ending 12:00 for 11:30: the
            # nowcast (to 11:12) has reached the first, not the second.
            frame(11 * hour, "forecast", "f4-aaaaaaaaaaaa.png", region.key),
            frame(12 * hour, "forecast", "f5-aaaaaaaaaaaa.png", region.key),
            frame(13 * hour, "forecast", "f6-aaaaaaaaaaaa.png", region.key),
        ],
    )
    assert [f["kind"] for f in ix["frames"]] == [
        "radar",
        "nowcast",
        "nowcast",
        "forecast",
        "forecast",
    ]
    assert [f["valid"] for f in ix["frames"]][-2:] == [11 * hour + 1800, 12 * hour + 1800]
    # Held back for the hand-over, and its file kept.
    assert [f["file"] for f in ix["under"]] == ["f4-aaaaaaaaaaaa.png"]
    assert {f.file for f in r._frames_of(r._read(), region)} >= {"f4-aaaaaaaaaaaa.png"}
    assert ix["version"] == 3


def test_nowcast_hands_over_to_the_forecast(tmp_path: Path) -> None:
    """The nowcast's frames mix in the forecast for the same moment, a little at first and
    all of it by the last, so the timeline has no jump where the two meet."""
    from snowwatch.maps import dataframe as df
    from snowwatch.maps.render import hand_over

    latest = 1_800_000_000 - 1_800_000_000 % 360
    net = GeoMet(latest)  # nowcast: rain at 1.5 mm/h in the south, snow at 0.7 in the north
    region = small_region()
    r = Renderer(tmp_path, net, now=lambda: latest + 60)
    shape = (region.height, region.width)
    # The forecast: 6 mm/h of rain everywhere, for the hours either side of the nowcast.
    forecast = []
    for i in range(3):
        t = latest - latest % 3600 + i * 3600
        name, data = r._save_precip(
            np.full(shape, 6.0, np.float32), np.full(shape, RAIN_T, np.uint8), f"f{t}", ds=2
        )
        forecast.append(
            FrameOut(t, False, name, f"f{t}", "", "forecast", 1, {}, "fine", data, 2, t - 1800)
        )
    r._commit(region, {"forecast"}, forecast)
    ix = r.radar(region)
    nowcast = [f for f in ix["frames"] if f["kind"] == "nowcast"]
    south = []
    for f in nowcast:
        got = df.decode((tmp_path / f["data"]).read_bytes())
        assert got is not None and got.ds == 1
        south.append(float(got.rates()[-3, 20]))
    # From near the nowcast's 1.5 mm/h to the forecast's 6, rising all the way.
    assert south == sorted(south) and south[0] < 2.2 and south[-1] == pytest.approx(6.0, rel=0.07)
    # No model frame is shown before the nowcast ends.
    shown = [f for f in ix["frames"] if f["kind"] == "forecast"]
    assert all(f["valid"] > nowcast[-1]["t"] for f in shown)
    # Whichever has more of the water behind it gives the type.
    amount = np.array([[1.0, 1.0]], np.float32)
    kind = np.array([[SNOW_T, SNOW_T]], np.uint8)
    ahead = (np.array([[4.0, 0.2]], np.float32), np.zeros((1, 2)), np.zeros((1, 2)))
    mixed, kinds = hand_over(amount, kind, ahead, 0.5)
    assert mixed[0].tolist() == pytest.approx([2.5, 0.6]) and kinds.tolist() == [[RAIN_T, SNOW_T]]

    # Nothing new: nothing redrawn.
    before = len(net.maps)
    again = r.radar(region)
    assert len(net.maps) == before and len(again["frames"]) == len(ix["frames"])


def test_radar_is_kept_when_no_source_answers(tmp_path: Path) -> None:
    class Dead(GeoMet):
        def json(self, url: str, params: dict[str, str] | None = None) -> Any:
            return None

    region = small_region()
    r = Renderer(tmp_path, Dead(0, up=False), now=lambda: 0)
    (tmp_path / "r1-aaaaaaaaaaaa.png").write_bytes(b"x")
    r._commit(region, {"radar"}, [frame(1000, "radar", "r1-aaaaaaaaaaaa.png", region.key)])
    assert [f["t"] for f in r.radar(region)["frames"]] == [1000]


# ---- MRMS's check over the US (sources/mrms.py) --------------------------------------------


def test_mrms_check_drops_clutter_adds_missed_echoes_and_types() -> None:
    from snowwatch.maps.sources.mrms import Scan

    h, w = 40, 80
    nan = np.float32(np.nan)
    # MRMS covers the left half; the right half is beyond it (Canada, say).
    m_rate = np.full((h, w), nan, np.float32)
    m_rate[:, :40] = 0.0
    m_kind = np.zeros((h, w), np.uint8)
    m_rate[5:15, 5:15], m_kind[5:15, 5:15] = 2.0, SNOW_T  # snow both see
    m_rate[25:35, 5:15], m_kind[25:35, 5:15] = 1.5, RAIN_T  # rain only MRMS sees
    check = rx.Check.of(Scan(0, m_rate, m_kind))
    rain = np.zeros((h, w), np.float32)
    snow = np.zeros((h, w), np.float32)
    snow[5:15, 5:15] = 1.8
    rain[18:22, 20:24] = 9.0  # a summit's clutter: MRMS dry there
    rain[18:22, 70:74] = 3.0  # beyond MRMS: left as it is
    types = np.zeros((h, w), np.uint8)
    types[5:15, 5:15] = RAIN_T  # ECCC thought rain; MRMS says snow
    types[18:22, 70:74] = RAIN_T
    out = rx.compose(rain, snow, types, None, check)
    assert out is not None
    amount, kind = out
    assert amount[10, 10] == pytest.approx(1.8) and kind[10, 10] == SNOW_T
    assert amount[20, 22] == 0 and kind[20, 22] == NONE  # clutter gone
    assert amount[30, 10] == pytest.approx(1.5) and kind[30, 10] == RAIN_T  # added
    assert amount[20, 72] == 3.0 and kind[20, 72] == RAIN_T  # outside: untouched
    # ECCC's "mixed" stands: MRMS has no such class.
    types[5:15, 5:15] = MIX_T
    _, kind = rx.compose(rain, snow, types, None, check)  # type: ignore[misc]
    assert kind[10, 10] == MIX_T
    # Its false echoes, for the clutter memory.
    false = check.false_echo((rain > 0) | (snow > 0))
    assert false[20, 22] and not false[10, 10] and not false[20, 72]
    # With the region: south of the border only (Canada's radar decides in Canada).
    region = box_region(44, -125, 54, -115, w)
    dry = np.zeros((region.height, region.width), np.float32)
    north = rx.Check.of(Scan(0, dry, dry.astype(np.uint8)), region)
    assert north.weight[0].max() == 0 and north.weight[-1].min() > 0.9
    # A lone speck only MRMS has isn't added.
    speck = np.full((h, w), 0.0, np.float32)
    speck[20, 30] = 3.0
    lone = rx.Check.of(Scan(0, speck, np.zeros((h, w), np.uint8)))
    assert not lone.wet.any()


def test_clutter_seen_scan_after_scan_is_left_out_of_the_nowcast(tmp_path: Path) -> None:
    path = tmp_path / "clutter.npy"
    echo = np.zeros((20, 20), bool)
    echo[8:10, 8:10] = True
    c = rx.Clutter(path, (20, 20))
    c.add(echo)
    assert not c.mask.any()  # once might be weather
    for _ in range(3):
        rx.Clutter(path, (20, 20)).add(echo)  # each run reads it back from disk
    mask = rx.Clutter(path, (20, 20)).mask
    assert mask[8, 8] and mask[7, 8] and not mask[0, 0]  # a pixel round it too
    # Gone quiet: it fades.
    for _ in range(8):
        rx.Clutter(path, (20, 20)).add(np.zeros((20, 20), bool))
    assert not rx.Clutter(path, (20, 20)).mask.any()


def test_mrms_scan_on_the_region(monkeypatch: pytest.MonkeyPatch) -> None:
    from snowwatch.maps.sources import mrms

    region = box_region(45, -125, 50, -115, 40)
    asked: list[str] = []

    def get(net: Any, product: str, t: int) -> bytes | None:
        asked.append(f"{product}@{t}")
        return None if t == 1000 else product.encode()  # the newest not out yet

    def sample(raw: bytes, region: Any) -> np.ndarray:
        shape = (region.height, region.width)
        if raw.startswith(b"PrecipRate"):
            out = np.full(shape, 0.0, np.float32)
            out[:, :5] = -3.0  # no coverage offshore
            out[10:20, 10:20] = 2.5
            return out
        out = np.zeros(shape, np.float32)
        out[10:20, 10:20] = 3  # snow
        return out

    monkeypatch.setattr(mrms, "_get", get)
    monkeypatch.setattr(mrms, "_sample", sample)
    scan = mrms.scan(Net(httpx.Client()), 1000, region)
    assert scan is not None and scan.t == 1000 - mrms.EVERY_S
    assert np.isnan(scan.rate[:, :5]).all() and scan.rate[15, 15] == 2.5
    assert scan.kind[15, 15] == SNOW_T and scan.kind[0, 30] == NONE
    assert not scan.covered[0, 0] and scan.covered[0, 30]
    assert "/CONUS/PrecipRate_00.00/" in mrms.url(mrms.RATE, 1_800_000_000)
    assert mrms.url(mrms.RATE, 1_800_000_000).endswith("_20270115-080000.grib2.gz")


def test_a_host_that_stops_answering_is_skipped_for_the_rest_of_the_job() -> None:
    from snowwatch.maps import geomet

    asked: list[str] = []

    def answer(req: httpx.Request) -> httpx.Response:
        asked.append(req.url.host)
        if req.url.host == "down.example":
            raise httpx.ConnectError("no route")
        if req.url.host == "busy.example":
            return httpx.Response(503)
        return httpx.Response(200, content=b"ok")

    net = geomet.Net(httpx.Client(transport=httpx.MockTransport(answer)), sleep=lambda s: None)
    for i in range(geomet.BREAK_AFTER):
        assert net.get(f"https://down.example/{i}") is None
    assert asked.count("down.example") == 3 * geomet.BREAK_AFTER  # 3 tries each
    assert net.get("https://down.example/more") is None
    assert net.found("https://down.example/tile") == (None, False)
    assert net.range("https://down.example/grib", 0, 9) is None
    assert asked.count("down.example") == 3 * geomet.BREAK_AFTER  # not asked again
    # Other hosts carry on, and an answer in between starts the count again.
    assert net.found("https://up.example/a") == (b"ok", False)
    for i in range(geomet.BREAK_AFTER - 1):
        net.get(f"https://busy.example/{i}")
    net._answered("https://busy.example/x", True)
    net.get("https://busy.example/again")
    assert net.get("https://busy.example/still") is None
    assert asked.count("busy.example") == 3 * (geomet.BREAK_AFTER + 1)
