"""ECMWF's long range on the map (longrange.py, docs/LONG-RANGE-PLAN.md milestone 1): the
grid request to the seasonal API (a real answer for four points, 5 Dec 2026), when a run
is asked for (self-hosted: each run; public: every other one), the failure paths, the
budget it keeps aside, the Snow and Pattern pictures, and a tap's weeks."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from snowwatch import budget, longrange
from snowwatch.api.app import create_app
from snowwatch.config import ForecastConfig
from snowwatch.http import Fetcher
from snowwatch.maps import layers
from snowwatch.maps.geomet import Net
from snowwatch.maps.palette import (
    PATTERN,
    hex_rgb,
    paint_long_snow,
    paint_pattern,
    pattern_classes,
    sureness,
)
from snowwatch.maps.region import WEST, box_region
from snowwatch.maps.render import Renderer
from snowwatch.settings import Settings
from tests.conftest import make_location

FIXTURES = Path(__file__).parent / "fixtures" / "longrange"
ANSWER = json.loads((FIXTURES / "ec46_20261205_4points.json").read_text())
META = json.loads((FIXTURES / "meta_20261205.json").read_text())
RUN = 1_796_428_800  # 2026-12-05 00 UTC, a Saturday
END = 1_800_230_400  # 2027-01-18 00 UTC: the end of its last whole week
DAY = 86400
WEEK = 7 * DAY
WEEKS = [RUN + 2 * DAY + k * WEEK for k in range(6)]  # Mondays from 7 Dec
NOW = RUN + 21 * 3600  # the evening of the run's day, after it's out
BOX = (48.0, -124.0, 50.0, -122.0)  # the fixture's four points at 2°
LOCAL = "http://om.test:8080"


def synthetic(params: dict[str, str]) -> list[dict[str, Any]]:
    """An answer for any points: the fixture's first point's weeks, the temperature
    anomaly shifted by each point's latitude so they differ."""
    lats = [float(x) for x in params["latitude"].split(",")]
    base = ANSWER[0]["weekly"]
    out = []
    for la in lats:
        weekly = dict(base)
        weekly["temperature_2m_anomaly"] = [
            v + (la - 40) / 10 for v in base["temperature_2m_anomaly"]
        ]
        out.append({"latitude": la, "weekly": weekly})
    return out


def asked_weeks(answers: list[dict[str, Any]], params: dict[str, str]) -> list[dict[str, Any]]:
    """The answers with the weeks a request asks for (the fixture's values, in order)."""
    from datetime import UTC, datetime

    start = int(datetime.strptime(params["start_date"], "%Y-%m-%d").replace(tzinfo=UTC).timestamp())
    end = int(datetime.strptime(params["end_date"], "%Y-%m-%d").replace(tzinfo=UTC).timestamp())
    times = list(range(start, end, WEEK))
    out = json.loads(json.dumps(answers))
    for a in out:
        a["weekly"] = {
            k: (times if k == "time" else (v * 2)[: len(times)]) for k, v in a["weekly"].items()
        }
    return out


class Server:
    """Canned answers: the meta.json, and the seasonal API (the real four-point answer,
    else a synthetic one), on the public hosts or the self-hosted server."""

    def __init__(self, *, meta: dict[str, Any] | None = None, local_down: bool = False) -> None:
        self.meta = META if meta is None else meta
        self.local_down = local_down
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.answer: Any = None  # replaces the seasonal API's answer when set

    def handler(self, req: httpx.Request) -> httpx.Response:
        params = {k: v[0] for k, v in parse_qs(urlsplit(str(req.url)).query).items()}
        self.asked.append((req.url.host, params))
        if req.url.host == "openmeteo.s3.amazonaws.com":
            return httpx.Response(200, json=self.meta)
        if req.url.host == "om.test" and self.local_down:
            raise httpx.ConnectError("connection refused")
        if req.url.path.endswith("/v1/seasonal"):
            if self.answer is not None:
                return httpx.Response(200, json=self.answer)
            if params["latitude"] == "50,50,48,48" and params["longitude"] == "-124,-122,-124,-122":
                return httpx.Response(200, json=asked_weeks(ANSWER, params))
            return httpx.Response(200, json=asked_weeks(synthetic(params), params))
        return httpx.Response(404)

    def fetcher(self, *, local: bool = False) -> Fetcher:
        return Fetcher(
            user_agent="t",
            transport=httpx.MockTransport(self.handler),
            sleep=lambda s: None,
            tries=1,
            local_url=LOCAL if local else "",
        )

    def seasonal(self) -> list[tuple[str, dict[str, str]]]:
        return [(h, p) for h, p in self.asked if "models" in p]


