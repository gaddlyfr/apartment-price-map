"""Streamlit dashboard: map, filters, district ranking and price distribution.

Run with ``apm dashboard`` (or ``streamlit run app/dashboard.py``).
"""

from __future__ import annotations

import geopandas as gpd
import numpy as np
import pandas as pd
import streamlit as st
from streamlit_folium import st_folium

from apartment_price_map.config import get_settings
from apartment_price_map.logging_config import setup_logging
from apartment_price_map.pipeline import (
    ProcessResult,
    load_district_polygons,
    load_processed,
    run_processing,
)
from apartment_price_map.processing.stats import city_summary, compute_district_stats
from apartment_price_map.viz.map import build_map

st.set_page_config(page_title="Apartment price map", page_icon="🏠", layout="wide")
setup_logging()
settings = get_settings()


@st.cache_data(show_spinner="Loading data…")
def load_data() -> ProcessResult:
    result = load_processed(settings)
    if result is None:
        # Nothing processed yet: process (scraped or sample data) in memory.
        result = run_processing(settings, save=False)
    return result


@st.cache_resource(show_spinner=False)
def load_polygons() -> gpd.GeoDataFrame:
    return load_district_polygons(settings)


def filter_listings(
    df: pd.DataFrame,
    rooms: list[int],
    area: tuple[float, float],
    markets: list[str],
) -> pd.DataFrame:
    mask = df["area_m2"].between(*area)
    if rooms:
        room_values = df["rooms"].fillna(0).astype(int).clip(upper=5)
        mask &= room_values.isin(rooms)
    if markets:
        mask &= df["market"].isin(markets)
    return df.loc[mask]


result = load_data()
districts = load_polygons()
listings = result.listings.dropna(subset=["district"])

st.title(f"🏠 Apartment prices in {settings.city}")
if result.dataset == "sample":
    st.info("Showing **synthetic sample data**. Run `apm scrape` + `apm process` for real data.")

# --- Sidebar filters -------------------------------------------------------------------------
with st.sidebar:
    st.header("Filters")
    rooms = st.multiselect(
        "Rooms", options=[1, 2, 3, 4, 5], format_func=lambda r: "5+" if r == 5 else str(r)
    )
    area_min, area_max = float(listings["area_m2"].min()), float(listings["area_m2"].max())
    area = st.slider(
        "Area (m²)",
        min_value=float(np.floor(area_min)),
        max_value=float(np.ceil(area_max)),
        value=(float(np.floor(area_min)), float(np.ceil(area_max))),
        step=1.0,
    )
    market_labels = {"primary": "Primary (new build)", "secondary": "Secondary"}
    markets = st.multiselect(
        "Market", options=list(market_labels), format_func=lambda m: market_labels[m]
    )
    min_listings = st.number_input(
        "Min. listings per district", min_value=1, value=settings.min_listings_per_district
    )
    show_points = st.checkbox("Allow listing points layer on the map", value=True)

filtered = filter_listings(listings, rooms, area, markets)
stats = compute_district_stats(
    filtered,
    districts["district"],
    min_listings=int(min_listings),
)

# --- KPIs --------------------------------------------------------------------------------------
summary = city_summary(filtered)
col1, col2, col3, col4 = st.columns(4)
col1.metric("Listings", f"{summary['listings_count']:,}".replace(",", " "))
if summary["listings_count"]:
    col2.metric("Median price / m²", f"{summary['median_price_per_m2']:,.0f} PLN".replace(",", " "))
    col3.metric("Median price", f"{summary['median_price_pln']:,.0f} PLN".replace(",", " "))
    col4.metric("Median area", f"{summary['median_area_m2']:.1f} m²")

if filtered.empty:
    st.warning("No listings match the filters.")
    st.stop()

# --- Map + ranking -----------------------------------------------------------------------------
left, right = st.columns([5, 4])
with left:
    fmap = build_map(
        districts,
        stats,
        filtered if show_points else None,
        city=settings.city,
        dataset=result.dataset,
    )
    st_folium(fmap, height=560, use_container_width=True, returned_objects=[])

with right:
    st.subheader("District ranking")
    ranking = stats.loc[stats["enough_data"]].reset_index(drop=True)
    ranking.index += 1
    st.dataframe(
        ranking[["district", "median_price_per_m2", "p25", "p75", "listings_count"]],
        column_config={
            "district": "District",
            "median_price_per_m2": st.column_config.NumberColumn("Median PLN/m²", format="%.0f"),
            "p25": st.column_config.NumberColumn("p25", format="%.0f"),
            "p75": st.column_config.NumberColumn("p75", format="%.0f"),
            "listings_count": "Listings",
        },
        height=560,
        width="stretch",
    )
    too_few = stats.loc[~stats["enough_data"], "district"].tolist()
    if too_few:
        st.caption(f"Not enough data (< {min_listings} listings): {', '.join(too_few)}")

# --- Distribution for one district -------------------------------------------------------------
st.subheader("Price per m² distribution")
options = ["Whole city", *sorted(filtered["district"].unique())]
choice = st.selectbox("District", options)
subset = filtered if choice == "Whole city" else filtered[filtered["district"] == choice]
counts, edges = np.histogram(subset["price_per_m2"], bins=min(30, max(5, len(subset) // 4)))
hist = pd.DataFrame({"price_per_m2": np.round(edges[:-1]).astype(int), "listings": counts})
st.bar_chart(
    hist,
    x="price_per_m2",
    y="listings",
    x_label="Price per m² (PLN, bin start)",
    y_label="Listings",
)
st.caption(
    f"{len(subset)} listings · median {subset['price_per_m2'].median():,.0f} PLN/m²".replace(
        ",", " "
    )
)

st.caption(
    "District boundaries © OpenStreetMap contributors (ODbL). "
    "Asking prices, not transaction prices."
)
