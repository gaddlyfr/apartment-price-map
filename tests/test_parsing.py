from __future__ import annotations

from pathlib import Path

import pytest

from apartment_price_map.scraping.parsing import (
    build_listing,
    extract_next_data,
    parse_floor,
    parse_int,
    parse_market,
    parse_number,
)


def test_extract_next_data(fixtures_dir: Path) -> None:
    html = (fixtures_dir / "next_data_page.html").read_text(encoding="utf-8")
    data = extract_next_data(html)
    assert data is not None
    items = data["props"]["pageProps"]["items"]
    assert [item["id"] for item in items] == [101, 102]


@pytest.mark.parametrize(
    "html",
    ["<html></html>", '<script id="__NEXT_DATA__">{not json</script>'],
)
def test_extract_next_data_missing_or_broken(html: str) -> None:
    assert extract_next_data(html) is None


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("450 000 zł", 450_000.0),
        ("1\xa0234\xa0567,50 zł", 1_234_567.5),
        ("48,5 m²", 48.5),
        ("12 345 zł/m²", 12_345.0),
        (99, 99.0),
        (12.5, 12.5),
        ("Zapytaj o cenę", None),
        (None, None),
        (True, None),
    ],
)
def test_parse_number(raw: object, expected: float | None) -> None:
    assert parse_number(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("parter", 0),
        ("GROUND_FLOOR", 0),
        ("3/10", 3),
        ("FLOOR_4", 4),
        ("> 10", 10),
        ("suterena", -1),
        (2, 2),
        (None, None),
        ("brak informacji", None),
    ],
)
def test_parse_floor(raw: object, expected: int | None) -> None:
    assert parse_floor(raw) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [("PRIMARY", "primary"), ("rynek wtórny", "secondary"), ("wtorny", "secondary"), ("x", None)],
)
def test_parse_market(raw: str, expected: str | None) -> None:
    assert parse_market(raw) == expected


def test_parse_int() -> None:
    assert parse_int("3 pokoje") == 3
    assert parse_int(None) is None


def test_build_listing_valid_and_invalid(fixtures_dir: Path) -> None:
    html = (fixtures_dir / "next_data_page.html").read_text(encoding="utf-8")
    data = extract_next_data(html)
    assert data is not None
    parsed = []
    for item in data["props"]["pageProps"]["items"]:
        parsed.append(
            build_listing(
                {
                    "listing_id": str(item["id"]),
                    "source": "fixture",
                    "url": f"https://example.com/{item['id']}",
                    "price_pln": parse_number(item.get("price")),
                    "area_m2": parse_number(item.get("area")),
                    "rooms": parse_int(item.get("rooms")),
                    "floor": parse_floor(item.get("floor")),
                    "market": parse_market(item.get("market")),
                    "district_raw": item.get("location"),
                    "lat": item.get("lat"),
                    "lon": item.get("lon"),
                }
            )
        )
    first, second = parsed
    assert first is not None
    assert first.price_per_m2 == pytest.approx(450_000 / 48.5, rel=1e-4)
    assert first.floor == 0
    assert first.market == "secondary"
    assert second is None  # 1 PLN is rejected, without raising
