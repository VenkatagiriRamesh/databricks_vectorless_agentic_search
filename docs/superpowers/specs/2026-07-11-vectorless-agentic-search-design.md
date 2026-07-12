# Design: Databricks Vectorless Agentic Search

Date: 2026-07-11
Status: Approved

## Purpose

A portfolio-grade, end-to-end Databricks Free Edition project demonstrating data
engineering (Kaggle → Unity Catalog Delta) plus agentic AI (Unity Catalog SQL
functions exposed as Managed MCP tools, wrapped by a Mosaic AI Model Serving
agent endpoint). Retrieval is pure SQL keyword/relevance search — no
embeddings, no vector index, no AI Search anywhere in the stack.

## Confirmed workspace facts (queried live via `databricks` CLI against a
Free Edition workspace, 2026-07-11 — workspace-specific values genericized
below; see `CLAUDE.md`/`docs/SETUP.md` for how to resolve your own)

- Host: `https://<your-workspace>.cloud.databricks.com` (Free Edition).
- SQL warehouse: `Serverless Starter Warehouse`, 2X-Small, id
  `<warehouse-id>` — reuse this, do not create a second warehouse.
- Existing catalogs in the workspace: several unrelated catalogs from other
  projects, plus system `workspace`/`system`/`samples`. This project gets
  its own catalog, `vectorless_agentic_search`, to avoid any collision.
- Foundation Model API chat endpoints live and pay-per-token in this
  workspace include `databricks-meta-llama-3-1-8b-instruct` and
  `databricks-meta-llama-3-3-70b-instruct` (plus GPT-5.6/Claude/Gemini/Qwen
  variants). **Decision: `databricks-meta-llama-3-3-70b-instruct`**, per
  explicit user choice — open-weight Llama, reliable tool-calling, CPU-only
  pay-per-token, no provisioned throughput required.

## Step 1 — Dataset

**HuffPost News Category Dataset** (`rmisra/news-category-dataset` on
Kaggle). Single JSON-lines file, ~85MB, ~210K records, fields: `headline`,
`short_description`, `category`, `authors`, `date`, `link`. License CC
BY-NC-SA — non-commercial use only, which matches this being a non-commercial
portfolio project. Well under the 250MB soft budget.

Because Kaggle credentials aren't present in this dev environment, the
ingestion script itself is the source of truth for size/license
verification: it calls the Kaggle API for dataset metadata before
downloading, logs size and license, and **hard-fails** if the reported size
exceeds 250MB — this is a runtime guard, not a one-time human check, so it
stays correct if the dataset is ever swapped.

## Step 2 — Unity Catalog layout

```
vectorless_agentic_search (catalog)
└── news_search (schema)
    ├── raw_files            (Volume — Kaggle JSON lands here)
    ├── articles              (Delta table — the one governed table)
    ├── search_events          (Delta table — write log from the procedure)
    ├── search_articles(...)                 (SQL function)
    ├── get_article_by_id(...)               (SQL function)
    ├── browse_by_category(...)              (SQL function)
    ├── browse_by_date_range(...)             (SQL function)
    ├── compare_articles(...)                (SQL function)
    ├── top_categories(...)                  (SQL function)
    ├── summarize_search_results(...)         (SQL function)
    └── log_search_event(...)                (SQL procedure — the write)
```

One governed table (`articles`) is enough — the dataset doesn't earn a
bronze/silver/gold chain. `search_events` is a second table but it's a log
sink written by the procedure, not part of the retrieval-read path.

`articles` schema: `article_id` (stable hash of link+date, PK-ish),
`headline`, `short_description`, `category`, `authors`, `link`,
`published_date`, `search_text` (generated: lower(headline || ' ' ||
short_description), used by the relevance scoring), `ingested_at`.

Ingestion is idempotent: raw JSON → staging view → `MERGE INTO articles`
keyed on `article_id`, so re-running the job never duplicates rows.

## Step 3 — Vectorless search tools (the "MCP server")

