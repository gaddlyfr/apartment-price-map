"""Polite page fetching with Playwright: robots.txt, random delays, retries, local cache."""

from __future__ import annotations

import asyncio
import hashlib
import logging
import random
import time
from pathlib import Path
from types import TracebackType
from typing import TYPE_CHECKING, Self
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx
from tenacity import (
    AsyncRetrying,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

if TYPE_CHECKING:
    from playwright.async_api import Browser, Page, Playwright
    from tenacity import RetryCallState

log = logging.getLogger(__name__)


class FetchError(RuntimeError):
    """A page could not be fetched (after retries)."""


class RetryableError(FetchError):
    """Transient error (HTTP 429/5xx, timeout) worth retrying with backoff."""

    def __init__(self, message: str, retry_after_s: float | None = None) -> None:
        super().__init__(message)
        self.retry_after_s = retry_after_s


class DisallowedByRobotsError(FetchError):
    """robots.txt disallows the URL for our user agent."""


class PageCache:
    """Raw responses on disk, keyed by URL hash, so development re-runs do not re-download."""

    def __init__(self, directory: Path, ttl_s: float = 24 * 3600) -> None:
        self.directory = directory
        self.ttl_s = ttl_s

    def _path(self, url: str) -> Path:
        return self.directory / f"{hashlib.sha256(url.encode()).hexdigest()[:32]}.html"

    def get(self, url: str) -> str | None:
        path = self._path(url)
        if not path.exists() or time.time() - path.stat().st_mtime > self.ttl_s:
            return None
        return path.read_text(encoding="utf-8")

    def put(self, url: str, content: str) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        self._path(url).write_text(content, encoding="utf-8")


class RobotsChecker:
    """Caches one parsed robots.txt per host."""

    def __init__(self, user_agent: str, timeout_s: float = 15.0) -> None:
        self.user_agent = user_agent
        self.timeout_s = timeout_s
        self._parsers: dict[str, RobotFileParser] = {}

    def allowed(self, url: str) -> bool:
        parts = urlsplit(url)
        base = f"{parts.scheme}://{parts.netloc}"
        parser = self._parsers.get(base)
        if parser is None:
            parser = RobotFileParser()
            try:
                response = httpx.get(
                    f"{base}/robots.txt",
                    headers={"User-Agent": self.user_agent},
                    timeout=self.timeout_s,
                    follow_redirects=True,
                )
                lines = response.text.splitlines() if response.status_code == 200 else []
            except httpx.HTTPError as exc:
                log.warning("Could not read robots.txt for %s: %s", base, exc)
                lines = []
            parser.parse(lines)
            self._parsers[base] = parser
        return parser.can_fetch(self.user_agent, url)


class PoliteBrowser:
    """Async context manager around a single headless Chromium page.

    Guarantees, for every network request it makes:
    - the URL is allowed by robots.txt,
    - at least ``min_delay_s``-``max_delay_s`` (random) seconds since the previous request,
    - sequential access only (no parallel requests),
    - exponential backoff on 429/5xx, honouring ``Retry-After``.
    """

    def __init__(
        self,
        *,
        user_agent: str,
        min_delay_s: float = 2.0,
        max_delay_s: float = 5.0,
        timeout_s: float = 30.0,
        cache: PageCache | None = None,
        robots: RobotsChecker | None = None,
        headless: bool = True,
        max_attempts: int = 4,
    ) -> None:
        self.user_agent = user_agent
        self.min_delay_s = min_delay_s
        self.max_delay_s = max_delay_s
        self.timeout_s = timeout_s
        self.cache = cache
        self.robots = robots or RobotsChecker(user_agent)
        self.headless = headless
        self.max_attempts = max_attempts
        self._last_request = 0.0
        self._lock = asyncio.Lock()
        self._playwright: Playwright | None = None
        self._browser: Browser | None = None
        self._page: Page | None = None

    async def __aenter__(self) -> Self:
        from playwright.async_api import async_playwright

        self._playwright = await async_playwright().start()
        browser = await self._playwright.chromium.launch(headless=self.headless)
        context = await browser.new_context(user_agent=self.user_agent, locale="pl-PL")
        self._browser = browser
        self._page = await context.new_page()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        if self._browser is not None:
            await self._browser.close()
        if self._playwright is not None:
            await self._playwright.stop()

    async def _wait_politely(self) -> None:
        delay = random.uniform(self.min_delay_s, self.max_delay_s)
        elapsed = time.monotonic() - self._last_request
        if elapsed < delay:
            await asyncio.sleep(delay - elapsed)
        self._last_request = time.monotonic()

    async def _fetch_once(self, url: str) -> str:
        await self._wait_politely()
        log.info("GET %s", url)
        page = self._page
        assert page is not None, "PoliteBrowser must be used as an async context manager"
        response = await page.goto(
            url, timeout=self.timeout_s * 1000, wait_until="domcontentloaded"
        )
        if response is None:
            raise RetryableError(f"No response for {url}")
        status = response.status
        if status == 429 or status >= 500:
            retry_after = parse_retry_after(await response.header_value("retry-after"))
            raise RetryableError(f"HTTP {status} for {url}", retry_after)
        if status >= 400:
            raise FetchError(f"HTTP {status} for {url}")
        content: str = await page.content()
        return content

    async def fetch(self, url: str) -> str:
        """Return the rendered HTML of ``url`` (from cache when possible)."""
        if self.cache is not None and (cached := self.cache.get(url)) is not None:
            log.debug("Cache hit %s", url)
            return cached
        if not self.robots.allowed(url):
            raise DisallowedByRobotsError(f"robots.txt disallows {url}")
        async with self._lock:
            async for attempt in AsyncRetrying(
                retry=retry_if_exception_type(RetryableError),
                wait=_wait_with_retry_after,
                stop=stop_after_attempt(self.max_attempts),
                reraise=True,
            ):
                with attempt:
                    content = await self._fetch_once(url)
        if self.cache is not None:
            self.cache.put(url, content)
        return content


_exp_wait = wait_exponential(multiplier=5, min=5, max=120)


def _wait_with_retry_after(retry_state: RetryCallState) -> float:
    """Backoff: the server's ``Retry-After`` if given, otherwise exponential."""
    outcome = retry_state.outcome
    exc = outcome.exception() if outcome is not None else None
    if isinstance(exc, RetryableError) and exc.retry_after_s is not None:
        return min(exc.retry_after_s, 600.0)
    return float(_exp_wait(retry_state))


def parse_retry_after(value: str | None) -> float | None:
    """Seconds from a ``Retry-After`` header (only the delta-seconds form is supported)."""
    if value is None:
        return None
    try:
        return max(0.0, float(value.strip()))
    except ValueError:
        return None
