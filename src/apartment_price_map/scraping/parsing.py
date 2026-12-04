"""Pure parsing helpers: HTML/JSON fragments -> typed values -> :class:`Listing`.

No network access here, so everything is unit-testable on saved fixtures.
"""

from __future__ import annotations

import json
import logging
import re
from typing import Any

from pydantic import ValidationError
from selectolax.lexbor import LexborHTMLParser

from apartment_price_map.models import Listing, Market

log = logging.getLogger(__name__)

_NUMBER_RE = re.compile(r"-?\d+(?:[.,]\d+)?")
_FLOOR_WORDS = {"parter": 0, "ground_floor": 0, "ground": 0, "suterena": -1, "cellar": -1}
_MARKET_WORDS: dict[str, Market] = {
    "primary": "primary",
    "pierwotny": "primary",
    "rynek pierwotny": "primary",
    "secondary": "secondary",
    "wtorny": "secondary",
    "wtórny": "secondary",
    "rynek wtórny": "secondary",
}


def extract_next_data(html: str) -> dict[str, Any] | None:
    """Return the embedded Next.js ``__NEXT_DATA__`` JSON, if the page has it."""
    node = LexborHTMLParser(html).css_first("script#__NEXT_DATA__")
    if node is None:
        return None
    try:
        data: dict[str, Any] = json.loads(node.text())
    except json.JSONDecodeError:
        log.warning("__NEXT_DATA__ present but not valid JSON")
        return None
    return data


def parse_number(value: object) -> float | None:
    """Parse numbers written the Polish way: ``"1 234 567,50 zł"`` -> ``1234567.5``."""
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, int | float):
        return float(value)
    text = str(value).replace("\xa0", "").replace(" ", "")
    match = _NUMBER_RE.search(text)
    return float(match.group().replace(",", ".")) if match else None


def parse_int(value: object) -> int | None:
    number = parse_number(value)
    return int(number) if number is not None else None


def parse_floor(value: object) -> int | None:
    """``"parter"``/``"GROUND_FLOOR"`` -> 0, ``"3/10"``/``"FLOOR_3"`` -> 3, ``">10"`` -> 10."""
    if value is None:
        return None
    if isinstance(value, int | float) and not isinstance(value, bool):
        return int(value)
    text = str(value).strip().lower()
    for word, floor in _FLOOR_WORDS.items():
        if word in text:
            return floor
    return parse_int(text.split("/")[0])


def parse_market(value: object) -> Market | None:
    if value is None:
        return None
    return _MARKET_WORDS.get(str(value).strip().lower())


def build_listing(data: dict[str, Any]) -> Listing | None:
    """Validate a dict into a :class:`Listing`; log and return ``None`` when invalid."""
    try:
        return Listing.model_validate(data)
    except ValidationError as exc:
        log.info("Skipping listing %s: %s", data.get("listing_id"), exc.errors()[0].get("msg", exc))
        return None
