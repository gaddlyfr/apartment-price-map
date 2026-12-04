"""Processing pipeline: raw listings -> clean, district-assigned listings -> statistics."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Literal, cast

import geopandas as gpd
import pandas as pd

from apartment_price_map import storage
from apartment_price_map.config import Settings
from apartment_price_map.geo.assign import Geocoder, assign_districts
from apartment_price_map.geo.districts import get_districts, load_districts
from apartment_price_map.processing.cleaning import deduplicate, remove_outliers, validate_listings
from apartment_price_map.processing.stats import compute_district_stats

log = logging.getLogger(__name__)

Dataset = Literal["auto", "sample", "scraped"]


@dataclass(frozen=True)
class ProcessResult:
    """Output of :func:`process_listings`."""

    listings: pd.DataFrame
    stats: pd.DataFrame
    dataset: str


def load_input(settings: Settings, dataset: Dataset = "auto") -> tuple[pd.DataFrame, str]:
    """Raw listings to process: scraped data if available (or requested), else the sample."""
    if dataset in ("auto", "scraped"):
        scraped = storage.load_raw_listings(settings.db_path)
        if not scraped.empty:
            return scraped, "scraped"
        if dataset == "scraped":
            raise FileNotFoundError(f"No scraped listings in {settings.db_path}; run `apm scrape`.")
        log.info("No scraped data found; falling back to the sample dataset.")
    if not settings.sample_listings_path.exists():
        raise FileNotFoundError(f"{settings.sample_listings_path} missing; run `apm sample`.")
    return pd.read_csv(settings.sample_listings_path), "sample"


def load_district_polygons(settings: Settings) -> gpd.GeoDataFrame:
    """District polygons for the configured city.

    Order: local cache -> bundled boundaries for this city (instant, offline) -> download.
    Use ``apm districts --refresh`` to fetch fresh boundaries from OpenStreetMap.
    """
    if not settings.districts_path.exists() and settings.sample_districts_path.exists():
        return load_districts(settings.sample_districts_path)
    return get_districts(
        settings.city,
        settings.districts_path,
        fallback_path=settings.sample_districts_path,
        user_agent=settings.nominatim_user_agent,
    )


def process_listings(
    raw: pd.DataFrame,
    districts: gpd.GeoDataFrame,
    settings: Settings,
    *,
    geocoder: Geocoder | None = None,
    dataset: str = "unknown",
) -> ProcessResult:
    """Validate -> deduplicate -> assign districts -> remove outliers -> aggregate."""
    listings = validate_listings(
        raw,
        min_area_m2=settings.min_area_m2,
        max_area_m2=settings.max_area_m2,
        min_price_per_m2=settings.min_price_per_m2,
        max_price_per_m2=settings.max_price_per_m2,
    )
    listings = deduplicate(listings)
    listings = assign_districts(listings, districts, geocoder=geocoder, city=settings.city)
    listings = remove_outliers(
        listings,
        method=cast(Literal["iqr", "percentile"], settings.outlier_method),
        iqr_k=settings.outlier_iqr_k,
        low_pct=settings.outlier_low_pct,
        high_pct=settings.outlier_high_pct,
    )
    stats = compute_district_stats(
        listings, districts["district"], min_listings=settings.min_listings_per_district
    )
    return ProcessResult(listings=listings, stats=stats, dataset=dataset)


def save_result(result: ProcessResult, settings: Settings) -> None:
    """Persist clean listings and statistics to SQLite and Parquet."""
    listings = result.listings.assign(dataset=result.dataset)
    stats = result.stats.assign(dataset=result.dataset)
    storage.save_table(settings.db_path, listings, storage.CLEAN_TABLE)
    storage.save_table(settings.db_path, stats, storage.STATS_TABLE)
    storage.export_parquet(listings, settings.processed_dir / "listings.parquet")
    storage.export_parquet(stats, settings.processed_dir / "district_stats.parquet")
    log.info("Saved processed data to %s and %s", settings.db_path, settings.processed_dir)


def load_processed(settings: Settings) -> ProcessResult | None:
    """Previously processed listings and stats from Parquet, if present."""
    listings_path = settings.processed_dir / "listings.parquet"
    stats_path = settings.processed_dir / "district_stats.parquet"
    if not (listings_path.exists() and stats_path.exists()):
        return None
    listings = pd.read_parquet(listings_path)
    stats = pd.read_parquet(stats_path)
    dataset = str(stats["dataset"].iloc[0]) if "dataset" in stats and len(stats) else "unknown"
    return ProcessResult(listings=listings, stats=stats, dataset=dataset)


def run_processing(
    settings: Settings, dataset: Dataset = "auto", *, save: bool = True
) -> ProcessResult:
    """Full processing step as used by ``apm process``."""
    raw, used = load_input(settings, dataset)
    log.info("Processing %d raw listings (%s dataset)", len(raw), used)
    districts = load_district_polygons(settings)
    geocoder: Geocoder | None = None
    if settings.geocoding_enabled:
        from apartment_price_map.geo.geocoding import CachedGeocoder

        geocoder = CachedGeocoder(
            settings.cache_dir / "geocoding.json", settings.nominatim_user_agent
        )
    result = process_listings(raw, districts, settings, geocoder=geocoder, dataset=used)
    if save:
        save_result(result, settings)
    return result
