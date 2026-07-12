"""Databricks Job entrypoint — thin wrapper so the bundle job can call this
directly as a python_file task."""
import os
import sys

# A serverless spark_python_task's execution context does not put the repo
# root or src/ on sys.path the way a local `python -m jobs.run_setup` (run
# from the repo root) does, so `from scripts... import ...` /
# `from vectorless_agentic_search... import ...` fail with ModuleNotFoundError
# at job run time. The whole repo is synced alongside this file, so derive
# both paths from this file's own location instead of relying on the
# runner's own sys.path. Databricks executes python_file tasks via
# exec(compile(source, filename, "exec")), which does NOT define __file__ in
# the executed globals (confirmed live: NameError: name '__file__' is not
# defined) — but it does set sys.argv[0] to the real file path, so fall back
# to that. See BUGFIXES.md.
try:
    _THIS_FILE = os.path.abspath(__file__)
except NameError:
    _THIS_FILE = os.path.abspath(sys.argv[0])
_REPO_ROOT = os.path.dirname(os.path.dirname(_THIS_FILE))
sys.path.insert(0, os.path.join(_REPO_ROOT, "src"))
sys.path.insert(0, _REPO_ROOT)

from scripts.setup_uc_resources import main  # noqa: E402

if __name__ == "__main__":
    # Serverless spark_python_task has no per-task env-var injection in the
    # Jobs API, so load_settings()'s required DATABRICKS_WAREHOUSE_ID is
    # passed as a command-line parameter instead (resources/jobs.yml sets
    # parameters: ["${var.warehouse_id}"], read here as sys.argv[1]) —
    # never overrides an explicitly-set env var. See BUGFIXES.md.
    if len(sys.argv) > 1 and sys.argv[1]:
        os.environ.setdefault("DATABRICKS_WAREHOUSE_ID", sys.argv[1])
    main()