# ---- The grid and its cost ------------------------------------------------------------------


def test_the_maps_box_at_two_degrees_costs_about_380_calls_a_day() -> None:
    lats, lons = longrange.grid_points(WEST, longrange.PUBLIC_STEP)
    assert (lats[0], lats[-1], lons[0], lons[-1]) == (58, 30, -134, -102)
    assert lats.size * lons.size == 255
    # Six weeks weigh three calls a point; every other day.
    assert longrange.public_daily_weight(WEST) == pytest.approx(255 * 3 / 2)
    lats, lons = longrange.grid_points(WEST, longrange.LOCAL_STEP)
    assert lats.size * lons.size == 53 * 65


def test_a_runs_weeks_start_on_the_first_monday_after_it() -> None:
    assert longrange.run_weeks(RUN, END) == WEEKS
    # A Monday run's first week is its own; a Tuesday run waits for the next Monday.
    monday = WEEKS[0]
    assert longrange.run_weeks(monday, monday + 46 * DAY)[0] == monday
    tuesday = monday + DAY
    assert longrange.run_weeks(tuesday, monday + 7 * WEEK)[0] == monday + WEEK


# ---- Fetching -------------------------------------------------------------------------------


def test_the_public_grid_is_one_request_with_the_runs_whole_weeks(tmp_path: Path) -> None:
    server = Server()
    fetcher = server.fetcher()
    assert longrange.refresh(tmp_path, BOX, fetcher, NOW) == RUN
    ((host, params),) = server.seasonal()
    assert host == "seasonal-api.open-meteo.com"
    assert params["models"] == "ecmwf_ec46" and params["timeformat"] == "unixtime"
    assert (params["start_date"], params["end_date"]) == ("2026-12-07", "2027-01-17")
    assert params["weekly"].split(",") == list(longrange.FIELDS.values())
    assert fetcher.total_weight == 4 * 3  # four points, six weeks
    w = longrange.load(tmp_path)
    assert w is not None and w.run == RUN and not w.local
    assert w.weeks.tolist() == WEEKS
    assert w.lats.tolist() == [50, 48] and w.lons.tolist() == [-124, -122]
    # The point at 50° N, 122° W is the fixture's second: its weekly anomalies to a tenth.
    t = ANSWER[1]["weekly"]["temperature_2m_anomaly"]
    assert w.get("t_anom")[:, 0, 1].tolist() == pytest.approx(t, abs=0.051)
    assert (tmp_path / "ec46-20261205.npz").exists()


def test_a_run_is_asked_for_once(tmp_path: Path) -> None:
    server = Server()
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW) == RUN
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW + 3600) is None
    assert len(server.seasonal()) == 1
    # A new box (a location added outside it) asks again.
    assert longrange.refresh(tmp_path, (46.0, -124.0, 50.0, -122.0), server.fetcher(), NOW) == RUN
    assert len(server.seasonal()) == 2


def test_the_public_api_is_asked_every_other_run(tmp_path: Path) -> None:
    server = Server()
    longrange.refresh(tmp_path, BOX, server.fetcher(), NOW)
    next_day = {**META, "last_run_initialisation_time": RUN + DAY, "data_end_time": END}
    server.meta = next_day
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW + DAY) is None
    server.meta = {
        **META,
        "last_run_initialisation_time": RUN + 2 * DAY,
        "data_end_time": END + WEEK,
    }
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW + 2 * DAY) == RUN + 2 * DAY
    assert len(server.seasonal()) == 2
    # Only the newest runs are kept.
    server.meta = {
        **META,
        "last_run_initialisation_time": RUN + 4 * DAY,
        "data_end_time": END + WEEK,
    }
    longrange.refresh(tmp_path, BOX, server.fetcher(), NOW + 4 * DAY)
    assert sorted(p.name for p in tmp_path.glob("ec46-*.npz")) == [
        "ec46-20261207.npz",
        "ec46-20261209.npz",
    ]


