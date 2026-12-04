"""Validation, deduplication and outlier removal for listing tables."""

from __future__ import annotations

import logging
from typing import Any, Literal

import numpy as np
import pandas as pd
from pydantic import ValidationError

from apartment_price_map.models import Listing

log = logging.getLogger(__name__)

LISTING_COLUMNS: list[str] = list(Listing.model_fields)

# ~100 m at Polish latitudes; used to decide that two listings describe the same flat.
_LOCATION_DECIMALS = 3


_FLOAT_COLUMNS = ("price_pln", "area_m2", "price_per_m2", "lat", "lon")
_INT_COLUMNS = ("rooms", "floor", "build_year")


def coerce_listing_dtypes(df: pd.DataFrame) -> pd.DataFrame:
    """Give listing columns consistent dtypes (floats, nullable ints, UTC timestamps)."""
    out = df.copy()
    for col in _FLOAT_COLUMNS:
        if col in out:
            out[col] = pd.to_numeric(out[col], errors="coerce").astype(float)
    for col in _INT_COLUMNS:
        if col in out:
            out[col] = pd.to_numeric(out[col], errors="coerce").astype("Int64")
    if "scraped_at" in out:
        out["scraped_at"] = pd.to_datetime(out["scraped_at"], utc=True, format="ISO8601")
    return out


def _none_if_nan(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and np.isnan(value):
        return None
    if value is pd.NaT:
        return None
    return value


def validate_listings(
    df: pd.DataFrame,
    *,
    min_area_m2: float | None = None,
    max_area_m2: float | None = None,
    min_price_per_m2: float | None = None,
    max_price_per_m2: float | None = None,
) -> pd.DataFrame:
    """Validate each row with :class:`Listing` and apply optional tighter ranges.

    Invalid rows are dropped and logged; the program never crashes on bad data.
    """
    valid: list[dict[str, Any]] = []
    rejected = 0
    for raw in df.reindex(columns=LISTING_COLUMNS).to_dict("records"):
        record = {key: _none_if_nan(value) for key, value in raw.items()}
        try:
            listing = Listing.model_validate(record)
        except ValidationError as exc:
            rejected += 1
            log.debug("Rejected listing %s: %s", record.get("listing_id"), exc.errors()[0]["msg"])
            continue
        if not _within(listing.area_m2, min_area_m2, max_area_m2) or not _within(
            listing.price_per_m2, min_price_per_m2, max_price_per_m2
        ):
            rejected += 1
            log.debug("Rejected listing %s: outside configured ranges", listing.listing_id)
            continue
        valid.append(listing.model_dump())
    if rejected:
        log.info("Validation rejected %d of %d listings", rejected, len(df))
    return coerce_listing_dtypes(pd.DataFrame(valid, columns=LISTING_COLUMNS))


def _within(value: float, low: float | None, high: float | None) -> bool:
    return (low is None or value >= low) and (high is None or value <= high)


def deduplicate(df: pd.DataFrame) -> pd.DataFrame:
    """Remove duplicate listings.

    1. Same ``(source, listing_id)``: keep the most recently scraped row.
    2. Heuristic cross-listing duplicates: identical price, area and location (coordinates
       rounded to ~100 m, or the raw district name when coordinates are missing). This catches
       the same flat advertised by several agencies or re-posted under a new id.
    """
    if df.empty:
        return df
    before = len(df)
    out = (
        coerce_listing_dtypes(df)
        .sort_values("scraped_at", ascending=False)
        .drop_duplicates(subset=["source", "listing_id"], keep="first")
        .copy()
    )
    by_id = before - len(out)

    location = np.where(
        out["lat"].notna() & out["lon"].notna(),
        out["lat"].round(_LOCATION_DECIMALS).astype(str)
        + ","
        + out["lon"].round(_LOCATION_DECIMALS).astype(str),
        out["district_raw"].fillna("").str.lower(),
    )
    out["_location_key"] = location
    has_location = out["_location_key"] != ""
    heuristic_dupes = has_location & out.duplicated(
        subset=["price_pln", "area_m2", "_location_key"], keep="first"
    )
    out = out.loc[~heuristic_dupes].drop(columns="_location_key")
    log.info(
        "Deduplication removed %d rows (%d same id, %d heuristic)",
        before - len(out),
        by_id,
        int(heuristic_dupes.sum()),
    )
    return out.sort_index().reset_index(drop=True)


def remove_outliers(
    df: pd.DataFrame,
    *,
    method: Literal["iqr", "percentile"] = "iqr",
    iqr_k: float = 1.5,
    low_pct: float = 0.01,
    high_pct: float = 0.99,
    group_col: str = "district",
    min_group_size: int = 8,
) -> pd.DataFrame:
    """Drop extreme ``price_per_m2`` values.

    - ``iqr``: per group (district), keep values within ``[Q1 - k*IQR, Q3 + k*IQR]``.
      Groups smaller than ``min_group_size`` (and rows without a district) are checked
      against city-wide bounds instead, since quartiles of a tiny sample are meaningless.
    - ``percentile``: keep values between the global ``low_pct`` and ``high_pct`` quantiles.
    """
    if df.empty:
        return df
    prices = df["price_per_m2"]
    if method == "percentile":
        low, high = prices.quantile(low_pct), prices.quantile(high_pct)
        mask = prices.between(low, high)
    elif method == "iqr":
        g_low, g_high = _iqr_bounds(prices, iqr_k)
        groups = df[group_col] if group_col in df.columns else pd.Series(None, index=df.index)
        sizes = groups.map(groups.value_counts())
        grouped = prices.groupby(groups)
        q1 = grouped.transform(lambda s: s.quantile(0.25)).reindex(df.index)
        q3 = grouped.transform(lambda s: s.quantile(0.75)).reindex(df.index)
        iqr = q3 - q1
        use_group = groups.notna() & (sizes >= min_group_size)
        lower = np.where(use_group, q1 - iqr_k * iqr, g_low)
        upper = np.where(use_group, q3 + iqr_k * iqr, g_high)
        mask = (prices >= lower) & (prices <= upper)
    else:  # pragma: no cover - guarded by the Literal type and settings pattern
        raise ValueError(f"Unknown outlier method: {method}")
    removed = int((~mask).sum())
    log.info("Outlier removal (%s) dropped %d of %d listings", method, removed, len(df))
    return df.loc[mask].reset_index(drop=True)


def _iqr_bounds(values: pd.Series, k: float) -> tuple[float, float]:
    q1, q3 = float(values.quantile(0.25)), float(values.quantile(0.75))
    iqr = q3 - q1
    return q1 - k * iqr, q3 + k * iqr
