from __future__ import annotations

from datetime import UTC, datetime

import pandas as pd

from apartment_price_map.processing.cleaning import (
    deduplicate,
    remove_outliers,
    validate_listings,
)

from .factories import make_listings


def test_validate_drops_invalid_rows_without_crashing() -> None:
    df = make_listings(
        [
            {},
            {"price_pln": -1.0},
            {"area_m2": 3.0},
            {"price_pln": float("nan")},
            {"market": "auction"},
        ]
    )
    out = validate_listings(df)
    assert out["listing_id"].tolist() == ["0"]


def test_validate_applies_configured_ranges() -> None:
    df = make_listings([{"area_m2": 40.0}, {"area_m2": 200.0, "price_pln": 2_000_000.0}])
    out = validate_listings(df, max_area_m2=150)
    assert out["listing_id"].tolist() == ["0"]


def test_validate_computes_missing_price_per_m2() -> None:
    df = make_listings([{"price_per_m2": float("nan")}])
    assert validate_listings(df)["price_per_m2"].iloc[0] == 10_000


def test_dedup_same_id_keeps_latest() -> None:
    df = make_listings(
        [
            {
                "listing_id": "a",
                "price_pln": 500_000.0,
                "scraped_at": datetime(2026, 1, 1, tzinfo=UTC),
            },
            {
                "listing_id": "a",
                "price_pln": 480_000.0,
                "scraped_at": datetime(2026, 2, 1, tzinfo=UTC),
            },
            {"listing_id": "b", "price_pln": 300_000.0, "area_m2": 35.0},
        ]
    )
    out = deduplicate(df)
    assert sorted(out["listing_id"]) == ["a", "b"]
    assert out.set_index("listing_id").loc["a", "price_pln"] == 480_000


def test_dedup_heuristic_same_price_area_location() -> None:
    df = make_listings(
        [
            {"listing_id": "a", "lat": 53.13001, "lon": 23.16001},
            {"listing_id": "b", "lat": 53.13004, "lon": 23.16003},  # ~5 m away -> duplicate
            {"listing_id": "c", "lat": 53.20000, "lon": 23.16000},  # different place
            {"listing_id": "d", "district_raw": "Centrum"},
            {"listing_id": "e", "district_raw": "centrum"},  # same flat, no coords
            {"listing_id": "f"},  # no location at all: never a heuristic duplicate
            {"listing_id": "g"},
        ]
    )
    out = deduplicate(df)
    assert sorted(out["listing_id"]) == ["a", "c", "d", "f", "g"]


def test_dedup_empty_frame() -> None:
    assert deduplicate(pd.DataFrame()).empty


def _prices(district: str, values: list[float]) -> list[dict[str, object]]:
    return [{"district": district, "price_pln": v * 50, "area_m2": 50.0} for v in values]


def test_iqr_outliers_per_district() -> None:
    cheap = [5_000.0, 5_100, 5_200, 5_300, 5_400, 5_500, 5_600, 5_700, 20_000]
    pricey = [15_000.0, 15_500, 16_000, 16_500, 17_000, 17_500, 18_000, 18_500, 5_200]
    df = make_listings(_prices("A", cheap) + _prices("B", pricey))
    out = remove_outliers(df, method="iqr", iqr_k=1.5)
    kept = set(zip(out["district"], out["price_per_m2"], strict=True))
    # 5 200 is normal in A but an outlier in B; 20 000 is the opposite.
    assert ("A", 5_200) in kept
    assert ("B", 5_200) not in kept
    assert ("A", 20_000) not in kept
    assert len(out) == len(df) - 2


def test_iqr_small_groups_use_global_bounds() -> None:
    values = [10_000.0, 10_100, 10_200, 10_300, 9_900, 9_800, 10_050, 9_950]
    df = make_listings(_prices("Big", values) + _prices("Tiny", [10_000.0, 40_000.0]))
    out = remove_outliers(df, method="iqr", min_group_size=5)
    assert 40_000 not in out["price_per_m2"].tolist()
    assert (out["district"] == "Tiny").sum() == 1


def test_percentile_outliers() -> None:
    values = [float(v) for v in range(5_000, 15_000, 100)]  # 100 values
    df = make_listings(_prices("A", values))
    out = remove_outliers(df, method="percentile", low_pct=0.05, high_pct=0.95)
    assert out["price_per_m2"].min() >= 5_495
    assert out["price_per_m2"].max() <= 14_405
    assert 85 <= len(out) <= 92
