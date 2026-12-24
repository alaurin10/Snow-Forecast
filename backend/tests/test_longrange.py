"""ECMWF's long range on the map (longrange.py, docs/LONG-RANGE-PLAN.md milestones 1 and 2):
the grid requests to the seasonal API (real answers for four points: EC46 of 5 Dec 2026,
SEAS5 of 1 Dec), when a run is asked for (self-hosted: each run, whole; public: EC46 every
other run, SEAS5 a month a day), the failure paths, the budget it keeps aside, the five
views' pictures for weeks and months, and a tap's weeks and months."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import numpy as np
import pytest
from fastapi.testclient import TestClient

from snowwatch import budget, longrange, nmme
from snowwatch.api.app import create_app
from snowwatch.config import ForecastConfig
from snowwatch.http import Fetcher
from snowwatch.maps import layers
from snowwatch.maps.geomet import Net
from snowwatch.maps.palette import (
    LONG_ALPHA,
    MONTH_SURE,
    PATTERN,
    PATTERN_ALPHA_MIN,
    agreement,
    hex_rgb,
    paint_long_precip,
    paint_long_snow,
    paint_long_temp,
    paint_pattern,
    pattern_classes,
    sureness,
)
from snowwatch.maps.region import WEST, box_region, merc_x, merc_y
from snowwatch.maps.render import Renderer
from snowwatch.settings import Settings
from tests.conftest import make_location

LAND = Path(__file__).parents[2] / "config" / "land.geojson"

FIXTURES = Path(__file__).parent / "fixtures" / "longrange"
ANSWER = json.loads((FIXTURES / "ec46_20261205_4points.json").read_text())
META = json.loads((FIXTURES / "meta_20261205.json").read_text())
ANSWER5 = json.loads((FIXTURES / "seas5_20261201_4points.json").read_text())
META5 = json.loads((FIXTURES / "meta_seas5_20261201.json").read_text())
RUN = 1_796_428_800  # 2026-12-05 00 UTC, a Saturday
END = 1_800_230_400  # 2027-01-18 00 UTC: the end of its last whole week
DAY = 86400
WEEK = 7 * DAY
WEEKS = [RUN + 2 * DAY + k * WEEK for k in range(6)]  # Mondays from 7 Dec
NOW = RUN + 21 * 3600  # the evening of the run's day, after it's out
BOX = (48.0, -124.0, 50.0, -122.0)  # the fixture's four points at 2°
LOCAL = "http://om.test:8080"
RUN5 = 1_796_083_200  # 2026-12-01 00 UTC, SEAS5's run
# Its months past EC46's weeks: February to June 2027 (1 Feb to 1 Jul).
MONTHS = [1_801_440_000, 1_803_859_200, 1_806_537_600, 1_809_129_600, 1_811_808_000]
MONTH_ENDS = [*MONTHS[1:], 1_814_400_000]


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


def asked_months(params: dict[str, str]) -> list[dict[str, Any]]:
    """SEAS5's answers for the months a request asks for: the fixture's four points, or
    any points with its first point's months."""
    from datetime import UTC, datetime

    def ts(day: str) -> int:
        return int(datetime.strptime(day, "%Y-%m-%d").replace(tzinfo=UTC).timestamp())

    start, last = ts(params["start_date"]), ts(params["end_date"])
    times = ANSWER5[0]["monthly"]["time"]
    keep = [k for k, t in enumerate(times) if start <= t <= last]
    four = params["latitude"] == "50,50,48,48" and params["longitude"] == "-124,-122,-124,-122"
    lats = params["latitude"].split(",")
    out = []
    for n in range(len(lats)):
        monthly = ANSWER5[n if four else 0]["monthly"]
        out.append({"monthly": {k: [v[i] for i in keep] for k, v in monthly.items()}})
    return out


class Server:
    """Canned answers: the meta.json files, and the seasonal API (the real four-point
    answers, else synthetic ones), on the public hosts or the self-hosted server."""

    def __init__(self, *, meta: dict[str, Any] | None = None, local_down: bool = False) -> None:
        self.meta = META if meta is None else meta
        self.meta5: dict[str, Any] = META5
        self.local_down = local_down
        self.asked: list[tuple[str, dict[str, str]]] = []
        self.answer: Any = None  # replaces the seasonal API's answer when set

    def handler(self, req: httpx.Request) -> httpx.Response:
        params = {k: v[0] for k, v in parse_qs(urlsplit(str(req.url)).query).items()}
        self.asked.append((req.url.host, params))
        if req.url.host == "openmeteo.s3.amazonaws.com":
            seas5 = "ecmwf_seas5_monthly" in req.url.path
            return httpx.Response(200, json=self.meta5 if seas5 else self.meta)
        if req.url.host == "om.test" and self.local_down:
            raise httpx.ConnectError("connection refused")
        if req.url.path.endswith("/v1/seasonal"):
            if params["models"] == "ecmwf_seas5":
                return httpx.Response(200, json=asked_months(params))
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

    def seasonal(self, model: str = "ecmwf_ec46") -> list[tuple[str, dict[str, str]]]:
        return [(h, p) for h, p in self.asked if p.get("models") == model]


# ---- The grid and its cost ------------------------------------------------------------------


