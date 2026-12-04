from __future__ import annotations

import pytest
from pydantic import ValidationError

from apartment_price_map.config import Settings
from apartment_price_map.models import Listing


def _listing(**overrides: object) -> Listing:
    data: dict[str, object] = {
        "listing_id": "1",
        "source": "test",
        "url": "https://example.com/1",
        "price_pln": 500_000,
        "area_m2": 50,
    }
    data.update(overrides)
    return Listing.model_validate(data)


def test_price_per_m2_is_computed_when_missing() -> None:
    assert _listing().price_per_m2 == 10_000


def test_price_per_m2_kept_when_given() -> None:
    assert _listing(price_per_m2=9_999).price_per_m2 == 9_999


@pytest.mark.parametrize(
    "overrides",
    [
        {"price_pln": 0},
        {"area_m2": 5},
        {"area_m2": 900},
        {"price_pln": 10_000, "area_m2": 50},  # 200 PLN/m²
        {"listing_id": ""},
    ],
)
def test_invalid_listing_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        _listing(**overrides)


def test_settings_derived_paths() -> None:
    settings = Settings(data_dir="d", city_slug="krakow")  # type: ignore[arg-type]
    assert settings.districts_path.as_posix() == "d/geo/krakow_districts.geojson"


def test_settings_reject_inverted_delays() -> None:
    with pytest.raises(ValidationError):
        Settings(min_delay_s=5, max_delay_s=1)
