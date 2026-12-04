"""Phone and desktop alerts through the W3C Web Push API.

The browser subscribes with our VAPID public key and hands us an endpoint at its
push service (Google, Apple or Mozilla). We encrypt a small JSON payload for
that subscription and POST it there; the service worker shows it. Push is off
until VAPID_PUBLIC_KEY and VAPID_PRIVATE_KEY are set (`snowwatch push keys`).

This module keeps the subscriptions and sends. What a device hears, and when, is
the daily briefing's business (`snowwatch/briefing.py`): at most one message a
day, at the time the device chose.
"""

from __future__ import annotations

import base64
import json
import logging
import re
import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator

from snowwatch.settings import Settings
from snowwatch.store.db import utcnow_iso

log = logging.getLogger("snowwatch.push")

ALERT_TYPES = ("powder_day", "storm_incoming", "wind_hold", "freezing_rain", "avalanche_danger")
DEFAULT_TYPES = ["powder_day", "storm_incoming"]
DEFAULT_SEND_AT = "18:00"  # the evening before: time to plan tomorrow
MAX_FAILURES = 5
_HHMM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")

# The browsers' own push services. The server POSTs to a subscription's endpoint,
# so only these hosts are accepted: anything else would let a visitor make the
# server send requests wherever they like.
PUSH_HOSTS = frozenset(
    {
        "fcm.googleapis.com",  # Chrome, Edge, Android
        "android.googleapis.com",
        "updates.push.services.mozilla.com",  # Firefox
        "web.push.apple.com",  # Safari, iOS
    }
)
PUSH_HOST_SUFFIXES = (".push.apple.com", ".notify.windows.com", ".push.services.mozilla.com")


def is_push_service(endpoint: str) -> bool:
    try:
        u = urlsplit(endpoint)
        port = u.port
    except ValueError:
        return False
    host = (u.hostname or "").lower()
    return (
        u.scheme == "https"
        and port is None
        and not u.username
        and (host in PUSH_HOSTS or host.endswith(PUSH_HOST_SUFFIXES))
    )


class SubscriptionKeys(BaseModel):
    p256dh: str = Field(min_length=1, max_length=200)
    auth: str = Field(min_length=1, max_length=100)


class PushSubscription(BaseModel):
    """What `PushManager.subscribe()` returns (its toJSON())."""

    endpoint: str = Field(max_length=1000)
    keys: SubscriptionKeys

    @field_validator("endpoint")
    @classmethod
    def _push_service(cls, v: str) -> str:
        if not is_push_service(v):
            raise ValueError("not a browser push service address")
        return v


class Endpoint(BaseModel):
    """Identifies a subscription without its keys (unsubscribe, test, prefs)."""

    endpoint: str = Field(max_length=1000)


Units = Literal["imperial", "metric"]


class AlertPrefs(BaseModel):
    locations: list[Annotated[str, Field(max_length=40)]] = Field(default=[], max_length=100)
    types: list[Annotated[str, Field(max_length=40)]] = Field(
        default=DEFAULT_TYPES, max_length=len(ALERT_TYPES)
    )
    units: Units = "imperial"
    # The device's time zone (the browser's), for when its briefing comes. None: the
    # time zone of the first location it follows.
    tz: str | None = Field(default=None, max_length=64)
    send_at: str = DEFAULT_SEND_AT  # local "HH:MM"
    # The smallest powder day worth a message (cm). None, or less than the server's
    # flags.powder_cm, means the server's.
    min_cm: float | None = Field(default=None, ge=0, le=200)

    @field_validator("tz")
    @classmethod
    def _known_zone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        try:
            ZoneInfo(v)
        except (ZoneInfoNotFoundError, ValueError) as e:
            raise ValueError("not a known time zone") from e
        return v

    @field_validator("send_at")
    @classmethod
    def _clock_time(cls, v: str) -> str:
        if not _HHMM.match(v):
            raise ValueError("a time like 18:00")
        return v


class SubscribeIn(AlertPrefs):
    subscription: PushSubscription


class SubscriptionLimitError(Exception):
    """The server already holds as many subscriptions as it allows."""


class PushOut(BaseModel):
    ok: bool
    sent: int = 0
    detail: str | None = None


# --- keys --------------------------------------------------------------------


