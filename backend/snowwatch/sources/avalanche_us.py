"""US avalanche forecasts from the National Avalanche Center's public API (avalanche.org).

Terms: danger ratings must be shown as published and expired on time, and their
intent must not be changed.
"""

from __future__ import annotations

from snowwatch.sources.base import Request

BASE = "https://api.avalanche.org/v2/public"
SOURCE = "avalanche-us"


def map_layer_request() -> Request:
    return Request("avalanche_us_map_layer", SOURCE, f"{BASE}/products/map-layer")


def product_request(center_id: str, zone_id: str) -> Request:
    return Request(
        "avalanche_us_product",
        SOURCE,
        f"{BASE}/product",
        {"type": "forecast", "center_id": center_id, "zone_id": zone_id},
    )


def products_request(center_id: str, date_start: str, date_end: str) -> Request:
    """The center's products published between two dates (YYYY-MM-DD): the archive."""
    return Request(
        "avalanche_us_products",
        SOURCE,
        f"{BASE}/products",
        {"avalanche_center_id": center_id, "date_start": date_start, "date_end": date_end},
    )


def product_by_id_request(product_id: str) -> Request:
    return Request("avalanche_us_product_id", SOURCE, f"{BASE}/product/{product_id}")
