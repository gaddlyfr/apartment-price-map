from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pandas as pd
import pytest

from apartment_price_map.geo.districts import load_districts
from apartment_price_map.models import Listing
from apartment_price_map.sample import generate_sample_listings, write_sample

from .conftest import SAMPLE_DISTRICTS


@pytest.fixture(scope="module")
def districts() -> gpd.GeoDataFrame:
    return load_districts(SAMPLE_DISTRICTS)


@pytest.fixture(scope="module")
def sample(districts: gpd.GeoDataFrame) -> pd.DataFrame:
    return generate_sample_listings(districts, n=400, seed=1)


def test_size_and_determinism(districts: gpd.GeoDataFrame, sample: pd.DataFrame) -> None:
    assert len(sample) == 400
    again = generate_sample_listings(districts, n=400, seed=1)
    pd.testing.assert_frame_equal(sample, again)


def test_contains_messy_cases(sample: pd.DataFrame) -> None:
    assert sample["listing_id"].duplicated().sum() >= 1
    with_coords = sample["lat"].notna().mean()
    assert 0.75 < with_coords < 0.95
    name_only = sample["lat"].isna() & sample["district_raw"].notna()
    assert name_only.sum() > 0


def test_points_lie_in_their_district(districts: gpd.GeoDataFrame, sample: pd.DataFrame) -> None:
    located = sample.dropna(subset=["lat", "lon"])
    polygons = districts.set_index("district").geometry
    points = gpd.points_from_xy(located["lon"], located["lat"])
    for point, district in zip(points, located["true_district"], strict=True):
        assert polygons[district].buffer(1e-9).contains(point)


def test_most_rows_are_valid_listings(sample: pd.DataFrame) -> None:
    columns = list(Listing.model_fields)
    records = sample[columns].astype(object).where(sample[columns].notna(), None)
    valid = 0
    for record in records.to_dict("records"):
        try:
            Listing.model_validate(record)
            valid += 1
        except ValueError:
            pass
    assert valid / len(sample) > 0.97


def test_write_sample(tmp_path: Path) -> None:
    out = tmp_path / "listings.csv"
    write_sample(SAMPLE_DISTRICTS, out, n=50, seed=3)
    df = pd.read_csv(out)
    assert len(df) == 50
    assert "true_district" not in df.columns
