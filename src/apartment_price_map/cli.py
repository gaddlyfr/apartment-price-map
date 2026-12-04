"""Command line interface (``apm``)."""

from __future__ import annotations

import logging

import typer

from apartment_price_map.config import Settings, get_settings
from apartment_price_map.logging_config import setup_logging
from apartment_price_map.text import slugify

app = typer.Typer(
    name="apm",
    help="Apartment price map: scrape listings, compute price/m² per district, draw a map.",
    no_args_is_help=True,
    add_completion=False,
)
log = logging.getLogger("apartment_price_map")


def _settings_for_city(city: str | None) -> Settings:
    settings = get_settings()
    if city is None or city == settings.city:
        return settings
    slug = slugify(city)
    return settings.model_copy(update={"city": city, "city_slug": slug})


@app.callback()
def main(verbose: bool = typer.Option(False, "--verbose", "-v", help="Debug logging.")) -> None:
    """Apartment price map CLI."""
    setup_logging(verbose)


@app.command()
def sample(
    n: int = typer.Option(500, "--n", "-n", min=10, help="Number of synthetic listings."),
    seed: int = typer.Option(42, help="Random seed (deterministic output)."),
) -> None:
    """Generate a synthetic sample dataset in data/sample/ (no scraping needed)."""
    from apartment_price_map.sample import write_sample

    settings = get_settings()
    write_sample(settings.sample_districts_path, settings.sample_listings_path, n, seed)


@app.command()
def districts(
    city: str | None = typer.Option(None, help="City name as in OSM, e.g. 'Kraków'."),
    admin_level: int = typer.Option(9, help="OSM admin_level of districts inside the city."),
    refresh: bool = typer.Option(False, help="Re-download even if cached."),
) -> None:
    """Download and cache district boundaries (OpenStreetMap / Overpass API)."""
    from apartment_price_map.geo.districts import district_summary, get_districts

    settings = _settings_for_city(city)
    gdf = get_districts(
        settings.city,
        settings.districts_path,
        fallback_path=settings.sample_districts_path,
        refresh=refresh,
        admin_level=admin_level,
        user_agent=settings.nominatim_user_agent,
    )
    for row in district_summary(gdf):
        typer.echo(f"  {row['district']:<24} {row['area_km2']:>7.2f} km²")
    typer.echo(f"{len(gdf)} districts -> {settings.districts_path}")


@app.command()
def scrape() -> None:
    """Scrape apartment listings (rate limited, page-capped)."""
    log.info("Not implemented yet.")


@app.command()
def process() -> None:
    """Clean listings, assign districts and compute statistics."""
    log.info("Not implemented yet.")


@app.command(name="map")
def map_() -> None:
    """Render the choropleth map to output/map.html."""
    log.info("Not implemented yet.")


@app.command()
def dashboard() -> None:
    """Launch the Streamlit dashboard."""
    log.info("Not implemented yet.")


@app.command(name="run-all")
def run_all() -> None:
    """Run the full pipeline: districts -> scrape -> process -> map."""
    log.info("Not implemented yet.")
