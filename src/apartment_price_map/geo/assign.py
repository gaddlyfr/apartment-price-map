"""Assign each listing to a district: spatial join first, then name matching, then geocoding."""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Iterable

import geopandas as gpd
import pandas as pd

from apartment_price_map.text import fold_ascii

log = logging.getLogger(__name__)

Geocoder = Callable[[str], tuple[float, float] | None]

# Normalised alias -> normalised canonical name. Extend per city as needed.
DISTRICT_ALIASES: dict[str, str] = {
    # Białystok
    "srodmiescie": "centrum",
    "os centrum": "centrum",
    "dojlidy fabryczne": "dojlidy",
    # Warszawa
    "praga pld": "praga poludnie",
    "praga pd": "praga poludnie",
    "praga pln": "praga polnoc",
    "praga pn": "praga polnoc",
}

_PREFIXES = ("osiedle ", "os ", "dzielnica ", "dzielnica: ")
_ARABIC_TO_ROMAN = {"1": "i", "2": "ii", "3": "iii", "4": "iv", "5": "v"}


def normalize_district_name(name: str) -> str:
    """Canonical comparison key: lower-case ASCII, no punctuation, roman numerals, no prefixes.

    >>> normalize_district_name("Os. Dziesięciny 1")
    'dziesieciny i'
    """
    text = fold_ascii(name).lower()
    text = re.sub(r"[.\-_/,]+", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    for prefix in _PREFIXES:
        if text.startswith(prefix):
            text = text[len(prefix) :]
    tokens = [_ARABIC_TO_ROMAN.get(token, token) for token in text.split()]
    text = " ".join(tokens)
    return DISTRICT_ALIASES.get(text, text)


def match_district_name(raw: object, district_names: Iterable[str]) -> str | None:
    """Match free text such as ``"ul. Lipowa, Centrum, Białystok"`` to a known district."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    lookup = {normalize_district_name(name): name for name in district_names}
    candidates = [raw, *raw.split(",")]
    for candidate in candidates:
        key = normalize_district_name(candidate)
        if key in lookup:
            return lookup[key]
    return None


def spatial_join(df: pd.DataFrame, districts: gpd.GeoDataFrame) -> pd.Series:
    """District name for every row with coordinates (``None`` if outside all polygons)."""
    result = pd.Series(None, index=df.index, dtype=object)
    lat = pd.to_numeric(df["lat"], errors="coerce")
    lon = pd.to_numeric(df["lon"], errors="coerce")
    located = pd.DataFrame({"lat": lat, "lon": lon}).dropna()
    if located.empty:
        return result
    points = gpd.GeoDataFrame(
        index=located.index,
        geometry=gpd.points_from_xy(located["lon"], located["lat"]),
        crs="EPSG:4326",
    )
    polygons = districts[["district", "geometry"]].to_crs("EPSG:4326")
    joined = gpd.sjoin(points, polygons, how="left", predicate="intersects")
    # A point lying exactly on a shared border matches two districts: keep the first.
    joined = joined[~joined.index.duplicated(keep="first")]
    names = joined["district"].astype(object)
    result.loc[joined.index] = names.where(names.notna(), None)
    return result


def assign_districts(
    df: pd.DataFrame,
    districts: gpd.GeoDataFrame,
    *,
    geocoder: Geocoder | None = None,
    city: str | None = None,
) -> pd.DataFrame:
    """Return a copy of ``df`` with ``district`` and ``district_source`` filled in.

    ``district_source`` is one of ``coords``, ``name``, ``geocoded`` or ``None``.
    """
    out = df.copy()
    out["district"] = spatial_join(out, districts)
    out["district_source"] = out["district"].map(lambda d: "coords" if pd.notna(d) else None)

    names = districts["district"].tolist()
    missing = out["district"].isna()
    by_name = out.loc[missing, "district_raw"].map(lambda raw: match_district_name(raw, names))
    matched = by_name.dropna()
    out.loc[matched.index, "district"] = matched
    out.loc[matched.index, "district_source"] = "name"

    if geocoder is not None:
        still_missing = out["district"].isna() & out["district_raw"].notna()
        for idx in out.index[still_missing]:
            query = str(out.at[idx, "district_raw"])
            if city and city.lower() not in query.lower():
                query = f"{query}, {city}"
            coords = geocoder(query)
            if coords is None:
                continue
            lat, lon = coords
            probe = pd.DataFrame({"lat": [lat], "lon": [lon]})
            district = spatial_join(probe, districts).iloc[0]
            if pd.notna(district):
                out.loc[idx, ["lat", "lon", "district", "district_source"]] = [
                    lat,
                    lon,
                    district,
                    "geocoded",
                ]

    counts = out["district_source"].fillna("unassigned").value_counts().to_dict()
    log.info("District assignment: %s", {str(k): int(v) for k, v in counts.items()})
    return out
