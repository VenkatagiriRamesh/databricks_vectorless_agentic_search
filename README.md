# Vectorless Agentic Search

A Databricks Free Edition project that ingests the HuffPost News Category Dataset into Unity
Catalog and exposes agentic search over it — with **zero embeddings, zero vector index, zero
AI/Vector Search calls anywhere in the code path**. Retrieval is plain SQL (`ILIKE` keyword
matching + window-function relevance scoring) over one governed Delta table, wrapped by a
tool-calling MLflow `ChatAgent` that reasons with a Databricks pay-per-token Foundation Model and
is served from one scale-to-zero Model Serving endpoint. See `docs/ARCHITECTURE.md` for why this
is enough, and what a vector-search version would have cost instead (`docs/COST_ANALYSIS.md`).

![Architecture diagram: Kaggle dataset → UC Volume → articles_raw → articles → 7 UC SQL functions + 1 procedure → Managed MCP / MLflow ChatAgent → Model Serving endpoint](docs/ARCHITECTURE_DIAGRAM.png)

## Quickstart

```bash
pip install -e ".[dev]"
databricks auth login --host https://<your-workspace>.cloud.databricks.com
export DATABRICKS_CONFIG_PROFILE=<your-profile>
export DATABRICKS_WAREHOUSE_ID=<your-warehouse-id>

databricks bundle validate -t dev --profile "$DATABRICKS_CONFIG_PROFILE" --var="warehouse_id=$DATABRICKS_WAREHOUSE_ID"
databricks bundle deploy -t dev --profile "$DATABRICKS_CONFIG_PROFILE" --var="warehouse_id=$DATABRICKS_WAREHOUSE_ID"

# Credential-free demo data (or see docs/SETUP.md for the real dataset):
python -m scripts.setup_uc_resources
python -m scripts.bootstrap_sample_data
python -m scripts.register_search_functions
python -m scripts.deploy_agent_endpoint
```

Full click-by-click instructions, including the real-dataset ingestion paths (manual download or
Kaggle API) and the Asset Bundle job-chain alternative, are in `docs/SETUP.md`.

## The 8 tools

Every tool is a plain Unity Catalog SQL function or procedure — no embeddings, defined in
`src/vectorless_agentic_search/tools/definitions.py` — and is automatically exposed to any
MCP-compatible client via Databricks Managed MCP, with no hosting code of its own.

| Tool | Purpose | Read/Write |
|---|---|---|
| `search_articles` | Keyword search over news articles, scored by token overlap. | Read |
| `get_article_by_id` | Exact lookup of a single article by its id. | Read |
| `browse_by_category` | Deterministic browse of articles in a category, most recent first. | Read |
| `browse_by_date_range` | Deterministic browse of articles published within a date range. | Read |
| `compare_articles` | Side-by-side comparison of two articles by id. | Read |
| `top_categories` | Facet counts of articles per category, most common first. | Read |
| `summarize_search_results` | Compact, citation-ready search results for grounding an LLM answer. | Read |
| `log_search_event` | Logs a search query event. The one write in the tool set. | Write |

## Try it: Databricks Playground via Managed MCP

Playground → select a model → add tools → choose the Managed MCP source for
`vectorless_agentic_search.news_search` → ask something like "What happened with the climate
bill?" and watch it call `search_articles` live, with no code deployed for the tool layer itself.

## Try it: call the deployed agent directly

```bash
databricks api post /serving-endpoints/vectorless_agentic_search_agent/invocations \
  --profile "$DATABRICKS_CONFIG_PROFILE" \
  --json '{"messages": [{"role": "user", "content": "What happened with the climate bill?"}]}'
```

The final assistant message cites a real `article_id` and headline, grounded entirely in SQL query
results — never an invented answer. (First call after idle time can take 1-3 minutes to cold-start
the scale-to-zero endpoint; see `docs/SETUP.md` for details.)

## More

- `docs/ARCHITECTURE.md` — the vectorless design decision, data flow, Unity Catalog layout, and how
  each Databricks Free Edition constraint maps to a concrete design choice here.
- `docs/COST_ANALYSIS.md` — why this stays at $0 while idle, and what a Vector Search-based version
  would have cost instead.
- `docs/SETUP.md` — full setup instructions.
- `BUGFIXES.md` — an honest, running log of every real issue hit building this against a live
  Databricks workspace, and how it was actually fixed. Read this before modifying
  `tools/definitions.py` or `agent/chat_agent.py` — several of its fixes are load-bearing, not
  cosmetic.

## License

MIT — see [LICENSE](LICENSE).
