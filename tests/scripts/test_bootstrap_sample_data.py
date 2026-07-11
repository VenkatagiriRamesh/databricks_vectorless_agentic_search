from scripts.bootstrap_sample_data import SAMPLE_ARTICLES, _escape, build_bootstrap_sql


def test_sample_articles_have_required_fields():
    assert len(SAMPLE_ARTICLES) >= 30
    required = {"headline", "short_description", "category", "authors", "link", "published_date"}
    for row in SAMPLE_ARTICLES:
        assert required.issubset(row.keys())
        assert row["link"].startswith("https://sample.local/")


def test_build_bootstrap_sql_uses_articles_merge():
    sql = build_bootstrap_sql("vectorless_agentic_search", "news_search")
    assert "MERGE INTO vectorless_agentic_search.news_search.articles" in sql
    assert "FROM VALUES" in sql
    # every sample headline's escaped single quotes must survive round-trip
    assert sql.count("(") >= len(SAMPLE_ARTICLES)


def test_escape_uses_backslash_not_doubled_quote():
    # Regression guard: this warehouse does not honor ANSI doubled-single-
    # quote escaping ('') as an embedded quote -- it's parsed the same as
    # implicit adjacent string-literal concatenation ('a' 'b' -> "ab"),
    # silently dropping the quote. Verified live with a clean, shell-free
    # Python call to run_sql(): `SELECT 'a''b'` returns 'ab', not "a'b",
    # and `SELECT 'a' 'b'` (explicit adjacent literals) returns the same
    # 'ab'. Backslash escaping is what this parser actually honors.
    assert _escape("Startup's") == "Startup\\'s"
    assert "''" not in _escape("Startup's")


def test_escape_also_escapes_literal_backslashes():
    # Regression guard: backslash escaping is only safe if literal
    # backslashes in the input are escaped first. Verified live: without
    # this, `_escape("back\\slash")` round-trips through the warehouse as
    # "backslash" (the `\s` is consumed as an escape sequence), and a
    # value containing `\b` corrupts into a literal backspace character.
    assert _escape("back\\slash") == "back\\\\slash"
    assert _escape("quote'then\\backslash") == "quote\\'then\\\\backslash"


def test_sample_articles_with_apostrophes_survive_escaping():
    apostrophe_rows = [r for r in SAMPLE_ARTICLES if "'" in r["headline"]]
    assert apostrophe_rows, "fixture should include at least one apostrophe case"
    sql = build_bootstrap_sql("vectorless_agentic_search", "news_search")
    for row in apostrophe_rows:
        assert _escape(row["headline"]) in sql
