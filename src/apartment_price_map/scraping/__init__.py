"""Web scraping: polite fetching (browser.py), portal scrapers (base.py) and parsers."""

from __future__ import annotations

from apartment_price_map.scraping.base import SCRAPERS, BaseScraper


def available_scrapers() -> dict[str, type[BaseScraper]]:
    """Registered portal scrapers, by name."""
    return dict(SCRAPERS)
