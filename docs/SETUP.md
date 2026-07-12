# Setup

Click-by-click steps to get this project running against your own Databricks Free Edition
workspace, from a clean checkout to a live, queryable agent endpoint.

## 1. Databricks CLI authentication

```bash
databricks auth login --host https://<your-workspace>.cloud.databricks.com
```

This creates a CLI profile via OAuth (no static token to manage or accidentally commit). Name the
profile whatever you like — every command in this repo takes `--profile <name>` or reads
`DATABRICKS_CONFIG_PROFILE` from the environment.

Export the profile and the SQL warehouse id for the rest of this guide:

```bash
export DATABRICKS_CONFIG_PROFILE=<your-profile>
export DATABRICKS_WAREHOUSE_ID=<your-warehouse-id>   # databricks warehouses list --profile <your-profile>
```

Free Edition workspaces ship with exactly one SQL warehouse (`Serverless Starter Warehouse`,
2X-Small) — reuse it. Never create a second one; every script in this repo takes a single
`warehouse_id` and none of them provision compute.

## 2. Install the package

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[dev]"
```

Verify: `python -c "import vectorless_agentic_search; print('ok')"` should print `ok`.

## 3. Set project environment variables

```bash
export UC_CATALOG=vectorless_agentic_search
export UC_SCHEMA=news_search
export FM_API_MODEL=databricks-meta-llama-3-3-70b-instruct
```

(`UC_CATALOG`/`UC_SCHEMA`/`FM_API_MODEL` have matching defaults in `load_settings()` — these
exports are only needed if you're pointing at different names. `DATABRICKS_WAREHOUSE_ID` has no
default and must always be set, from Step 1.)

## 4. Bootstrap Unity Catalog resources

```bash
python -m scripts.setup_uc_resources
```

Idempotent — creates the catalog, schema, volume, and the `articles`/`search_events` tables if they
don't already exist. Safe to re-run any time.

## 5. Get data in: pick one path

**Credential-free demo path (no Kaggle account needed):**

```bash
python -m scripts.bootstrap_sample_data
```

Seeds ~30 synthetic, HuffPost-shaped sample articles (links under `https://sample.local/...`) —
enough to exercise every search tool and the deployed agent end-to-end without any external
credentials.

**Real dataset path — manually downloaded (also credential-free):**