def test_the_maps_box_at_two_degrees_costs_about_480_calls_a_day() -> None:
    lats, lons = longrange.grid_points(WEST, longrange.PUBLIC_STEP)
    assert (lats[0], lats[-1], lons[0], lons[-1]) == (58, 30, -134, -102)
    assert lats.size * lons.size == 255
    # EC46's six weeks weigh three calls a point, every other day; SEAS5's month (31 days)
    # weighs 31 / 14 a point, five a month.
    seas5 = longrange.request_weight(longrange.SEAS5, 255, 31)
    assert seas5 == pytest.approx(255 * 31 / 14, abs=0.01)  # weights are to hundredths
    assert longrange.public_daily_weight(WEST) == pytest.approx(
        255 * 3 / 2 + 5 * seas5 / 30, abs=0.01
    )
    assert longrange.public_daily_weight(WEST) == pytest.approx(476.6, abs=0.01)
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
    assert longrange.refresh_ec46(tmp_path, BOX, fetcher, NOW) == RUN
    ((host, params),) = server.seasonal()
    assert host == "seasonal-api.open-meteo.com"
    assert params["models"] == "ecmwf_ec46" and params["timeformat"] == "unixtime"
    assert (params["start_date"], params["end_date"]) == ("2026-12-07", "2027-01-17")
    assert params["weekly"].split(",") == list(longrange.FIELDS.values())
    assert fetcher.total_weight == 4 * 3  # four points, six weeks
    w = longrange.load(tmp_path)
    assert w is not None and w.run == RUN and not w.local
    assert w.starts.tolist() == WEEKS
    assert w.lats.tolist() == [50, 48] and w.lons.tolist() == [-124, -122]
    # The point at 50° N, 122° W is the fixture's second: its weekly anomalies to a tenth.
    t = ANSWER[1]["weekly"]["temperature_2m_anomaly"]
    assert w.get("t_anom")[:, 0, 1].tolist() == pytest.approx(t, abs=0.051)
    assert (tmp_path / "ec46-20261205.npz").exists()


def test_a_run_is_asked_for_once(tmp_path: Path) -> None:
    server = Server()
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW) == RUN
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW + 3600) is None
    assert len(server.seasonal()) == 1
    # A new box (a location added outside it) asks again.
    assert (
        longrange.refresh_ec46(tmp_path, (46.0, -124.0, 50.0, -122.0), server.fetcher(), NOW) == RUN
    )
    assert len(server.seasonal()) == 2


def test_the_public_api_is_asked_every_other_run(tmp_path: Path) -> None:
    server = Server()
    longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW)
    next_day = {**META, "last_run_initialisation_time": RUN + DAY, "data_end_time": END}
    server.meta = next_day
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW + DAY) is None
    server.meta = {
        **META,
        "last_run_initialisation_time": RUN + 2 * DAY,
        "data_end_time": END + WEEK,
    }
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW + 2 * DAY) == RUN + 2 * DAY
    assert len(server.seasonal()) == 2
    # Only the newest runs are kept.
    server.meta = {
        **META,
        "last_run_initialisation_time": RUN + 4 * DAY,
        "data_end_time": END + WEEK,
    }
    longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW + 4 * DAY)
    assert sorted(p.name for p in tmp_path.glob("ec46-*.npz")) == [
        "ec46-20261207.npz",
        "ec46-20261209.npz",
    ]


def test_a_self_hosted_server_answers_each_run_at_half_a_degree(tmp_path: Path) -> None:
    server = Server()
    fetcher = server.fetcher(local=True)
    assert longrange.refresh_ec46(tmp_path, BOX, fetcher, NOW) == RUN
    hosts = {h for h, _ in server.seasonal()}
    assert hosts == {"om.test"} and fetcher.total_weight == 0
    w = longrange.load(tmp_path)
    assert w is not None and w.local and w.step == 0.5 and w.lats.size * w.lons.size == 25
    # The next day's run is asked for at once: it's free.
    server.meta = {**META, "last_run_initialisation_time": RUN + DAY}
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(local=True), NOW + DAY) == RUN + DAY


def test_many_points_go_in_batches(tmp_path: Path) -> None:
    server = Server()
    fetcher = server.fetcher(local=True)
    box = (40.0, -130.0, 52.0, -116.0)  # 25 x 29 points at 0.5°
    assert longrange.refresh_ec46(tmp_path, box, fetcher, NOW) == RUN
    sizes = [len(p["latitude"].split(",")) for _, p in server.seasonal()]
    assert sizes == [200, 200, 200, 125]
    w = longrange.load(tmp_path)
    assert w is not None
    # Each point kept its own answer: the anomaly follows the latitude, north to south.
    assert w.get("t_anom")[0, 0, 0] == pytest.approx(w.get("t_anom")[0, -1, 0] + 1.2, abs=0.11)


def test_a_server_that_is_down_never_falls_back_to_the_public_api(tmp_path: Path) -> None:
    server = Server(local_down=True)
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(local=True), NOW) is None
    assert {h for h, _ in server.seasonal()} == {"om.test"}
    assert longrange.load(tmp_path) is None
    # It's tried again after an hour, not sooner.
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(local=True), NOW + 600) is None
    assert len(server.seasonal()) == 1
    server.local_down = False
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(local=True), NOW + 3700) == RUN
    assert not (tmp_path / "failed-ec46.json").exists()


def test_an_answer_for_other_weeks_is_refused(tmp_path: Path) -> None:
    server = Server()
    wrong = json.loads(json.dumps(ANSWER))
    for a in wrong:
        a["weekly"]["time"] = [t - WEEK for t in a["weekly"]["time"]]
    server.answer = wrong
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW) is None
    assert longrange.load(tmp_path) is None
    # On the public API the next try waits six hours (the batches that answered cost).
    server.answer = None
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW + 3 * 3600) is None
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW + 7 * 3600) == RUN


def test_too_few_answers_or_none_with_data_are_refused(tmp_path: Path) -> None:
    server = Server()
    server.answer = ANSWER[:3]
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW) is None
    empty = json.loads(json.dumps(ANSWER))
    for a in empty:
        for k, v in a["weekly"].items():
            if k != "time":
                a["weekly"][k] = [None] * len(v)
    server.answer = empty
    (tmp_path / "failed-ec46.json").unlink()
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW) is None


@pytest.mark.parametrize(
    "meta", [{}, {"last_run_initialisation_time": RUN}, {**META, "data_end_time": RUN}]
)
def test_without_a_readable_run_nothing_is_asked(tmp_path: Path, meta: dict[str, Any]) -> None:
    server = Server(meta=meta)
    assert longrange.refresh_ec46(tmp_path, BOX, server.fetcher(), NOW) is None
    assert server.seasonal() == []


