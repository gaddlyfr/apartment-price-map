"""Logging setup shared by the CLI and the dashboard."""

from __future__ import annotations

import logging


def setup_logging(verbose: bool = False) -> None:
    """Configure root logging once with a compact, readable format."""
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        force=True,
    )
    # Silence chatty third-party loggers.
    for noisy in ("httpx", "httpcore", "urllib3", "asyncio", "fiona", "pyogrio"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