1. Download the [HuffPost News Category Dataset](https://www.kaggle.com/datasets/rmisra/news-category-dataset)
   from Kaggle's website (no API key needed for a manual download) and unzip it locally.
2. Land it:
   ```bash
   python -m scripts.land_local_file /path/to/News_Category_Dataset_v3.json
   ```
   This uploads the file to the project's UC Volume and rebuilds the `articles_raw` bronze table
   from it via `read_files()` — no cluster needed.
3. Merge it into the governed table:
   ```bash
   python -m jobs.run_ingestion
   ```
   Idempotent (`MERGE ... ON article_id = sha2(link, 256)`) — safe to re-run any time
   `articles_raw` is refreshed.

**Real dataset path — via the Kaggle API (optional, needs credentials):**

Only needed if you'd rather script the download than fetch it by hand. Get an API token at
[kaggle.com/settings → API → Create New Token](https://www.kaggle.com/settings), then either:

- place it at `~/.kaggle/kaggle.json` with permissions `600`
  (`chmod 600 ~/.kaggle/kaggle.json`), or
- export `KAGGLE_USERNAME` and `KAGGLE_KEY`.

Then:

```bash
python -m scripts.fetch_kaggle_dataset   # fetches, lands, and refreshes articles_raw in one step
python -m jobs.run_ingestion             # same idempotent MERGE as above
```

Note: **the bundle job chain itself never needs Kaggle credentials at all** — `jobs/run_ingestion.py`
only reads from the already-populated `articles_raw` table. Both Kaggle-touching scripts
(`land_local_file.py`, `fetch_kaggle_dataset.py`) are deliberately run by hand, outside the bundle,
so no Kaggle secret scope is required to deploy or run the bundle job.

## 6. Register the search tools

```bash
python -m scripts.register_search_functions
```

Idempotent (`CREATE OR REPLACE FUNCTION`/`PROCEDURE`) — registers all 7 search functions and the
`log_search_event` write procedure. Verify:

```bash
databricks api post /api/2.0/sql/statements --profile "$DATABRICKS_CONFIG_PROFILE" \
  --json "{\"warehouse_id\":\"$DATABRICKS_WAREHOUSE_ID\",\"statement\":\"SHOW FUNCTIONS IN news_search\",\"catalog\":\"vectorless_agentic_search\",\"schema\":\"news_search\"}"
```

For the procedure specifically, `SHOW PROCEDURES` errors on some warehouse versions — use
`DESCRIBE PROCEDURE vectorless_agentic_search.news_search.log_search_event` instead (see
`BUGFIXES.md`).

> **If you re-run this script after an agent endpoint is already deployed:** re-registering
> functions can invalidate the endpoint's auto-provisioned UC execute access (see `BUGFIXES.md`).
> Redeploy the agent (Step 8 below) afterward to restore it.

## 7. Deploy the agent

```bash
python -m scripts.deploy_agent_endpoint
```

Idempotent — logs a new model version to the UC Model Registry and creates/updates the scale-to-zero
serving endpoint `vectorless_agentic_search_agent` (CPU, workload size `Small`, $0 while idle). First
deploys typically take a few minutes; watch for `state.ready: READY`:

```bash
databricks serving-endpoints get vectorless_agentic_search_agent --profile "$DATABRICKS_CONFIG_PROFILE"
```

## 8. Deploying via the Asset Bundle instead

Steps 4, 5 (the MERGE step only, not the landing scripts), 6, and 7 are also wired into one bundle
job (`vectorless_agentic_search_pipeline`):

```bash
databricks bundle validate -t dev --profile "$DATABRICKS_CONFIG_PROFILE" --var="warehouse_id=$DATABRICKS_WAREHOUSE_ID"
databricks bundle deploy -t dev --profile "$DATABRICKS_CONFIG_PROFILE" --var="warehouse_id=$DATABRICKS_WAREHOUSE_ID"
databricks bundle run vectorless_agentic_search_pipeline -t dev --profile "$DATABRICKS_CONFIG_PROFILE" --var="warehouse_id=$DATABRICKS_WAREHOUSE_ID"
```

(`warehouse_id` has no default in `databricks.yml` on purpose — it's workspace-specific. Pass it via
`--var` every time, or `export BUNDLE_VAR_warehouse_id=$DATABRICKS_WAREHOUSE_ID` once per shell
session to skip repeating the flag.)

Run Step 5's landing script (`land_local_file.py` or `fetch_kaggle_dataset.py`) by hand at least
once before `bundle run` — `run_ingestion`'s `articles_raw` table has to actually exist first, or
the task fails with `TABLE_OR_VIEW_NOT_FOUND` (not a harmless no-op, despite the table existing but
empty being harmless — the difference is whether the table was ever created at all).

## 9. Try it: Databricks Playground via Managed MCP

Every UC function/procedure in `vectorless_agentic_search.news_search` is automatically exposed as
a Managed MCP tool — no hosting code required. In the Databricks workspace UI:
Playground → select a model → add tools → choose the Managed MCP source for
`vectorless_agentic_search.news_search` → ask a question like "What happened with the climate
bill?" and watch it call `search_articles` live.

## 10. Try it: call the deployed endpoint directly

```bash
databricks api post /serving-endpoints/vectorless_agentic_search_agent/invocations \
  --profile "$DATABRICKS_CONFIG_PROFILE" \
  --json '{"messages": [{"role": "user", "content": "What happened with the climate bill?"}]}'
```

The response's final assistant message should cite a real `article_id` and headline. First call
after idle time may take 1-3 minutes (scale-to-zero cold start) — the CLI's own inactivity timeout
can be shorter than that; a `request timed out` on the first attempt usually just means the
endpoint is still waking up, not a real failure. Retry once.

## 11. Establish an evaluation baseline (optional)

```bash
python -m scripts.evaluate_agent
```

Runs 5 grounding questions against the live endpoint and logs pass rate + latency as an MLflow run
at `/Users/<your-email>/vectorless_agentic_search_eval` in the Databricks workspace — a real
baseline to compare future prompt/tool/model changes against, not a vibe check.
