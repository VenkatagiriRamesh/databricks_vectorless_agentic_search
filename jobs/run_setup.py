"""Databricks Job entrypoint — thin wrapper so the bundle job can call this
directly as a python_file task."""
from scripts.setup_uc_resources import main

if __name__ == "__main__":
    main()
