"""Generate the synthetic sample dataset in data/sample/.

Equivalent to ``apm sample``; kept as a standalone script for discoverability.
"""

from __future__ import annotations

import argparse

from apartment_price_map.config import get_settings
from apartment_price_map.logging_config import setup_logging
from apartment_price_map.sample import write_sample


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("-n", type=int, default=500, help="number of listings")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    setup_logging()
    settings = get_settings()
    write_sample(settings.sample_districts_path, settings.sample_listings_path, args.n, args.seed)


if __name__ == "__main__":
    main()
