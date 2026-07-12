"""Databricks Job entrypoint: idempotent MERGE from the raw/bronze landing
table `articles_raw` into the governed `articles` table. Deliberately has
no Kaggle API dependency and needs no credentials at run time —
`articles_raw` is populated separately, either by a human running
`python -m scripts.land_local_file <path>` against a manually-downloaded
dataset file, or by `python -m scripts.fetch_kaggle_dataset` for users who
do have Kaggle credentials. This keeps the bundle job itself
credential-free while still being a real, idempotent transform step
(MERGE keyed on sha2(link, 256), safe to re-run any time articles_raw is
refreshed)."""
from __future__ import annotations

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.merge import build_articles_merge
from vectorless_agentic_search.common.sql import run_sql


def main() -> None:
    settings = load_settings()

    source_select = f"""
    SELECT
      category,
      headline,
      short_description,
      authors,
      link,
      to_date(date) AS published_date
    FROM {settings.catalog}.{settings.schema}.articles_raw
    """
    merge_sql = build_articles_merge(settings.catalog, settings.schema, source_select)
    run_sql(merge_sql, settings.warehouse_id)
    print("OK: merged articles_raw into articles")


if __name__ == "__main__":
    main()
