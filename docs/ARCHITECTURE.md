# Architecture

## What this is

An end-to-end Databricks project demonstrating that a genuinely useful agentic search system does
not require an embedding model, a vector index, or any AI/Vector Search product. Retrieval is pure
SQL: keyword matching (`ILIKE`) plus window functions for relevance ranking, over a governed Delta
table. The "agentic" layer is a Foundation Model that reasons about which SQL tool to call and how
to phrase the answer — it never sees or produces a vector embedding anywhere in its own path.

## Why vectorless

For a corpus like a single well-scoped news dataset, the queries users actually ask ("what happened
with the climate bill", "show me tech articles from January") are answerable by keyword/relevance
matching and structured filters. A vector index earns its cost when semantic similarity beyond
literal keyword overlap is genuinely needed at scale — it also means:

- a second standing service (the vector index) that has to be built, kept in sync with the source
  table, and paid for even when idle,
- an embedding model call on every write (to index) and every read (to query), and
- an entirely separate failure mode (embedding drift, index staleness) on top of the SQL layer.

None of that is justified here. Every one of the 7 read tools in this project is a plain SQL
`SELECT` with `ILIKE`/`regexp_like` token matching and a `ROW_NUMBER()`/`COUNT()` window function
for scoring — see `src/vectorless_agentic_search/tools/definitions.py`. The one write (logging a
search event) is a UC SQL procedure, because UC SQL functions cannot perform writes.

## Data flow

```
Kaggle (rmisra/news-category-dataset)
  │  (manual download, or scripts/fetch_kaggle_dataset.py with Kaggle API creds)
  ▼
UC Volume: vectorless_agentic_search.news_search.raw_files
  │  read_files(..., format => 'json')   [serverless SQL table function, no cluster]
  ▼
articles_raw  (raw/bronze landing table, CREATE OR REPLACE TABLE ... AS SELECT)
  │  MERGE ... ON article_id = sha2(link, 256)   [idempotent, common/merge.py]
  ▼
articles  (governed Delta table — the one table every search tool reads)
  │
  ▼
7 UC SQL functions (search_articles, get_article_by_id, browse_by_category,
browse_by_date_range, compare_articles, top_categories, summarize_search_results)
+ 1 UC SQL procedure (log_search_event, writes to search_events)
  │
  ├─► Managed MCP  (Databricks auto-exposes the UC functions — zero hosting code,
  │                 testable directly in Databricks Playground)
  │
  └─► MLflow ChatAgent (src/vectorless_agentic_search/agent/chat_agent.py)
        — binds the same 8 UC functions as OpenAI-style tools via unitycatalog-ai
        — calls databricks-meta-llama-3-3-70b-instruct (pay-per-token FM API) for
          reasoning/tool-calling
        — registered to the UC Model Registry, deployed as ONE Model Serving
          endpoint (vectorless_agentic_search_agent), scale-to-zero, CPU-only
```

## Unity Catalog layout

```
vectorless_agentic_search (catalog)
└── news_search (schema)
    ├── raw_files                             (Volume)
    ├── articles_raw                          (raw/bronze table, full-refresh)
    ├── articles                              (governed table, MERGE-idempotent)
    ├── search_events                         (write log from log_search_event)
    ├── search_articles / get_article_by_id / browse_by_category /
    │   browse_by_date_range / compare_articles / top_categories /
    │   summarize_search_results              (SQL functions)
    ├── log_search_event                      (SQL procedure — the one write)
    └── search_agent                          (registered MLflow model)
```

`articles_raw` earns its existence here specifically because two ingestion paths exist (manual
download, optional Kaggle API) and both should land in the same shape before the idempotent MERGE
into `articles` — that's the whole justification for a second table; nothing else in this project
does.

## Free Edition constraint → design choice

| Constraint | Design choice |
|---|---|
| Serverless compute only, no clusters, no GPUs | Every SQL operation goes through the Statement Execution API (`common/sql.py::run_sql`) against a SQL warehouse — never a cluster. Raw JSON is parsed via `read_files()`, a SQL table function, instead of a Spark DataFrame read, so no cluster is ever needed for ingestion either. |
| One SQL warehouse, 2X-Small max | Every script/job reuses the single `Serverless Starter Warehouse` (`DATABRICKS_WAREHOUSE_ID`). Nothing in this project creates a second warehouse. |
| Max 5 concurrent job tasks, one active pipeline per type | The bundle defines one job with 4 sequential (not parallel) tasks — trivially within the limit. |
| Model Serving: CPU-only, pay-per-token FM API, no provisioned throughput | The agent calls `databricks-meta-llama-3-3-70b-instruct`, a Databricks-hosted pay-per-token Foundation Model endpoint — never a custom GPU-serving deployment. |
| No AI Search / Vector Search / embedding index | Enforced structurally (every tool is plain SQL) and by a standing test (`tests/tools/test_definitions.py::test_no_embeddings_anywhere`) that greps the actual SQL definitions for banned terms. |
| One standing service, scale-to-zero, $0 idle | The only persistent resource in the whole architecture is `vectorless_agentic_search_agent`, `scale_to_zero_enabled=True`. Managed MCP has zero hosting footprint (Databricks-managed). The SQL warehouse also auto-suspends. See `docs/COST_ANALYSIS.md`. |

## The tool-calling loop

`VectorlessSearchAgent.predict()` (an MLflow `ChatAgent`) runs a bounded loop (`MAX_TOOL_ROUNDS =
6`): call the FM API with the conversation + the 8 UC tools, execute any requested tool calls via
`DatabricksFunctionClient.execute_function`, feed results back, repeat until the model returns a
plain-text answer with no further tool calls. Two non-obvious fixes make this actually work — see
`BUGFIXES.md`:

- the FM API echoes back a *sanitized* tool name (`catalog__schema__function`, dots aren't legal in
  OpenAI tool names) that must be converted back to the dotted UC form before executing, and
- `UCFunctionToolkit`'s generated JSON schema marks SQL-defaulted parameters as required and
  non-nullable, which caused the model to guess wrong filter values — patched by
  `_fix_optional_params()` in `chat_agent.py`.
