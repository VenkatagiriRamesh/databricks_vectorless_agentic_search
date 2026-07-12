---
marp: true
theme: default
paginate: true
class: lead
---

# Vectorless Agentic Search

Agentic search over Unity Catalog — **zero embeddings, zero vector index, zero AI/Vector Search calls**

Databricks Free Edition · HuffPost News Category Dataset

---

## The idea

For a well-scoped corpus, "search" doesn't need a vector database.

- Plain SQL: `ILIKE` keyword matching + window-function relevance scoring
- One governed Delta table (`articles`)
- A Foundation Model does the *reasoning* — never touches raw vectors
- Zero embedding calls, anywhere, in the code path (enforced by a standing test)

**Thesis:** the "agentic" part is the LLM choosing which SQL tool to call — not a similarity search.

---

## Why *not* vector search?

A vector index earns its cost when semantic similarity beyond literal keyword overlap is genuinely
needed at scale. Here it isn't — but if it were, it would mean:

- a second standing service to build, sync, and pay for even when idle
- an embedding model call on every write *and* every read
- a whole separate failure mode (embedding drift, index staleness) on top of the SQL layer

None of that is justified for a single, well-scoped news dataset.

---

## Architecture

```
Kaggle dataset
  │  manual download, or scripts/fetch_kaggle_dataset.py (optional, Kaggle API)
  ▼
UC Volume → read_files() → articles_raw (bronze)
  │  idempotent MERGE  (article_id = sha2(link, 256))
  ▼
articles  (governed Delta table)
  │
  ├─► Managed MCP  — auto-exposed, zero hosting code
  │
  └─► MLflow ChatAgent → Foundation Model (databricks-meta-llama-3-3-70b-instruct)
        → registered to UC Model Registry
        → ONE scale-to-zero Model Serving endpoint
```

---

## The 8 tools

Every tool is a plain UC SQL function/procedure — no embeddings, defined once, auto-exposed via
Managed MCP with zero hosting code.

| Tool | Purpose | R/W |
|---|---|---|
| `search_articles` | Keyword search, scored by token overlap | R |
| `get_article_by_id` | Exact lookup by id | R |
| `browse_by_category` | Browse by category, newest first | R |
| `browse_by_date_range` | Browse by date range | R |
| `compare_articles` | Side-by-side comparison of two articles | R |
| `top_categories` | Facet counts per category | R |
| `summarize_search_results` | Compact, citation-ready results | R |
| `log_search_event` | Logs a search query — the one write | **W** |

---

## Free Edition constraints → design choices

| Constraint | Design choice |
|---|---|
| Serverless only, no clusters/GPUs | Everything via the Statement Execution API against one SQL warehouse |
| One 2X-Small warehouse | Reused everywhere; never a second one created |
| CPU-only, pay-per-token FM API | `databricks-meta-llama-3-3-70b-instruct`, no provisioned throughput |
| No AI/Vector Search | Structurally enforced + a standing test greps the actual SQL for banned terms |
| One standing service, $0 idle | Only the serving endpoint persists — `scale_to_zero_enabled=True` |

---

## Real bugs, found live — not hypothetical

This isn't a demo built against docs. Every fix below was hit against the **real, live workspace**
and is logged honestly in `BUGFIXES.md` — including the ones that were first misdiagnosed.

1. Databricks SQL parses `'a''b'` as string concatenation, not an escaped quote → silent data corruption
2. `QUALIFY ... <= p_limit_n` and correlated aggregate `CASE` don't resolve as UC function bodies
3. The model doesn't reliably stop calling tools from prompt instructions alone
4. Re-registering a UC function (`CREATE OR REPLACE`) silently breaks the serving endpoint's access

---

## Case study: the tool-loop that wouldn't stop

**Symptom:** agent finds the right article immediately, then keeps calling
`search_articles`/`summarize_search_results` again with the same arguments — exhausts its budget,
returns *"I could not complete this search."*

**First fix (prompt-only):** explicit decisiveness rules in the system prompt.
**Result live: still failed.** Prompt instructions alone aren't a reliable control surface.

**Real fix (code-level):** force `tool_choice="none"` on the last permitted round — the API is no
longer *allowed* to call another tool, so it must answer from what it already gathered.

**Verified live:** real, grounded answer with a correct citation, every time.

---

## Case study: the permission that broke itself

**Symptom:** endpoint answers correctly → re-run function registration to add a missing tool →
endpoint immediately starts failing with `Permission denied: no EXECUTE on Routine`.

