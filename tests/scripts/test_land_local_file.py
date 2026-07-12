from scripts.land_local_file import build_raw_table_sql


def test_build_raw_table_sql_shape():
    sql = build_raw_table_sql(
        catalog="vectorless_agentic_search",
        schema="news_search",
        volume_path="/Volumes/vectorless_agentic_search/news_search/raw_files/News_Category_Dataset_v3.json",
    )

    assert sql == (
        "CREATE OR REPLACE TABLE vectorless_agentic_search.news_search.articles_raw AS "
        "SELECT * FROM read_files("
        "'/Volumes/vectorless_agentic_search/news_search/raw_files/News_Category_Dataset_v3.json', "
        "format => 'json')"
    )
