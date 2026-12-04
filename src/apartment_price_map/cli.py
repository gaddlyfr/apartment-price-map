"""Command line interface (``apm``)."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, cast

import typer

from apartment_price_map.config import Settings, get_settings
from apartment_price_map.logging_config import setup_logging
from apartment_price_map.text import slugify

if TYPE_CHECKING:
    import pandas as pd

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


def _print_stats(stats: pd.DataFrame) -> None:
    typer.echo(f"{'District':<22}{'n':>5}{'median PLN/m²':>15}{'p25-p75':>18}")
    for row in stats.itertuples():
        if row.enough_data:
            spread = f"{row.p25:,.0f}-{row.p75:,.0f}"
            median = f"{row.median_price_per_m2:,.0f}"
        else:
            spread, median = "not enough data", "-"
        typer.echo(f"{row.district:<22}{row.listings_count:>5}{median:>15}{spread:>18}")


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
def scrape(
    pages: int | None = typer.Option(None, "--pages", min=1, help="Max result pages to fetch."),
    source: str | None = typer.Option(None, help="Scraper to use (see --help for the list)."),
    no_cache: bool = typer.Option(False, "--no-cache", help="Ignore cached responses."),
) -> None:
    """Scrape apartment listings politely (robots.txt, 2-5 s delays, retries, page cap)."""
    import asyncio

    from apartment_price_map.scraping import available_scrapers
    from apartment_price_map.scraping.browser import PageCache, PoliteBrowser
    from apartment_price_map.storage import upsert_raw_listings

    settings = get_settings()
    scrapers = available_scrapers()
    if not scrapers:
        typer.echo(
            "No portal scraper is enabled yet. Use the sample data (`apm sample`) "
            "or add a scraper in apartment_price_map/scraping/ (see base.py)."
        )
        raise typer.Exit(code=1)
    name = source or next(iter(scrapers))
    if name not in scrapers:
        raise typer.BadParameter(f"choose one of: {', '.join(scrapers)}", param_hint="--source")
    scraper = scrapers[name](settings)
    cache = None if no_cache or not settings.use_cache else PageCache(settings.cache_dir / name)

    async def _run() -> int:
        async with PoliteBrowser(
            user_agent=settings.user_agent,
            min_delay_s=settings.min_delay_s,
            max_delay_s=settings.max_delay_s,
            timeout_s=settings.request_timeout_s,
            cache=cache,
            headless=settings.headless,
        ) as browser:
            listings = await scraper.scrape(browser, pages or settings.max_pages)
        return upsert_raw_listings(settings.db_path, listings)

    saved = asyncio.run(_run())
    typer.echo(f"Saved {saved} listings from {name} to {settings.db_path}")


@app.command()
def process(
    dataset: str = typer.Option(
        "auto", help="auto (scraped if available, else sample), sample or scraped."
    ),
) -> None:
    """Clean listings, assign districts and compute per-district statistics."""
    from apartment_price_map.pipeline import Dataset, run_processing

    if dataset not in ("auto", "sample", "scraped"):
        raise typer.BadParameter("must be auto, sample or scraped", param_hint="--dataset")
    result = run_processing(get_settings(), cast(Dataset, dataset))
    _print_stats(result.stats)
    typer.echo(f"{len(result.listings)} clean listings ({result.dataset} data).")


@app.command(name="map")
def map_(
    markers: bool = typer.Option(True, help="Include a (toggleable) layer with listing points."),
    open_browser: bool = typer.Option(False, "--open", help="Open the map in a browser."),
) -> None:
    """Render the choropleth map to output/map.html."""
    from apartment_price_map.pipeline import load_district_polygons, load_processed, run_processing
    from apartment_price_map.viz.map import build_map, save_map

    settings = get_settings()
    result = load_processed(settings)
    if result is None:
        log.info("No processed data yet; running processing first.")
        result = run_processing(settings)
    fmap = build_map(
        load_district_polygons(settings),
        result.stats,
        result.listings if markers else None,
        city=settings.city,
        dataset=result.dataset,
        min_listings=settings.min_listings_per_district,
    )
    path = save_map(fmap, settings.map_path)
    typer.echo(f"Map saved to {path}")
    if open_browser:
        import webbrowser

        webbrowser.open(path.resolve().as_uri())


@app.command()
def dashboard(port: int = typer.Option(8501, help="Port to serve the dashboard on.")) -> None:
    """Launch the Streamlit dashboard (works on sample data if nothing was scraped)."""
    import subprocess
    import sys
    from pathlib import Path

    script = Path("app/dashboard.py")
    if not script.exists():  # running from outside the repo root
        script = Path(__file__).resolve().parents[2] / "app" / "dashboard.py"
    command = [sys.executable, "-m", "streamlit", "run", str(script), "--server.port", str(port)]
    raise typer.Exit(subprocess.call(command))


@app.command(name="run-all")
def run_all(
    pages: int | None = typer.Option(None, "--pages", min=1, help="Max result pages to scrape."),
) -> None:
    """Run the full pipeline: districts -> scrape -> process -> map."""
    from apartment_price_map.scraping import available_scrapers

    districts(city=None, admin_level=9, refresh=False)
    if available_scrapers():
        scrape(pages=pages, source=None, no_cache=False)
    else:
        log.warning("No portal scraper enabled; continuing with existing or sample data.")
    process(dataset="auto")
    map_(markers=True, open_browser=False)