**First hypothesis:** IAM gap, grant `EXECUTE` to the service principal.
→ Granted (with explicit approval). **Still broken.**

**Second hypothesis:** missing `USE CATALOG`/`USE SCHEMA` traversal privileges.
→ Granted (with explicit approval). **Still broken.**

**Actual root cause:** Databricks auto-provisions the endpoint's UC access from the `resources=[...]`
declared at *deploy* time — `CREATE OR REPLACE FUNCTION` recreates the routine object and
invalidates that binding. **The fix was just: redeploy.**

---

## Evaluation baseline

Not a vibe check — a reproducible MLflow run against the *live* endpoint:

```
OK: pass_rate=100%, avg_latency=22.5s over 5 questions
  [PASS] What happened with the climate bill?
  [PASS] What's new with solar panel manufacturing?
  [PASS] What did the Senate do about rural broadband?
  [PASS] Tell me about the new AI regulation.
  [PASS] What's the latest exoplanet discovery?
```

Logged to the Databricks workspace, not a local file — future prompt/tool/model changes get
compared against this baseline, not guessed at.

---

## Cost: exactly one standing resource

| Resource | Standing? | Cost while idle |
|---|---|---|
| SQL warehouse | Reused, not created | $0 (auto-suspends) |
| UC catalog/schema/functions | No compute of their own | $0 |
| Managed MCP | Databricks-managed | $0 |
| **Serving endpoint** | **Yes — the one standing service** | **$0** (scale-to-zero) |
| Bundle job (setup→ingest→register→deploy) | On-demand only | $0 between runs |

Pay-per-token FM calls only when actually invoked. No minimum spend to keep anything "warm."

---

## Try it

**Databricks Playground** → Managed MCP source for `vectorless_agentic_search.news_search`

**Direct call:**
```bash
databricks api post /serving-endpoints/vectorless_agentic_search_agent/invocations \
  --profile <profile> \
  --json '{"messages": [{"role": "user", "content": "What happened with the climate bill?"}]}'
```

Returns a grounded answer citing a real `article_id` and headline — never an invented fact.

---

## Sample questions to try — keyword search

Exercises `search_articles` / `summarize_search_results` (ILIKE + token-overlap relevance):

- "What happened with the climate bill?"
- "Tell me about the latest iPhone or smartphone news."
- "What's going on with layoffs in tech companies?"
- "Any news about a royal family wedding?"
- "What are people saying about remote work trends?"
- "Is there anything about a new COVID variant?"
- "What happened in the latest Supreme Court ruling?"
- "Tell me about a recent celebrity divorce."
- "What's new in electric vehicle news?"
- "Any stories about a school shooting or gun violence policy?"

---

## Sample questions to try — lookup, browse, compare

**Exact lookup** (`get_article_by_id` — ask for an id from a prior answer):
- "Give me the full details on article <article_id> from your last answer."

**Category browse** (`browse_by_category`):
- "Show me the most recent articles in the POLITICS category."
- "What's new in SCIENCE?"
- "Browse the latest COMEDY articles."
- "What's happening in WELLNESS right now?"

**Date range** (`browse_by_date_range`):
- "What articles were published in January 2022?"
- "Show me news from the first week of March 2022."

**Compare** (`compare_articles` — use two ids from earlier answers):
- "Compare article <id_a> and article <id_b> — are they in the same category, and how far apart were they published?"

---

## Sample questions to try — facets & synthesis

**Facets** (`top_categories`):
- "What are the top 5 most common categories in this dataset?"
- "Which category has the most articles overall?"

**Multi-step / conversational** (chains several tools in one turn):
- "Find an article about a tech company earnings report, then tell me what category it's in and whether there are other articles in that same category."
- "What's the most recent SPORTS article, and how does it compare to the most recent BUSINESS article?"
- "Search for something about a wildfire, then log that search for me."

**Grounding check** (should decline, not invent):
- "What did the article say about a topic that clearly isn't in a US news dataset, like a fictional planet?" — a good answer cites nothing and says it found no matching article, rather than making one up.

---

## What this demonstrates

- Agentic search that's **cheap, simple, and honest** about when it doesn't need embeddings
- Real engineering against a **live system** — bugs found, root-caused, and fixed, not assumed away
- An honest `BUGFIXES.md`: including the times the *first* fix was wrong
- A reproducible **evaluation baseline**, not a one-off demo

**29/29 tests passing · endpoint live · 100% eval pass rate**
