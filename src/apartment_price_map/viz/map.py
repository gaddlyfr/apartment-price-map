"""Interactive choropleth map of median price per m² by district (folium)."""

from __future__ import annotations

import html
import logging
from collections.abc import Hashable
from pathlib import Path
from typing import Any

import branca.colormap as cm
import folium
import geopandas as gpd
import pandas as pd
from branca.element import Element
from folium.plugins import MarkerCluster

log = logging.getLogger(__name__)

NO_DATA_COLOR = "#bdbdbd"
# Sequential palette (light = cheaper, dark = pricier).
PALETTE = ["#fff5eb", "#fdd0a2", "#fd8d3c", "#d94801", "#7f2704"]
MAX_MARKERS = 3_000


def _fmt_pln(value: Any) -> str:
    if value is None or pd.isna(value):
        return "-"
    return f"{float(value):,.0f}".replace(",", " ")


def prepare_map_frame(
    districts: gpd.GeoDataFrame, stats: pd.DataFrame, min_listings: int | None = None
) -> gpd.GeoDataFrame:
    """Join stats onto district polygons and add display-ready tooltip columns."""
    columns = ["district", "listings_count", "median_price_per_m2", "p25", "p75"]
    if "enough_data" in stats.columns:
        columns.append("enough_data")
    merged = districts[["district", "geometry"]].merge(stats[columns], on="district", how="left")
    merged["listings_count"] = merged["listings_count"].fillna(0).astype(int)
    if min_listings is not None:
        merged["enough_data"] = merged["listings_count"] >= min_listings
    elif "enough_data" not in merged.columns:
        merged["enough_data"] = merged["listings_count"] > 0
    merged["enough_data"] = merged["enough_data"].fillna(False).astype(bool)
    merged["median_label"] = [
        f"{_fmt_pln(v)} PLN/m²" if ok else "not enough data"
        for v, ok in zip(merged["median_price_per_m2"], merged["enough_data"], strict=True)
    ]
    merged["range_label"] = [
        f"{_fmt_pln(lo)} - {_fmt_pln(hi)} PLN/m²" if ok else "-"
        for lo, hi, ok in zip(merged["p25"], merged["p75"], merged["enough_data"], strict=True)
    ]
    return gpd.GeoDataFrame(merged, geometry="geometry", crs=districts.crs).to_crs("EPSG:4326")


def build_colormap(values: pd.Series) -> cm.LinearColormap:
    """Sequential colour scale spanning the observed medians."""
    clean = values.dropna()
    vmin = float(clean.min()) if not clean.empty else 0.0
    vmax = float(clean.max()) if not clean.empty else 1.0
    if vmin == vmax:
        vmax = vmin + 1
    colormap = cm.LinearColormap(PALETTE, vmin=vmin, vmax=vmax)
    colormap.caption = "Median asking price per m² (PLN)"
    return colormap


def build_map(
    districts: gpd.GeoDataFrame,
    stats: pd.DataFrame,
    listings: pd.DataFrame | None = None,
    *,
    city: str = "",
    dataset: str | None = None,
    min_listings: int | None = None,
) -> folium.Map:
    """Build the folium map: choropleth + tooltips, optional listing markers layer."""
    frame = prepare_map_frame(districts, stats, min_listings)
    reliable = frame.loc[frame["enough_data"], "median_price_per_m2"]
    colormap = build_colormap(reliable)

    bounds = frame.total_bounds  # minx, miny, maxx, maxy
    fmap = folium.Map(tiles="OpenStreetMap", control_scale=True)
    fmap.fit_bounds([[bounds[1], bounds[0]], [bounds[3], bounds[2]]])

    def style(feature: dict[str, Any]) -> dict[str, Any]:
        props = feature["properties"]
        value = props.get("median_price_per_m2")
        has_data = bool(props.get("enough_data")) and value is not None
        return {
            "fillColor": colormap(value) if has_data else NO_DATA_COLOR,
            "fillOpacity": 0.75 if has_data else 0.45,
            "color": "#4a4a4a",
            "weight": 1,
            "dashArray": None if has_data else "4 4",
        }

    geojson_frame = frame[
        [
            "district",
            "listings_count",
            "median_price_per_m2",
            "enough_data",
            "median_label",
            "range_label",
            "geometry",
        ]
    ]
    folium.GeoJson(
        geojson_frame.to_json(),
        name="Median price per m²",
        style_function=style,
        highlight_function=lambda _: {"weight": 3, "color": "#000000", "fillOpacity": 0.85},
        tooltip=folium.GeoJsonTooltip(
            fields=["district", "median_label", "listings_count", "range_label"],
            aliases=["District", "Median", "Listings", "Middle 50% (p25-p75)"],
            sticky=True,
        ),
    ).add_to(fmap)
    colormap.add_to(fmap)

    if listings is not None and not listings.empty:
        _add_listing_markers(fmap, listings)

    folium.LayerControl(collapsed=False).add_to(fmap)
    root: Any = fmap.get_root()
    root.html.add_child(Element(_overlay_html(city, frame, dataset)))
    return fmap


def _add_listing_markers(fmap: folium.Map, listings: pd.DataFrame) -> None:
    located = listings.dropna(subset=["lat", "lon"])
    if len(located) > MAX_MARKERS:
        located = located.sample(MAX_MARKERS, random_state=0)
    cluster = MarkerCluster(name="Listings", show=False)
    row: dict[Hashable, Any]
    for row in located.to_dict("records"):
        rooms = "" if pd.isna(row["rooms"]) else f"{int(row['rooms'])} rooms, "
        popup = (
            f"<b>{_fmt_pln(row['price_pln'])} PLN</b><br>"
            f"{rooms}{row['area_m2']:.1f} m²<br>{_fmt_pln(row['price_per_m2'])} PLN/m²"
        )
        url = row.get("url")
        if isinstance(url, str) and url.startswith("http"):
            popup += f'<br><a href="{html.escape(url)}" target="_blank">listing</a>'
        folium.CircleMarker(
            location=[float(row["lat"]), float(row["lon"])],
            radius=4,
            weight=1,
            color="#08306b",
            fill=True,
            fill_opacity=0.7,
            popup=folium.Popup(popup, max_width=220),
        ).add_to(cluster)
    cluster.add_to(fmap)


def _overlay_html(city: str, frame: gpd.GeoDataFrame, dataset: str | None) -> str:
    title = html.escape(f"Apartment prices in {city}" if city else "Apartment prices")
    total = int(frame["listings_count"].sum())
    note = " · synthetic sample data" if dataset == "sample" else ""
    return f"""
<div style="position: fixed; bottom: 28px; right: 10px; z-index: 9999; background: white;
            padding: 8px 12px; border-radius: 6px; box-shadow: 0 1px 4px rgba(0,0,0,.3);
            font-family: system-ui, sans-serif; font-size: 13px;">
  <div style="font-size: 16px; font-weight: 600;">{title}</div>
  <div>Median asking price per m² by district · {total} listings{note}</div>
  <div style="margin-top: 4px;">
    <span style="display: inline-block; width: 12px; height: 12px; background: {NO_DATA_COLOR};
                 border: 1px dashed #4a4a4a; vertical-align: middle;"></span>
    not enough data
  </div>
</div>
"""


def save_map(fmap: folium.Map, path: Path) -> Path:
    """Write the map to a standalone HTML file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fmap.save(str(path))
    log.info("Map written to %s", path)
    return path
