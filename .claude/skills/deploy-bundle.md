---
name: deploy-bundle
description: Validate, deploy, and run this project's Databricks Asset Bundle against the dev target on Free Edition.
---

# Deploy the bundle

1. Confirm the warehouse is reachable: `databricks warehouses list --profile <profile>` — Free
   Edition has exactly one (`Serverless Starter Warehouse`, 2X-Small). Start it if `STOPPED`:
   `databricks warehouses start <warehouse_id> --profile <profile>`.
2. `databricks bundle validate -t dev --profile <profile>` — expect `Validation OK!`.
3. `databricks bundle deploy -t dev --profile <profile>` — expect `Deployment complete!`.
4. **Before the first `bundle run`:** the job chain's `run_ingestion` task MERGEs from
   `articles_raw` into `articles` — it needs no credentials itself, but `articles_raw` must
   already be populated. Run one of these by hand first (neither is part of the bundle job chain
   by design, so the job itself never needs Kaggle credentials):
   - `python -m scripts.land_local_file <path-to-downloaded-json>` (manually downloaded, no
     credentials), or
   - `python -m scripts.fetch_kaggle_dataset` (needs `~/.kaggle/kaggle.json` or
     `KAGGLE_USERNAME`/`KAGGLE_KEY`).

   Skipping this isn't an error — `run_ingestion` just MERGEs zero rows — but the demo will have
   no real data. `python -m scripts.bootstrap_sample_data` (outside the bundle) is the
   credential-free fallback for a working demo without touching Kaggle at all.
5. `databricks bundle run vectorless_agentic_search_pipeline -t dev --profile <profile>`.
6. Free Edition allows at most 5 concurrent job tasks and one active pipeline per pipeline type —
   this bundle defines exactly one job with 4 sequential (not parallel) tasks, so it always fits.
7. **If you re-ran `register_search_functions` (task 3, `register_search_functions`) outside a
   fresh `bundle run`,** redeploy the agent afterward — re-registration can invalidate the
   endpoint's auto-provisioned UC execute access (see `BUGFIXES.md`). The bundle job chain already
   does this in the right order (register, then deploy) each run.
8. **Known, unverified risk:** `scripts/deploy_agent_endpoint.py`'s `AGENT_SOURCE =
   "src/vectorless_agentic_search/agent/chat_agent.py"` is a repo-root-relative path, and
   `python -m scripts.deploy_agent_endpoint` has only ever been verified live run locally from the
   repo root (Task 9), never via `bundle run`'s `deploy_agent_endpoint` task on serverless compute.
   If the job's working directory at run time isn't the repo/bundle root, `mlflow.pyfunc.log_model`
   will fail to find the file. The first real `bundle run` should be watched closely at this step;
   if it fails on path resolution, fix `AGENT_SOURCE` to be robust to the job's actual cwd (e.g.
   derived from `__file__` instead of hardcoded) and record the fix in `BUGFIXES.md`.
