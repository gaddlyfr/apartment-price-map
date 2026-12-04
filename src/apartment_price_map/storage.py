"""Persistence: SQLite as the system of record, Parquet exports for analysis/dashboard."""

from __future__ import annotations

import logging
import sqlite3
from collections.abc import Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

import pandas as pd

from apartment_price_map.models import Listing

log = logging.getLogger(__name__)

RAW_TABLE = "raw_listings"
CLEAN_TABLE = "listings"
STATS_TABLE = "district_stats"

_RAW_SCHEMA = f"""
CREATE TABLE IF NOT EXISTS {RAW_TABLE} (
    source        TEXT NOT NULL,
    listing_id    TEXT NOT NULL,
    url           TEXT NOT NULL,
    price_pln     REAL NOT NULL,
    area_m2       REAL NOT NULL,
    price_per_m2  REAL NOT NULL,
    rooms         INTEGER,
    floor         INTEGER,
    build_year    INTEGER,
    market        TEXT,
    district_raw  TEXT,
    lat           REAL,
    lon           REAL,
    district      TEXT,
    scraped_at    TEXT NOT NULL,
    PRIMARY KEY (source, listing_id)
)
"""


@contextmanager
def connect(db_path: Path) -> Iterator[sqlite3.Connection]:
    """Open a SQLite connection, creating the schema if needed."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(db_path)
    try:
        conn.execute(_RAW_SCHEMA)
        yield conn
        conn.commit()
    finally:
        conn.close()


def upsert_raw_listings(db_path: Path, listings: Iterable[Listing]) -> int:
    """Insert or update scraped listings (latest scrape wins). Returns rows written."""
    rows = [listing.model_dump(mode="json") for listing in listings]
    if not rows:
        return 0
    columns = list(rows[0])
    placeholders = ", ".join(f":{c}" for c in columns)
    sql = (
        f"INSERT INTO {RAW_TABLE} ({', '.join(columns)}) VALUES ({placeholders}) "
        "ON CONFLICT(source, listing_id) DO UPDATE SET "
        + ", ".join(f"{c}=excluded.{c}" for c in columns if c not in ("source", "listing_id"))
    )
    with connect(db_path) as conn:
        conn.executemany(sql, rows)
    log.info("Upserted %d listings into %s", len(rows), db_path)
    return len(rows)


def load_raw_listings(db_path: Path) -> pd.DataFrame:
    """All scraped listings (empty frame if the database does not exist yet)."""
    if not db_path.exists():
        return pd.DataFrame()
    with connect(db_path) as conn:
        return pd.read_sql_query(f"SELECT * FROM {RAW_TABLE}", conn)


def save_table(db_path: Path, df: pd.DataFrame, table: str) -> None:
    """Replace ``table`` with the contents of ``df``."""
    out = df.copy()
    for col in out.select_dtypes(include=["datetimetz", "datetime"]).columns:
        out[col] = out[col].astype(str)
    with connect(db_path) as conn:
        out.to_sql(table, conn, if_exists="replace", index=False)


def load_table(db_path: Path, table: str) -> pd.DataFrame:
    """Read a whole table (empty frame if missing)."""
    if not db_path.exists():
        return pd.DataFrame()
    with connect(db_path) as conn:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        if not exists:
            return pd.DataFrame()
        return pd.read_sql_query(f"SELECT * FROM {table}", conn)


def export_parquet(df: pd.DataFrame, path: Path) -> Path:
    """Write ``df`` to Parquet, creating parent directories."""
    path.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(path, index=False)
    return path
