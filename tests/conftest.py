from __future__ import annotations

from pathlib import Path

import geopandas as gpd
import pytest
from shapely.geometry import box

FIXTURES = Path(__file__).parent / "fixtures"
REPO_ROOT = Path(__file__).parent.parent
SAMPLE_DISTRICTS = REPO_ROOT / "data" / "sample" / "bialystok_districts.geojson"


@pytest.fixture
def fixtures_dir() -> Path:
    return FIXTURES


@pytest.fixture
def toy_districts() -> gpd.GeoDataFrame:
    """Three adjacent unit squares: A [0,1], B [1,2], C [2,3] (lon) x [0,1] (lat)."""
    return gpd.GeoDataFrame(
        {"district": ["Alpha", "Beta", "Gamma"]},
        geometry=[box(0, 0, 1, 1), box(1, 0, 2, 1), box(2, 0, 3, 1)],
        crs="EPSG:4326",
    )
