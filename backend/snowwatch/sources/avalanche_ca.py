"""Avalanche Canada forecasts. Area ids change during the season, so zones are found by point."""

from __future__ import annotations

from snowwatch.sources.base import Request

BASE = "https://api.avalanche.ca/forecasts/en"
SOURCE = "avalanche-ca"


def areas_request(at: str | None = None) -> Request:
    """The forecast areas; `at` (UTC ISO): as they were then."""
    return Request("avalanche_ca_areas", SOURCE, f"{BASE}/areas", {"date": at} if at else {})


def products_request(at: str | None = None) -> Request:
    """The forecasts; `at` (UTC ISO): those in force then, the archive."""
    return Request("avalanche_ca_products", SOURCE, f"{BASE}/products", {"date": at} if at else {})
