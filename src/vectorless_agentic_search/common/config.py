from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    catalog: str
    schema: str
    warehouse_id: str
    fm_model: str


def load_settings() -> Settings:
    return Settings(
        catalog=os.environ.get("UC_CATALOG", "vectorless_agentic_search"),
        schema=os.environ.get("UC_SCHEMA", "news_search"),
        warehouse_id=os.environ["DATABRICKS_WAREHOUSE_ID"],
        fm_model=os.environ.get(
            "FM_API_MODEL", "databricks-meta-llama-3-3-70b-instruct"
        ),
    )
