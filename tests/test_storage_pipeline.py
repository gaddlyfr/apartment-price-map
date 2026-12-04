from __future__ import annotations

from pathlib import Path

import pytest

from apartment_price_map import storage
from apartment_price_map.config import Settings
from apartment_price_map.models import Listing
from apartment_price_map.pipeline import load_processed, run_processing

from .conftest import REPO_ROOT


def _listing(listing_id: str, price: float) -> Listing:
    return Listing(listing_id=listing_id, source="t", url="u", price_pln=price, area_m2=50, rooms=2)


def test_upsert_raw_listings(tmp_path: Path) -> None:
    db = tmp_path / "x.db"
    storage.upsert_raw_listings(db, [_listing("1", 500_000), _listing("2", 400_000)])
    storage.upsert_raw_listings(db, [_listing("1", 450_000)])
    df = storage.load_raw_listings(db).set_index("listing_id")
    assert len(df) == 2
    assert df.loc["1", "price_pln"] == 450_000
    assert df.loc["1", "price_per_m2"] == 9_000


def test_load_missing(tmp_path: Path) -> None:
    assert storage.load_raw_listings(tmp_path / "none.db").empty
    assert storage.load_table(tmp_path / "none.db", "x").empty


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    sample = tmp_path / "data" / "sample"
    sample.mkdir(parents=True)
    for name in ("listings.csv", "bialystok_districts.geojson"):
        (sample / name).write_bytes((REPO_ROOT / "data" / "sample" / name).read_bytes())
    # Pretend the city cache exists so that no download is attempted.
    geo = tmp_path / "data" / "geo"
    geo.mkdir()
    (geo / "bialystok_districts.geojson").write_bytes(
        (sample / "bialystok_districts.geojson").read_bytes()
    )
    return Settings(data_dir=tmp_path / "data", output_dir=tmp_path / "output")


def test_pipeline_on_sample(settings: Settings) -> None:
    result = run_processing(settings)
    assert result.dataset == "sample"
    assert 400 < len(result.listings) < 500
    assert result.listings["district"].notna().mean() > 0.9
    assert result.listings["listing_id"].is_unique
    stats = result.stats.set_index("district")
    assert len(stats) >= 28
    # Synthetic levels: Centrum should be clearly pricier than Starosielce.
    assert (
        stats.loc["Centrum", "median_price_per_m2"]
        > stats.loc["Starosielce", "median_price_per_m2"]
    )

    loaded = load_processed(settings)
    assert loaded is not None
    assert loaded.dataset == "sample"
    assert len(loaded.listings) == len(result.listings)
    assert not storage.load_table(settings.db_path, storage.STATS_TABLE).empty


def test_pipeline_prefers_scraped(settings: Settings) -> None:
    storage.upsert_raw_listings(settings.db_path, [_listing(str(i), 450_000) for i in range(3)])
    result = run_processing(settings, save=False)
    assert result.dataset == "scraped"


def test_pipeline_scraped_required(settings: Settings) -> None:
    with pytest.raises(FileNotFoundError):
        run_processing(settings, "scraped", save=False)
