from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import anyio
import pytest
from fastapi.testclient import TestClient

from snowwatch.api.app import content_security_policy, create_app, inline_script_hashes
from snowwatch.settings import Settings


def add_run(conn: sqlite3.Connection, finished: datetime, status: str = "ok") -> None:
    with conn:
        conn.execute(
            "INSERT INTO runs (kind, started_at, finished_at, status) VALUES ('full', ?, ?, ?)",
            (finished.isoformat(), finished.isoformat(), status),
        )


def test_health_without_database_is_503(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    r = client.get("/api/health")
    assert r.status_code == 503 and r.json()["status"] == "no_data"
    assert client.get("/api/livez").json() == {"ok": True}


def test_health_ok_then_stale(settings: Settings, conn: sqlite3.Connection) -> None:
    client = TestClient(create_app(settings))
    add_run(conn, datetime.now(UTC) - timedelta(hours=13))
    assert client.get("/api/health").json()["status"] == "stale"
    add_run(conn, datetime.now(UTC) - timedelta(minutes=5), status="partial")
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok"


def test_failed_runs_do_not_count(settings: Settings, conn: sqlite3.Connection) -> None:
    add_run(conn, datetime.now(UTC), status="failed")
    assert TestClient(create_app(settings)).get("/api/health").status_code == 503


def test_spa_fallback_and_static_files(settings: Settings, tmp_path: Path) -> None:
    static = tmp_path / "static"
    (static / "assets").mkdir(parents=True)
    (static / "index.html").write_text("<html>app</html>")
    (static / "assets" / "app.js").write_text("js")
    client = TestClient(create_app(settings.model_copy(update={"static_dir": static})))
    assert client.get("/").text == "<html>app</html>"
    assert client.get("/location/crystal").text == "<html>app</html>"
    assert client.get("/assets/app.js").text == "js"
    assert client.get("/api/nope").status_code == 404
    assert client.get("/../secret").text == "<html>app</html>"


def test_the_page_and_its_files_are_checked_not_sent_again(
    settings: Settings, tmp_path: Path
) -> None:
    static = tmp_path / "static"
    (static / "_app" / "immutable").mkdir(parents=True)
    (static / "index.html").write_text("<html><script>one()</script></html>")
    (static / "manifest.webmanifest").write_text("{}")
    (static / "_app" / "immutable" / "a1.js").write_text("js")
    client = TestClient(create_app(settings.model_copy(update={"static_dir": static})))
    for path in ("/", "/location/crystal", "/manifest.webmanifest"):
        first = client.get(path)
        assert first.headers["cache-control"] == "no-cache"
        again = client.get(path, headers={"if-none-match": f"W/{first.headers['etag']}"})
        assert again.status_code == 304 and again.content == b""
        assert again.headers["cache-control"] == "no-cache"
    assert "immutable" in client.get("/_app/immutable/a1.js").headers["cache-control"]

    # A new build under a running server: the new page, allowed to run its own script.
    old = client.get("/").headers
    (static / "index.html").write_text("<html><script>another()</script></html>")
    new = client.get("/", headers={"if-none-match": old["etag"]})
    assert new.status_code == 200 and "another()" in new.text
    policies = old["content-security-policy"], new.headers["content-security-policy"]
    assert policies[0] != policies[1]
    assert policies[1] == content_security_policy(inline_script_hashes(static / "index.html"))
    assert len(new.headers.get_list("content-security-policy")) == 1


def test_security_headers_and_inline_script_hash(settings: Settings, tmp_path: Path) -> None:
    import base64
    import hashlib

    static = tmp_path / "static"
    (static / "_app" / "immutable").mkdir(parents=True)
    boot = "start({ base: '' });"
    (static / "index.html").write_text(f"<html><script>{boot}</script><script src=x.js></script>")
    (static / "_app" / "immutable" / "a1.js").write_text("js")
    client = TestClient(create_app(settings.model_copy(update={"static_dir": static})))
    r = client.get("/")
    csp = r.headers["content-security-policy"]
    digest = base64.b64encode(hashlib.sha256(boot.encode()).digest()).decode()
    assert f"'sha256-{digest}'" in csp and "'unsafe-inline'" not in csp.split("style-src")[0]
    assert "frame-ancestors 'none'" in csp
    frames = csp.split("frame-src")[1].split(";")[0]
    assert "https://www.youtube-nocookie.com" in frames and "https://player.brownrice.com" in frames
    assert "https://tiles.mapterhorn.com" in csp.split("connect-src")[1].split(";")[0]
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["cache-control"] == "no-cache"
    assert "strict-transport-security" not in r.headers  # dev
    assert "immutable" in client.get("/_app/immutable/a1.js").headers["cache-control"]
    assert client.get("/api/livez").headers["x-frame-options"] == "DENY"


def test_production_hides_api_docs_and_sends_hsts(settings: Settings) -> None:
    dev = TestClient(create_app(settings))
    assert dev.get("/api/docs").status_code == 200
    prod = TestClient(create_app(settings.model_copy(update={"env": "prod"})))
    assert prod.get("/api/docs").status_code == 404
    assert prod.get("/api/openapi.json").status_code == 404
    assert "max-age" in prod.get("/api/livez").headers["strict-transport-security"]


def test_meta_reports_version_and_thresholds(settings: Settings) -> None:
    from snowwatch import __version__

    s = settings.model_copy(update={"git_commit": "abc1234"})
    body = TestClient(create_app(s)).get("/api/meta").json()
    assert body["version"] == __version__ and body["commit"] == "abc1234"
    assert body["powder_cm"] == 15 and body["storm_cm"] == 30
    assert body["open_meteo_daily_budget"] == 10_000
    assert body["hazard_index"] is True
    off = s.model_copy(update={"hazard_index": "off"})
    assert TestClient(create_app(off)).get("/api/meta").json()["hazard_index"] is False


def test_requests_get_an_id(settings: Settings) -> None:
    client = TestClient(create_app(settings))
    assert len(client.get("/api/livez").headers["x-request-id"]) == 12
    assert (
        client.get("/api/livez", headers={"X-Request-ID": "abc"}).headers["x-request-id"] == "abc"
    )


def test_a_request_dropped_before_its_answer_is_not_an_error(
    settings: Settings, tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    """A browser that cancels a request (a page closed mid-load) is not a server failure.
    A file answer then sends nothing at all; the access log notes it at DEBUG, and nothing
    is raised or logged as an error."""
    static = tmp_path / "static"
    static.mkdir()
    (static / "index.html").write_text("<html>app</html>")
    (static / "icon.svg").write_text("<svg/>")
    app = create_app(settings.model_copy(update={"static_dir": static}))
    sent: list[dict[str, Any]] = []

    async def receive() -> dict[str, Any]:
        return {"type": "http.disconnect"}  # the client is already gone

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {
        "type": "http",
        "asgi": {"version": "3.0", "spec_version": "2.3"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": "/icon.svg",
        "raw_path": b"/icon.svg",
        "query_string": b"",
        "root_path": "",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
    }
    with caplog.at_level(logging.DEBUG, logger="snowwatch.access"):
        anyio.run(app, scope, receive, send)
    assert sent == []
    assert not [r for r in caplog.records if r.levelno >= logging.WARNING]
    assert any("went away" in r.getMessage() for r in caplog.records)
