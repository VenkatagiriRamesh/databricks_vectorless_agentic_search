import pytest
from vectorless_agentic_search.common.config import load_settings


def test_load_settings_reads_env(monkeypatch):
    monkeypatch.setenv("UC_CATALOG", "vectorless_agentic_search")
    monkeypatch.setenv("UC_SCHEMA", "news_search")
    monkeypatch.setenv("DATABRICKS_WAREHOUSE_ID", "test-warehouse-id")
    monkeypatch.setenv("FM_API_MODEL", "databricks-meta-llama-3-3-70b-instruct")

    settings = load_settings()

    assert settings.catalog == "vectorless_agentic_search"
    assert settings.schema == "news_search"
    assert settings.warehouse_id == "test-warehouse-id"
    assert settings.fm_model == "databricks-meta-llama-3-3-70b-instruct"


def test_load_settings_requires_warehouse_id(monkeypatch):
    monkeypatch.delenv("DATABRICKS_WAREHOUSE_ID", raising=False)
    with pytest.raises(KeyError):
        load_settings()
