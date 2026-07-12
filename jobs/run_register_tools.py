import os

from scripts.register_search_functions import main

if __name__ == "__main__":
    # Serverless spark_python_task has no per-task env-var injection in the
    # Jobs API, so load_settings()'s required DATABRICKS_WAREHOUSE_ID would
    # otherwise KeyError at job run time. Fall back to this Free Edition
    # workspace's one and only warehouse (same id as this bundle's own
    # variables.warehouse_id default in databricks.yml) — never overrides an
    # explicitly-set env var. See BUGFIXES.md.
    os.environ.setdefault("DATABRICKS_WAREHOUSE_ID", "<warehouse-id>")
    main()
