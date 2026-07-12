"""Idempotent: uploads a manually-downloaded Kaggle dataset file (no Kaggle
API or credentials needed) into the project's UC Volume, then builds/
refreshes the raw/bronze landing table `articles_raw` straight from it via
read_files(). This is the credential-free front door to real ingestion —
jobs/run_ingestion.py MERGEs from `articles_raw` into the governed
`articles` table, so the job itself never needs Kaggle credentials at run
time."""
from __future__ import annotations

import sys

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.sql import run_sql
from vectorless_agentic_search.ingestion.land_to_volume import upload_to_volume


def build_raw_table_sql(catalog: str, schema: str, volume_path: str) -> str:
    return (
        f"CREATE OR REPLACE TABLE {catalog}.{schema}.articles_raw AS "
        f"SELECT * FROM read_files('{volume_path}', format => 'json')"
    )


def main(local_path: str) -> None:
    settings = load_settings()
    volume_path = upload_to_volume(local_path, settings.catalog, settings.schema)
    print(f"Landed at {volume_path}")
    run_sql(build_raw_table_sql(settings.catalog, settings.schema, volume_path), settings.warehouse_id)
    print(f"OK: refreshed {settings.catalog}.{settings.schema}.articles_raw from {volume_path}")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit("usage: python -m scripts.land_local_file <path-to-downloaded-json>")
    main(sys.argv[1])