def _b64(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def generate_keys() -> tuple[str, str]:
    """A new VAPID key pair: (public key for the browser, private key), base64url."""
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from py_vapid import Vapid01

    v = Vapid01()
    v.generate_keys()
    raw = v.private_key.private_numbers().private_value.to_bytes(32, "big")
    public = v.public_key.public_bytes(Encoding.X962, PublicFormat.UncompressedPoint)
    return _b64(public), _b64(raw)


def contact(settings: Settings) -> str:
    """The VAPID "sub" claim: how a push service can reach the sender (an email)."""
    for candidate in [settings.contact_email, settings.nws_contact]:
        if candidate and "@" in candidate and " " not in candidate.strip():
            return f"mailto:{candidate.strip()}"
    return "mailto:snowwatch@example.com"


def enabled(settings: Settings) -> bool:
    return bool(settings.vapid_public_key and settings.vapid_private_key)


# --- subscriptions -------------------------------------------------------------


def subscribe(conn: sqlite3.Connection, body: SubscribeIn, *, max_subs: int = 500) -> None:
    types = [t for t in body.types if t in ALERT_TYPES] or DEFAULT_TYPES
    with conn:
        known = conn.execute(
            "SELECT 1 FROM push_subs WHERE endpoint = ?", (body.subscription.endpoint,)
        ).fetchone()
        if not known:
            count = conn.execute("SELECT COUNT(*) FROM push_subs").fetchone()[0]
            if count >= max_subs:
                raise SubscriptionLimitError
        conn.execute(
            "INSERT INTO push_subs (endpoint, keys_json, units, locations_json, "
            "types_json, tz, send_at, min_cm, created_at, fail_count) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 0) "
            "ON CONFLICT (endpoint) DO UPDATE SET keys_json = excluded.keys_json, "
            "units = excluded.units, "
            "locations_json = excluded.locations_json, types_json = excluded.types_json, "
            "tz = excluded.tz, send_at = excluded.send_at, min_cm = excluded.min_cm, "
            "fail_count = 0",
            (
                body.subscription.endpoint,
                body.subscription.keys.model_dump_json(),
                body.units,
                json.dumps(body.locations),
                json.dumps(types),
                body.tz,
                body.send_at,
                body.min_cm,
                utcnow_iso(),
            ),
        )


def prefs(conn: sqlite3.Connection, endpoint: str) -> AlertPrefs | None:
    """What a subscription asked for, so the Alerts card can show it."""
    row = conn.execute("SELECT * FROM push_subs WHERE endpoint = ?", (endpoint,)).fetchone()
    if row is None:
        return None
    return AlertPrefs(
        locations=json.loads(row["locations_json"]),
        types=json.loads(row["types_json"]),
        units=row["units"],
        tz=row["tz"],
        send_at=row["send_at"],
        min_cm=row["min_cm"],
    )


def unsubscribe(conn: sqlite3.Connection, endpoint: str) -> bool:
    with conn:
        return conn.execute("DELETE FROM push_subs WHERE endpoint = ?", (endpoint,)).rowcount > 0


@dataclass
class Sub:
    endpoint: str
    keys: dict[str, str]
    units: str
    locations: list[str]
    types: list[str]
    tz: str | None = None
    send_at: str = DEFAULT_SEND_AT
    min_cm: float | None = None
    last_briefing_on: str | None = None


def subscriptions(conn: sqlite3.Connection) -> list[Sub]:
    return [
        Sub(
            endpoint=r["endpoint"],
            keys=json.loads(r["keys_json"]),
            units=r["units"],
            locations=json.loads(r["locations_json"]),
            types=json.loads(r["types_json"]),
            tz=r["tz"],
            send_at=r["send_at"],
            min_cm=r["min_cm"],
            last_briefing_on=r["last_briefing_on"],
        )
        for r in conn.execute("SELECT * FROM push_subs ORDER BY created_at, endpoint")
    ]


# --- sending -------------------------------------------------------------------

# (subscription info, JSON payload, private key, claims) -> HTTP status from the push service
Sender = Callable[[Mapping[str, Any], str, str, dict[str, str]], int]


def webpush_sender(info: Mapping[str, Any], data: str, key: str, claims: dict[str, str]) -> int:
    from pywebpush import WebPushException, webpush

    try:
        resp = webpush(
            subscription_info=dict(info),
            data=data,
            vapid_private_key=key,
            vapid_claims=dict(claims),
            ttl=12 * 3600,
            timeout=10,
        )
    except WebPushException as e:
        return e.response.status_code if e.response is not None else 0
    return int(getattr(resp, "status_code", 201))


def send(
    conn: sqlite3.Connection,
    settings: Settings,
    sub: Sub,
    payload: Mapping[str, str],
    sender: Sender = webpush_sender,
) -> bool:
    """Send one notification. Gone subscriptions are removed; repeated failures too."""
    claims = {"sub": contact(settings)}
    info = {"endpoint": sub.endpoint, "keys": sub.keys}
    try:
        status = sender(info, json.dumps(payload), settings.vapid_private_key, claims)
    except Exception as e:  # a push problem must never break a run
        log.warning("push to %s failed: %s", sub.endpoint[:40], e)
        status = 0
    with conn:
        if 200 <= status < 300:
            conn.execute(
                "UPDATE push_subs SET last_ok_at = ?, fail_count = 0 WHERE endpoint = ?",
                (utcnow_iso(), sub.endpoint),
            )
            return True
        if status in (404, 410):  # the browser unsubscribed or the subscription expired
            conn.execute("DELETE FROM push_subs WHERE endpoint = ?", (sub.endpoint,))
            return False
        conn.execute(
            "UPDATE push_subs SET fail_count = fail_count + 1 WHERE endpoint = ?", (sub.endpoint,)
        )
        conn.execute(
            "DELETE FROM push_subs WHERE endpoint = ? AND fail_count >= ?",
            (sub.endpoint, MAX_FAILURES),
        )
    return False
