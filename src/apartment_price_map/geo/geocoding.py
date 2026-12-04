"""Fallback geocoding with Nominatim: at most 1 request/s and a persistent JSON cache.

See https://operations.osmfoundation.org/policies/nominatim/ for the usage policy.
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from geopy.exc import GeopyError
from geopy.extra.rate_limiter import RateLimiter
from geopy.geocoders import Nominatim

log = logging.getLogger(__name__)


class CachedGeocoder:
    """Callable ``query -> (lat, lon) | None`` backed by Nominatim and a JSON cache file."""

    def __init__(self, cache_path: Path, user_agent: str, min_delay_s: float = 1.0) -> None:
        self.cache_path = cache_path
        self._cache: dict[str, list[float] | None] = {}
        if cache_path.exists():
            self._cache = json.loads(cache_path.read_text(encoding="utf-8"))
        self._geocode = RateLimiter(
            Nominatim(user_agent=user_agent, timeout=10).geocode,
            min_delay_seconds=max(min_delay_s, 1.0),
            max_retries=2,
            error_wait_seconds=5.0,
            swallow_exceptions=False,
        )

    def __call__(self, query: str) -> tuple[float, float] | None:
        key = query.strip().lower()
        if key in self._cache:
            hit = self._cache[key]
            return (hit[0], hit[1]) if hit else None
        try:
            location = self._geocode(query, country_codes="pl")
        except GeopyError as exc:
            log.warning("Geocoding failed for %r: %s", query, exc)
            return None
        result = (location.latitude, location.longitude) if location else None
        self._cache[key] = list(result) if result else None
        self._save()
        return result

    def _save(self) -> None:
        self.cache_path.parent.mkdir(parents=True, exist_ok=True)
        self.cache_path.write_text(
            json.dumps(self._cache, ensure_ascii=False, indent=1), encoding="utf-8"
        )