def test_seasons_months_start_two_after_the_runs_and_end_with_its_data() -> None:
    assert longrange.run_months(RUN5, MONTH_ENDS[-1]) == list(zip(MONTHS, MONTH_ENDS, strict=True))
    # A month the data doesn't reach the end of is left out; a run late in a month counts
    # from its own month.
    assert longrange.run_months(RUN5, MONTH_ENDS[-1] - DAY)[-1] == (MONTHS[-2], MONTH_ENDS[-2])
    assert longrange.run_months(RUN5 + 9 * DAY, MONTH_ENDS[-1])[0][0] == MONTHS[0]


def test_a_self_hosted_server_gives_seas5s_months_in_one_go(tmp_path: Path) -> None:
    server = Server()
    fetcher = server.fetcher(local=True)
    assert longrange.refresh(tmp_path, BOX, fetcher, NOW) == ["ec46", "seas5"]
    asked = server.seasonal("ecmwf_seas5")
    assert len(asked) == 1  # 25 points at 0.5°
    (_, params) = asked[0]
    assert (params["start_date"], params["end_date"]) == ("2027-02-01", "2027-06-30")
    assert params["monthly"].split(",") == list(longrange.SEAS5.fields.values())
    m = longrange.load(tmp_path, longrange.SEAS5)
    assert m is not None and m.system == "seas5" and m.run == RUN5 and m.local
    assert m.starts.tolist() == MONTHS and m.ends.tolist() == MONTH_ENDS
    assert "t_gt0" not in m.fields and "u_anom" in m.fields
    assert (tmp_path / "seas5-20261201.npz").exists()
    # Asked once a run.
    assert longrange.refresh(tmp_path, BOX, server.fetcher(local=True), NOW + 3600) == []
    assert len(server.seasonal("ecmwf_seas5")) == 1


def test_the_public_api_gives_seas5_a_month_a_day_on_days_ec46_is_not_asked(
    tmp_path: Path,
) -> None:
    server = Server()
    # The first day EC46 is asked; SEAS5 waits for a day the layer hasn't used.
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW) == ["ec46"]
    assert server.seasonal("ecmwf_seas5") == []
    for day in range(1, 5):
        fetcher = server.fetcher()
        assert longrange.refresh(tmp_path, BOX, fetcher, NOW + day * DAY) == []
        assert longrange.load(tmp_path, longrange.SEAS5) is None  # not whole yet
        part = longrange._read(longrange.path_for(tmp_path, RUN5, longrange.SEAS5, part=True))
        assert part is not None and part.starts.tolist() == MONTHS[:day]
        # One month, its days' weight: four points, February's 28 days count twice.
        days = (MONTH_ENDS[day - 1] - MONTHS[day - 1]) // DAY
        assert fetcher.total_weight == pytest.approx(4 * max(1, days / 14), abs=0.01)
        # Once a day.
        assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW + day * DAY + 3600) == []
        assert len(server.seasonal("ecmwf_seas5")) == day
    assert longrange.refresh(tmp_path, BOX, server.fetcher(), NOW + 5 * DAY) == ["seas5"]
    m = longrange.load(tmp_path, longrange.SEAS5)
    assert m is not None and m.starts.tolist() == MONTHS and not m.local
    assert not list(tmp_path.glob("*.part.npz"))
    # Each month kept its own values: the fixture's second point, June's anomaly.
    t = ANSWER5[1]["monthly"]["temperature_2m_anomaly"]
    assert m.get("t_anom")[:, 0, 1].tolist() == pytest.approx(t, abs=0.051)


def test_a_newer_seas5_run_starts_its_months_over(tmp_path: Path) -> None:
    server = Server()
    longrange.refresh_seas5(tmp_path, BOX, server.fetcher(), NOW)
    assert len(server.seasonal("ecmwf_seas5")) == 1
    # A newer run: its months come from scratch; the old part goes once the new is whole.
    server.meta5 = {**META5, "last_run_initialisation_time": RUN5 + 31 * DAY}
    assert longrange.refresh_seas5(tmp_path, BOX, server.fetcher(), NOW + DAY) is None
    _, params = server.seasonal("ecmwf_seas5")[-1]
    assert params["start_date"] == "2027-03-01"  # January's run: March onwards
    assert longrange.path_for(tmp_path, RUN5 + 31 * DAY, longrange.SEAS5, part=True).exists()


def test_a_file_without_the_new_fields_is_fetched_again(tmp_path: Path) -> None:
    w = weeks_file(tmp_path)
    w.fields.pop("u_anom")
    assert longrange.due(w, RUN, False, WEST, None, NOW) == "new fields"
    w = weeks_file(tmp_path)
    assert longrange.due(w, RUN, False, WEST, None, NOW) is None
    # Milestone 1's files (weeks, no system or ends) still read.
    import io

    buf = io.BytesIO()
    np.savez_compressed(
        buf,
        run=np.int64(RUN),
        weeks=np.asarray(WEEKS, np.int64),
        lats=w.lats.astype(np.float32),
        lons=w.lons.astype(np.float32),
        local=np.bool_(False),
        fetched=np.int64(NOW),
        f_t_anom=np.zeros((6, w.lats.size, w.lons.size), np.int16),
    )
    old = tmp_path / "old" / "ec46-20261205.npz"
    old.parent.mkdir()
    old.write_bytes(buf.getvalue())
    got = longrange.load(old.parent)
    assert got is not None and got.system == "ec46" and got.starts.tolist() == WEEKS
    assert (got.ends - got.starts).tolist() == [WEEK] * 6


def test_months_mostly_past_or_in_ec46s_weeks_are_not_shown(tmp_path: Path) -> None:
    w, m = weeks_file(tmp_path), months_file(tmp_path)
    assert longrange.months_shown(w, m, NOW) == [0, 1, 2, 3, 4]
    assert longrange.months_shown(None, None, NOW) == []
    # Late in February, with weeks into March: February's days are mostly past; a week of
    # March is in EC46's weeks, not most of it.
    late = longrange.Outlook(
        "ec46",
        RUN,
        np.asarray([MONTHS[1] - 2 * WEEK + k * WEEK for k in range(3)]),
        np.asarray([MONTHS[1] - WEEK + k * WEEK for k in range(3)]),
        w.lats,
        w.lons,
    )
    assert longrange.months_shown(late, m, MONTHS[1] - 9 * DAY) == [1, 2, 3, 4]
    # Most of February in EC46's weeks, before it starts.
    feb = longrange.Outlook(
        "ec46",
        RUN,
        np.asarray([MONTHS[0] + k * WEEK for k in range(3)]),
        np.asarray([MONTHS[0] + (k + 1) * WEEK for k in range(3)]),
        w.lats,
        w.lons,
    )
    assert longrange.months_shown(feb, m, NOW) == [1, 2, 3, 4]


