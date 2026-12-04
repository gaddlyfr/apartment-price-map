"""Helpers to build small listing frames for tests."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pandas as pd

_DEFAULTS: dict[str, Any] = {
    "source": "test",
    "price_pln": 500_000.0,
    "area_m2": 50.0,
    "rooms": 2,
    "floor": 1,
    "build_year": 2000,
    "market": "secondary",
    "district_raw": None,
    "lat": None,
    "lon": None,
    "district": None,
}


def make_listings(rows: list[dict[str, Any]]) -> pd.DataFrame:
    records = []
    for i, row in enumerate(rows):
        record = {**_DEFAULTS, "listing_id": str(i), **row}
        record.setdefault("url", f"https://example.com/{record['listing_id']}")
        record.setdefault("price_per_m2", record["price_pln"] / record["area_m2"])
        record.setdefault("scraped_at", datetime(2026, 1, 1, tzinfo=UTC))
        records.append(record)
    return pd.DataFrame(records)
