from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from apartment_price_map.config import get_settings

from .conftest import REPO_ROOT


@pytest.fixture
def sample_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    data = tmp_path / "data"
    (data / "sample").mkdir(parents=True)
    (data / "geo").mkdir()
    for name in ("listings.csv", "bialystok_districts.geojson"):
        (data / "sample" / name).write_bytes((REPO_ROOT / "data" / "sample" / name).read_bytes())
    (data / "geo" / "bialystok_districts.geojson").write_bytes(
        (REPO_ROOT / "data" / "sample" / "bialystok_districts.geojson").read_bytes()
    )
    monkeypatch.setenv("APM_DATA_DIR", str(data))
    monkeypatch.setenv("APM_OUTPUT_DIR", str(tmp_path / "output"))
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


@pytest.mark.usefixtures("sample_env")
def test_dashboard_runs_on_sample_data() -> None:
    app = AppTest.from_file(str(REPO_ROOT / "app" / "dashboard.py"), default_timeout=60)
    app.run()
    assert not app.exception
    assert "Białystok" in app.title[0].value
    assert any("synthetic sample data" in info.value for info in app.info)
    total = int(app.metric[0].value)
    assert 400 < total < 500

    # Filtering by rooms reduces the listing count.
    app.sidebar.multiselect[0].select(2).run()
    assert not app.exception
    assert int(app.metric[0].value) < total