def test_the_public_budget_keeps_the_layers_calls_aside(cfg: ForecastConfig) -> None:
    locs = [make_location()]
    everything = list(cfg.ensembles)
    on = budget.plan(locs, cfg, budget=10_000, public=everything, local_forecasts=False)
    off_cfg = cfg.model_copy(update={"map": cfg.map.model_copy(update={"long_range": False})})
    off = budget.plan(locs, off_cfg, budget=10_000, public=everything, local_forecasts=False)
    assert off.available - on.available == pytest.approx(longrange.public_daily_weight(WEST))
    # With a server it's free.
    assert longrange.daily_reserve(cfg, locs, local=True) == 0


def test_a_self_hosted_server_covers_a_wider_box(
    settings: Settings, cfg: ForecastConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    from snowwatch.scheduler import Worker

    worker = Worker(settings, cfg)
    monkeypatch.setattr(worker, "_map_box", lambda: (31.0, -134.0, 61.0, -102.0))
    # The public API keeps to the map's box (its calls cost); a server takes in both.
    assert worker._long_range_box(local=False) == (31.0, -134.0, 61.0, -102.0)
    assert cfg.map.long_range_local_region == (15.0, -170.0, 72.0, -50.0)
    assert worker._long_range_box(local=True) == (15.0, -170.0, 72.0, -50.0)
    far = (10.0, -175.0, 61.0, -102.0)  # a location beyond even the wide box
    monkeypatch.setattr(worker, "_map_box", lambda: far)
    assert worker._long_range_box(local=True) == (10.0, -175.0, 72.0, -50.0)
    # Set to none, a server too keeps to the map's box.
    off = cfg.model_copy(
        update={"map": cfg.map.model_copy(update={"long_range_local_region": None})}
    )
    worker = Worker(settings, off)
    monkeypatch.setattr(worker, "_map_box", lambda: WEST)
    assert worker._long_range_box(local=True) == WEST


def test_noaas_job_fetches_nmme_over_the_layers_box_and_the_ocean(
    settings: Settings, cfg: ForecastConfig, monkeypatch: pytest.MonkeyPatch
) -> None:
    from snowwatch import cpc
    from snowwatch.scheduler import Worker

    worker = Worker(settings, cfg)
    monkeypatch.setattr(worker, "_map_box", lambda: WEST)
    asked: list[tuple[float, float, float, float]] = []
    monkeypatch.setattr(nmme, "refresh", lambda folder, box, net, now: asked.append(box))
    monkeypatch.setattr(cpc, "refresh", lambda folder, net, now: [])
    assert cfg.map.long_range_ocean_region == (-15.0, -180.0, 72.0, -75.0)
    worker.noaa_long_range()
    assert asked == [(-15.0, -180.0, 72.0, -75.0)]  # the map's box is inside the ocean's
    off = cfg.model_copy(
        update={"map": cfg.map.model_copy(update={"long_range_ocean_region": None})}
    )
    worker = Worker(settings, off)
    monkeypatch.setattr(worker, "_map_box", lambda: WEST)
    worker.noaa_long_range()
    assert asked[-1] == WEST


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


def test_temperature_and_precipitation_are_clear_near_usual_and_fade_with_the_chances() -> None:
    t = np.array([0.1, 0.4, 3.0, -3.0, np.nan])
    sure = np.array([1.0, 1.0, 1.0, 0.0, 1.0])
    rgba = paint_long_temp(t, sure)
    assert rgba[0, 3] == 0 and 0 < rgba[1, 3] < rgba[2, 3] and rgba[4, 3] == 0
    assert rgba[2, 3] == round(LONG_ALPHA * 255)  # sure and far from usual: full
    assert rgba[3, 3] == round(LONG_ALPHA * PATTERN_ALPHA_MIN * 255)  # an even chance
    assert rgba[2, 0] > rgba[2, 2] and rgba[3, 2] > rgba[3, 0]  # milder red, colder blue
    # A month has no chances: one strength throughout.
    month = paint_long_temp(np.array([3.0]), None)
    assert month[0, 3] == round(LONG_ALPHA * (0.3 + 0.7 * MONTH_SURE) * 255)
    wet = paint_long_precip(np.array([100.0, 200.0, 50.0, np.nan]), np.ones(4))
    assert wet[0, 3] == 0 and wet[1, 3] > 200 and wet[2, 3] > 200 and wet[3, 3] == 0
    assert wet[1, 2] > wet[1, 0] and wet[2, 0] > wet[2, 2]  # wetter green-blue, drier brown


def test_snow_is_blank_where_little_usually_falls_and_off_the_land() -> None:
    pct = longrange.percent_of_usual(
        np.array([10.0, 2.0, 30.0]), np.array([0.0, 0.5, 15.0]), longrange.MIN_USUAL_SNOW_MM
    )
    assert pct[0] == 100 and np.isnan(pct[1]) and pct[2] == 200
    rgba = paint_long_snow(pct, np.isfinite(pct).astype(float), np.array([1.0, 1.0, 0.0]))
    assert rgba[0, 3] > 200 and rgba[1, 3] == 0 and rgba[2, 3] == 0


def outlook(system: longrange.System, starts: list[int], ends: list[int]) -> longrange.Outlook:
    """A run over the West box at 2°: snowier than usual in the north, milder in the
    east, lower pressure and a wind from the south in the north."""
    lats, lons = longrange.grid_points(WEST, longrange.PUBLIC_STEP)
    shape = (len(starts), lats.size, lons.size)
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
        "msl_anom": -6 * north - east**2 / 2,  # curved lines: straight ones thin to scraps
        "u_anom": 0 * north,
        "v_anom": 3 * north,
    }
    return longrange.Outlook(
        system.key,
        RUN if system is longrange.EC46 else RUN5,
        np.asarray(starts),
        np.asarray(ends),
        lats,
        lons,
        {k: v.astype(np.float32) for k, v in fields.items() if k in system.fields},
        False,
        NOW,
    )


