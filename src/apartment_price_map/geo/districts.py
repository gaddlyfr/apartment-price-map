"""Download, cache and load district boundaries from OpenStreetMap (Overpass API)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import geopandas as gpd
import httpx
from shapely.geometry import LineString, MultiPolygon, Polygon
from shapely.ops import polygonize, unary_union
from tenacity import (
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

log = logging.getLogger(__name__)

OVERPASS_ENDPOINTS = (
    "https://overpass-api.de/api/interpreter",
    "https://maps.mail.ru/osm/tools/overpass/api/interpreter",
    "https://overpass.private.coffee/api/interpreter",
)
CRS_WGS84 = "EPSG:4326"
CRS_POLAND = "EPSG:2180"  # metric CRS (PUWG 1992) for area/distance computations
DEFAULT_ADMIN_LEVEL = 9  # districts / "osiedla" of Polish cities in OSM


class OverpassError(RuntimeError):
    """Raised when no Overpass endpoint returned a usable response."""


def build_query(city: str, admin_level: int = DEFAULT_ADMIN_LEVEL) -> str:
    """Overpass QL returning district relations (with geometry) inside a city."""
    return (
        "[out:json][timeout:120];"
        f'area["name"="{city}"]["boundary"="administrative"]["admin_level"="8"]->.city;'
        f'relation(area.city)["boundary"="administrative"]["admin_level"="{admin_level}"];'
        "out geom;"
    )


@retry(
    retry=retry_if_exception_type((httpx.HTTPError, OverpassError)),
    wait=wait_exponential(multiplier=5, max=60),
    stop=stop_after_attempt(3),
    reraise=True,
)
def _fetch_overpass(query: str, user_agent: str, timeout_s: float) -> dict[str, Any]:
    errors: list[str] = []
    for endpoint in OVERPASS_ENDPOINTS:
        try:
            response = httpx.post(
                endpoint,
                data={"data": query},
                headers={"User-Agent": user_agent},
                timeout=timeout_s,
            )
            response.raise_for_status()
            payload: dict[str, Any] = response.json()
            log.info("Overpass response from %s", endpoint)
            return payload
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("Overpass endpoint %s failed: %s", endpoint, exc)
            errors.append(f"{endpoint}: {exc}")
    raise OverpassError("All Overpass endpoints failed: " + "; ".join(errors))


def _relation_to_geometry(relation: dict[str, Any]) -> Polygon | MultiPolygon | None:
    """Assemble an OSM multipolygon relation (``out geom``) into a shapely geometry."""
    outer: list[LineString] = []
    inner: list[LineString] = []
    for member in relation.get("members", []):
        if member.get("type") != "way" or "geometry" not in member:
            continue
        coords = [(pt["lon"], pt["lat"]) for pt in member["geometry"]]
        if len(coords) < 2:
            continue
        (inner if member.get("role") == "inner" else outer).append(LineString(coords))

    outer_polys = list(polygonize(outer))
    if not outer_polys:
        return None
    geometry = unary_union(outer_polys)
    inner_polys = list(polygonize(inner))
    if inner_polys:
        geometry = geometry.difference(unary_union(inner_polys))
    if isinstance(geometry, Polygon | MultiPolygon):
        return geometry
    return None


def overpass_to_geodataframe(payload: dict[str, Any]) -> gpd.GeoDataFrame:
    """Convert an Overpass JSON payload into a GeoDataFrame with ``district`` and ``osm_id``."""
    records: list[dict[str, Any]] = []
    for element in payload.get("elements", []):
        if element.get("type") != "relation":
            continue
        name = element.get("tags", {}).get("name")
        geometry = _relation_to_geometry(element)
        if not name or geometry is None:
            log.warning("Skipping relation %s (missing name or geometry)", element.get("id"))
            continue
        records.append({"district": name, "osm_id": element["id"], "geometry": geometry})
    gdf = gpd.GeoDataFrame(records, columns=["district", "osm_id", "geometry"], crs=CRS_WGS84)
    return gdf.sort_values("district").reset_index(drop=True)


def fetch_districts(
    city: str,
    *,
    admin_level: int = DEFAULT_ADMIN_LEVEL,
    user_agent: str = "apartment-price-map/0.1 (educational project)",
    timeout_s: float = 180.0,
) -> gpd.GeoDataFrame:
    """Download district polygons for ``city`` from Overpass."""
    payload = _fetch_overpass(build_query(city, admin_level), user_agent, timeout_s)
    gdf = overpass_to_geodataframe(payload)
    if gdf.empty:
        raise OverpassError(f"No districts (admin_level={admin_level}) found for {city!r}")
    log.info("Fetched %d districts for %s", len(gdf), city)
    return gdf


def save_districts(gdf: gpd.GeoDataFrame, path: Path, simplify_tolerance: float = 0.0) -> Path:
    """Save districts as GeoJSON, optionally simplified (tolerance in degrees)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    out = gdf.copy()
    if simplify_tolerance > 0:
        out["geometry"] = out.geometry.simplify(simplify_tolerance, preserve_topology=True)
    path.write_text(out.to_json(drop_id=True, to_wgs84=True), encoding="utf-8")
    return path


def load_districts(path: Path) -> gpd.GeoDataFrame:
    """Load a district GeoJSON and validate the expected schema."""
    if not path.exists():
        raise FileNotFoundError(f"District file not found: {path}. Run `apm districts` first.")
    gdf = gpd.read_file(path)
    if "district" not in gdf.columns:
        raise ValueError(f"{path} has no 'district' property")
    if gdf.crs is None:
        gdf = gdf.set_crs(CRS_WGS84)
    return gdf.to_crs(CRS_WGS84)[["district", "geometry"]]


def get_districts(
    city: str,
    cache_path: Path,
    *,
    fallback_path: Path | None = None,
    refresh: bool = False,
    admin_level: int = DEFAULT_ADMIN_LEVEL,
    user_agent: str = "apartment-price-map/0.1 (educational project)",
) -> gpd.GeoDataFrame:
    """Return districts from cache, downloading them if needed.

    If the download fails and ``fallback_path`` exists (e.g. the bundled sample boundaries),
    the fallback is used instead so that the pipeline still works offline.
    """
    if cache_path.exists() and not refresh:
        log.info("Using cached districts: %s", cache_path)
        return load_districts(cache_path)
    try:
        gdf = fetch_districts(city, admin_level=admin_level, user_agent=user_agent)
    except (OverpassError, httpx.HTTPError) as exc:
        if fallback_path is not None and fallback_path.exists():
            log.warning("Download failed (%s); using bundled %s", exc, fallback_path)
            return load_districts(fallback_path)
        raise
    save_districts(gdf, cache_path)
    log.info("Saved districts to %s", cache_path)
    return load_districts(cache_path)


def district_summary(gdf: gpd.GeoDataFrame) -> list[dict[str, Any]]:
    """Name and area (km²) of each district, for quick inspection."""
    metric = gdf.to_crs(CRS_POLAND)
    return [
        {"district": name, "area_km2": round(float(area) / 1e6, 2)}
        for name, area in zip(metric["district"], metric.geometry.area, strict=True)
    ]
