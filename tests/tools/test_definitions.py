from vectorless_agentic_search.tools.definitions import (
    FUNCTION_DEFINITIONS,
    PROCEDURE_DEFINITIONS,
)
from vectorless_agentic_search.tools.tool_registry import (
    ALL_FUNCTION_NAMES,
    ALL_PROCEDURE_NAMES,
)

EXPECTED_FUNCTIONS = {
    "search_articles",
    "get_article_by_id",
    "browse_by_category",
    "browse_by_date_range",
    "compare_articles",
    "top_categories",
    "summarize_search_results",
}
EXPECTED_PROCEDURES = {"log_search_event"}


def test_all_expected_functions_defined():
    assert set(FUNCTION_DEFINITIONS.keys()) == EXPECTED_FUNCTIONS


def test_all_expected_procedures_defined():
    assert set(PROCEDURE_DEFINITIONS.keys()) == EXPECTED_PROCEDURES


def test_definitions_are_catalog_schema_templated():
    for name, ddl in {**FUNCTION_DEFINITIONS, **PROCEDURE_DEFINITIONS}.items():
        rendered = ddl.format(catalog="vectorless_agentic_search", schema="news_search")
        assert "vectorless_agentic_search.news_search" in rendered
        assert "{catalog}" not in rendered and "{schema}" not in rendered


def test_no_embeddings_anywhere():
    joined = " ".join(FUNCTION_DEFINITIONS.values()).lower()
    for banned in ("embedding", "vector_search", "ai_search", "cosine"):
        assert banned not in joined


def test_registry_names_match_definitions():
    assert set(ALL_FUNCTION_NAMES("c", "s")) == {f"c.s.{n}" for n in EXPECTED_FUNCTIONS}
    assert set(ALL_PROCEDURE_NAMES("c", "s")) == {f"c.s.{n}" for n in EXPECTED_PROCEDURES}