All tools are UC SQL functions (`CREATE FUNCTION ... RETURNS TABLE`) except
the one write, which must be a procedure. Relevance scoring uses SQL window
functions over ILIKE / regexp_like token-overlap counts — zero embeddings.

1. `search_articles(query STRING, category STRING DEFAULT NULL, limit_n INT DEFAULT 10)`
   — token-overlap keyword search over `search_text`, scored and ranked with
   `ROW_NUMBER() OVER (ORDER BY relevance_score DESC)`, optional category
   filter.
2. `get_article_by_id(article_id STRING)` — exact lookup, full record.
3. `browse_by_category(category STRING, limit_n INT DEFAULT 20)` —
   deterministic filter/browse, most recent first.
4. `browse_by_date_range(start_date DATE, end_date DATE, category STRING DEFAULT NULL, limit_n INT DEFAULT 20)`
   — deterministic filter/browse.
5. `compare_articles(article_id_a STRING, article_id_b STRING)` — side-by-side
   fields for two articles (category match, date delta, shared keywords).
6. `top_categories(limit_n INT DEFAULT 10)` — facet counts, `GROUP BY
   category ORDER BY COUNT(*) DESC`.
7. `summarize_search_results(query STRING, limit_n INT DEFAULT 5)` —
   convenience wrapper: runs the same keyword search as
   `search_articles` and returns a compact table (id, headline, category,
   score) sized for grounding an LLM answer with citations.
8. `log_search_event(query STRING, result_count INT, user_id STRING DEFAULT NULL)`
   **[PROCEDURE]** — the required write: inserts a row into `search_events`
   (query text, result count, caller, timestamp). Called by the agent after
   every search so there's an auditable log.

These are exposed with zero extra hosting via Databricks **Managed MCP**
(UC function/procedure auto-exposure) — testable directly in Databricks
Playground once granted.

## Step 4 — Agentic serving endpoint

Two deployables:

1. **Managed MCP** — no code, just UC function grants; Databricks exposes
   `vectorless_agentic_search.news_search.*` functions as MCP tools
   automatically.
2. **Model Serving agent endpoint** — an MLflow `ChatAgent` (pyfunc) that:
   - calls `databricks-meta-llama-3-3-70b-instruct` (pay-per-token FM API,
     CPU-only, no provisioned throughput) for reasoning/tool-calling,
   - has all 8 UC tools bound via the MCP/UC-function tool-calling client,
   - is logged with MLflow, registered to
     `vectorless_agentic_search.news_search.search_agent` in the UC Model
     Registry,
   - deployed as one Model Serving endpoint,
     `vectorless_agentic_search_agent`, scale-to-zero, CPU workload size
     Small — the single standing service in the whole architecture, $0 while
     idle.

External callers hit this one REST endpoint with a natural-language question
and get back a cited, tool-grounded answer without knowing MCP or the tools
exist.

## Step 5 — Deployment (Databricks Asset Bundle)

```
databricks.yml
resources/
  jobs.yml            (setup_uc_resources → bootstrap_sample_data → register_search_functions, chained tasks, serverless)
  model_serving.yml    (the agent endpoint as a bundle resource)
targets: dev (only target needed for a portfolio project)
```

Job tasks are serverless `python_file` tasks referencing `jobs/` entrypoints
directly — no wheel build step, keeps `bundle deploy` fast and avoids
packaging complexity Free Edition doesn't need. Max 5 concurrent tasks and
"one active pipeline per type" are satisfied trivially since this bundle
defines one job with three sequential tasks and one serving endpoint.

The agent endpoint registration/deploy step (`scripts/deploy_agent_endpoint.py`)
runs as the final job task where possible; if the Databricks Terraform
provider's `model_serving_endpoint` resource can express the config
declared by MLflow logging, it's captured directly under
`resources/model_serving.yml` — otherwise the bundle triggers the deploy
script as a job task instead of leaving it purely manual. Either way it's
still `databricks bundle deploy && databricks bundle run` from the user's
side, no console clicking required except the one-time `databricks auth
login`.

