from __future__ import annotations

import pytest

from apartment_price_map.text import fold_ascii, slugify


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("Białystok", "Bialystok"), ("Łódź", "Lodz"), ("Żółć", "Zolc"), ("abc", "abc")],
)
def test_fold_ascii(raw: str, expected: str) -> None:
    assert fold_ascii(raw) == expected


def test_slugify() -> None:
    assert slugify("Kraków  Nowa-Huta!") == "krakow-nowa-huta"
