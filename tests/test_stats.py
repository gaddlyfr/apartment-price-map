from __future__ import annotations

import pytest

from apartment_price_map.processing.stats import city_summary, compute_district_stats

from .factories import make_listings


def _frame() -> object:
    rows = [{"district": "A", "price_pln": p * 50, "area_m2": 50.0} for p in (8_000, 9_000, 10_000)]
    rows += [{"district": "B", "price_pln": 12_000 * 40, "area_m2": 40.0}]
    rows += [{"district": None, "price_pln": 99_000 * 10, "area_m2": 10.0}]
    return make_listings(rows)


def test_stats_values() -> None:
    stats = compute_district_stats(_frame(), ["A", "B", "C"], min_listings=2)  # type: ignore[arg-type]
    by = stats.set_index("district")
    assert by.loc["A", "listings_count"] == 3
    assert by.loc["A", "median_price_per_m2"] == 9_000
    assert by.loc["A", "mean_price_per_m2"] == 9_000
    assert by.loc["A", "p25"] == 8_500
    assert by.loc["A", "p75"] == 9_500
    assert by.loc["A", "median_area_m2"] == 50
    assert bool(by.loc["A", "enough_data"])
    assert not bool(by.loc["B", "enough_data"])
    assert by.loc["C", "listings_count"] == 0
    assert not bool(by.loc["C", "enough_data"])


def test_stats_sorted_reliable_first_by_median() -> None:
    stats = compute_district_stats(_frame(), ["A", "B", "C"], min_listings=1)  # type: ignore[arg-type]
    assert stats["district"].tolist() == ["B", "A", "C"]


def test_stats_without_district_list_only_observed() -> None:
    stats = compute_district_stats(_frame())  # type: ignore[arg-type]
    assert set(stats["district"]) == {"A", "B"}


def test_city_summary() -> None:
    summary = city_summary(make_listings([{"price_pln": 400_000.0}, {"price_pln": 600_000.0}]))
    assert summary["listings_count"] == 2
    assert summary["median_price_per_m2"] == pytest.approx(10_000)
