"""Databricks Job entrypoint: real Kaggle -> Volume -> MERGE ingestion.
Requires KAGGLE_USERNAME / KAGGLE_KEY (job env vars backed by a Databricks
secret scope, or a local ~/.kaggle/kaggle.json when run locally). Uses
read_files(), a serverless-SQL-warehouse table function, so no Spark
cluster is required to parse the landed JSON."""
from __future__ import annotations

import tempfile

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.merge import build_articles_merge
from vectorless_agentic_search.common.sql import run_sql
from vectorless_agentic_search.ingestion.kaggle_client import (
    DATASET_REF,
    download_dataset,
    fetch_dataset_info,
)
from vectorless_agentic_search.ingestion.land_to_volume import upload_to_volume


def main() -> None:
    settings = load_settings()

    info = fetch_dataset_info(DATASET_REF)
    print(f"Dataset {info.ref}: {info.size_bytes} bytes, license={info.license_name}")

    with tempfile.TemporaryDirectory() as tmp:
        local_path = download_dataset(DATASET_REF, tmp)
        volume_path = upload_to_volume(local_path, settings.catalog, settings.schema)
        print(f"Landed at {volume_path}")

    source_select = f"""
    SELECT
      category,
      headline,
      short_description,
      authors,
      link,
      to_date(date) AS published_date
    FROM read_files('{volume_path}', format => 'json')
    """
    merge_sql = build_articles_merge(settings.catalog, settings.schema, source_select)
    run_sql(merge_sql, settings.warehouse_id)
    print("OK: merged Kaggle dataset into articles")


if __name__ == "__main__":
    main()
