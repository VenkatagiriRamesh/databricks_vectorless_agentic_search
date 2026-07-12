from __future__ import annotations


def build_articles_merge(catalog: str, schema: str, source_select: str) -> str:
    """Build the idempotent MERGE used to land articles into the governed table.

    article_id is a deterministic hash of the article's link, so re-running
    ingestion (or bootstrap) with the same rows never creates duplicates —
    this is the idempotency contract both the Kaggle pipeline and the
    sample-data bootstrap rely on. The source is deduplicated by link before
    the MERGE's ON clause runs: the real Kaggle dataset contains duplicate
    rows for the same link, and an un-deduplicated source silently produces
    duplicate target rows on first insert, then fails outright on any later
    re-run with DELTA_MULTIPLE_SOURCE_ROW_MATCHING_TARGET_ROW_IN_MERGE once
    those rows exist as MERGE targets (verified live).
    """
    return f"""
MERGE INTO {catalog}.{schema}.articles AS target
USING (
  SELECT
    sha2(link, 256) AS article_id,
    headline,
    short_description,
    category,
    authors,
    link,
    published_date,
    lower(concat_ws(' ', headline, short_description)) AS search_text,
    current_timestamp() AS ingested_at
  FROM ({source_select}) AS src
  WHERE link IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (PARTITION BY link ORDER BY link) = 1
) AS source
ON target.article_id = source.article_id
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
""".strip()
