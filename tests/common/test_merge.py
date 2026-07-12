from vectorless_agentic_search.common.merge import build_articles_merge


def test_build_articles_merge_shape():
    sql = build_articles_merge(
        catalog="vectorless_agentic_search",
        schema="news_search",
        source_select="SELECT headline, short_description, category, authors, link, published_date FROM src",
    )

    assert "MERGE INTO vectorless_agentic_search.news_search.articles AS target" in sql
    assert "sha2(link, 256) AS article_id" in sql
    assert "ON target.article_id = source.article_id" in sql
    assert "WHEN MATCHED THEN UPDATE SET *" in sql
    assert "WHEN NOT MATCHED THEN INSERT *" in sql
    assert "WHERE link IS NOT NULL" in sql


def test_build_articles_merge_deduplicates_source_rows_by_link():
    # The real Kaggle HuffPost dataset contains duplicate rows for the same
    # link. Without dedup, a MERGE's WHEN NOT MATCHED -> INSERT path
    # silently accepts duplicate source rows on first run (Delta's ambiguity
    # check only fires when a target row already exists to be UPDATEd), so
    # duplicates land in `articles` invisibly — then any later re-run of the
    # exact same MERGE fails outright with DELTA_MULTIPLE_SOURCE_ROW_
    # MATCHING_TARGET_ROW_IN_MERGE once those rows do exist as targets.
    # Verified live against the real dataset. Deduplicating in the source
    # subquery, before the MERGE's ON clause ever runs, prevents both.
    sql = build_articles_merge(
        catalog="vectorless_agentic_search",
        schema="news_search",
        source_select="SELECT headline, short_description, category, authors, link, published_date FROM src",
    )

    assert "QUALIFY ROW_NUMBER() OVER (PARTITION BY link ORDER BY link) = 1" in sql