def weeks_file(folder: Path) -> longrange.Outlook:
    w = outlook(longrange.EC46, WEEKS, [t + WEEK for t in WEEKS])
    longrange.save(longrange.path_for(folder, RUN), w)
    return w


def months_file(folder: Path) -> longrange.Outlook:
    m = outlook(longrange.SEAS5, MONTHS, MONTH_ENDS)
    longrange.save(longrange.path_for(folder, RUN5, longrange.SEAS5), m)
    return m


# The views ECMWF's weeks and months draw (the sea's temperature is NMME's alone).
ECMWF_VIEWS = [v for v in layers.LONG_LAYERS if v != "sst"]


def renderer(
    tmp_path: Path,
    now: int,
    longrange_dir: Path | None,
    ocean: tuple[float, float, float, float] | None = None,
    land: Path | None = None,
) -> Renderer:
    return Renderer(
        tmp_path / "precip",
        Net(httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))),
        now=lambda: now,
        longrange_dir=longrange_dir,
        ocean_box=ocean,
        land=land,
    )


def test_each_view_has_a_picture_a_week_on_its_own_box(tmp_path: Path) -> None:
    weeks_file(tmp_path / "lr")
    region = box_region(*WEST, 1700)
    r = renderer(tmp_path, NOW, tmp_path / "lr")
    got = {view: layers.long_range(r, region, view, []) for view in ECMWF_VIEWS}
    for view, frames in got.items():
        assert frames is not None and [f.t for f in frames] == WEEKS, view
        assert frames[0].file.startswith(f"{layers.LONG_PREFIX[view]}{WEEKS[0]}-")
    snow = got["snow"]
    assert snow is not None
    f = snow[0]
    assert f.span_h == 168 and f.src == {"north": "ec46", "south": "ec46"}
    assert f.runs == {"ec46": RUN} and f.size == [720, round(720 * region.height / region.width)]
    assert f.bounds == region.bounds and f.file.endswith(".webp")
    assert f.lines == "" and f.vectors == ""
    # The map serves them: a letter or two, the time, a hash.
    import re

    served = r"[a-z]{1,2}\d+l?-[0-9a-f]{12}\.(png|webp|bin|json)"
    assert re.fullmatch(served, f.file)
    # Drawn again, the same pictures are kept, not redrawn.
    again = layers.long_range(r, region, "snow", snow)
    assert again is not None and [x.file for x in again] == [x.file for x in snow]
    # The pressure's lines against the usual (not its own, 0) and the wind's arrows.
    pressure = got["pressure"]
    assert pressure is not None
    p = pressure[0]
    assert re.fullmatch(served, p.lines) and re.fullmatch(served, p.vectors)
    doc = json.loads((tmp_path / "precip" / p.lines).read_text())
    levels = {line[0] for line in doc["lines"]}
    assert levels and levels <= {-8, -6, -4, -2} and doc["centres"] == []
    arrows = json.loads((tmp_path / "precip" / p.vectors).read_text())
    assert (arrows["rows"], arrows["cols"], arrows["dlat"]) == (15, 17, -2.0)
    assert arrows["v"][0] == 3.0 and arrows["v"][17 * 7] == pytest.approx(1.5)


def test_a_wider_grid_widens_the_pictures_box(tmp_path: Path) -> None:
    # A self-hosted server's grid reaches past the map's box: the pictures take it in,
    # at the region's pixels a degree up to LONG_MAX_WIDTH.
    lats, lons = longrange.grid_points((15.0, -170.0, 72.0, -50.0), longrange.PUBLIC_STEP)
    w = outlook(longrange.EC46, WEEKS, [t + WEEK for t in WEEKS])
    shape = (len(WEEKS), lats.size, lons.size)
    fields = {k: np.full(shape, 5, np.float32) for k in w.fields}
    wide = longrange.Outlook(w.system, w.run, w.starts, w.ends, lats, lons, fields, True, w.fetched)
    longrange.save(longrange.path_for(tmp_path / "lr", RUN), wide)
    region = box_region(*WEST, 1700)
    box = layers.long_range_region(region, wide)
    assert (lats[-1], lats[0], lons[0], lons[-1]) == (14, 72, -170, -50)  # whole steps out
    assert (box.x0, box.x1) == (merc_x(-170.0), merc_x(-50.0))
    assert (box.y0, box.y1) == (merc_y(14.0), merc_y(72.0))
    assert box.width == layers.LONG_MAX_WIDTH
    assert box.height == round(box.width * (box.y1 - box.y0) / (box.x1 - box.x0))
    frames = layers.long_range(renderer(tmp_path, NOW, tmp_path / "lr"), region, "temp", [])
    assert frames is not None and frames[0].bounds == box.bounds
    assert frames[0].size == [box.width, box.height]
    # A grid inside the region (the public API's) leaves the region's box as it was.
    inside = layers.long_range_region(region, w, None)
    assert (inside.x0, inside.y1, inside.width) == (region.x0, region.y1, layers.LONG_WIDTH)


