"""Small text helpers: ASCII folding, slugs and district-name normalisation."""

from __future__ import annotations

import re
import unicodedata

# "ł" has no Unicode decomposition, so NFKD alone would drop it.
_SPECIAL = str.maketrans({"ł": "l", "Ł": "L"})


def fold_ascii(text: str) -> str:
    """Strip Polish (and other) diacritics: 'Białystok' -> 'Bialystok'."""
    decomposed = unicodedata.normalize("NFKD", text.translate(_SPECIAL))
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch))


def slugify(text: str) -> str:
    """'Kraków Nowa Huta' -> 'krakow-nowa-huta'."""
    return re.sub(r"[^a-z0-9]+", "-", fold_ascii(text).lower()).strip("-")