## Step 6 — Repo structure

```
databricks.yml
pyproject.toml
.env.example
.gitignore
resources/
  jobs.yml
  model_serving.yml
src/vectorless_agentic_search/
  ingestion/        kaggle_client.py, land_to_volume.py
  common/           sql.py (warehouse/UC helpers), fmapi.py (FM API client), config.py
  tools/            sql definitions for the 8 tools (as .sql or python-templated strings) + tool_registry.py
  agent/            chat_agent.py (MLflow ChatAgent), tool_client.py
scripts/
  setup_uc_resources.py
  register_search_functions.py
  deploy_agent_endpoint.py
  bootstrap_sample_data.py
jobs/
  run_setup.py
  run_ingestion.py
  run_register_tools.py
docs/
  ARCHITECTURE.md
  SETUP.md
  COST_ANALYSIS.md
README.md
CLAUDE.md
BUGFIXES.md
.claude/
  skills/
    add-search-tool.md
    deploy-bundle.md
    verify-deployment.md
  agents/
    databricks-sql-tool-author.md
    bundle-deploy-verifier.md
```

Every script in `scripts/` is idempotent and safe to re-run (CREATE ... IF
NOT EXISTS / MERGE / CREATE OR REPLACE FUNCTION), matching the job
chain that also calls them.

### Claude Code tooling for this repo (skills + agents)

- `.claude/skills/add-search-tool.md` — scaffolds a new UC SQL
  function/procedure following the existing 8-tool pattern (naming,
  relevance-scoring convention, registration script entry, README table
  update).
- `.claude/skills/deploy-bundle.md` — the exact `databricks bundle
  validate/deploy/run` sequence against the `dev` target plus Free Edition
  gotchas (warehouse must be started, one active pipeline rule, etc.).
- `.claude/skills/verify-deployment.md` — runs the Step 7 checklist below
  and reports pass/fail per item.
- `.claude/agents/databricks-sql-tool-author.md` — subagent specialized in
  authoring/reviewing vectorless UC SQL tools (keyword/relevance patterns,
  idempotency, no embeddings ever).
- `.claude/agents/bundle-deploy-verifier.md` — subagent that runs deploy +
  the verification checklist end-to-end and reports back tersely, so the
  main session doesn't fill up with CLI output.

## Step 7 — Verification checklist

- `databricks bundle validate` and `databricks bundle deploy -t dev` both
  clean.
- `articles` table populated (row count > 0) after the job runs.
- `SHOW FUNCTIONS IN vectorless_agentic_search.news_search` lists all 7
  functions; `SHOW PROCEDURES` (or equivalent `SHOW USER FUNCTIONS`) lists
  `log_search_event`.
- Databricks Playground, Managed MCP source pointed at the schema, returns
  relevant cited results for a few realistic HuffPost-style queries, with
  zero embedding computation in the code path (verified by inspecting the
  SQL function bodies — ILIKE/regexp/window functions only).
- The deployed `vectorless_agentic_search_agent` endpoint, called directly
  over REST, answers a natural-language question end-to-end and cites
  article ids/headlines it used.
- Endpoint is CPU-only, scale-to-zero; job uses serverless compute only;
  single SQL warehouse at 2X-Small; one job with ≤5 concurrent tasks —
  all Free Edition ceilings respected.

## What's automated vs. manual (to be restated in README)

- Automated by the bundle: catalog/schema/volume/table creation, ingestion,
  tool + procedure registration, (best-effort) endpoint deploy.
- Manual, by design: `databricks auth login` (user's own credentials),
  Kaggle credentials in `~/.kaggle/kaggle.json` or env vars (never
  committed), first-time review of the agent endpoint in Playground/UI,
  and — if the Terraform provider can't express the MLflow-logged model
  serving config — the final `python scripts/deploy_agent_endpoint.py` run.
