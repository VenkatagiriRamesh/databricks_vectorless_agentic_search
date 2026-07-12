---
name: deploy-bundle
description: Validate, deploy, and run this project's Databricks Asset Bundle against the dev target on Free Edition.
---

# Deploy the bundle

`warehouse_id` has no default in `databricks.yml` (workspace-specific, deliberately not committed)
— pass it via `--var="warehouse_id=<id>"` on every command below, or
`export BUNDLE_VAR_warehouse_id=<id>` once per shell session.

1. Confirm the warehouse is reachable: `databricks warehouses list --profile <profile>` — Free
   Edition has exactly one (`Serverless Starter Warehouse`, 2X-Small). Start it if `STOPPED`:
   `databricks warehouses start <warehouse_id> --profile <profile>`.
2. `databricks bundle validate -t dev --profile <profile> --var="warehouse_id=<id>"` — expect
   `Validation OK!`.
3. `databricks bundle deploy -t dev --profile <profile> --var="warehouse_id=<id>"` — expect
   `Deployment complete!`.
4. **Before the first `bundle run`:** the job chain's `run_ingestion` task MERGEs from
   `articles_raw` into `articles` — it needs no credentials itself, but the `articles_raw` table
   must already exist. Run one of these by hand first (neither is part of the bundle job chain by
   design, so the job itself never needs Kaggle credentials):
   - `python -m scripts.land_local_file <path-to-downloaded-json>` (manually downloaded, no
     credentials), or
   - `python -m scripts.fetch_kaggle_dataset` (needs `~/.kaggle/kaggle.json` or
     `KAGGLE_USERNAME`/`KAGGLE_KEY`).

   Skipping this is a real error, not a harmless no-op — `run_ingestion` fails with
   `TABLE_OR_VIEW_NOT_FOUND` if `articles_raw` was never created (confirmed live; see
   `BUGFIXES.md`). `python -m scripts.bootstrap_sample_data` (outside the bundle) is the
   credential-free fallback for a working demo without touching Kaggle or `articles_raw` at all.
5. `databricks bundle run vectorless_agentic_search_pipeline -t dev --profile <profile> --var="warehouse_id=<id>"`.
6. Free Edition allows at most 5 concurrent job tasks and one active pipeline per pipeline type —
   this bundle defines exactly one job with 4 sequential (not parallel) tasks, so it always fits.
7. **If you re-ran `register_search_functions` (task 3, `register_search_functions`) outside a
   fresh `bundle run`,** redeploy the agent afterward — re-registration can invalidate the
   endpoint's auto-provisioned UC execute access (see `BUGFIXES.md`). The bundle job chain already
   does this in the right order (register, then deploy) each run.
8. **Two real bugs only surface on the first actual `bundle run`, both fixed — verified live:**
   the job's cwd when running a `python_file` task is the file's own directory (`jobs/`), not the
   bundle root, so a naive repo-root-relative path in `deploy_agent_endpoint.py`'s `AGENT_SOURCE`
   resolved wrong; and a serverless `spark_python_task` has no notebook-scoped default MLflow
   experiment, so `mlflow.start_run()` failed with `RESOURCE_DOES_NOT_EXIST: Could not find
   experiment with ID None` until the script set `mlflow.set_tracking_uri`/`set_experiment`
   explicitly. Both fixes are in `scripts/deploy_agent_endpoint.py` — see `BUGFIXES.md` if either
   resurfaces after a refactor.
