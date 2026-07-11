"""Idempotent: creates the catalog, schema, volume, and tables this project
needs. Safe to re-run — every statement is CREATE ... IF NOT EXISTS."""
from __future__ import annotations

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.sql import run_sql

STATEMENTS = [
    "CREATE CATALOG IF NOT EXISTS {catalog}",
    "CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}",
    "CREATE VOLUME IF NOT EXISTS {catalog}.{schema}.raw_files",
    """
    CREATE TABLE IF NOT EXISTS {catalog}.{schema}.articles (
      article_id STRING NOT NULL,
      headline STRING,
      short_description STRING,
      category STRING,
      authors STRING,
      link STRING,
      published_date DATE,
      search_text STRING,
      ingested_at TIMESTAMP
    ) USING DELTA
    """,
    """
    CREATE TABLE IF NOT EXISTS {catalog}.{schema}.search_events (
      event_id STRING NOT NULL,
      query STRING,
      result_count INT,
      user_id STRING,
      created_at TIMESTAMP
    ) USING DELTA
    """,
]


def main() -> None:
    settings = load_settings()
    for template in STATEMENTS:
        statement = template.format(catalog=settings.catalog, schema=settings.schema)
        run_sql(statement, settings.warehouse_id)
        print(f"OK: {statement.strip().splitlines()[0]}...")


if __name__ == "__main__":
    main()