def test_a_self_hosted_server_answers_each_run_at_half_a_degree(tmp_path: Path) -> None:
    server = Server()
    fetcher = server.fetcher(local=True)
    assert longrange.refresh(tmp_path, BOX, fetcher, NOW) == RUN
    hosts = {h for h, _ in server.seasonal()}
    assert hosts == {"om.test"} and fetcher.total_weight == 0
    w = longrange.load(tmp_path)
    assert w is not None and w.local and w.step == 0.5 and w.lats.size * w.lons.size == 25
    # The next day's run is asked for at once: it's free.
    server.meta = {**META, "last_run_initialisation_time": RUN + DAY}
    assert longrange.refresh(tmp_path, BOX, server.fetcher(local=True), NOW + DAY) == RUN + DAY


def test_many_points_go_in_batches(tmp_path: Path) -> None:
    server = Server()
    fetcher = server.fetcher(local=True)
    box = (40.0, -130.0, 52.0, -116.0)  # 25 x 29 points at 0.5°
    assert longrange.refresh(tmp_path, box, fetcher, NOW) == RUN
    sizes = [len(p["latitude"].split(",")) for _, p in server.seasonal()]
    assert sizes == [200, 200, 200, 125]
    w = longrange.load(tmp_path)
    assert w is not None
    # Each point kept its own answer: the anomaly follows the latitude, north to south.
    assert w.get("t_anom")[0, 0, 0] == pytest.approx(w.get("t_anom")[0, -1, 0] + 1.2, abs=0.11)


def test_a_server_that_is_down_never_falls_back_to_the_public_api(tmp_path: Path) -> None:
    server = Server(local_down=True)
    assert longrange.refresh(tmp_path, BOX, server.fetcher(local=True), NOW) is None
    assert {h for h, _ in server.seasonal()} == {"om.test"}
    assert longrange.load(tmp_path) is None
    # It's tried again after an hour, not sooner.
    assert longrange.refresh(tmp_path, BOX, server.fetcher(local=True), NOW + 600) is None
    assert len(server.seasonal()) == 1
    server.local_down = False
    assert longrange.refresh(tmp_path, BOX, server.fetcher(local=True), NOW + 3700) == RUN
    assert not (tmp_path / "failed.json").exists()


def test_an_answer_for_other_weeks_is_refused(tmp_path: Path) -> None:
    server = Server()
    wrong = json.loads(json.dumps(ANSWER))
    for a in wrong:
        a["weekly"]["time"] = [t - WEEK for t in a["weekly"]["time"]]
    server.answer = wrong
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW) is None
    assert longrange.load(tmp_path) is None
    # On the public API the next try waits six hours (the batches that answered cost).
    server.answer = None
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW + 3 * 3600) is None
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW + 7 * 3600) == RUN


def test_too_few_answers_or_none_with_data_are_refused(tmp_path: Path) -> None:
    server = Server()
    server.answer = ANSWER[:3]
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW) is None
    empty = json.loads(json.dumps(ANSWER))
    for a in empty:
        for k, v in a["weekly"].items():
            if k != "time":
                a["weekly"][k] = [None] * len(v)
    server.answer = empty
    (tmp_path / "failed.json").unlink()
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW) is None


@pytest.mark.parametrize(
    "meta", [{}, {"last_run_initialisation_time": RUN}, {**META, "data_end_time": RUN}]
)
def test_without_a_readable_run_nothing_is_asked(tmp_path: Path, meta: dict[str, Any]) -> None:
    server = Server(meta=meta)
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW) is None
    assert server.seasonal() == []


