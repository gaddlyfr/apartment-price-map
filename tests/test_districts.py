from __future__ import annotations

import json
from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import Point

from apartment_price_map.geo import districts as districts_mod
from apartment_price_map.geo.districts import (
    build_query,
    get_districts,
    load_districts,
    overpass_to_geodataframe,
    save_districts,
)

from .conftest import SAMPLE_DISTRICTS


@pytest.fixture
def overpass_payload(fixtures_dir: Path) -> dict[str, object]:
    data: dict[str, object] = json.loads((fixtures_dir / "overpass_districts.json").read_text())
    return data


def test_build_query_mentions_city_and_level() -> None:
    query = build_query("Białystok", 9)
    assert '"name"="Białystok"' in query
    assert '"admin_level"="9"' in query


def test_overpass_relations_are_assembled(overpass_payload: dict[str, object]) -> None:
    gdf = overpass_to_geodataframe(overpass_payload)
    # The unnamed relation is skipped.
    assert gdf["district"].tolist() == ["East", "West"]
    west = gdf.set_index("district").geometry["West"]
    assert west.is_valid
    assert west.contains(Point(0.2, 0.2))
    # Inner ring is a hole.
    assert not west.contains(Point(0.5, 0.5))
    assert west.area == pytest.approx(1 - 0.04)


def test_save_and_load_roundtrip(tmp_path: Path, overpass_payload: dict[str, object]) -> None:
    gdf = overpass_to_geodataframe(overpass_payload)
    path = save_districts(gdf, tmp_path / "geo" / "x.geojson")
    loaded = load_districts(path)
    assert list(loaded.columns) == ["district", "geometry"]
    assert loaded.crs is not None and loaded.crs.to_epsg() == 4326
    assert len(loaded) == 2


def test_load_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        load_districts(tmp_path / "nope.geojson")


def test_get_districts_uses_cache_without_network(
    tmp_path: Path, overpass_payload: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    cache = save_districts(overpass_to_geodataframe(overpass_payload), tmp_path / "c.geojson")

    def boom(*_: object, **__: object) -> gpd.GeoDataFrame:
        raise AssertionError("network must not be used when cache exists")

    monkeypatch.setattr(districts_mod, "fetch_districts", boom)
    assert len(get_districts("X", cache)) == 2


def test_get_districts_falls_back_to_bundled_file(
    tmp_path: Path, overpass_payload: dict[str, object], monkeypatch: pytest.MonkeyPatch
) -> None:
    fallback = save_districts(overpass_to_geodataframe(overpass_payload), tmp_path / "f.geojson")

    def fail(*_: object, **__: object) -> gpd.GeoDataFrame:
        raise districts_mod.OverpassError("down")

    monkeypatch.setattr(districts_mod, "fetch_districts", fail)
    gdf = get_districts("X", tmp_path / "missing.geojson", fallback_path=fallback)
    assert len(gdf) == 2


def test_bundled_sample_districts_are_valid() -> None:
    gdf = load_districts(SAMPLE_DISTRICTS)
    assert len(gdf) >= 28
    assert gdf["district"].is_unique
    assert gdf.geometry.is_valid.all()
    assert "Centrum" in set(gdf["district"])


@pytest.mark.network
def test_fetch_districts_live() -> None:
    gdf = districts_mod.fetch_districts("Białystok")
    assert len(gdf) >= 28
