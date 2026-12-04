"""Synthetic sample data so the project can be run and tested without scraping.

The generated listings mimic real-world messiness on purpose: some have no coordinates
(only a free-text district name, sometimes misspelled or abbreviated), a few are duplicates,
and a few are extreme price outliers. Cleaning and district assignment must handle all of that.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path

import geopandas as gpd
import numpy as np
import pandas as pd
from shapely.geometry import Point
from shapely.geometry.base import BaseGeometry

from apartment_price_map.geo.districts import load_districts

log = logging.getLogger(__name__)

SAMPLE_SOURCE = "sample"
DEFAULT_PRICE_PER_M2 = 8_800.0

# Rough, illustrative median asking price per m² (PLN) for Białystok districts.
# Synthetic numbers for demo purposes only, not real market data.
BIALYSTOK_PRICE_LEVELS: dict[str, float] = {
    "Centrum": 11_200,
    "Bojary": 10_600,
    "Sienkiewicza": 10_300,
    "Piaski": 10_100,
    "Mickiewicza": 9_900,
    "Wygoda": 9_800,
    "Przydworcowe": 9_400,
    "Kawaleryjskie": 9_300,
    "Nowe Miasto": 9_200,
    "Bema": 9_000,
    "Białostoczek": 8_900,
    "Piasta I": 8_900,
    "Piasta II": 8_800,
    "Jaroszówka": 8_900,
    "Leśna Dolina": 8_700,
    "Słoneczny Stok": 8_700,
    "Wysoki Stoczek": 8_600,
    "Zielone Wzgórza": 8_600,
    "Młodych": 8_500,
    "Antoniuk": 8_400,
    "Dziesięciny I": 8_300,
    "Dziesięciny II": 8_300,
    "Skorupy": 8_600,
    "Dojlidy": 8_200,
    "Bagnówka": 8_000,
    "Bacieczki": 7_900,
    "Zawady": 7_700,
    "Dojlidy Górne": 7_600,
    "Starosielce": 7_400,
}

# Popularity weights: more listings in big residential districts.
POPULARITY: dict[str, float] = {
    "Nowe Miasto": 3.0,
    "Centrum": 2.5,
    "Wygoda": 2.0,
    "Bojary": 1.8,
    "Antoniuk": 1.8,
    "Dziesięciny I": 1.6,
    "Dziesięciny II": 1.3,
    "Białostoczek": 1.6,
    "Wysoki Stoczek": 1.5,
    "Mickiewicza": 1.5,
    "Bacieczki": 1.4,
    "Dojlidy": 1.4,
    "Starosielce": 1.2,
    "Piaski": 1.2,
    "Przydworcowe": 1.1,
    "Bagnówka": 0.25,
    "Jaroszówka": 0.3,
    "Zawady": 0.4,
    "Dojlidy Górne": 0.3,
}

# How district names may appear in free-text listing locations.
RAW_NAME_VARIANTS: dict[str, list[str]] = {
    "Dziesięciny I": ["Dziesięciny 1", "dziesieciny I", "Os. Dziesięciny I"],
    "Dziesięciny II": ["Dziesięciny 2", "DZIESIĘCINY II"],
    "Piasta I": ["Piasta 1", "os. Piasta I"],
    "Piasta II": ["Piasta 2"],
    "Słoneczny Stok": ["Sloneczny Stok", "słoneczny stok"],
    "Leśna Dolina": ["Lesna Dolina"],
    "Białostoczek": ["Bialostoczek"],
    "Nowe Miasto": ["Nowe miasto", "os. Nowe Miasto"],
    "Centrum": ["centrum", "Śródmieście"],
}


def _random_point_in(
    polygon: BaseGeometry, rng: np.random.Generator, max_tries: int = 500
) -> Point:
    minx, miny, maxx, maxy = polygon.bounds
    for _ in range(max_tries):
        point = Point(rng.uniform(minx, maxx), rng.uniform(miny, maxy))
        if polygon.contains(point):
            return point
    return polygon.representative_point()


def _raw_name(district: str, rng: np.random.Generator) -> str:
    variants = RAW_NAME_VARIANTS.get(district)
    if variants and rng.random() < 0.6:
        return str(rng.choice(variants))
    return district


def generate_sample_listings(
    districts: gpd.GeoDataFrame,
    n: int = 500,
    *,
    seed: int = 42,
    price_levels: dict[str, float] | None = None,
    now: datetime | None = None,
) -> pd.DataFrame:
    """Generate ``n`` synthetic listings located inside ``districts`` polygons.

    Roughly: 85% with coordinates, 12% with a district name only, 3% without any location;
    plus a handful of exact duplicates and extreme outliers.
    """
    rng = np.random.default_rng(seed)
    levels = price_levels or BIALYSTOK_PRICE_LEVELS
    now = now or datetime(2026, 12, 1, tzinfo=UTC)

    names = districts["district"].tolist()
    weights = np.array([POPULARITY.get(name, 1.0) for name in names], dtype=float)
    weights /= weights.sum()
    geoms: dict[str, BaseGeometry] = dict(zip(names, districts.geometry, strict=True))

    n_outliers = max(1, n // 100)
    n_duplicates = max(1, n // 50)
    n_regular = n - n_outliers - n_duplicates

    rows: list[dict[str, object]] = []
    for i in range(n_regular + n_outliers):
        district = str(rng.choice(names, p=weights))
        rooms = int(rng.choice([1, 2, 3, 4, 5], p=[0.12, 0.38, 0.33, 0.13, 0.04]))
        area = float(np.clip(rng.normal(18 + rooms * 15, 6 + rooms * 2), 18, 180))
        market = "primary" if rng.random() < 0.35 else "secondary"
        build_year = (
            int(rng.integers(2024, 2028))
            if market == "primary"
            else int(rng.choice([rng.integers(1950, 1990), rng.integers(1990, 2024)]))
        )
        level = levels.get(district, DEFAULT_PRICE_PER_M2)
        factor = 1.0
        factor *= 1.08 if market == "primary" else 1.0
        factor *= 1.04 if area < 35 else (0.95 if area > 90 else 1.0)
        factor *= 0.92 if build_year < 1990 else 1.0
        price_per_m2 = level * factor * float(rng.lognormal(0, 0.09))
        if i >= n_regular:  # deliberate outliers
            price_per_m2 *= float(rng.choice([0.35, 2.8]))
        price = round(price_per_m2 * area / 1000) * 1000
        max_floor = int(rng.choice([4, 4, 10, 11, 5, 7]))

        location = rng.random()
        lat: float | None = None
        lon: float | None = None
        district_raw: str | None = None
        if location < 0.85:
            point = _random_point_in(geoms[district], rng)
            lat, lon = round(point.y, 6), round(point.x, 6)
            district_raw = district if rng.random() < 0.7 else None
        elif location < 0.97:
            district_raw = _raw_name(district, rng)

        listing_id = f"S{i + 1:05d}"
        rows.append(
            {
                "listing_id": listing_id,
                "source": SAMPLE_SOURCE,
                "url": f"https://example.com/listing/{listing_id}",
                "price_pln": float(price),
                "area_m2": round(area, 1),
                "price_per_m2": round(price / area, 2),
                "rooms": rooms,
                "floor": int(rng.integers(0, max_floor + 1)),
                "build_year": build_year,
                "market": market,
                "district_raw": district_raw,
                "lat": lat,
                "lon": lon,
                "district": None,
                "scraped_at": (now - timedelta(hours=int(rng.integers(0, 24 * 14)))).isoformat(),
                "true_district": district,
            }
        )

    # Exact re-posts of existing listings (same id) to exercise deduplication.
    for idx in rng.choice(n_regular, size=n_duplicates, replace=False):
        rows.append(dict(rows[int(idx)]))

    df = pd.DataFrame(rows)
    return df.sample(frac=1, random_state=seed).reset_index(drop=True)


def write_sample(
    districts_path: Path, out_path: Path, n: int = 500, seed: int = 42
) -> pd.DataFrame:
    """Generate the sample dataset and write it as CSV (without the ground-truth column)."""
    districts = load_districts(districts_path)
    df = generate_sample_listings(districts, n=n, seed=seed)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    df.drop(columns=["true_district"]).to_csv(out_path, index=False)
    log.info("Wrote %d synthetic listings to %s", len(df), out_path)
    return df
