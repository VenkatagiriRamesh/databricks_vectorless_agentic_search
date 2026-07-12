"""Databricks Job entrypoint: idempotent MERGE from the raw/bronze landing
table `articles_raw` into the governed `articles` table. Deliberately has
no Kaggle API dependency and needs no credentials at run time —
`articles_raw` is populated separately, either by a human running
`python -m scripts.land_local_file <path>` against a manually-downloaded
dataset file, or by `python -m scripts.fetch_kaggle_dataset` for users who
do have Kaggle credentials. This keeps the bundle job itself
credential-free while still being a real, idempotent transform step
(MERGE keyed on sha2(link, 256), safe to re-run any time articles_raw is
refreshed)."""
from __future__ import annotations

import os
import sys

# A serverless spark_python_task's execution context does not put src/ on
# sys.path the way a local `python -m jobs.run_ingestion` (run from the repo
# root, with PYTHONPATH=src) does, so the imports below would otherwise fail
# with ModuleNotFoundError at job run time. The whole repo is synced
# alongside this file, so derive the path from this file's own location
# instead of relying on the runner's own sys.path. Databricks executes
# python_file tasks via exec(compile(source, filename, "exec")), which does
# NOT define __file__ in the executed globals (confirmed live: NameError:
# name '__file__' is not defined) — but it does set sys.argv[0] to the real
# file path, so fall back to that. See BUGFIXES.md.
try:
    _THIS_FILE = os.path.abspath(__file__)
except NameError:
    _THIS_FILE = os.path.abspath(sys.argv[0])
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(_THIS_FILE)), "src"))

from vectorless_agentic_search.common.config import load_settings  # noqa: E402
from vectorless_agentic_search.common.merge import build_articles_merge
from vectorless_agentic_search.common.sql import run_sql


def main() -> None:
    # Serverless spark_python_task has no per-task env-var injection in the
    # Jobs API, so load_settings()'s required DATABRICKS_WAREHOUSE_ID is
    # passed as a command-line parameter instead (resources/jobs.yml sets
    # parameters: ["${var.warehouse_id}"], read here as sys.argv[1]) —
    # never overrides an explicitly-set env var. See BUGFIXES.md.
    if len(sys.argv) > 1 and sys.argv[1]:
        os.environ.setdefault("DATABRICKS_WAREHOUSE_ID", sys.argv[1])
    settings = load_settings()

    source_select = f"""
    SELECT
      category,
      headline,
      short_description,
      authors,
      link,
      to_date(date) AS published_date
    FROM {settings.catalog}.{settings.schema}.articles_raw
    """
    merge_sql = build_articles_merge(settings.catalog, settings.schema, source_select)
    run_sql(merge_sql, settings.warehouse_id)
    print("OK: merged articles_raw into articles")


if __name__ == "__main__":
    main()
