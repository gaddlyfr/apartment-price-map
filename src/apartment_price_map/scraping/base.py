"""Scraper interface. Adding a new portal = subclassing :class:`BaseScraper`."""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod

from apartment_price_map.config import Settings
from apartment_price_map.models import Listing
from apartment_price_map.scraping.browser import FetchError, PoliteBrowser

log = logging.getLogger(__name__)


class BaseScraper(ABC):
    """Paginates over search-result pages and turns each page into listings.

    Implementations only provide URLs and pure parsing; fetching (rate limits, retries,
    cache, robots.txt) is handled by :class:`PoliteBrowser`. Scrapers must never collect
    personal data (names, phone numbers, e-mails, agency/agent names).
    """

    #: Short source identifier stored with every listing.
    name: str

    def __init__(self, settings: Settings) -> None:
        self.settings = settings

    @abstractmethod
    def search_url(self, page: int) -> str:
        """URL of the ``page``-th (1-based) search results page."""

    @abstractmethod
    def parse_search_page(self, html: str) -> list[Listing]:
        """Extract listings from one search results page (pure function, no I/O)."""

    def has_next_page(self, html: str, page: int) -> bool:
        """Whether another results page exists after ``page``. Defaults to "yes"."""
        return True

    async def scrape(self, browser: PoliteBrowser, max_pages: int) -> list[Listing]:
        """Fetch up to ``max_pages`` result pages and return all parsed listings."""
        listings: list[Listing] = []
        for page in range(1, max_pages + 1):
            url = self.search_url(page)
            try:
                html = await browser.fetch(url)
            except FetchError as exc:
                log.error("Stopping: could not fetch page %d (%s)", page, exc)
                break
            found = self.parse_search_page(html)
            log.info("Page %d: %d listings", page, len(found))
            listings.extend(found)
            if not found or not self.has_next_page(html, page):
                break
        return listings


SCRAPERS: dict[str, type[BaseScraper]] = {}


def register(cls: type[BaseScraper]) -> type[BaseScraper]:
    """Class decorator adding a scraper to the registry used by ``apm scrape``."""
    SCRAPERS[cls.name] = cls
    return cls