def test_the_public_budget_keeps_the_layers_calls_aside(cfg: ForecastConfig) -> None:
    locs = [make_location()]
    everything = list(cfg.ensembles)
    on = budget.plan(locs, cfg, budget=10_000, public=everything, local_forecasts=False)
    off_cfg = cfg.model_copy(update={"map": cfg.map.model_copy(update={"long_range": False})})
    off = budget.plan(locs, off_cfg, budget=10_000, public=everything, local_forecasts=False)
    assert off.available - on.available == pytest.approx(longrange.public_daily_weight(WEST))
    # With a server it's free.
    assert longrange.daily_reserve(cfg, locs, local=True) == 0


# ---- The pictures ---------------------------------------------------------------------------


def test_the_pattern_has_nine_classes_and_fades_with_the_chances() -> None:
    t = np.array([-1.0, 0.0, 1.0, -1.0, 1.0])
    ratio = np.array([1.2, 1.0, 1.2, 0.8, 1.0])
    tc, pc = pattern_classes(t, ratio)
    assert tc.tolist() == [0, 1, 2, 0, 2] and pc.tolist() == [2, 1, 2, 0, 1]
    assert sureness(np.array([50.0, 70.0, 90.0, 5.0, np.nan])).tolist() == [0, 0.5, 1, 1, 0]
    rgba = paint_pattern(t, np.full(5, 90.0), ratio, np.full(5, 50.0))
    assert tuple(rgba[0, :3]) == hex_rgb(PATTERN[(0, 2)])  # cold and wet: snowy
    assert rgba[1, 3] == 0  # near usual both ways: clear
    # Milder (a temperature class only) is as sure as the temperature's chance: full; cold
    # and wet averages a sure temperature with an even precipitation chance.
    assert rgba[4, 3] == round(0.92 * 255) and rgba[0, 3] == round((0.3 + 0.31) * 255)


def test_snow_is_blank_where_little_usually_falls_and_off_the_land() -> None:
    pct = longrange.percent_of_usual(
        np.array([10.0, 2.0, 30.0]), np.array([0.0, 0.5, 15.0]), longrange.MIN_USUAL_SNOW_MM
    )
    assert pct[0] == 100 and np.isnan(pct[1]) and pct[2] == 200
    rgba = paint_long_snow(pct, np.isfinite(pct).astype(float), np.array([1.0, 1.0, 0.0]))
    assert rgba[0, 3] > 200 and rgba[1, 3] == 0 and rgba[2, 3] == 0


def weeks_file(folder: Path, *, local: bool = False) -> longrange.Weeks:
    """A run over the West box at 2°: snowier than usual in the north, milder in the east."""
    lats, lons = longrange.grid_points(WEST, longrange.PUBLIC_STEP)
    shape = (6, lats.size, lons.size)
    north = np.linspace(1, 0, lats.size)[None, :, None] * np.ones(shape)
    east = np.linspace(-2, 2, lons.size)[None, None, :] * np.ones(shape)
    fields = {
        "snow": 20 + 20 * north,
        "snow_anom": 10 * north,
        "t_anom": east,
        "t_gt0": 50 + 20 * east,
        "precip": 30 + 10 * north,
        "precip_anom": 10 * north,
        "precip_gt0": 50 + 40 * north,
        "msl_anom": -3 * north,
    }
    w = longrange.Weeks(
        RUN,
        np.asarray(WEEKS),
        lats,
        lons,
        {k: v.astype(np.float32) for k, v in fields.items()},
        local,
        NOW,
    )
    longrange.save(longrange.path_for(folder, RUN), w)
    return w


def renderer(tmp_path: Path, now: int, longrange_dir: Path | None) -> Renderer:
    return Renderer(
        tmp_path / "precip",
        Net(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))),
        now=lambda: now,
        longrange_dir=longrange_dir,
    )


