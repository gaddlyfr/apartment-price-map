from __future__ import annotations

import os
import time
from pathlib import Path

import pytest

from apartment_price_map.config import Settings
from apartment_price_map.models import Listing
from apartment_price_map.scraping.base import BaseScraper
from apartment_price_map.scraping.browser import (
    FetchError,
    PageCache,
    PoliteBrowser,
    RobotsChecker,
    parse_retry_after,
)


def test_page_cache_roundtrip_and_ttl(tmp_path: Path) -> None:
    cache = PageCache(tmp_path, ttl_s=60)
    assert cache.get("https://x/1") is None
    cache.put("https://x/1", "<html>1</html>")
    assert cache.get("https://x/1") == "<html>1</html>"
    path = next(tmp_path.iterdir())
    old = time.time() - 3600
    os.utime(path, (old, old))
    assert cache.get("https://x/1") is None


def test_robots_checker_uses_parsed_rules() -> None:
    robots = RobotsChecker("apm-test")
    from urllib.robotparser import RobotFileParser

    parser = RobotFileParser()
    parser.parse(["User-agent: *", "Disallow: /api/", "Allow: /"])
    robots._parsers["https://example.com"] = parser
    assert robots.allowed("https://example.com/listings?page=2")
    assert not robots.allowed("https://example.com/api/query")


@pytest.mark.parametrize(
    ("raw", "expected"), [("30", 30.0), (" 5 ", 5.0), ("soon", None), (None, None)]
)
def test_parse_retry_after(raw: str | None, expected: float | None) -> None:
    assert parse_retry_after(raw) == expected


async def test_fetch_served_from_cache_without_browser(tmp_path: Path) -> None:
    cache = PageCache(tmp_path)
    cache.put("https://example.com/a", "cached")
    browser = PoliteBrowser(user_agent="t", cache=cache)
    # No __aenter__: a cache hit must not touch the network or the browser.
    assert await browser.fetch("https://example.com/a") == "cached"


class _FakeBrowser:
    def __init__(self, pages: dict[str, str], fail_on: str | None = None) -> None:
        self.pages = pages
        self.fail_on = fail_on
        self.requested: list[str] = []

    async def fetch(self, url: str) -> str:
        self.requested.append(url)
        if url == self.fail_on:
            raise FetchError("boom")
        return self.pages.get(url, "")


class _ToyScraper(BaseScraper):
    name = "toy"

    def search_url(self, page: int) -> str:
        return f"https://example.com/?page={page}"

    def parse_search_page(self, html: str) -> list[Listing]:
        return (
            [
                Listing(
                    listing_id=f"{html}-{i}", source=self.name, url="u", price_pln=5e5, area_m2=50
                )
                for i in range(2)
            ]
            if html
            else []
        )


async def test_scraper_stops_on_empty_page_and_respects_cap() -> None:
    pages = {f"https://example.com/?page={i}": f"p{i}" for i in (1, 2, 3)}
    browser = _FakeBrowser(pages)
    scraper = _ToyScraper(Settings())
    listings = await scraper.scrape(browser, max_pages=2)  # type: ignore[arg-type]
    assert len(listings) == 4
    assert len(browser.requested) == 2

    browser = _FakeBrowser({"https://example.com/?page=1": "p1"})
    listings = await scraper.scrape(browser, max_pages=10)  # type: ignore[arg-type]
    assert len(listings) == 2
    assert len(browser.requested) == 2  # page 2 is empty -> stop


async def test_scraper_stops_on_fetch_error() -> None:
    browser = _FakeBrowser(
        {"https://example.com/?page=1": "p1"}, fail_on="https://example.com/?page=2"
    )
    listings = await _ToyScraper(Settings()).scrape(browser, max_pages=5)  # type: ignore[arg-type]
    assert len(listings) == 2


@pytest.mark.network
async def test_polite_browser_live() -> None:
    async with PoliteBrowser(user_agent="apm-test", min_delay_s=0, max_delay_s=0) as browser:
        html = await browser.fetch("https://example.com/")
    assert "Example Domain" in html
