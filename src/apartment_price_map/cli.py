"""Command line interface (``apm``)."""

from __future__ import annotations

import logging

import typer

from apartment_price_map.logging_config import setup_logging

app = typer.Typer(
    name="apm",
    help="Apartment price map: scrape listings, compute price/m² per district, draw a map.",
    no_args_is_help=True,
    add_completion=False,
)
log = logging.getLogger("apartment_price_map")


@app.callback()
def main(verbose: bool = typer.Option(False, "--verbose", "-v", help="Debug logging.")) -> None:
    """Apartment price map CLI."""
    setup_logging(verbose)


@app.command()
def sample() -> None:
    """Generate a synthetic sample dataset in data/sample/."""
    log.info("Not implemented yet.")


@app.command()
def districts() -> None:
    """Download and cache district boundaries for the configured city."""
    log.info("Not implemented yet.")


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
