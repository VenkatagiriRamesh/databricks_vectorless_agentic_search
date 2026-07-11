from __future__ import annotations

from vectorless_agentic_search.tools.definitions import (
    FUNCTION_DEFINITIONS,
    PROCEDURE_DEFINITIONS,
)


def ALL_FUNCTION_NAMES(catalog: str, schema: str) -> list[str]:
    return [f"{catalog}.{schema}.{name}" for name in FUNCTION_DEFINITIONS]


def ALL_PROCEDURE_NAMES(catalog: str, schema: str) -> list[str]:
    return [f"{catalog}.{schema}.{name}" for name in PROCEDURE_DEFINITIONS]
