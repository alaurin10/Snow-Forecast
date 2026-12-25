"""Whose request it is, for the rate limits and the sign-in lockout (TRUSTED_PROXY)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest
from fastapi import Request
from pydantic import ValidationError

from snowwatch.api.ratelimit import client_key
from snowwatch.settings import Settings

TUNNEL = "192.168.1.20"


def key(trusted: Any, peer: str, **headers: str) -> str:
    app = SimpleNamespace(state=SimpleNamespace(settings=Settings(trusted_proxy=trusted)))
    raw = [(k.replace("_", "-").encode(), v.encode()) for k, v in headers.items()]
    return client_key(Request({"type": "http", "app": app, "client": (peer, 1), "headers": raw}))


def test_off_ignores_the_headers() -> None:
    for off in ("0", "", "false", False):
        sent = {"cf_connecting_ip": "1.1.1.1", "x_forwarded_for": "2.2.2.2"}
        assert key(off, "9.9.9.9", **sent) == "9.9.9.9"


def test_on_reads_what_the_proxy_added() -> None:
    for on in ("1", "true", True):
        assert key(on, TUNNEL, cf_connecting_ip="1.1.1.1", x_forwarded_for="1.1.1.1") == "1.1.1.1"
        # The first address is the visitor's own invention, the last the proxy's.
        assert key(on, TUNNEL, x_forwarded_for="6.6.6.6, 1.1.1.1") == "1.1.1.1"
        assert key(on, TUNNEL) == TUNNEL


def test_an_address_believes_only_that_machine() -> None:
    made_up = {"cf_connecting_ip": "6.6.6.6", "x_forwarded_for": "6.6.6.6"}
    assert key(TUNNEL, "192.168.1.77", **made_up) == "192.168.1.77"
    assert key(TUNNEL, TUNNEL, x_forwarded_for="6.6.6.6, 1.1.1.1") == "1.1.1.1"
    # Only X-Forwarded-For: a plain proxy passes on a visitor's CF-Connecting-IP.
    assert key(TUNNEL, TUNNEL, cf_connecting_ip="6.6.6.6", x_forwarded_for="1.1.1.1") == "1.1.1.1"
    assert key(TUNNEL, f"::ffff:{TUNNEL}", x_forwarded_for="1.1.1.1") == "1.1.1.1"
    assert key(TUNNEL, TUNNEL) == TUNNEL


def test_several_proxies_and_networks() -> None:
    both = "10.0.0.0/8, 2001:db8::1"
    assert key(both, "10.1.2.3", x_forwarded_for="6.6.6.6, 1.1.1.1, 2001:db8::1") == "1.1.1.1"
    assert key(both, "2001:db8::2", x_forwarded_for="1.1.1.1") == "2001:db8::2"


def test_a_typo_stops_the_app() -> None:
    with pytest.raises(ValidationError, match=r"192\.168\.1\.300"):
        Settings(trusted_proxy="192.168.1.300")
