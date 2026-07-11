from __future__ import annotations

import time

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementState


class StatementError(RuntimeError):
    pass


def run_sql(
    statement: str,
    warehouse_id: str,
    client: WorkspaceClient | None = None,
) -> list[dict]:
    """Run one SQL statement on the given warehouse and return rows as dicts.

    Polls the Statement Execution API to completion — this is the only way
    to run SQL against a serverless warehouse without a cluster.
    """
    w = client or WorkspaceClient()
    resp = w.statement_execution.execute_statement(
        statement=statement, warehouse_id=warehouse_id, wait_timeout="30s"
    )
    while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
        time.sleep(1)
        resp = w.statement_execution.get_statement(resp.statement_id)

    if resp.status.state != StatementState.SUCCEEDED:
        raise StatementError(f"statement failed ({resp.status.state}): {resp.status.error}")

    if resp.manifest is None or resp.result is None or resp.result.data_array is None:
        return []

    columns = [c.name for c in resp.manifest.schema.columns]
    return [dict(zip(columns, row)) for row in resp.result.data_array]
