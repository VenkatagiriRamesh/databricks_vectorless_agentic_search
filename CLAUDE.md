# CLAUDE.md

Working notes for future Claude Code sessions on this repo. This is a Databricks Free Edition
project — vectorless (no embeddings, no vector index, no AI/Vector Search anywhere) agentic search
over the HuffPost News Category Dataset.

## Live workspace facts (workspace-specific — fill these in for your own deployment)

This repo is a template: none of the values below are committed as real infrastructure
identifiers, on purpose (see `BUGFIXES.md`'s history-scrub note if you're wondering why). Resolve
your own before running anything live:

- Databricks CLI profile: set your own via `databricks auth login`, then
  `export DATABRICKS_CONFIG_PROFILE=<your-profile>`.
- SQL warehouse: Free Edition workspaces ship with exactly one (`Serverless Starter Warehouse`,
  2X-Small) — never create a second one. Find its id with
  `databricks warehouses list --profile <your-profile>`, then
  `export DATABRICKS_WAREHOUSE_ID=<your-warehouse-id>`.
- Unity Catalog: catalog `vectorless_agentic_search`, schema `news_search` (these two names are
  this project's own convention, not workspace-specific — safe to keep, or rename consistently
  across `scripts/`, `src/`, and `resources/jobs.yml` if you prefer). If your workspace has other
  catalogs from unrelated projects, don't touch them — this project only ever creates/reads
  `vectorless_agentic_search.news_search`.
- Foundation Model: `databricks-meta-llama-3-3-70b-instruct` (Databricks-hosted, pay-per-token,
  CPU-only Foundation Model API).
- Serving endpoint: `vectorless_agentic_search_agent`, scale-to-zero, workload size `Small`,
  serving `vectorless_agentic_search.news_search.search_agent` from the UC Model Registry.

## Where things live

- `src/vectorless_agentic_search/common/` — `config.py` (`load_settings()`), `sql.py`
  (`run_sql(statement, warehouse_id)` — the only way SQL gets executed, via the serverless
  Statement Execution API, never a cluster), `merge.py` (`build_articles_merge()`, the shared
  idempotency contract used by both the sample-data bootstrap and real ingestion).
- `src/vectorless_agentic_search/ingestion/` — `kaggle_client.py` (optional Kaggle API path),
  `land_to_volume.py` (uploads any local file to the UC Volume).
- `src/vectorless_agentic_search/tools/definitions.py` — the SQL text for all 7 search functions +
  1 write procedure. This is the entire retrieval layer. Read `BUGFIXES.md` before touching this
  file — several non-obvious live-warehouse SQL restrictions are documented there (parameterized
  `LIMIT`/`QUALIFY`, correlated aggregates, `CREATE PROCEDURE` syntax).
- `src/vectorless_agentic_search/agent/chat_agent.py` — the MLflow `ChatAgent`. Read `BUGFIXES.md`
  before touching this file too — the `_fix_optional_params()` schema patch and the tool-name
  desanitization are load-bearing, not incidental.
- `scripts/` — idempotent, safe to re-run. `setup_uc_resources.py` (catalog/schema/volume/tables),
  `bootstrap_sample_data.py` (~31 synthetic rows for credential-free smoke testing),
  `land_local_file.py` (manually-downloaded dataset → Volume → `articles_raw` raw table),
  `fetch_kaggle_dataset.py` (optional: same, via the Kaggle API), `register_search_functions.py`,
  `deploy_agent_endpoint.py`, `evaluate_agent.py` (MLflow baseline/benchmark).
- `jobs/` — thin entrypoints wrapping the `scripts/` modules for Databricks Job / bundle execution.
  `jobs/run_ingestion.py` deliberately has **no** Kaggle API dependency — it only MERGEs from the
  already-populated `articles_raw` table, so the bundle job itself never needs Kaggle credentials.

## Idempotency contract

Every table-mutating script uses `MERGE ... ON target.article_id = source.article_id` where
`article_id = sha2(link, 256)` (see `common/merge.py`). Re-running any ingestion/bootstrap script is
always safe — it upserts, never duplicates. Every SQL function/procedure is `CREATE OR REPLACE`.

## Data reality

The `articles` table can contain two distinct sets of rows that coexist without collision:
synthetic sample rows from `bootstrap_sample_data.py` (links under `https://sample.local/...`) and
real HuffPost rows from real ingestion (links under `https://www.huffpost.com/...`). Their
`article_id` hashes never collide since the underlying links differ, so both can be present at once
— useful for smoke-testing without disturbing real data, but don't assume `articles` only ever
contains one or the other when writing new tools or docs.

## Re-running verification

Use `.claude/skills/verify-deployment.md` for the full Step 7 checklist. `.claude/skills/
deploy-bundle.md` has the exact `databricks bundle` command sequence and Free Edition gotchas.
`.claude/skills/add-search-tool.md` walks through adding a new UC SQL tool following the established
pattern.

## Known SDK-version gotchas

See `BUGFIXES.md` — it's an honest, load-bearing log, not a changelog. Several fixes there
(the JSON-schema optional-parameter patch in particular) are the difference between the agent
working and silently returning wrong/empty results, not cosmetic.
