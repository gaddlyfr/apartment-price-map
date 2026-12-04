from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd

from apartment_price_map.processing.stats import compute_district_stats
from apartment_price_map.viz.map import NO_DATA_COLOR, build_map, prepare_map_frame, save_map

from .factories import make_listings


def _listings() -> pd.DataFrame:
    rows = [
        {"district": "Alpha", "lat": 0.5, "lon": 0.5, "price_pln": p * 50, "area_m2": 50.0}
        for p in (8_000, 9_000, 10_000)
    ]
    rows.append({"district": "Beta", "lat": 0.5, "lon": 1.5, "price_pln": 600_000.0})
    return make_listings(rows)


def test_prepare_frame_flags_and_labels(toy_districts: gpd.GeoDataFrame) -> None:
    stats = compute_district_stats(_listings(), toy_districts["district"], min_listings=2)
    frame = prepare_map_frame(toy_districts, stats).set_index("district")
    assert frame.loc["Alpha", "median_label"] == "9 000 PLN/m²"
    assert frame.loc["Alpha", "range_label"] == "8 500 - 9 500 PLN/m²"
    assert frame.loc["Beta", "median_label"] == "not enough data"
    assert frame.loc["Gamma", "listings_count"] == 0
    assert not frame.loc["Gamma", "enough_data"]


def test_build_and_save_map(toy_districts: gpd.GeoDataFrame, tmp_path: Path) -> None:
    stats = compute_district_stats(_listings(), toy_districts["district"], min_listings=2)
    fmap = build_map(toy_districts, stats, _listings(), city="Toy City", dataset="sample")
    path = save_map(fmap, tmp_path / "out" / "map.html")
    html = path.read_text(encoding="utf-8")
    assert "Apartment prices in Toy City" in html
    assert "synthetic sample data" in html
    assert "Median asking price per m\\u00b2 (PLN)" in html
    assert NO_DATA_COLOR in html
    assert "Middle 50% (p25-p75)" in html
    assert "markerClusterGroup" in html


def test_build_map_without_any_data(toy_districts: gpd.GeoDataFrame) -> None:
    stats = compute_district_stats(pd.DataFrame(), toy_districts["district"])
    fmap = build_map(toy_districts, stats)
    assert "not enough data" in fmap.get_root().render()
