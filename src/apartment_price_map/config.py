"""Application settings loaded from environment variables and an optional ``.env`` file."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Runtime configuration. Every field can be overridden with an ``APM_``-prefixed env var."""

    model_config = SettingsConfigDict(
        env_prefix="APM_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # --- Location ---------------------------------------------------------------------------
    city: str = Field(default="Białystok", description="City to analyse (display name).")
    city_slug: str = Field(default="bialystok", description="ASCII slug used in file names/URLs.")
    voivodeship_slug: str = Field(
        default="podlaskie", description="Voivodeship slug used in portal search URLs."
    )

    # --- Paths ------------------------------------------------------------------------------
    data_dir: Path = Path("data")
    output_dir: Path = Path("output")

    # --- Scraping ---------------------------------------------------------------------------
    max_pages: int = Field(default=20, ge=1, description="Max result pages per scrape run.")
    min_delay_s: float = Field(default=2.0, ge=0.0)
    max_delay_s: float = Field(default=5.0, ge=0.0)
    user_agent: str = (
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 14_0) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/126.0 Safari/537.36 apartment-price-map/0.1 (educational)"
    )
    request_timeout_s: float = 30.0
    use_cache: bool = True
    headless: bool = True

    # --- Validation ranges --------------------------------------------------------------------
    min_area_m2: float = 10.0
    max_area_m2: float = 500.0
    min_price_per_m2: float = 1_000.0
    max_price_per_m2: float = 60_000.0

    # --- Processing -------------------------------------------------------------------------
    outlier_method: str = Field(default="iqr", pattern="^(iqr|percentile)$")
    outlier_iqr_k: float = 1.5
    outlier_low_pct: float = 0.01
    outlier_high_pct: float = 0.99
    min_listings_per_district: int = Field(default=5, ge=1)

    # --- Geocoding --------------------------------------------------------------------------
    geocoding_enabled: bool = False
    nominatim_user_agent: str = "apartment-price-map/0.1 (educational project)"

    @model_validator(mode="after")
    def _check_delays(self) -> Settings:
        if self.max_delay_s < self.min_delay_s:
            raise ValueError("max_delay_s must be >= min_delay_s")
        return self

    # --- Derived paths ------------------------------------------------------------------------
    @property
    def sample_dir(self) -> Path:
        return self.data_dir / "sample"

    @property
    def geo_dir(self) -> Path:
        return self.data_dir / "geo"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    @property
    def db_path(self) -> Path:
        return self.data_dir / "apartments.db"

    @property
    def processed_dir(self) -> Path:
        return self.data_dir / "processed"

    @property
    def districts_path(self) -> Path:
        return self.geo_dir / f"{self.city_slug}_districts.geojson"

    @property
    def sample_listings_path(self) -> Path:
        return self.sample_dir / "listings.csv"

    @property
    def sample_districts_path(self) -> Path:
        return self.sample_dir / f"{self.city_slug}_districts.geojson"

    @property
    def map_path(self) -> Path:
        return self.output_dir / "map.html"


@lru_cache
def get_settings() -> Settings:
    """Return a cached settings instance."""
    return Settings()
