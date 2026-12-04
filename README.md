# apartment-price-map

**Apartment asking prices per m², by district, on an interactive map. It collects listings, cleans them, assigns each one to a district and draws a choropleth map and a dashboard.**

[![CI](https://github.com/gaddlyfr/apartment-price-map/actions/workflows/ci.yml/badge.svg)](https://github.com/gaddlyfr/apartment-price-map/actions/workflows/ci.yml)
![Python](https://img.shields.io/badge/python-3.12%2B-blue)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

![Choropleth map of median price per m² in Białystok](docs/images/map.png)

> The screenshots show the bundled **synthetic** sample data, not real market prices.

## Features

- **Polite scraping framework** (Playwright). It checks robots.txt, waits a random 2–5 s between requests that run one at a time, retries with backoff and honours `Retry-After`, caches pages locally and stops at a page limit. It collects no personal data.
- **District boundaries from OpenStreetMap** via the Overpass API, with mirror fallback, a local cache and bundled boundaries for offline use.
- **District assignment** in three steps: spatial join on coordinates, then matching the district name from the listing text (handles diacritics, aliases and Roman numerals), then optional Nominatim geocoding (at most 1 request/s, cached).
- **Cleaning**: validation with pydantic, deduplication by id and by a price, area and location heuristic, and outlier removal by IQR per district.
- **Statistics**: per district median, mean, p25/p75 and median area. Districts with too few listings are marked "not enough data".
- **Interactive map** (folium): a choropleth with tooltips and an optional clustered layer of listing points.
- **Dashboard** (Streamlit): filters by rooms, area and market, a district ranking and a histogram for each district.
- **Engineering**: typed throughout (mypy strict), ruff, 100+ tests, GitHub Actions CI, Docker.

## Quick start (sample data, no scraping)

```bash
git clone https://github.com/gaddlyfr/apartment-price-map.git && cd apartment-price-map
uv sync
uv run apm map --open        # processes data/sample/ and opens output/map.html
```

To get the dashboard, run `uv run apm dashboard` and open <http://localhost:8501>. Docker also works: `docker compose up` serves the dashboard at the same address.

![Dashboard](docs/images/dashboard.png)

## Full run

```bash
uv sync
uv run playwright install chromium   # browser used for scraping
cp .env.example .env                 # optional: city, limits, outlier settings…

uv run apm districts                 # download + cache district boundaries (OSM)
uv run apm scrape --pages 20         # scrape listings into data/apartments.db
uv run apm process                   # clean -> assign districts -> statistics
uv run apm map                       # output/map.html
uv run apm dashboard                 # Streamlit dashboard
uv run apm run-all                   # districts -> scrape -> process -> map
```

`uv run apm sample` regenerates the synthetic dataset. Every command takes `--help`.

> **Scraper status:** the scraping infrastructure is complete and tested, but **no portal
> scraper is enabled yet**. Each portal's terms of service have to be reviewed before a
> scraper is added (see [Limitations and ethics](#limitations-and-ethics)). To add one,
> subclass `BaseScraper` in `src/apartment_price_map/scraping/` and decorate it with
> `@register`. Until then, `apm process` uses the sample data.

### Configuration

All settings are environment variables with the `APM_` prefix, or entries in a `.env` file. [`.env.example`](.env.example) lists them all.

| Variable | Default | Meaning |
|---|---|---|
| `APM_CITY` / `APM_CITY_SLUG` | `Białystok` / `bialystok` | City to analyse (OSM name / file slug) |
| `APM_MAX_PAGES` | `20` | Result pages per scrape run |
| `APM_MIN_DELAY_S` / `APM_MAX_DELAY_S` | `2` / `5` | Random delay between requests |
| `APM_OUTLIER_METHOD` | `iqr` | `iqr` (per district) or `percentile` (global) |
| `APM_MIN_LISTINGS_PER_DISTRICT` | `5` | Below this, a district shows "not enough data" |
| `APM_GEOCODING_ENABLED` | `false` | Nominatim fallback for listings without coordinates |

For another city, run `apm districts --city "Kraków"`. Adjust `--admin-level` if the city's districts use a different OSM level.

## Architecture

```mermaid
flowchart LR
    A[Portal search pages] -->|PoliteBrowser<br/>robots.txt · delays · retries · cache| B[Scraper + parsers]
    S[Synthetic sample<br/>data/sample/] --> C
    B -->|Listing models| D[(SQLite<br/>raw_listings)]
    D --> C[Validate + deduplicate]
    O[OSM / Overpass<br/>district polygons] --> E
    C --> E[Assign district<br/>spatial join → name match → geocode]
    E --> F[Remove outliers<br/>IQR per district]
    F --> G[District stats<br/>median · p25 · p75]
    G --> H[(SQLite + Parquet)]
    H --> I[folium map<br/>output/map.html]
    H --> J[Streamlit dashboard]
```

```
src/apartment_price_map/
├── config.py          settings (pydantic-settings)
├── models.py          Listing, DistrictStats
├── cli.py             typer CLI (apm)
├── pipeline.py        processing orchestration
├── storage.py         SQLite + Parquet
├── sample.py          synthetic data generator
├── scraping/          base.py (interface), browser.py (polite fetching), parsing.py
├── geo/               districts.py (OSM), assign.py (spatial join + names), geocoding.py
├── processing/        cleaning.py, stats.py
└── viz/map.py         folium choropleth
app/dashboard.py       Streamlit
```

## Technical decisions

- **Median as the main metric.** Asking prices are right-skewed: a few luxury penthouses or "price on request = 1 PLN" listings pull the mean far off. The median and the p25–p75 range describe a typical flat better and are stable on small samples.
- **Outliers: IQR per district.** A price that is normal in the city centre can be an outlier in a peripheral district. Each district therefore uses its own bounds, `[Q1 − 1.5·IQR, Q3 + 1.5·IQR]`. Districts with fewer than 8 listings fall back to city-wide bounds, because quartiles of 3 values mean little. A global percentile cut is available as an alternative.
- **District assignment.** Coordinates are the most reliable source, so a spatial join with OSM polygons comes first. Listings without coordinates are matched by the district name in their location text. Names are normalised: `"Os. Dziesięciny 1"` → `dziesieciny i`, and aliases such as `Praga Płd.` → `Praga-Południe` are applied. Nominatim geocoding is the last resort. It is off by default and limited to 1 request/s with a persistent cache, as the Nominatim usage policy requires.
- **Coordinate systems.** Data is stored in EPSG:4326. Areas and distances are computed in EPSG:2180, the metric PUWG 1992 system.
- **Playwright for fetching.** Portals render with JavaScript and may block plain HTTP clients. The parsers prefer embedded JSON (`__NEXT_DATA__`) over CSS selectors, because embedded JSON survives redesigns better. Parsing is a set of pure functions, tested on saved fixtures without network access.
- **SQLite and Parquet.** SQLite needs no server and stores the raw listings, with an upsert on `(source, listing_id)`. Parquet exports keep the dashboard fast and are convenient for notebooks.
- **Synthetic sample data.** Scraped data never goes into the repository. A deterministic generator produces about 500 realistic listings, including messy cases such as missing coordinates, misspelled districts, duplicates and outliers. This lets anyone run the project and its tests offline.

## Example insights

_To be filled in after a run on real data: top 3 most and least expensive districts, the spread between them, and the share of the primary market._

## Limitations and ethics

- These are **asking prices**, not transaction prices. They are usually higher than final sale prices.
- Small districts often have too few listings for reliable statistics and are marked as such.
- **Scraping ethics.** This is an educational project. Before scraping a portal, check its `robots.txt` and its terms of service. Some portals forbid reusing or aggregating their content without permission (for example, Otodom's terms, §2.3). The scraper is deliberately slow, never sends requests in parallel, stops at a page limit and stores only apartment parameters: no names, phone numbers, e-mails or agency names. Scraped data stays local (`data/` is git-ignored).
- District boundaries come from OpenStreetMap, © OpenStreetMap contributors, under the [ODbL](https://opendatacommons.org/licenses/odbl/).

## Roadmap

- [ ] A portal scraper, once a source whose terms allow it has been chosen
- [ ] Price history over time (scheduled scraping, trend per district)
- [ ] An ML price model (regression + SHAP) as a dashboard tab
- [ ] A second data source and a comparison of portals
- [ ] Multiple cities and comparisons between them
- [ ] An H3 hexagon map instead of districts
- [ ] Dashboard deployment on Streamlit Community Cloud (sample data)

## Development

```bash
make lint     # ruff check + ruff format --check + mypy
make test     # pytest -m "not network"
make format   # auto-fix
```

Tests that need the network or a browser are marked `@pytest.mark.network` and skipped in CI. Run them with `make test-all`.

## License

[MIT](LICENSE)