def test_seas5s_months_follow_the_weeks(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(layers, "LONG_WIDTH", 120)  # which pictures, not how they look
    weeks_file(tmp_path / "lr")
    months_file(tmp_path / "lr")
    region = box_region(*WEST, 400)
    r = renderer(tmp_path, NOW, tmp_path / "lr")
    for view in ECMWF_VIEWS:
        frames = layers.long_range(r, region, view, [])
        assert frames is not None and [f.t for f in frames] == WEEKS + MONTHS, view
        m = frames[6]
        assert m.span_h == 28 * 24 and m.src == {"north": "seas5", "south": "seas5"}
        assert m.runs == {"seas5": RUN5}
        assert frames[7].span_h == 31 * 24  # March
    # Months alone, before EC46's first run is kept.
    only = tmp_path / "only"
    months_file(only)
    frames = layers.long_range(renderer(tmp_path, NOW, only), region, "temp", [])
    assert frames is not None and [f.t for f in frames] == MONTHS


def test_systems_are_as_sure_as_they_agree() -> None:
    v = np.array(
        [
            [2.0, 2.0, 2.0, np.nan],
            [1.0, -1.0, 0.1, np.nan],
            [3.0, 1.0, 0.0, 1.0],
            [2.0, -2.0, 0.0, np.nan],
        ]
    )
    mean, sure, n = agreement(v, 0.25)
    assert mean[0] == 2.0 and n.tolist() == [4, 4, 4, 1]
    # All four milder: full. Two and two: faint. One milder, three near: faint.
    assert sure[:3].tolist() == [1.0, 0.0, 0.0]
    assert sure[3] == MONTH_SURE  # one system alone: as SEAS5 alone
    _, sure5, _ = agreement(np.array([[1.0], [1.0], [1.0], [1.0], [1.0], [-1.0]]), 0.25)
    assert sure5[0] == pytest.approx(2 / 3)  # five of six


def nmme_file(folder: Path, split_west: bool = True, run: int = 1_796_688_000) -> nmme.Nmme:
    """Five systems over the map's box at 1° for December to August: milder in the east
    for all of them; in the west, two milder and three colder when `split_west`."""
    lats = np.arange(58.0, 29.0, -1.0)
    lons = np.arange(-135.0, -100.0, 1.0)
    starts = [1_796_083_200, 1_798_761_600, *MONTHS, 1_814_400_000, 1_817_078_400]
    ends = [*starts[1:], 1_819_756_800]
    shape = (len(starts), lats.size, lons.size)
    east = (lons > -118)[None, None, :] * np.ones(shape, bool)
    t = []
    for s in range(5):
        west = 2.0 if (s < 2 or not split_west) else -2.0
        t.append(np.where(east, 2.0, west))
    n = nmme.Nmme(
        run=run,
        starts=np.asarray(starts, np.int64),
        ends=np.asarray(ends, np.int64),
        lats=lats,
        lons=lons,
        systems=["CFSv2", "CanESM5", "GEM5.2_NEMO", "NCAR_CCSM4", "NCAR_CESM1"],
        t_anom=np.stack(t).astype(np.float32),
        precip=np.full((5, *shape), 100.0, np.float32),
        precip_anom=np.full((5, *shape), 40.0, np.float32),  # 167 % of usual
        fetched=NOW,
    )
    nmme.save(nmme.path_for(folder, run), n)
    return n


OCEAN = (-15.0, -180.0, 72.0, -75.0)
ALL_MONTHS = [1_796_083_200, 1_798_761_600, *MONTHS, 1_814_400_000, 1_817_078_400]


def nmme_ocean_file(folder: Path, sea: bool = True) -> nmme.Nmme:
    """Five systems over the North Pacific at 1°, milder everywhere, December to August;
    with `sea`, the sea 2.5 °C warmer than usual, frozen (NaN) north of 66° N."""
    lats = np.arange(73.0, -17.0, -1.0)
    lons = np.arange(-180.0, -73.0, 1.0)
    ends = [*ALL_MONTHS[1:], 1_819_756_800]
    shape = (5, len(ALL_MONTHS), lats.size, lons.size)
    ice = (lats > 66)[None, None, :, None] & np.ones(shape, bool)
    n = nmme.Nmme(
        run=1_796_688_000,
        starts=np.asarray(ALL_MONTHS, np.int64),
        ends=np.asarray(ends, np.int64),
        lats=lats,
        lons=lons,
        systems=["CFSv2", "CanESM5", "GEM5.2_NEMO", "NCAR_CCSM4", "NCAR_CESM1"],
        t_anom=np.full(shape, 2.0, np.float32),
        precip=np.full(shape, 100.0, np.float32),
        precip_anom=np.full(shape, 40.0, np.float32),
        fetched=NOW,
        sst_anom=np.where(ice, np.nan, 2.5).astype(np.float32) if sea else None,
    )
    nmme.save(nmme.path_for(folder, n.run), n)
    return n


def pixel(tmp_path: Path, frame: Any, lat: float, lon: float) -> np.ndarray:
    """A frame's picture's RGBA at a place."""
    from PIL import Image

    img = np.asarray(Image.open(tmp_path / "precip" / frame.file).convert("RGBA"))
    (south, west), (north, east) = frame.bounds
    h, w = img.shape[:2]
    x = (lon - west) / (east - west) * w
    y = (merc_y(north) - merc_y(lat)) / (merc_y(north) - merc_y(south)) * h
    return img[min(h - 1, int(y)), min(w - 1, int(x))]


def test_the_months_reach_over_the_pacific_with_noaas_models_alone(tmp_path: Path) -> None:
    weeks_file(tmp_path / "lr")
    months_file(tmp_path / "lr")
    nmme_ocean_file(tmp_path / "lr")
    region = box_region(*WEST, 400)
    r = renderer(tmp_path, NOW, tmp_path / "lr", ocean=OCEAN)
    frames = layers.long_range(r, region, "temp", [])
    assert frames is not None and [f.t for f in frames] == WEEKS + MONTHS
    # One box for them all (the map draws a layer's frames on one canvas): the ocean's.
    assert {json.dumps(f.bounds) for f in frames} == {json.dumps(frames[0].bounds)}
    (south, west), (_north, east) = frames[0].bounds
    assert (west, east) == (-180.0, -75.0) and south == pytest.approx(-15, abs=0.01)
    assert frames[0].size[0] == 1050  # 105° at ten pixels a degree
    # Near Hawaii, far beyond ECMWF's grid: the weeks clear, the months NOAA's five, red.
    week, month = pixel(tmp_path, frames[0], 21, -157), pixel(tmp_path, frames[6], 21, -157)
    assert week[3] == 0
    assert month[3] > 0 and month[0] > month[2]
    assert frames[6].src == {"north": "seas5", "south": "seas5", "with": "nmme", "beyond": "nmme"}
    # Rain and snow there too, from NOAA's alone (167 % of usual: green to blue).
    wet = layers.long_range(r, region, "precip", [])
    assert wet is not None and pixel(tmp_path, wet[6], 21, -157)[3] > 0
    # No seam where ECMWF's grid ends: SEAS5 fades out over its last few degrees.
    _, lons5 = longrange.grid_points(WEST, longrange.PUBLIC_STEP)
    edge = float(lons5.min())
    inside = pixel(tmp_path, frames[6], 45, edge + 0.2).astype(int)
    outside = pixel(tmp_path, frames[6], 45, edge - 0.2).astype(int)
    assert np.abs(inside - outside).max() <= 8
    # Snow and pressure stay on ECMWF's own box.
    snow = layers.long_range(r, region, "snow", [])
    assert snow is not None and snow[0].bounds[0][1] == pytest.approx(WEST[1], abs=0.01)


def test_the_seas_temperature_is_noaas_months_over_the_sea_only(tmp_path: Path) -> None:
    nmme_ocean_file(tmp_path / "lr")
    region = box_region(*WEST, 400)
    r = renderer(tmp_path, NOW, tmp_path / "lr", ocean=OCEAN, land=LAND)
    frames = layers.long_range(r, region, "sst", [])
    assert frames is not None
    # Every month not yet over, from December (the weeks have no sea temperature).
    assert [f.t for f in frames] == ALL_MONTHS
    keys = {nmme.key(s) for s in ("CFSv2", "CanESM5", "GEM5.2_NEMO", "NCAR_CCSM4", "NCAR_CESM1")}
    assert frames[0].src == {"north": "nmme", "south": "nmme", "with": "nmme"}
    assert set(frames[0].runs) == keys
    assert frames[0].bounds[0][1] == -180.0
    jan = frames[1]
    # El Niño's water, all five warmer: red, full strength.
    nino = pixel(tmp_path, jan, 0, -140)
    assert nino[0] > nino[2] and nino[3] >= round(LONG_ALPHA * 255) - 2
    assert pixel(tmp_path, jan, 39, -98)[3] == 0  # Kansas: land
    assert pixel(tmp_path, jan, 70, -165)[3] == 0  # the Chukchi Sea, frozen
    # Kept as it was while nothing changes; a month that's over leaves.
    assert layers.long_range(r, region, "sst", frames) == frames
    later = renderer(tmp_path, ALL_MONTHS[1] + DAY, tmp_path / "lr", ocean=OCEAN, land=LAND)
    got = layers.long_range(later, region, "sst", frames)
    assert got is not None and [f.t for f in got] == ALL_MONTHS[1:]


def test_without_the_seas_temperature_its_view_keeps_what_it_had(tmp_path: Path) -> None:
    region = box_region(*WEST, 400)
    r = renderer(tmp_path, NOW, tmp_path / "lr", ocean=OCEAN)
    assert layers.long_range(r, region, "sst", []) is None  # no run at all
    nmme_ocean_file(tmp_path / "lr", sea=False)
    assert layers.long_range(r, region, "sst", []) is None  # an older file without it
    # Without the ocean's box, the map's.
    nmme_ocean_file(tmp_path / "lr")
    frames = layers.long_range(renderer(tmp_path, NOW, tmp_path / "lr"), region, "sst", [])
    assert frames is not None and frames[0].bounds == region.bounds


def test_a_month_is_seas5_and_nmmes_systems_together(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(layers, "LONG_WIDTH", 120)  # which pictures, not how they look
    weeks_file(tmp_path / "lr")
    months_file(tmp_path / "lr")
    nmme_file(tmp_path / "lr")
    region = box_region(*WEST, 400)
    r = renderer(tmp_path, NOW, tmp_path / "lr")
    keys = {nmme.key(s) for s in ("CFSv2", "CanESM5", "GEM5.2_NEMO", "NCAR_CCSM4", "NCAR_CESM1")}
    for view in ECMWF_VIEWS:
        frames = layers.long_range(r, region, view, [])
        assert frames is not None and [f.t for f in frames] == WEEKS + MONTHS, view
        week, month = frames[0], frames[6]
        assert week.src == {"north": "ec46", "south": "ec46"}  # the weeks stay EC46's
        if view in layers.CONSENSUS_VIEWS:
            assert month.src == {"north": "seas5", "south": "seas5", "with": "nmme"}
            assert set(month.runs) == {"seas5", *keys}
        else:  # NMME has no snowfall or pressure
            assert month.src == {"north": "seas5", "south": "seas5"}
            assert month.runs == {"seas5": RUN5}


def test_months_already_drawn_are_kept_without_regridding_noaas_systems(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    weeks_file(tmp_path / "lr")
    months_file(tmp_path / "lr")
    nmme_file(tmp_path / "lr")
    region = box_region(*WEST, 400)
    r = renderer(tmp_path, NOW, tmp_path / "lr")
    first = layers.long_range(r, region, "temp", [])
    assert first is not None and first[6].src.get("with") == "nmme"
    # The next round, with the same runs: every frame is reused as it was, and NOAA's
    # systems are not put on the box again (about a dozen regrids a month).
    calls: list[int] = []
    real = layers.month_systems

    def counted(*args: object, **kw: object) -> object:
        calls.append(1)
        return real(*args, **kw)  # type: ignore[arg-type]

    monkeypatch.setattr(layers, "month_systems", counted)
    again = layers.long_range(r, region, "temp", first)
    assert again is not None
    assert [(f.key, f.file, f.src, f.runs) for f in again] == [
        (f.key, f.file, f.src, f.runs) for f in first
    ]
    assert calls == []


def test_a_months_colour_is_as_strong_as_the_systems_agree(tmp_path: Path) -> None:
    from PIL import Image

    months_file(tmp_path / "lr")
    nmme_file(tmp_path / "lr")
    region = box_region(*WEST, 400)
    r = renderer(tmp_path, NOW, tmp_path / "lr")
    frames = layers.long_range(r, region, "temp", [])
    assert frames is not None
    box = layers.long_range_region(region, longrange.load(tmp_path / "lr", longrange.SEAS5))
    img = np.asarray(Image.open(tmp_path / "precip" / frames[0].file).convert("RGBA"))
    lon, _ = box.lonlats()
    row = img.shape[0] // 2
    east = img[row, int(np.argmin(abs(lon + 106)))]
    west = img[row, int(np.argmin(abs(lon + 128)))]
    # East: SEAS5 (+1.4 °C there) and all five milder: red, full strength.
    assert east[0] > east[2] and east[3] >= round(LONG_ALPHA * 255) - 2
    # West: SEAS5 colder (−1.6 °C), two systems milder and three colder: four of six, faint.
    assert west[3] < east[3] * 0.7
    # When all six agree in the west too, it's as strong as the east.
    nmme_file(tmp_path / "lr", split_west=False, run=1_799_366_400)  # a newer run
    again = layers.long_range(r, region, "temp", frames)
    assert again is not None and again[0].file != frames[0].file  # drawn again
    img = np.asarray(Image.open(tmp_path / "precip" / again[0].file).convert("RGBA"))
    assert img[row, int(np.argmin(abs(lon + 128)))][3] < east[3]  # SEAS5 still says colder


def test_without_nmme_a_month_is_seas5_alone(tmp_path: Path) -> None:
    months_file(tmp_path / "lr")
    region = box_region(*WEST, 400)
    frames = layers.long_range(renderer(tmp_path, NOW, tmp_path / "lr"), region, "precip", [])
    assert frames is not None and frames[0].src == {"north": "seas5", "south": "seas5"}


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


def test_the_layers_job_lists_them_and_clears_them_when_off(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(layers, "LONG_WIDTH", 120)  # which pictures, not how they look
    weeks_file(tmp_path / "lr")
    months_file(tmp_path / "lr")
    region = box_region(*WEST, 300)
    r = renderer(tmp_path, NOW, tmp_path / "lr")
    got = layers.draw(r, region)
    for view in ECMWF_VIEWS:
        assert len(got[layers.LONG_LAYERS[view]]) == 11, view
    assert "longsst" not in got  # no NMME run: nothing yet
    r._commit(region, set(), None, None, got)
    off = renderer(tmp_path, NOW, None)
    cleared = layers.draw(off, region)
    assert all(cleared.get(name, []) == [] for name in layers.LONG_LAYERS.values())
    index = off._commit(region, set(), None, None, cleared)
    assert index["layers"]["longpressure"]["frames"] == []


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
    assert (w.t_anom_c, w.t_warmer_pct, w.msl_anom_hpa) == (0.0, 50.0, -3.0)
    assert p.months == [] and p.seas5_run is None
    assert longrange.point(tmp_path, 10.0, -118.0, NOW) is None  # off the box
    assert longrange.point(tmp_path / "none", 44.0, -118.0, NOW) is None


def test_a_tap_gets_the_months_the_map_shows(tmp_path: Path) -> None:
    weeks_file(tmp_path)
    months_file(tmp_path)
    p = longrange.point(tmp_path, 44.0, -118.0, NOW)
    assert p is not None and len(p.weeks) == 6 and p.seas5_run == RUN5
    assert [(m.start, m.end) for m in p.months] == list(zip(MONTHS, MONTH_ENDS, strict=True))
    m = p.months[0]
    assert (m.snow_mm, m.snow_usual_mm, m.t_anom_c, m.msl_anom_hpa) == (30.0, 25.0, 0.0, -3.0)
    assert (m.precip_mm, m.precip_usual_mm) == (35.0, 30.0)
    # Months alone: no weeks, and no EC46 run.
    only = tmp_path / "only"
    months_file(only)
    q = longrange.point(only, 44.0, -118.0, NOW)
    assert q is not None and q.weeks == [] and q.run == 0 and len(q.months) == 5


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


def test_a_taps_months_list_nmmes_systems(tmp_path: Path) -> None:
    months_file(tmp_path)
    p = longrange.point(tmp_path, 44.0, -128.0, NOW)
    assert p is not None and p.nmme_run is None and p.months[0].systems == []
    nmme_file(tmp_path)
    p = longrange.point(tmp_path, 44.0, -128.0, NOW)
    assert p is not None and p.nmme_run == 1_796_688_000
    systems = p.months[0].systems
    assert [s.name for s in systems] == ["CFSv2", "CanESM5", "GEM5.2-NEMO", "CCSM4", "CESM1"]
    assert systems[0].centre == "NOAA" and systems[1].centre == "Environment Canada"
    assert [s.t_anom_c for s in systems] == [2.0, 2.0, -2.0, -2.0, -2.0]
    assert (systems[0].precip_mm, systems[0].precip_usual_mm) == (100.0, 60.0)


def test_the_point_api_has_noaas_outlooks_in_the_us(
    settings: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    import time

    from snowwatch import cpc
    from tests.test_cpc import NOW as CPC_NOW
    from tests.test_cpc import serve

    cpc.refresh(settings.longrange_dir, serve([]), CPC_NOW)
    client = TestClient(create_app(settings))
    settings.precip_dir.mkdir(parents=True)
    region = box_region(*WEST, 100)
    (settings.precip_dir / "index.json").write_text(
        json.dumps({"bounds": region.bounds, "width": region.width, "height": region.height})
    )
    monkeypatch.setattr(time, "time", lambda: float(CPC_NOW))  # while the outlooks run
    body = client.get("/api/map/point?lat=46.94&lon=-121.48").json()
    assert [o["kind"] for o in body["cpc"]["outlooks"]] == ["814", "wk34"]
    assert body["cpc"]["heavy_snow"][0]["risk"] == "slight"
    assert client.get("/api/map/point?lat=50.06&lon=-122.95").json()["cpc"] is None
