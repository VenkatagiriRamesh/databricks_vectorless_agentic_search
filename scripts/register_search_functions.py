"""Idempotent: (re)creates every search function and the log_search_event
procedure. Safe to re-run — every statement is CREATE OR REPLACE."""
from __future__ import annotations

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.sql import run_sql
from vectorless_agentic_search.tools.definitions import (
    FUNCTION_DEFINITIONS,
    PROCEDURE_DEFINITIONS,
)


def main() -> None:
    settings = load_settings()
    for name, template in {**FUNCTION_DEFINITIONS, **PROCEDURE_DEFINITIONS}.items():
        statement = template.format(catalog=settings.catalog, schema=settings.schema)
        run_sql(statement, settings.warehouse_id)
        print(f"OK: registered {name}")


if __name__ == "__main__":
    main()
