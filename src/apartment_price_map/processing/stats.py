"""Per-district price statistics."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import UTC, datetime

import pandas as pd

from apartment_price_map.models import DistrictStats

STATS_COLUMNS: list[str] = [*DistrictStats.model_fields, "enough_data"]


def compute_district_stats(
    listings: pd.DataFrame,
    districts: Iterable[str] | None = None,
    *,
    min_listings: int = 5,
    now: datetime | None = None,
) -> pd.DataFrame:
    """Aggregate ``price_per_m2`` per district.

    The median is the headline metric (robust to the remaining skew and outliers). Every name in
    ``districts`` gets a row, even with zero listings, so the map can show "not enough data".
    ``enough_data`` is ``False`` for districts with fewer than ``min_listings`` listings; their
    price metrics are still reported but should not be presented as reliable.
    """
    now = now or datetime.now(UTC)
    if listings.empty or "district" not in listings.columns:
        listings = pd.DataFrame(
            {"district": [], "price_per_m2": [], "area_m2": []}, dtype=float
        ).astype({"district": object})
    located = listings.dropna(subset=["district"])
    grouped = located.groupby("district")
    stats = pd.DataFrame(
        {
            "listings_count": grouped.size(),
            "median_price_per_m2": grouped["price_per_m2"].median(),
            "mean_price_per_m2": grouped["price_per_m2"].mean(),
            "p25": grouped["price_per_m2"].quantile(0.25),
            "p75": grouped["price_per_m2"].quantile(0.75),
            "median_area_m2": grouped["area_m2"].median(),
        }
    )
    if districts is not None:
        stats = stats.reindex(sorted(set(districts) | set(stats.index)))
    stats.index.name = "district"
    stats = stats.reset_index()
    stats["listings_count"] = stats["listings_count"].fillna(0).astype(int)
    for col in ("median_price_per_m2", "mean_price_per_m2", "p25", "p75", "median_area_m2"):
        stats[col] = stats[col].astype(float).round(2)
    stats["updated_at"] = now
    stats["enough_data"] = stats["listings_count"] >= min_listings
    return (
        stats[STATS_COLUMNS]
        .sort_values(["enough_data", "median_price_per_m2"], ascending=[False, False])
        .reset_index(drop=True)
    )


def city_summary(listings: pd.DataFrame) -> dict[str, float | int]:
    """Headline numbers for the whole city."""
    if listings.empty:
        return {"listings_count": 0}
    return {
        "listings_count": len(listings),
        "median_price_per_m2": round(float(listings["price_per_m2"].median()), 2),
        "median_price_pln": round(float(listings["price_pln"].median()), 2),
        "median_area_m2": round(float(listings["area_m2"].median()), 2),
    }
