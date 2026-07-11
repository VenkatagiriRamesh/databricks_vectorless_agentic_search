"""SQL text for the 8 vectorless search tools. Every RETURN body is plain
SQL — ILIKE token matching plus window functions for relevance — no
embeddings, no vector index, no AI/Vector Search calls anywhere."""
from __future__ import annotations

FUNCTION_DEFINITIONS: dict[str, str] = {
    "search_articles": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.search_articles(
  p_query STRING COMMENT 'Free-text keyword search query',
  p_category STRING DEFAULT NULL COMMENT 'Optional category filter, exact match',
  p_limit_n INT DEFAULT 10 COMMENT 'Max rows to return'
)
RETURNS TABLE (
  article_id STRING, headline STRING, short_description STRING,
  category STRING, published_date DATE, relevance_score BIGINT
)
COMMENT 'Keyword search over news articles, scored by token overlap. Plain SQL only.'
RETURN
  WITH tokens AS (
    SELECT explode(filter(split(lower(trim(p_query)), '[^a-z0-9]+'), t -> t != '')) AS token
  ),
  matches AS (
    SELECT a.article_id, a.headline, a.short_description, a.category, a.published_date, a.search_text
    FROM {catalog}.{schema}.articles a
    WHERE (p_category IS NULL OR a.category = p_category)
  ),
  scored AS (
    SELECT m.article_id, m.headline, m.short_description, m.category, m.published_date,
           count(t.token) AS relevance_score
    FROM matches m
    LEFT JOIN tokens t ON m.search_text ILIKE concat('%', t.token, '%')
    GROUP BY m.article_id, m.headline, m.short_description, m.category, m.published_date
  )
  SELECT article_id, headline, short_description, category, published_date, relevance_score
  FROM (
    SELECT article_id, headline, short_description, category, published_date, relevance_score,
           ROW_NUMBER() OVER (ORDER BY relevance_score DESC, published_date DESC) AS rn
    FROM scored
    WHERE relevance_score > 0
  ) ranked
  WHERE rn <= p_limit_n
  ORDER BY relevance_score DESC, published_date DESC
""",
    "get_article_by_id": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.get_article_by_id(
  p_article_id STRING COMMENT 'article_id to look up'
)
RETURNS TABLE (
  article_id STRING, headline STRING, short_description STRING, category STRING,
  authors STRING, link STRING, published_date DATE
)
COMMENT 'Exact lookup of a single article by its id.'
RETURN
  SELECT article_id, headline, short_description, category, authors, link, published_date
  FROM {catalog}.{schema}.articles
  WHERE article_id = p_article_id
""",
    "browse_by_category": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.browse_by_category(
  p_category STRING COMMENT 'Category to browse, exact match',
  p_limit_n INT DEFAULT 20 COMMENT 'Max rows to return'
)
RETURNS TABLE (
  article_id STRING, headline STRING, short_description STRING, category STRING, published_date DATE
)
COMMENT 'Deterministic browse of articles in a category, most recent first.'
RETURN
  SELECT article_id, headline, short_description, category, published_date
  FROM (
    SELECT article_id, headline, short_description, category, published_date,
           ROW_NUMBER() OVER (ORDER BY published_date DESC) AS rn
    FROM {catalog}.{schema}.articles
    WHERE category = p_category
  ) ranked
  WHERE rn <= p_limit_n
  ORDER BY published_date DESC
""",
    "browse_by_date_range": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.browse_by_date_range(
  p_start_date DATE COMMENT 'Inclusive start date',
  p_end_date DATE COMMENT 'Inclusive end date',
  p_category STRING DEFAULT NULL COMMENT 'Optional category filter',
  p_limit_n INT DEFAULT 20 COMMENT 'Max rows to return'
)
RETURNS TABLE (
  article_id STRING, headline STRING, short_description STRING, category STRING, published_date DATE
)
COMMENT 'Deterministic browse of articles published within a date range.'
RETURN
  SELECT article_id, headline, short_description, category, published_date
  FROM (
    SELECT article_id, headline, short_description, category, published_date,
           ROW_NUMBER() OVER (ORDER BY published_date DESC) AS rn
    FROM {catalog}.{schema}.articles
    WHERE published_date BETWEEN p_start_date AND p_end_date
      AND (p_category IS NULL OR category = p_category)
  ) ranked
  WHERE rn <= p_limit_n
  ORDER BY published_date DESC
""",
    "compare_articles": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.compare_articles(
  p_article_id_a STRING COMMENT 'First article id',
  p_article_id_b STRING COMMENT 'Second article id'
)
RETURNS TABLE (
  article_id STRING, headline STRING, category STRING, published_date DATE,
  same_category BOOLEAN, days_apart INT
)
COMMENT 'Side-by-side comparison of two articles by id.'
RETURN
  WITH a AS (
    SELECT * FROM {catalog}.{schema}.articles WHERE article_id = p_article_id_a
  ),
  b AS (
    SELECT * FROM {catalog}.{schema}.articles WHERE article_id = p_article_id_b
  )
  SELECT
    p.article_id, p.headline, p.category, p.published_date,
    (a.category = b.category) AS same_category,
    abs(datediff(a.published_date, b.published_date)) AS days_apart
  FROM (SELECT * FROM a UNION ALL SELECT * FROM b) p, a, b
""",
    "top_categories": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.top_categories(
  p_limit_n INT DEFAULT 10 COMMENT 'Max categories to return'
)
RETURNS TABLE (category STRING, article_count BIGINT)
COMMENT 'Facet counts of articles per category, most common first.'
RETURN
  SELECT category, article_count
  FROM (
    SELECT category, count(*) AS article_count,
           ROW_NUMBER() OVER (ORDER BY count(*) DESC) AS rn
    FROM {catalog}.{schema}.articles
    GROUP BY category
  ) ranked
  WHERE rn <= p_limit_n
  ORDER BY article_count DESC
""",
    "summarize_search_results": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.summarize_search_results(
  p_query STRING COMMENT 'Free-text keyword search query',
  p_limit_n INT DEFAULT 5 COMMENT 'Max rows to return'
)
RETURNS TABLE (article_id STRING, headline STRING, category STRING, relevance_score BIGINT)
COMMENT 'Compact, citation-ready search results for grounding an LLM answer.'
RETURN
  SELECT article_id, headline, category, relevance_score
  FROM {catalog}.{schema}.search_articles(p_query, NULL, p_limit_n)
""",
}

PROCEDURE_DEFINITIONS: dict[str, str] = {
    "log_search_event": """
CREATE OR REPLACE PROCEDURE {catalog}.{schema}.log_search_event(
  p_query STRING COMMENT 'The search query text',
  p_result_count INT COMMENT 'Number of results returned',
  p_user_id STRING DEFAULT NULL COMMENT 'Optional caller identifier'
)
LANGUAGE SQL
SQL SECURITY DEFINER
COMMENT 'Logs a search query event. The one write in the tool set.'
BEGIN
  INSERT INTO {catalog}.{schema}.search_events (event_id, query, result_count, user_id, created_at)
  SELECT uuid(), p_query, p_result_count, p_user_id, current_timestamp();
END
""",
}
