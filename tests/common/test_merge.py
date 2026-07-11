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
