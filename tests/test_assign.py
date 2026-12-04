from __future__ import annotations

import geopandas as gpd
import pandas as pd
import pytest

from apartment_price_map.geo.assign import (
    assign_districts,
    match_district_name,
    normalize_district_name,
    spatial_join,
)

from .factories import make_listings


def _values(series: pd.Series) -> list[object]:
    return [None if pd.isna(value) else value for value in series]


BIALYSTOK = ["Centrum", "Dziesięciny I", "Dziesięciny II", "Piasta I", "Słoneczny Stok"]
WARSAW = ["Praga-Południe", "Praga-Północ", "Śródmieście", "Mokotów"]


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Centrum", "Centrum"),
        ("centrum", "Centrum"),
        ("  CENTRUM ", "Centrum"),
        ("Śródmieście", "Centrum"),  # alias
        ("Dziesięciny 1", "Dziesięciny I"),
        ("dziesieciny II", "Dziesięciny II"),
        ("Os. Dziesięciny 2", "Dziesięciny II"),
        ("osiedle Piasta I", "Piasta I"),
        ("Sloneczny-Stok", "Słoneczny Stok"),
        ("ul. Lipowa, Centrum, Białystok, podlaskie", "Centrum"),
        ("Bojary", None),
        ("", None),
        (None, None),
        (float("nan"), None),
    ],
)
def test_match_bialystok_names(raw: object, expected: str | None) -> None:
    assert match_district_name(raw, BIALYSTOK) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Praga Płd.", "Praga-Południe"),
        ("praga pd", "Praga-Południe"),
        ("Praga Pn.", "Praga-Północ"),
        ("Mokotow", "Mokotów"),
        ("Śródmieście", "Śródmieście"),
    ],
)
def test_match_warsaw_aliases(raw: str, expected: str) -> None:
    assert match_district_name(raw, WARSAW) == expected


def test_normalize_is_idempotent() -> None:
    key = normalize_district_name("Os. Dziesięciny 1")
    assert key == "dziesieciny i"
    assert normalize_district_name(key) == key


def test_spatial_join_inside_outside_and_border(toy_districts: gpd.GeoDataFrame) -> None:
    df = make_listings(
        [
            {"lat": 0.5, "lon": 0.5},  # Alpha
            {"lat": 0.5, "lon": 2.5},  # Gamma
            {"lat": 5.0, "lon": 5.0},  # outside
            {"lat": 0.5, "lon": 1.0},  # on Alpha/Beta border -> exactly one match
            {},  # no coords
        ]
    )
    result = spatial_join(df, toy_districts)
    values = _values(result)
    assert values[:3] == ["Alpha", "Gamma", None]
    assert values[3] in {"Alpha", "Beta"}
    assert values[4] is None
    assert len(result) == len(df)


def test_assign_prefers_coords_then_name_then_geocoder(toy_districts: gpd.GeoDataFrame) -> None:
    df = make_listings(
        [
            {"lat": 0.5, "lon": 1.5, "district_raw": "Alpha"},  # coords win over text
            {"district_raw": "beta"},  # name match
            {"district_raw": "Somewhere street"},  # geocoded into Gamma
            {"district_raw": "Unknown place"},  # geocoder fails
            {},
        ]
    )
    calls: list[str] = []

    def fake_geocoder(query: str) -> tuple[float, float] | None:
        calls.append(query)
        return (0.5, 2.5) if query.startswith("Somewhere") else None

    out = assign_districts(df, toy_districts, geocoder=fake_geocoder, city="Toy City")
    assert _values(out["district"]) == ["Beta", "Beta", "Gamma", None, None]
    assert _values(out["district_source"]) == ["coords", "name", "geocoded", None, None]
    assert calls == ["Somewhere street, Toy City", "Unknown place, Toy City"]
    assert out.loc[2, "lat"] == 0.5
