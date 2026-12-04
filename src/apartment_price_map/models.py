"""Domain models: a single apartment listing and per-district statistics."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

Market = Literal["primary", "secondary"]

# Hard sanity bounds. Tighter, configurable bounds are applied during cleaning.
MIN_AREA_M2 = 10.0
MAX_AREA_M2 = 500.0
MIN_PRICE_PER_M2 = 1_000.0
MAX_PRICE_PER_M2 = 60_000.0


class Listing(BaseModel):
    """A single "apartment for sale" listing. Contains no personal data by design."""

    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    listing_id: str = Field(min_length=1)
    source: str = Field(min_length=1)
    url: str
    price_pln: float = Field(gt=0)
    area_m2: float = Field(ge=MIN_AREA_M2, le=MAX_AREA_M2)
    price_per_m2: float = Field(default=0.0, ge=0)
    rooms: int | None = Field(default=None, ge=1, le=20)
    floor: int | None = Field(default=None, ge=-1, le=100)
    build_year: int | None = Field(default=None, ge=1700, le=2035)
    market: Market | None = None
    district_raw: str | None = None
    lat: float | None = Field(default=None, ge=-90, le=90)
    lon: float | None = Field(default=None, ge=-180, le=180)
    district: str | None = None
    scraped_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @model_validator(mode="before")
    @classmethod
    def _fill_price_per_m2(cls, data: object) -> object:
        if isinstance(data, dict) and not data.get("price_per_m2"):
            price, area = data.get("price_pln"), data.get("area_m2")
            if price and area:
                data = {**data, "price_per_m2": round(float(price) / float(area), 2)}
        return data

    @model_validator(mode="after")
    def _check_price_per_m2(self) -> Listing:
        if not MIN_PRICE_PER_M2 <= self.price_per_m2 <= MAX_PRICE_PER_M2:
            raise ValueError(f"price_per_m2 out of range: {self.price_per_m2}")
        return self


class DistrictStats(BaseModel):
    """Aggregated price statistics for one district."""

    district: str
    listings_count: int = Field(ge=0)
    median_price_per_m2: float | None
    mean_price_per_m2: float | None
    p25: float | None
    p75: float | None
    median_area_m2: float | None
    updated_at: datetime = Field(default_factory=lambda: datetime.now(UTC))
