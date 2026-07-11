from types import SimpleNamespace

import pytest
from databricks.sdk.service.sql import StatementState

from vectorless_agentic_search.common.sql import StatementError, run_sql


def _column(name):
    return SimpleNamespace(name=name)


def test_run_sql_returns_rows_as_dicts():
    manifest = SimpleNamespace(schema=SimpleNamespace(columns=[_column("a"), _column("b")]))
    result = SimpleNamespace(data_array=[["1", "2"], ["3", "4"]])
    response = SimpleNamespace(
        status=SimpleNamespace(state=StatementState.SUCCEEDED, error=None),
        manifest=manifest,
        result=result,
        statement_id="stmt-1",
    )
    client = SimpleNamespace(
        statement_execution=SimpleNamespace(
            execute_statement=lambda **kwargs: response,
            get_statement=lambda statement_id: response,
        )
    )

    rows = run_sql("SELECT 1", warehouse_id="wh-1", client=client)

    assert rows == [{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]


def test_run_sql_raises_on_failure():
    response = SimpleNamespace(
        status=SimpleNamespace(state=StatementState.FAILED, error="boom"),
        manifest=None,
        result=None,
        statement_id="stmt-2",
    )
    client = SimpleNamespace(
        statement_execution=SimpleNamespace(
            execute_statement=lambda **kwargs: response,
            get_statement=lambda statement_id: response,
        )
    )

    with pytest.raises(StatementError):
        run_sql("SELECT 1", warehouse_id="wh-1", client=client)