def test_each_view_has_a_picture_a_week_on_its_own_box(tmp_path: Path) -> None:
    weeks_file(tmp_path / "lr")
    region = box_region(*WEST, 1700)
    r = renderer(tmp_path, NOW, tmp_path / "lr")
    snow = layers.long_range(r, region, "snow", [])
    pattern = layers.long_range(r, region, "pattern", [])
    assert snow is not None and pattern is not None
    assert [f.t for f in snow] == WEEKS and [f.t for f in pattern] == WEEKS
    f = snow[0]
    assert f.span_h == 168 and f.src == {"north": "ec46", "south": "ec46"}
    assert f.runs == {"ec46": RUN} and f.size == [720, round(720 * region.height / region.width)]
    assert f.bounds == region.bounds
    assert f.file.startswith(f"ls{WEEKS[0]}-") and f.file.endswith(".webp")
    assert pattern[0].file.startswith(f"lp{WEEKS[0]}-")
    # The map serves them: a letter or two, the time, a hash.
    import re

    assert re.fullmatch(r"[a-z]{1,2}\d+l?-[0-9a-f]{12}\.(png|webp|bin|json)", f.file)
    # Drawn again, the same pictures are kept, not redrawn.
    again = layers.long_range(r, region, "snow", snow)
    assert again is not None and [x.file for x in again] == [x.file for x in snow]


def test_weeks_that_are_over_leave_and_an_off_layer_is_empty(tmp_path: Path) -> None:
    weeks_file(tmp_path / "lr")
    region = box_region(*WEST, 400)
    later = layers.long_range(
        renderer(tmp_path, WEEKS[2] + DAY, tmp_path / "lr"), region, "snow", []
    )
    assert later is not None and [f.t for f in later] == WEEKS[2:]
    assert layers.long_range(renderer(tmp_path, NOW, None), region, "snow", []) == []
    # Without a file yet the pictures it has are kept (None).
    assert layers.long_range(renderer(tmp_path, NOW, tmp_path / "none"), region, "snow", []) is None


def test_the_layers_job_lists_them_and_clears_them_when_off(tmp_path: Path) -> None:
    weeks_file(tmp_path / "lr")
    region = box_region(*WEST, 300)
    r = renderer(tmp_path, NOW, tmp_path / "lr")
    got = layers.draw(r, region)
    assert len(got["longsnow"]) == 6 and len(got["longpattern"]) == 6
    r._commit(region, set(), None, None, got)
    off = renderer(tmp_path, NOW, None)
    cleared = layers.draw(off, region)
    assert cleared["longsnow"] == [] and cleared["longpattern"] == []
    index = off._commit(region, set(), None, None, cleared)
    assert index["layers"]["longsnow"]["frames"] == []


# ---- A tap ----------------------------------------------------------------------------------


def test_a_tap_gets_the_areas_weeks_not_yet_over(tmp_path: Path) -> None:
    weeks_file(tmp_path)
    p = longrange.point(tmp_path, 44.0, -118.0, WEEKS[1] + DAY)
    assert p is not None and p.run == RUN and p.model == "ecmwf_ec46"
    assert [w.start for w in p.weeks] == WEEKS[1:]
    w = p.weeks[0]
    # 44° N is half way down the box (lats 58 to 30), -118° half way across it.
    assert (w.snow_mm, w.snow_usual_mm) == (30.0, 25.0)
    assert (w.precip_mm, w.precip_usual_mm, w.precip_wetter_pct) == (35.0, 30.0, 70.0)
    assert (w.t_anom_c, w.t_warmer_pct, w.msl_anom_hpa) == (0.0, 50.0, -1.5)
    assert longrange.point(tmp_path, 10.0, -118.0, NOW) is None  # off the box
    assert longrange.point(tmp_path / "none", 44.0, -118.0, NOW) is None


def test_the_point_api_has_the_long_range(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    weeks_file(settings.longrange_dir)
    settings.precip_dir.mkdir(parents=True)
    region = box_region(*WEST, 100)
    (settings.precip_dir / "index.json").write_text(
        json.dumps({"bounds": region.bounds, "width": region.width, "height": region.height})
    )
    body = client.get("/api/map/point?lat=44&lon=-118").json()
    assert body["long_range"]["run"] == RUN
    assert len(body["long_range"]["weeks"]) >= 1
    assert client.get("/api/map/point?lat=10&lon=-118").json()["long_range"] is None
