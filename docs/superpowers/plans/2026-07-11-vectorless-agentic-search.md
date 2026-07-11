# Vectorless Agentic Search Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build a Databricks Free Edition project that ingests the HuffPost News Category Dataset into Unity Catalog, exposes SQL-native (no-embedding) search tools via Managed MCP, and serves them through a Mosaic AI Model Serving agent endpoint — packaged as a Databricks Asset Bundle.

**Architecture:** Kaggle → UC Volume → idempotent MERGE into one governed Delta table (`articles`) → 7 UC SQL functions + 1 UC procedure implementing keyword/relevance search (ILIKE + window functions, zero embeddings) → Managed MCP auto-exposure + an MLflow `ChatAgent` that calls a Databricks pay-per-token Foundation Model endpoint with those UC functions as tools, registered to UC Model Registry and deployed as one scale-to-zero CPU serving endpoint.

**Tech Stack:** Databricks SDK for Python, Databricks SQL Statement Execution API (serverless, no clusters), MLflow `ChatAgent`, `unitycatalog-ai[databricks]`, OpenAI-compatible client against Databricks Foundation Model API, Databricks Asset Bundles, pytest.

## Global Constraints

- Serverless compute only — no clusters, no GPUs, no `new_cluster`/`existing_cluster_id` anywhere.
- Reuse the existing SQL warehouse `Serverless Starter Warehouse` (id `<warehouse-id>`, 2X-Small) — never create a second warehouse.
- Unity Catalog location: catalog `vectorless_agentic_search`, schema `news_search` — do not touch any of the workspace's other existing catalogs (`other_project_d`, `other_project_a`, `other_project_b`, `other_project_e`, `other_project_c`).
- Foundation Model: `databricks-meta-llama-3-3-70b-instruct` (pay-per-token FM API, CPU-only, no provisioned throughput).
- Zero embeddings, zero vector index, zero AI/Vector Search calls anywhere in the code path.
- Kaggle dataset: `rmisra/news-category-dataset`; ingestion must hard-fail if reported size exceeds 250MB.
- Credentials are never hardcoded or committed: Databricks auth comes from the CLI profile / `DATABRICKS_HOST`+`DATABRICKS_TOKEN` env vars (resolved by `WorkspaceClient()` with no args); Kaggle auth comes from `~/.kaggle/kaggle.json` or `KAGGLE_USERNAME`/`KAGGLE_KEY` env vars.
- Model Serving endpoint: scale-to-zero, CPU workload size `Small`, name `vectorless_agentic_search_agent` — the one standing service in the architecture.
- Repo remote is already `https://github.com/VenkatagiriRamesh/databricks_vectorless_agentic_search.git` on branch `main`; commit after every task (incremental history, not one giant commit).
- Every script under `scripts/` and `jobs/` must be idempotent (`CREATE ... IF NOT EXISTS`, `CREATE OR REPLACE FUNCTION/PROCEDURE`, `MERGE`).

---

### Task 1: Repo scaffolding and packaging

**Files:**
- Create: `pyproject.toml`
- Create: `.gitignore`
- Create: `.env.example`
- Create: `src/vectorless_agentic_search/__init__.py`
- Create: `src/vectorless_agentic_search/ingestion/__init__.py`
- Create: `src/vectorless_agentic_search/common/__init__.py`
- Create: `src/vectorless_agentic_search/tools/__init__.py`
- Create: `src/vectorless_agentic_search/agent/__init__.py`
- Create: `tests/__init__.py`
- Create: `scripts/.gitkeep`
- Create: `jobs/.gitkeep`

**Interfaces:**
- Produces: an installable package `vectorless_agentic_search` importable from `src/`, and a `dev` extra providing `pytest`/`pytest-mock` for all later tasks' tests.

- [ ] **Step 1: Write `pyproject.toml`**

```toml
[project]
name = "vectorless-agentic-search"
version = "0.1.0"
description = "Vectorless agentic search over Databricks Unity Catalog — SQL-native retrieval, no embeddings, no vector index."
requires-python = ">=3.11"
dependencies = [
    "databricks-sdk>=0.40.0",
    "mlflow>=2.18.0",
    "unitycatalog-ai[databricks]>=0.1.0",
    "openai>=1.50.0",
    "kaggle>=1.6.17",
]

[project.optional-dependencies]
dev = ["pytest>=8.0.0", "pytest-mock>=3.14.0"]

[build-system]
requires = ["setuptools>=68"]
build-backend = "setuptools.build_meta"

[tool.setuptools.packages.find]
where = ["src"]
```

- [ ] **Step 2: Write `.gitignore`**

```
__pycache__/
*.pyc
.venv/
venv/
.env
.databricks/
*.egg-info/
.pytest_cache/
dist/
build/
.DS_Store
kaggle.json
.databricks-login.json
```

- [ ] **Step 3: Write `.env.example`**

```
# Databricks workspace auth (only needed when running scripts locally outside
# a Databricks job — inside a job, identity is provided automatically).
# Prefer `databricks auth login` + a CLI profile over raw tokens.
DATABRICKS_HOST=https://your-workspace.cloud.databricks.com
DATABRICKS_TOKEN=

# SQL warehouse used for all UC operations (Free Edition: reuse the one
# Serverless Starter Warehouse already in the workspace).
DATABRICKS_WAREHOUSE_ID=

# Unity Catalog location for this project
UC_CATALOG=vectorless_agentic_search
UC_SCHEMA=news_search

# Foundation Model API endpoint used by the agent
FM_API_MODEL=databricks-meta-llama-3-3-70b-instruct

# Kaggle API credentials — never commit kaggle.json.
# Get one at https://www.kaggle.com/settings -> API -> Create New Token
KAGGLE_USERNAME=
KAGGLE_KEY=
```

- [ ] **Step 4: Create package skeleton**

```bash
mkdir -p src/vectorless_agentic_search/{ingestion,common,tools,agent} tests scripts jobs docs .claude/skills .claude/agents
touch src/vectorless_agentic_search/__init__.py \
      src/vectorless_agentic_search/ingestion/__init__.py \
      src/vectorless_agentic_search/common/__init__.py \
      src/vectorless_agentic_search/tools/__init__.py \
      src/vectorless_agentic_search/agent/__init__.py \
      tests/__init__.py
```

- [ ] **Step 5: Create a local dev venv and install**

Run: `python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[dev]"`
Expected: installs cleanly, ends with `Successfully installed vectorless-agentic-search-0.1.0 ...`

- [ ] **Step 6: Verify the package imports**

Run: `source .venv/bin/activate && python -c "import vectorless_agentic_search; print('ok')"`
Expected: `ok`

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml .gitignore .env.example src tests scripts jobs .claude
git commit -m "chore: scaffold package structure and packaging config"
```

---

### Task 2: Settings loader and SQL statement-execution helper

**Files:**
- Create: `src/vectorless_agentic_search/common/config.py`
- Create: `src/vectorless_agentic_search/common/sql.py`
- Test: `tests/common/test_config.py`
- Test: `tests/common/test_sql.py`

**Interfaces:**
- Produces: `load_settings() -> Settings` (fields: `catalog: str`, `schema: str`, `warehouse_id: str`, `fm_model: str`); `run_sql(statement: str, warehouse_id: str, client: WorkspaceClient | None = None) -> list[dict]`; `class StatementError(RuntimeError)`.
- Consumes: nothing from earlier tasks.

- [ ] **Step 1: Write the failing config test**

`tests/common/__init__.py` (empty file) and `tests/common/test_config.py`:

```python
import pytest
from vectorless_agentic_search.common.config import load_settings


def test_load_settings_reads_env(monkeypatch):
    monkeypatch.setenv("UC_CATALOG", "vectorless_agentic_search")
    monkeypatch.setenv("UC_SCHEMA", "news_search")
    monkeypatch.setenv("DATABRICKS_WAREHOUSE_ID", "<warehouse-id>")
    monkeypatch.setenv("FM_API_MODEL", "databricks-meta-llama-3-3-70b-instruct")

    settings = load_settings()

    assert settings.catalog == "vectorless_agentic_search"
    assert settings.schema == "news_search"
    assert settings.warehouse_id == "<warehouse-id>"
    assert settings.fm_model == "databricks-meta-llama-3-3-70b-instruct"


def test_load_settings_requires_warehouse_id(monkeypatch):
    monkeypatch.delenv("DATABRICKS_WAREHOUSE_ID", raising=False)
    with pytest.raises(KeyError):
        load_settings()
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `source .venv/bin/activate && pytest tests/common/test_config.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'vectorless_agentic_search.common.config'`

- [ ] **Step 3: Implement `config.py`**

```python
from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True)
class Settings:
    catalog: str
    schema: str
    warehouse_id: str
    fm_model: str


def load_settings() -> Settings:
    return Settings(
        catalog=os.environ.get("UC_CATALOG", "vectorless_agentic_search"),
        schema=os.environ.get("UC_SCHEMA", "news_search"),
        warehouse_id=os.environ["DATABRICKS_WAREHOUSE_ID"],
        fm_model=os.environ.get(
            "FM_API_MODEL", "databricks-meta-llama-3-3-70b-instruct"
        ),
    )
```

- [ ] **Step 4: Run again, confirm it passes**

Run: `pytest tests/common/test_config.py -v`
Expected: `2 passed`

- [ ] **Step 5: Write the failing SQL helper test**

`tests/common/test_sql.py`:

```python
from types import SimpleNamespace

import pytest
from databricks.sdk.service.sql import StatementState

from vectorless_agentic_search.common.sql import StatementError, run_sql


def _column(name):
    return SimpleNamespace(name=name)


def test_run_sql_returns_rows_as_dicts():
    manifest = SimpleNamespace(schema=SimpleNamespace(columns=[_column("a"), _column("b")]))
    result = SimpleNamespace(data_array=[["1", "2"], ["3", "4"]])
    response = SimpleNamespace(
        status=SimpleNamespace(state=StatementState.SUCCEEDED, error=None),
        manifest=manifest,
        result=result,
        statement_id="stmt-1",
    )
    client = SimpleNamespace(
        statement_execution=SimpleNamespace(
            execute_statement=lambda **kwargs: response,
            get_statement=lambda statement_id: response,
        )
    )

    rows = run_sql("SELECT 1", warehouse_id="wh-1", client=client)

    assert rows == [{"a": "1", "b": "2"}, {"a": "3", "b": "4"}]


def test_run_sql_raises_on_failure():
    response = SimpleNamespace(
        status=SimpleNamespace(state=StatementState.FAILED, error="boom"),
        manifest=None,
        result=None,
        statement_id="stmt-2",
    )
    client = SimpleNamespace(
        statement_execution=SimpleNamespace(
            execute_statement=lambda **kwargs: response,
            get_statement=lambda statement_id: response,
        )
    )

    with pytest.raises(StatementError):
        run_sql("SELECT 1", warehouse_id="wh-1", client=client)
```

- [ ] **Step 6: Run it, confirm it fails**

Run: `pytest tests/common/test_sql.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'vectorless_agentic_search.common.sql'`

- [ ] **Step 7: Implement `sql.py`**

```python
from __future__ import annotations

import time

from databricks.sdk import WorkspaceClient
from databricks.sdk.service.sql import StatementState


class StatementError(RuntimeError):
    pass


def run_sql(
    statement: str,
    warehouse_id: str,
    client: WorkspaceClient | None = None,
) -> list[dict]:
    """Run one SQL statement on the given warehouse and return rows as dicts.

    Polls the Statement Execution API to completion — this is the only way
    to run SQL against a serverless warehouse without a cluster.
    """
    w = client or WorkspaceClient()
    resp = w.statement_execution.execute_statement(
        statement=statement, warehouse_id=warehouse_id, wait_timeout="30s"
    )
    while resp.status.state in (StatementState.PENDING, StatementState.RUNNING):
        time.sleep(1)
        resp = w.statement_execution.get_statement(resp.statement_id)

    if resp.status.state != StatementState.SUCCEEDED:
        raise StatementError(f"statement failed ({resp.status.state}): {resp.status.error}")

    if resp.manifest is None or resp.result is None or resp.result.data_array is None:
        return []

    columns = [c.name for c in resp.manifest.schema.columns]
    return [dict(zip(columns, row)) for row in resp.result.data_array]
```

- [ ] **Step 8: Run both test files, confirm all pass**

Run: `pytest tests/common/ -v`
Expected: `4 passed`

- [ ] **Step 9: Commit**

```bash
git add src/vectorless_agentic_search/common tests/common
git commit -m "feat: add settings loader and serverless SQL execution helper"
```

---

### Task 3: Idempotent article-MERGE SQL builder

**Files:**
- Create: `src/vectorless_agentic_search/common/merge.py`
- Test: `tests/common/test_merge.py`

**Interfaces:**
- Consumes: nothing beyond stdlib.
- Produces: `build_articles_merge(catalog: str, schema: str, source_select: str) -> str` — used by both Task 4 (`bootstrap_sample_data.py`) and Task 5 (`jobs/run_ingestion.py`) so both paths share one idempotency rule.

- [ ] **Step 1: Write the failing test**

```python
from vectorless_agentic_search.common.merge import build_articles_merge


def test_build_articles_merge_shape():
    sql = build_articles_merge(
        catalog="vectorless_agentic_search",
        schema="news_search",
        source_select="SELECT headline, short_description, category, authors, link, published_date FROM src",
    )

    assert "MERGE INTO vectorless_agentic_search.news_search.articles AS target" in sql
    assert "sha2(link, 256) AS article_id" in sql
    assert "ON target.article_id = source.article_id" in sql
    assert "WHEN MATCHED THEN UPDATE SET *" in sql
    assert "WHEN NOT MATCHED THEN INSERT *" in sql
    assert "WHERE link IS NOT NULL" in sql
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `pytest tests/common/test_merge.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement `merge.py`**

```python
from __future__ import annotations


def build_articles_merge(catalog: str, schema: str, source_select: str) -> str:
    """Build the idempotent MERGE used to land articles into the governed table.

    article_id is a deterministic hash of the article's link, so re-running
    ingestion (or bootstrap) with the same rows never creates duplicates —
    this is the idempotency contract both the Kaggle pipeline and the
    sample-data bootstrap rely on.
    """
    return f"""
MERGE INTO {catalog}.{schema}.articles AS target
USING (
  SELECT
    sha2(link, 256) AS article_id,
    headline,
    short_description,
    category,
    authors,
    link,
    published_date,
    lower(concat_ws(' ', headline, short_description)) AS search_text,
    current_timestamp() AS ingested_at
  FROM ({source_select}) AS src
  WHERE link IS NOT NULL
) AS source
ON target.article_id = source.article_id
WHEN MATCHED THEN UPDATE SET *
WHEN NOT MATCHED THEN INSERT *
""".strip()
```

- [ ] **Step 4: Run again, confirm it passes**

Run: `pytest tests/common/test_merge.py -v`
Expected: `1 passed`

- [ ] **Step 5: Commit**

```bash
git add src/vectorless_agentic_search/common/merge.py tests/common/test_merge.py
git commit -m "feat: add idempotent MERGE builder for the articles table"
```

---

### Task 4: Unity Catalog bootstrap script (catalog, schema, volume, tables)

**Files:**
- Create: `scripts/setup_uc_resources.py`
- Create: `jobs/run_setup.py`

**Interfaces:**
- Consumes: `load_settings()` (Task 2), `run_sql()` (Task 2).
- Produces: `main() -> None` in `setup_uc_resources.py`, importable and callable from `jobs/run_setup.py`; creates `{catalog}.{schema}.articles` and `{catalog}.{schema}.search_events` tables that Tasks 5–8 depend on.

- [ ] **Step 1: Implement `scripts/setup_uc_resources.py`**

```python
"""Idempotent: creates the catalog, schema, volume, and tables this project
needs. Safe to re-run — every statement is CREATE ... IF NOT EXISTS."""
from __future__ import annotations

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.sql import run_sql

STATEMENTS = [
    "CREATE CATALOG IF NOT EXISTS {catalog}",
    "CREATE SCHEMA IF NOT EXISTS {catalog}.{schema}",
    "CREATE VOLUME IF NOT EXISTS {catalog}.{schema}.raw_files",
    """
    CREATE TABLE IF NOT EXISTS {catalog}.{schema}.articles (
      article_id STRING NOT NULL,
      headline STRING,
      short_description STRING,
      category STRING,
      authors STRING,
      link STRING,
      published_date DATE,
      search_text STRING,
      ingested_at TIMESTAMP
    ) USING DELTA
    """,
    """
    CREATE TABLE IF NOT EXISTS {catalog}.{schema}.search_events (
      event_id STRING NOT NULL,
      query STRING,
      result_count INT,
      user_id STRING,
      created_at TIMESTAMP
    ) USING DELTA
    """,
]


def main() -> None:
    settings = load_settings()
    for template in STATEMENTS:
        statement = template.format(catalog=settings.catalog, schema=settings.schema)
        run_sql(statement, settings.warehouse_id)
        print(f"OK: {statement.strip().splitlines()[0]}...")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Implement `jobs/run_setup.py`**

```python
"""Databricks Job entrypoint — thin wrapper so the bundle job can call this
directly as a python_file task."""
from scripts.setup_uc_resources import main

if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Run it for real against the live workspace**

Run:
```bash
source .venv/bin/activate
export DATABRICKS_WAREHOUSE_ID=<warehouse-id>
export DATABRICKS_CONFIG_PROFILE=<profile>
python -m scripts.setup_uc_resources
```
Expected: five `OK: ...` lines, no errors.

- [ ] **Step 4: Verify against the live workspace**

Run: `databricks schemas list vectorless_agentic_search --profile <profile>`
Expected: a row for `vectorless_agentic_search.news_search`.

Run: `databricks tables list vectorless_agentic_search news_search --profile <profile>`
Expected: `articles` and `search_events` listed.

- [ ] **Step 5: Verify idempotency by re-running**

Run: `python -m scripts.setup_uc_resources`
Expected: same five `OK:` lines, no errors, no duplicate-object failures.

- [ ] **Step 6: Commit**

```bash
git add scripts/setup_uc_resources.py jobs/run_setup.py
git commit -m "feat: add idempotent UC bootstrap (catalog, schema, volume, tables)"
```

---

### Task 5: Sample-data bootstrap (no Kaggle credentials required)

**Files:**
- Create: `scripts/bootstrap_sample_data.py`
- Test: `tests/scripts/test_bootstrap_sample_data.py`

**Interfaces:**
- Consumes: `build_articles_merge()` (Task 3), `load_settings()`/`run_sql()` (Task 2).
- Produces: `SAMPLE_ARTICLES: list[dict]`, `build_bootstrap_sql(catalog: str, schema: str) -> str`, `main() -> None`. Gives every later task (SQL tools, agent, endpoint) real rows to query without needing live Kaggle credentials.

- [ ] **Step 1: Write the failing test**

`tests/scripts/__init__.py` (empty) and `tests/scripts/test_bootstrap_sample_data.py`:

```python
from scripts.bootstrap_sample_data import SAMPLE_ARTICLES, build_bootstrap_sql


def test_sample_articles_have_required_fields():
    assert len(SAMPLE_ARTICLES) >= 30
    required = {"headline", "short_description", "category", "authors", "link", "published_date"}
    for row in SAMPLE_ARTICLES:
        assert required.issubset(row.keys())
        assert row["link"].startswith("https://sample.local/")


def test_build_bootstrap_sql_uses_articles_merge():
    sql = build_bootstrap_sql("vectorless_agentic_search", "news_search")
    assert "MERGE INTO vectorless_agentic_search.news_search.articles" in sql
    assert "FROM VALUES" in sql
    # every sample headline's escaped single quotes must survive round-trip
    assert sql.count("(") >= len(SAMPLE_ARTICLES)
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `pytest tests/scripts/test_bootstrap_sample_data.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.bootstrap_sample_data'`

Note: create `scripts/__init__.py` (empty) so `scripts` is importable as a package for tests.

- [ ] **Step 3: Implement `scripts/bootstrap_sample_data.py`**

```python
"""Idempotent: seeds ~30 synthetic, HuffPost-shaped sample articles so the
search tools, agent, and endpoint can be built and smoke-tested end-to-end
without live Kaggle credentials. This is NOT the real dataset — see
jobs/run_ingestion.py for the real Kaggle pull. Safe to re-run: it MERGEs
on the same article_id derived from `link`, so re-running never duplicates
rows."""
from __future__ import annotations

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.merge import build_articles_merge
from vectorless_agentic_search.common.sql import run_sql

SAMPLE_ARTICLES = [
    {"headline": "Senate Passes Sweeping Climate Bill After Marathon Session",
     "short_description": "Lawmakers reached a deal after weeks of negotiation over clean energy tax credits.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-climate-bill",
     "published_date": "2024-01-12"},
    {"headline": "Local Startup Raises $40M To Build Cheaper Solar Panels",
     "short_description": "The Series B round will fund a new manufacturing line in Ohio.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-solar-startup",
     "published_date": "2024-02-03"},
    {"headline": "What To Know About The New Wave Of AI Regulation",
     "short_description": "Several states introduced bills targeting facial recognition and hiring algorithms.",
     "category": "TECH", "authors": "Sam Okafor", "link": "https://sample.local/tech-ai-regulation",
     "published_date": "2024-01-25"},
    {"headline": "Underdog Team Clinches Championship In Overtime Thriller",
     "short_description": "A last-second goal sealed the win after a scoreless first half.",
     "category": "SPORTS", "authors": "Casey Fields", "link": "https://sample.local/sports-championship-ot",
     "published_date": "2024-03-10"},
    {"headline": "Five Budget-Friendly Recipes For Weeknight Dinners",
     "short_description": "These one-pan meals take under 30 minutes and use pantry staples.",
     "category": "FOOD & DRINK", "authors": "Maria Gomez", "link": "https://sample.local/food-weeknight-recipes",
     "published_date": "2024-02-14"},
    {"headline": "How Remote Work Reshaped The Housing Market",
     "short_description": "Smaller cities saw a surge in demand as workers left expensive metro areas.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-remote-work-housing",
     "published_date": "2024-01-30"},
    {"headline": "New Study Links Sleep Quality To Long-Term Heart Health",
     "short_description": "Researchers tracked over 10,000 adults for a decade to reach the finding.",
     "category": "HEALTHY LIVING", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/health-sleep-heart",
     "published_date": "2024-02-20"},
    {"headline": "Congress Debates Funding For Rural Broadband Expansion",
     "short_description": "The bill would extend high-speed internet to underserved counties.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-rural-broadband",
     "published_date": "2024-03-01"},
    {"headline": "Streaming Service Announces Price Hike Amid Subscriber Growth",
     "short_description": "The company says the increase will fund a larger original content slate.",
     "category": "ENTERTAINMENT", "authors": "Devon Marsh", "link": "https://sample.local/entertainment-price-hike",
     "published_date": "2024-01-18"},
    {"headline": "Scientists Discover New Exoplanet In Habitable Zone",
     "short_description": "The planet orbits a star roughly 120 light-years from Earth.",
     "category": "SCIENCE", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/science-new-exoplanet",
     "published_date": "2024-02-08"},
    {"headline": "City Council Approves Funding For New Bike Lanes",
     "short_description": "The plan adds protected lanes to five major downtown corridors.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-bike-lanes",
     "published_date": "2024-03-15"},
    {"headline": "Tech Giant Unveils Faster Chip For AI Workloads",
     "short_description": "The new chip claims a 40% performance gain over the previous generation.",
     "category": "TECH", "authors": "Sam Okafor", "link": "https://sample.local/tech-new-ai-chip",
     "published_date": "2024-02-27"},
    {"headline": "Marathon Runner Sets Surprise Course Record At Age 41",
     "short_description": "She trained through injuries to finish nearly two minutes ahead of the field.",
     "category": "SPORTS", "authors": "Casey Fields", "link": "https://sample.local/sports-marathon-record",
     "published_date": "2024-01-22"},
    {"headline": "Ten Minimalist Recipes To Reduce Weeknight Stress",
     "short_description": "Fewer ingredients, faster cleanup, still packed with flavor.",
     "category": "FOOD & DRINK", "authors": "Maria Gomez", "link": "https://sample.local/food-minimalist-recipes",
     "published_date": "2024-03-05"},
    {"headline": "Federal Reserve Holds Interest Rates Steady Again",
     "short_description": "Officials cited mixed signals on inflation and employment.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-fed-rates-steady",
     "published_date": "2024-02-01"},
    {"headline": "Documentary On Climate Migration Wins Top Festival Prize",
     "short_description": "The film follows three families displaced by rising sea levels.",
     "category": "ENTERTAINMENT", "authors": "Devon Marsh", "link": "https://sample.local/entertainment-doc-wins-prize",
     "published_date": "2024-01-29"},
    {"headline": "Simple Habits That Actually Improve Sleep Quality",
     "short_description": "Doctors say consistent wake times matter more than total hours.",
     "category": "HEALTHY LIVING", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/health-sleep-habits",
     "published_date": "2024-03-08"},
    {"headline": "State Lawmakers Reach Deal On School Funding Formula",
     "short_description": "The new formula directs more money to low-income districts.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-school-funding",
     "published_date": "2024-02-11"},
    {"headline": "Underdog Startup's App Hits Number One On Download Charts",
     "short_description": "The budgeting app grew mostly through word of mouth on social media.",
     "category": "TECH", "authors": "Sam Okafor", "link": "https://sample.local/tech-app-number-one",
     "published_date": "2024-01-15"},
    {"headline": "Coach Credits Defense For Team's Unlikely Playoff Run",
     "short_description": "The squad allowed the fewest points per game in franchise history this season.",
     "category": "SPORTS", "authors": "Casey Fields", "link": "https://sample.local/sports-defense-playoff-run",
     "published_date": "2024-02-24"},
    {"headline": "Chefs Embrace Fermentation As A Flavor Shortcut",
     "short_description": "Home cooks are picking up the technique for deeper umami without extra work.",
     "category": "FOOD & DRINK", "authors": "Maria Gomez", "link": "https://sample.local/food-fermentation-trend",
     "published_date": "2024-01-20"},
    {"headline": "New Trade Agreement Aims To Lower Consumer Prices",
     "short_description": "Economists are split on how quickly shoppers would feel the effect.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-trade-agreement",
     "published_date": "2024-03-12"},
    {"headline": "Researchers Map Deep-Sea Coral Reef For The First Time",
     "short_description": "The reef sits over 2,000 feet below the surface and hosts rare species.",
     "category": "SCIENCE", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/science-deep-sea-reef",
     "published_date": "2024-02-17"},
    {"headline": "Award-Winning Series Renewed For Two More Seasons",
     "short_description": "The streamer says viewership doubled after the season finale.",
     "category": "ENTERTAINMENT", "authors": "Devon Marsh", "link": "https://sample.local/entertainment-series-renewed",
     "published_date": "2024-03-19"},
    {"headline": "City Reports Drop In Commute Times After Transit Upgrade",
     "short_description": "The upgraded light-rail line opened six months ago.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-transit-upgrade",
     "published_date": "2024-01-08"},
    {"headline": "Wearable Device Startup Pivots To Health Data Platform",
     "short_description": "The company says hardware margins pushed it toward software instead.",
     "category": "TECH", "authors": "Sam Okafor", "link": "https://sample.local/tech-wearable-pivot",
     "published_date": "2024-02-05"},
    {"headline": "Rookie Pitcher Throws Complete Game In MLB Debut",
     "short_description": "He allowed just three hits across nine innings.",
     "category": "SPORTS", "authors": "Casey Fields", "link": "https://sample.local/sports-rookie-complete-game",
     "published_date": "2024-03-22"},
    {"headline": "Bakery Chain Brings Back Discontinued Sourdough Recipe",
     "short_description": "Customers had petitioned for its return for over a year.",
     "category": "FOOD & DRINK", "authors": "Maria Gomez", "link": "https://sample.local/food-sourdough-return",
     "published_date": "2024-01-27"},
    {"headline": "Nutrition Experts Push Back On Latest Diet Trend",
     "short_description": "They warn the plan cuts entire food groups without clear benefit.",
     "category": "HEALTHY LIVING", "authors": "Dr. Elena Ruiz", "link": "https://sample.local/health-diet-trend-pushback",
     "published_date": "2024-02-29"},
    {"headline": "Governor Signs Bill Expanding Access To Broadband Grants",
     "short_description": "Small towns can now apply directly instead of going through the state.",
     "category": "POLITICS", "authors": "Jordan Lee", "link": "https://sample.local/politics-broadband-grants",
     "published_date": "2024-03-27"},
    {"headline": "Quarterly Earnings Beat Estimates For Major Retailer",
     "short_description": "Online sales grew faster than in-store traffic for the third straight quarter.",
     "category": "BUSINESS", "authors": "Priya Nair", "link": "https://sample.local/business-earnings-beat",
     "published_date": "2024-02-22"},
]


def _escape(value: str) -> str:
    return value.replace("'", "''")


def _row_sql(row: dict) -> str:
    return (
        "(" +
        ", ".join([
            f"'{_escape(row['headline'])}'",
            f"'{_escape(row['short_description'])}'",
            f"'{_escape(row['category'])}'",
            f"'{_escape(row['authors'])}'",
            f"'{_escape(row['link'])}'",
            f"DATE'{row['published_date']}'",
        ]) +
        ")"
    )


def build_bootstrap_sql(catalog: str, schema: str) -> str:
    values = ",\n    ".join(_row_sql(r) for r in SAMPLE_ARTICLES)
    source_select = f"""
    SELECT * FROM VALUES
    {values}
    AS t(headline, short_description, category, authors, link, published_date)
    """
    return build_articles_merge(catalog, schema, source_select)


def main() -> None:
    settings = load_settings()
    sql = build_bootstrap_sql(settings.catalog, settings.schema)
    run_sql(sql, settings.warehouse_id)
    print(f"OK: merged {len(SAMPLE_ARTICLES)} sample articles")


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run the test, confirm it passes**

Run: `pytest tests/scripts/test_bootstrap_sample_data.py -v`
Expected: `2 passed`

- [ ] **Step 5: Run it for real against the live workspace**

Run:
```bash
export DATABRICKS_WAREHOUSE_ID=<warehouse-id>
export DATABRICKS_CONFIG_PROFILE=<profile>
python -m scripts.bootstrap_sample_data
```
Expected: `OK: merged 30 sample articles`

- [ ] **Step 6: Verify row count and idempotency**

Run:
```bash
databricks api post /api/2.0/sql/statements --profile <profile> --json '{"warehouse_id":"<warehouse-id>","statement":"SELECT COUNT(*) FROM vectorless_agentic_search.news_search.articles"}'
python -m scripts.bootstrap_sample_data
databricks api post /api/2.0/sql/statements --profile <profile> --json '{"warehouse_id":"<warehouse-id>","statement":"SELECT COUNT(*) FROM vectorless_agentic_search.news_search.articles"}'
```
Expected: both counts equal 30 — the second run does not duplicate rows.

- [ ] **Step 7: Commit**

```bash
git add scripts/__init__.py scripts/bootstrap_sample_data.py tests/scripts
git commit -m "feat: add idempotent sample-data bootstrap for Kaggle-free smoke testing"
```

---

### Task 6: Real Kaggle ingestion pipeline

**Files:**
- Create: `src/vectorless_agentic_search/ingestion/kaggle_client.py`
- Create: `src/vectorless_agentic_search/ingestion/land_to_volume.py`
- Create: `jobs/run_ingestion.py`
- Test: `tests/ingestion/test_kaggle_client.py`

**Interfaces:**
- Consumes: `build_articles_merge()` (Task 3), `load_settings()`/`run_sql()` (Task 2).
- Produces: `DATASET_REF: str`, `MAX_DATASET_BYTES: int`, `check_dataset_size(size_bytes: int, max_bytes: int = MAX_DATASET_BYTES) -> None` (raises `DatasetTooLargeError`), `fetch_dataset_info(ref: str = DATASET_REF) -> DatasetInfo`, `download_dataset(ref: str, dest_dir: str) -> str`, `upload_to_volume(local_path: str, catalog: str, schema: str) -> str`.

- [ ] **Step 1: Write the failing test for the size guard (the part that needs no network)**

`tests/ingestion/__init__.py` (empty) and `tests/ingestion/test_kaggle_client.py`:

```python
import pytest
from vectorless_agentic_search.ingestion.kaggle_client import (
    DATASET_REF,
    DatasetTooLargeError,
    check_dataset_size,
)


def test_dataset_ref_is_huffpost():
    assert DATASET_REF == "rmisra/news-category-dataset"


def test_check_dataset_size_passes_under_budget():
    check_dataset_size(size_bytes=90 * 1024 * 1024, max_bytes=250 * 1024 * 1024)


def test_check_dataset_size_raises_over_budget():
    with pytest.raises(DatasetTooLargeError):
        check_dataset_size(size_bytes=300 * 1024 * 1024, max_bytes=250 * 1024 * 1024)
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `pytest tests/ingestion/test_kaggle_client.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement `kaggle_client.py`**

```python
"""Fetches and validates the HuffPost News Category Dataset from Kaggle.
Requires Kaggle credentials in ~/.kaggle/kaggle.json or the KAGGLE_USERNAME /
KAGGLE_KEY environment variables — never hardcoded here."""
from __future__ import annotations

from dataclasses import dataclass

DATASET_REF = "rmisra/news-category-dataset"
MAX_DATASET_BYTES = 250 * 1024 * 1024  # Free Edition fair-usage budget


class DatasetTooLargeError(RuntimeError):
    pass


@dataclass(frozen=True)
class DatasetInfo:
    ref: str
    size_bytes: int
    license_name: str


def check_dataset_size(size_bytes: int, max_bytes: int = MAX_DATASET_BYTES) -> None:
    if size_bytes > max_bytes:
        raise DatasetTooLargeError(
            f"Dataset is {size_bytes} bytes, exceeds Free Edition budget of {max_bytes} bytes"
        )


def _kaggle_api():
    # Imported lazily: importing the kaggle package eagerly authenticates
    # against ~/.kaggle/kaggle.json at import time, which breaks tests that
    # never touch the network.
    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    api.authenticate()
    return api


def fetch_dataset_info(ref: str = DATASET_REF) -> DatasetInfo:
    api = _kaggle_api()
    search_term = ref.split("/")[1]
    matches = [d for d in api.dataset_list(search=search_term) if d.ref == ref]
    if not matches:
        raise ValueError(f"dataset {ref} not found via Kaggle API search")
    match = matches[0]
    info = DatasetInfo(ref=ref, size_bytes=int(match.totalBytes), license_name=str(match.licenseName))
    check_dataset_size(info.size_bytes)
    return info


def download_dataset(ref: str, dest_dir: str) -> str:
    """Downloads and unzips the dataset into dest_dir, returns the path to
    the single JSON file it contains."""
    import os

    api = _kaggle_api()
    api.dataset_download_files(ref, path=dest_dir, unzip=True, quiet=False)
    json_files = [f for f in os.listdir(dest_dir) if f.endswith(".json")]
    if len(json_files) != 1:
        raise RuntimeError(f"expected exactly one JSON file in {dest_dir}, found {json_files}")
    return os.path.join(dest_dir, json_files[0])
```

- [ ] **Step 4: Run the test again, confirm it passes**

Run: `pytest tests/ingestion/test_kaggle_client.py -v`
Expected: `3 passed`

- [ ] **Step 5: Implement `land_to_volume.py`**

```python
"""Uploads a local file into the project's UC Volume."""
from __future__ import annotations

import os

from databricks.sdk import WorkspaceClient


def upload_to_volume(local_path: str, catalog: str, schema: str, client: WorkspaceClient | None = None) -> str:
    w = client or WorkspaceClient()
    filename = os.path.basename(local_path)
    volume_path = f"/Volumes/{catalog}/{schema}/raw_files/{filename}"
    with open(local_path, "rb") as f:
        w.files.upload(volume_path, f, overwrite=True)
    return volume_path
```

- [ ] **Step 6: Implement `jobs/run_ingestion.py`**

```python
"""Databricks Job entrypoint: real Kaggle -> Volume -> MERGE ingestion.
Requires KAGGLE_USERNAME / KAGGLE_KEY (job env vars backed by a Databricks
secret scope, or a local ~/.kaggle/kaggle.json when run locally). Uses
read_files(), a serverless-SQL-warehouse table function, so no Spark
cluster is required to parse the landed JSON."""
from __future__ import annotations

import tempfile

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.merge import build_articles_merge
from vectorless_agentic_search.common.sql import run_sql
from vectorless_agentic_search.ingestion.kaggle_client import (
    DATASET_REF,
    download_dataset,
    fetch_dataset_info,
)
from vectorless_agentic_search.ingestion.land_to_volume import upload_to_volume


def main() -> None:
    settings = load_settings()

    info = fetch_dataset_info(DATASET_REF)
    print(f"Dataset {info.ref}: {info.size_bytes} bytes, license={info.license_name}")

    with tempfile.TemporaryDirectory() as tmp:
        local_path = download_dataset(DATASET_REF, tmp)
        volume_path = upload_to_volume(local_path, settings.catalog, settings.schema)
        print(f"Landed at {volume_path}")

    source_select = f"""
    SELECT
      category,
      headline,
      short_description,
      authors,
      link,
      to_date(date) AS published_date
    FROM read_files('{volume_path}', format => 'json')
    """
    merge_sql = build_articles_merge(settings.catalog, settings.schema, source_select)
    run_sql(merge_sql, settings.warehouse_id)
    print("OK: merged Kaggle dataset into articles")


if __name__ == "__main__":
    main()
```

- [ ] **Step 7: Note on live execution**

This task's Kaggle-touching code paths (`fetch_dataset_info`, `download_dataset`, `jobs/run_ingestion.py`) cannot be executed from this dev environment — there are no Kaggle credentials configured here (verified: `~/.kaggle/kaggle.json` absent, `KAGGLE_USERNAME`/`KAGGLE_KEY` unset). Do not attempt a live run. The pure logic (`check_dataset_size`, `DATASET_REF`) is unit-tested in Step 4; `build_articles_merge` is already integration-tested for real against the live warehouse in Task 5. Record this as a manual step for the user in `docs/SETUP.md` (Task 12): add Kaggle credentials, then run `python -m jobs.run_ingestion` once (locally or via the bundle job) to replace the sample rows with the real ~210K-row dataset.

- [ ] **Step 8: Commit**

```bash
git add src/vectorless_agentic_search/ingestion jobs/run_ingestion.py tests/ingestion
git commit -m "feat: add real Kaggle ingestion pipeline (Volume land + serverless MERGE)"
```

---

### Task 7: The 7 SQL search functions + 1 write procedure

**Files:**
- Create: `src/vectorless_agentic_search/tools/definitions.py`
- Create: `src/vectorless_agentic_search/tools/tool_registry.py`
- Create: `scripts/register_search_functions.py`
- Create: `jobs/run_register_tools.py`
- Test: `tests/tools/test_definitions.py`

**Interfaces:**
- Consumes: `load_settings()`/`run_sql()` (Task 2); reads from `{catalog}.{schema}.articles` and writes to `{catalog}.{schema}.search_events` (Task 4).
- Produces: `FUNCTION_DEFINITIONS: dict[str, str]` (7 entries, each a `{catalog}`/`{schema}`-templated `CREATE OR REPLACE FUNCTION` statement), `PROCEDURE_DEFINITIONS: dict[str, str]` (1 entry), `ALL_FUNCTION_NAMES(catalog, schema) -> list[str]`, `ALL_PROCEDURE_NAMES(catalog, schema) -> list[str]` — `ALL_FUNCTION_NAMES` is consumed by Task 9's `deploy_agent_endpoint.py` to declare model resources.

- [ ] **Step 1: Write the failing test**

`tests/tools/__init__.py` (empty) and `tests/tools/test_definitions.py`:

```python
from vectorless_agentic_search.tools.definitions import (
    FUNCTION_DEFINITIONS,
    PROCEDURE_DEFINITIONS,
)
from vectorless_agentic_search.tools.tool_registry import (
    ALL_FUNCTION_NAMES,
    ALL_PROCEDURE_NAMES,
)

EXPECTED_FUNCTIONS = {
    "search_articles",
    "get_article_by_id",
    "browse_by_category",
    "browse_by_date_range",
    "compare_articles",
    "top_categories",
    "summarize_search_results",
}
EXPECTED_PROCEDURES = {"log_search_event"}


def test_all_expected_functions_defined():
    assert set(FUNCTION_DEFINITIONS.keys()) == EXPECTED_FUNCTIONS


def test_all_expected_procedures_defined():
    assert set(PROCEDURE_DEFINITIONS.keys()) == EXPECTED_PROCEDURES


def test_definitions_are_catalog_schema_templated():
    for name, ddl in {**FUNCTION_DEFINITIONS, **PROCEDURE_DEFINITIONS}.items():
        rendered = ddl.format(catalog="vectorless_agentic_search", schema="news_search")
        assert "vectorless_agentic_search.news_search" in rendered
        assert "{catalog}" not in rendered and "{schema}" not in rendered


def test_no_embeddings_anywhere():
    joined = " ".join(FUNCTION_DEFINITIONS.values()).lower()
    for banned in ("embedding", "vector_search", "ai_search", "cosine"):
        assert banned not in joined


def test_registry_names_match_definitions():
    assert set(ALL_FUNCTION_NAMES("c", "s")) == {f"c.s.{n}" for n in EXPECTED_FUNCTIONS}
    assert set(ALL_PROCEDURE_NAMES("c", "s")) == {f"c.s.{n}" for n in EXPECTED_PROCEDURES}
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `pytest tests/tools/test_definitions.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement `definitions.py`**

```python
"""SQL text for the 8 vectorless search tools. Every RETURN body is plain
SQL — ILIKE token matching plus window functions for relevance — no
embeddings, no vector index, no AI/Vector Search calls anywhere."""
from __future__ import annotations

FUNCTION_DEFINITIONS: dict[str, str] = {
    "search_articles": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.search_articles(
  p_query STRING COMMENT 'Free-text keyword search query',
  p_category STRING DEFAULT NULL COMMENT 'Optional category filter, exact match',
  p_limit_n INT DEFAULT 10 COMMENT 'Max rows to return'
)
RETURNS TABLE (
  article_id STRING, headline STRING, short_description STRING,
  category STRING, published_date DATE, relevance_score BIGINT
)
COMMENT 'Keyword search over news articles, scored by token overlap. No embeddings.'
RETURN
  WITH tokens AS (
    SELECT explode(filter(split(lower(trim(p_query)), '[^a-z0-9]+'), t -> t != '')) AS token
  ),
  matches AS (
    SELECT a.article_id, a.headline, a.short_description, a.category, a.published_date, a.search_text
    FROM {catalog}.{schema}.articles a
    WHERE (p_category IS NULL OR a.category = p_category)
  ),
  scored AS (
    SELECT m.article_id, m.headline, m.short_description, m.category, m.published_date,
           count(t.token) AS relevance_score
    FROM matches m
    LEFT JOIN tokens t ON m.search_text ILIKE concat('%', t.token, '%')
    GROUP BY m.article_id, m.headline, m.short_description, m.category, m.published_date
  )
  SELECT article_id, headline, short_description, category, published_date, relevance_score
  FROM scored
  WHERE relevance_score > 0
  QUALIFY ROW_NUMBER() OVER (ORDER BY relevance_score DESC, published_date DESC) <= p_limit_n
  ORDER BY relevance_score DESC, published_date DESC
""",
    "get_article_by_id": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.get_article_by_id(
  p_article_id STRING COMMENT 'article_id to look up'
)
RETURNS TABLE (
  article_id STRING, headline STRING, short_description STRING, category STRING,
  authors STRING, link STRING, published_date DATE
)
COMMENT 'Exact lookup of a single article by its id.'
RETURN
  SELECT article_id, headline, short_description, category, authors, link, published_date
  FROM {catalog}.{schema}.articles
  WHERE article_id = p_article_id
""",
    "browse_by_category": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.browse_by_category(
  p_category STRING COMMENT 'Category to browse, exact match',
  p_limit_n INT DEFAULT 20 COMMENT 'Max rows to return'
)
RETURNS TABLE (
  article_id STRING, headline STRING, short_description STRING, category STRING, published_date DATE
)
COMMENT 'Deterministic browse of articles in a category, most recent first.'
RETURN
  SELECT article_id, headline, short_description, category, published_date
  FROM {catalog}.{schema}.articles
  WHERE category = p_category
  QUALIFY ROW_NUMBER() OVER (ORDER BY published_date DESC) <= p_limit_n
  ORDER BY published_date DESC
""",
    "browse_by_date_range": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.browse_by_date_range(
  p_start_date DATE COMMENT 'Inclusive start date',
  p_end_date DATE COMMENT 'Inclusive end date',
  p_category STRING DEFAULT NULL COMMENT 'Optional category filter',
  p_limit_n INT DEFAULT 20 COMMENT 'Max rows to return'
)
RETURNS TABLE (
  article_id STRING, headline STRING, short_description STRING, category STRING, published_date DATE
)
COMMENT 'Deterministic browse of articles published within a date range.'
RETURN
  SELECT article_id, headline, short_description, category, published_date
  FROM {catalog}.{schema}.articles
  WHERE published_date BETWEEN p_start_date AND p_end_date
    AND (p_category IS NULL OR category = p_category)
  QUALIFY ROW_NUMBER() OVER (ORDER BY published_date DESC) <= p_limit_n
  ORDER BY published_date DESC
""",
    "compare_articles": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.compare_articles(
  p_article_id_a STRING COMMENT 'First article id',
  p_article_id_b STRING COMMENT 'Second article id'
)
RETURNS TABLE (
  article_id STRING, headline STRING, category STRING, published_date DATE,
  same_category BOOLEAN, days_apart INT
)
COMMENT 'Side-by-side comparison of two articles by id.'
RETURN
  WITH pair AS (
    SELECT * FROM {catalog}.{schema}.articles WHERE article_id IN (p_article_id_a, p_article_id_b)
  ),
  agg AS (
    SELECT
      max(CASE WHEN article_id = p_article_id_a THEN category END) AS cat_a,
      max(CASE WHEN article_id = p_article_id_b THEN category END) AS cat_b,
      max(CASE WHEN article_id = p_article_id_a THEN published_date END) AS date_a,
      max(CASE WHEN article_id = p_article_id_b THEN published_date END) AS date_b
    FROM pair
  )
  SELECT
    p.article_id, p.headline, p.category, p.published_date,
    (agg.cat_a = agg.cat_b) AS same_category,
    abs(datediff(agg.date_a, agg.date_b)) AS days_apart
  FROM pair p, agg
""",
    "top_categories": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.top_categories(
  p_limit_n INT DEFAULT 10 COMMENT 'Max categories to return'
)
RETURNS TABLE (category STRING, article_count BIGINT)
COMMENT 'Facet counts of articles per category, most common first.'
RETURN
  SELECT category, count(*) AS article_count
  FROM {catalog}.{schema}.articles
  GROUP BY category
  QUALIFY ROW_NUMBER() OVER (ORDER BY count(*) DESC) <= p_limit_n
  ORDER BY article_count DESC
""",
    "summarize_search_results": """
CREATE OR REPLACE FUNCTION {catalog}.{schema}.summarize_search_results(
  p_query STRING COMMENT 'Free-text keyword search query',
  p_limit_n INT DEFAULT 5 COMMENT 'Max rows to return'
)
RETURNS TABLE (article_id STRING, headline STRING, category STRING, relevance_score BIGINT)
COMMENT 'Compact, citation-ready search results for grounding an LLM answer.'
RETURN
  SELECT article_id, headline, category, relevance_score
  FROM {catalog}.{schema}.search_articles(p_query, NULL, p_limit_n)
""",
}

PROCEDURE_DEFINITIONS: dict[str, str] = {
    "log_search_event": """
CREATE OR REPLACE PROCEDURE {catalog}.{schema}.log_search_event(
  p_query STRING COMMENT 'The search query text',
  p_result_count INT COMMENT 'Number of results returned',
  p_user_id STRING DEFAULT NULL COMMENT 'Optional caller identifier'
)
LANGUAGE SQL
COMMENT 'Logs a search query event. The one write in the tool set.'
BEGIN
  INSERT INTO {catalog}.{schema}.search_events (event_id, query, result_count, user_id, created_at)
  VALUES (uuid(), p_query, p_result_count, p_user_id, current_timestamp());
END
""",
}
```

- [ ] **Step 4: Implement `tool_registry.py`**

```python
from __future__ import annotations

from vectorless_agentic_search.tools.definitions import (
    FUNCTION_DEFINITIONS,
    PROCEDURE_DEFINITIONS,
)


def ALL_FUNCTION_NAMES(catalog: str, schema: str) -> list[str]:
    return [f"{catalog}.{schema}.{name}" for name in FUNCTION_DEFINITIONS]


def ALL_PROCEDURE_NAMES(catalog: str, schema: str) -> list[str]:
    return [f"{catalog}.{schema}.{name}" for name in PROCEDURE_DEFINITIONS]
```

- [ ] **Step 5: Run the tests, confirm they pass**

Run: `pytest tests/tools/test_definitions.py -v`
Expected: `5 passed`

- [ ] **Step 6: Implement `scripts/register_search_functions.py`**

```python
"""Idempotent: (re)creates every search function and the log_search_event
procedure. Safe to re-run — every statement is CREATE OR REPLACE."""
from __future__ import annotations

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.common.sql import run_sql
from vectorless_agentic_search.tools.definitions import (
    FUNCTION_DEFINITIONS,
    PROCEDURE_DEFINITIONS,
)


def main() -> None:
    settings = load_settings()
    for name, template in {**FUNCTION_DEFINITIONS, **PROCEDURE_DEFINITIONS}.items():
        statement = template.format(catalog=settings.catalog, schema=settings.schema)
        run_sql(statement, settings.warehouse_id)
        print(f"OK: registered {name}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 7: Implement `jobs/run_register_tools.py`**

```python
from scripts.register_search_functions import main

if __name__ == "__main__":
    main()
```

- [ ] **Step 8: Run it for real against the live workspace**

Run:
```bash
export DATABRICKS_WAREHOUSE_ID=<warehouse-id>
export DATABRICKS_CONFIG_PROFILE=<profile>
python -m scripts.register_search_functions
```
Expected: 8 `OK: registered ...` lines. **If `log_search_event` fails with a syntax error**, the Free Edition SQL warehouse's SQL-scripting procedure syntax differs from what's written above — inspect the real error, fix the `CREATE OR REPLACE PROCEDURE` body to match, re-run, and record the exact fix in `BUGFIXES.md` (Task 12). Do not skip getting this statement to actually succeed — the write procedure is a hard requirement.

- [ ] **Step 9: Verify against the live workspace**

Run: `databricks api post /api/2.0/sql/statements --profile <profile> --json '{"warehouse_id":"<warehouse-id>","statement":"SHOW FUNCTIONS IN vectorless_agentic_search.news_search"}'`
Expected: 7 function rows.

Run: `databricks api post /api/2.0/sql/statements --profile <profile> --json '{"warehouse_id":"<warehouse-id>","statement":"SHOW PROCEDURES IN vectorless_agentic_search.news_search"}'`
Expected: 1 procedure row (`log_search_event`). **If `SHOW PROCEDURES` is not a valid command on this warehouse**, find the correct introspection command for the workspace's DBSQL version (candidates: `SHOW USER FUNCTIONS`, `DESCRIBE PROCEDURE ...`), confirm the procedure exists, and record which command actually works in `BUGFIXES.md`.

- [ ] **Step 10: Exercise each tool against the sample data seeded in Task 5**

Run each via `databricks api post /api/2.0/sql/statements --profile <profile> --json '{"warehouse_id":"<warehouse-id>","statement":"<stmt>"}'` with:
- `SELECT * FROM vectorless_agentic_search.news_search.search_articles('climate bill', NULL, 5)` — expect the climate-bill sample row ranked first with `relevance_score >= 1`.
- `SELECT * FROM vectorless_agentic_search.news_search.top_categories(5)` — expect category counts summing sensibly across the 30 sample rows.
- `CALL vectorless_agentic_search.news_search.log_search_event('climate bill', 1, 'smoke-test')` then `SELECT * FROM vectorless_agentic_search.news_search.search_events` — expect one row with `query = 'climate bill'`.

Fix any SQL that errors (correlated join edge cases, `LIMIT`-by-parameter restrictions, `QUALIFY` support) directly in `definitions.py`, re-run Step 8, and log the fix in `BUGFIXES.md`.

- [ ] **Step 11: Commit**

```bash
git add src/vectorless_agentic_search/tools scripts/register_search_functions.py jobs/run_register_tools.py tests/tools
git commit -m "feat: add 7 vectorless SQL search tools and the log_search_event write procedure"
```

---

### Task 8: MLflow ChatAgent wrapping the FM API + UC tools

**Files:**
- Create: `src/vectorless_agentic_search/agent/chat_agent.py`
- Test: `tests/agent/test_chat_agent.py`

**Interfaces:**
- Consumes: `ALL_FUNCTION_NAMES()` (Task 7, for tool discovery pattern `{catalog}.{schema}.*`).
- Produces: `class VectorlessSearchAgent(mlflow.pyfunc.ChatAgent)` with `predict(messages, context=None, custom_inputs=None) -> ChatAgentResponse`; `SYSTEM_PROMPT: str`. Consumed by Task 9's `deploy_agent_endpoint.py`.

- [ ] **Step 1: Write the failing test (mocks the OpenAI-compatible client and the UC function client — no live model call, no live tool execution)**

`tests/agent/__init__.py` (empty) and `tests/agent/test_chat_agent.py`:

```python
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from vectorless_agentic_search.agent.chat_agent import VectorlessSearchAgent


def _tool_call_message(name, args, call_id="call-1"):
    tool_call = SimpleNamespace(
        id=call_id,
        function=SimpleNamespace(name=name, arguments=json.dumps(args)),
    )
    return SimpleNamespace(content=None, tool_calls=[tool_call])


def _final_message(text):
    return SimpleNamespace(content=text, tool_calls=None)


def test_predict_executes_one_tool_call_then_answers():
    agent = VectorlessSearchAgent.__new__(VectorlessSearchAgent)
    agent.catalog = "vectorless_agentic_search"
    agent.schema = "news_search"
    agent.fm_model = "databricks-meta-llama-3-3-70b-instruct"
    agent._toolkit = SimpleNamespace(tools=[{"type": "function", "function": {"name": "search_articles"}}])

    agent._uc_client = MagicMock()
    agent._uc_client.execute_function.return_value = SimpleNamespace(
        value="article_id=abc123, headline=Senate Passes Climate Bill", error=None
    )

    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = [
        SimpleNamespace(id="r1", choices=[SimpleNamespace(message=_tool_call_message(
            "search_articles", {"p_query": "climate bill"}
        ))]),
        SimpleNamespace(id="r2", choices=[SimpleNamespace(message=_final_message(
            "The Senate passed a climate bill (abc123)."
        ))]),
    ]
    agent._openai_client = fake_client

    from vectorless_agentic_search.agent.chat_agent import ChatAgentMessage

    response = agent.predict(messages=[ChatAgentMessage(role="user", content="What happened with the climate bill?", id="u1")])

    assert fake_client.chat.completions.create.call_count == 2
    agent._uc_client.execute_function.assert_called_once_with(
        "search_articles", {"p_query": "climate bill"}
    )
    assert "abc123" in response.messages[-1].content
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `pytest tests/agent/test_chat_agent.py -v`
Expected: FAIL — `ModuleNotFoundError`

- [ ] **Step 3: Implement `chat_agent.py`**

```python
"""MLflow ChatAgent that answers questions using only the vectorless UC
search tools plus a Databricks pay-per-token Foundation Model for
reasoning/tool-calling — no embeddings anywhere in this path."""
from __future__ import annotations

import json
from typing import Any, Optional

import mlflow
from mlflow.pyfunc import ChatAgent
from mlflow.types.agent import ChatAgentMessage, ChatAgentResponse, ChatContext

SYSTEM_PROMPT = (
    "You are a news research assistant over the HuffPost-style article "
    "archive. Answer only using the search tools provided — never invent "
    "article content. Always cite article_id and headline for any fact you "
    "state. After you finish answering, call log_search_event once with "
    "the query you used and how many results you found."
)

MAX_TOOL_ROUNDS = 6


class VectorlessSearchAgent(ChatAgent):
    def __init__(self, catalog: str, schema: str, fm_model: str):
        from unitycatalog.ai.core.databricks import DatabricksFunctionClient
        from unitycatalog.ai.openai.toolkit import UCFunctionToolkit

        self.catalog = catalog
        self.schema = schema
        self.fm_model = fm_model
        self._uc_client = DatabricksFunctionClient()
        self._toolkit = UCFunctionToolkit(
            function_names=[f"{catalog}.{schema}.*"], client=self._uc_client
        )
        self._openai_client = None

    def _client(self):
        if self._openai_client is None:
            from databricks.sdk import WorkspaceClient
            from openai import OpenAI

            w = WorkspaceClient()
            self._openai_client = OpenAI(
                base_url=f"{w.config.host}/serving-endpoints",
                api_key=w.config.token,
            )
        return self._openai_client

    def predict(
        self,
        messages: list[ChatAgentMessage],
        context: Optional[ChatContext] = None,
        custom_inputs: Optional[dict[str, Any]] = None,
    ) -> ChatAgentResponse:
        client = self._client()
        tools = self._toolkit.tools
        convo: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
        convo += [{"role": m.role, "content": m.content} for m in messages]
        output_messages: list[ChatAgentMessage] = []

        for _ in range(MAX_TOOL_ROUNDS):
            resp = client.chat.completions.create(
                model=self.fm_model, messages=convo, tools=tools
            )
            choice = resp.choices[0].message

            if not choice.tool_calls:
                output_messages.append(
                    ChatAgentMessage(role="assistant", content=choice.content, id=resp.id)
                )
                return ChatAgentResponse(messages=output_messages)

            convo.append({
                "role": "assistant",
                "content": choice.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in choice.tool_calls
                ],
            })

            for tc in choice.tool_calls:
                args = json.loads(tc.function.arguments or "{}")
                result = self._uc_client.execute_function(tc.function.name, args)
                content = str(result.value) if result.error is None else f"error: {result.error}"
                convo.append({"role": "tool", "tool_call_id": tc.id, "content": content})
                output_messages.append(
                    ChatAgentMessage(role="tool", content=content, id=tc.id)
                )

        output_messages.append(
            ChatAgentMessage(
                role="assistant",
                id="fallback",
                content="I could not complete this search within the tool-call budget.",
            )
        )
        return ChatAgentResponse(messages=output_messages)


mlflow.models.set_model(
    VectorlessSearchAgent(
        catalog="vectorless_agentic_search",
        schema="news_search",
        fm_model="databricks-meta-llama-3-3-70b-instruct",
    )
)
```

- [ ] **Step 4: Run the test, confirm it passes**

Run: `pytest tests/agent/test_chat_agent.py -v`
Expected: `1 passed`

Note: if `ChatAgentMessage`/`ChatAgentResponse` field names or `mlflow.models.set_model` usage don't match the installed `mlflow` version exactly, fix by checking `python -c "import mlflow.types.agent as m; help(m.ChatAgentMessage)"` and adjust — this is expected first-pass friction with a fast-moving SDK; record the correction in `BUGFIXES.md`.

- [ ] **Step 5: Commit**

```bash
git add src/vectorless_agentic_search/agent tests/agent
git commit -m "feat: add MLflow ChatAgent wrapping FM API and UC search tools"
```

---

### Task 9: Register and deploy the agent serving endpoint

**Files:**
- Create: `scripts/deploy_agent_endpoint.py`
- Create: `jobs/run_deploy_agent.py`

**Interfaces:**
- Consumes: `VectorlessSearchAgent` (Task 8, via file path, not import — MLflow logs the module file itself), `ALL_FUNCTION_NAMES()` (Task 7), `load_settings()` (Task 2).
- Produces: `ENDPOINT_NAME = "vectorless_agentic_search_agent"`, `main() -> None` that logs+registers the model to UC and creates/updates the serving endpoint.

This creates a real, scale-to-zero Databricks Model Serving endpoint in the user's Free Edition workspace ($0 while idle, no billing attached to Free Edition). The user has already given explicit go-ahead to deploy directly — proceed through Steps 4–5 without pausing for confirmation.

- [ ] **Step 1: Implement `scripts/deploy_agent_endpoint.py`**

```python
"""Registers the ChatAgent to the UC Model Registry and deploys it as a
scale-to-zero, CPU-only Model Serving endpoint. Idempotent: re-running logs
a new model version and updates the existing endpoint in place rather than
creating a second one."""
from __future__ import annotations

import mlflow
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import EndpointCoreConfigInput, ServedEntityInput
from mlflow.models.resources import DatabricksFunction, DatabricksServingEndpoint

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.tools.tool_registry import ALL_FUNCTION_NAMES

MODEL_NAME_SUFFIX = "search_agent"
ENDPOINT_NAME = "vectorless_agentic_search_agent"
AGENT_SOURCE = "src/vectorless_agentic_search/agent/chat_agent.py"


def log_and_register(settings) -> str:
    mlflow.set_registry_uri("databricks-uc")
    resources = [DatabricksServingEndpoint(endpoint_name=settings.fm_model)]
    resources += [
        DatabricksFunction(function_name=fqn)
        for fqn in ALL_FUNCTION_NAMES(settings.catalog, settings.schema)
    ]

    registered_name = f"{settings.catalog}.{settings.schema}.{MODEL_NAME_SUFFIX}"
    with mlflow.start_run(run_name="vectorless-agentic-search-agent"):
        model_info = mlflow.pyfunc.log_model(
            python_model=AGENT_SOURCE,
            artifact_path="agent",
            resources=resources,
            registered_model_name=registered_name,
        )
    return model_info.registered_model_version


def deploy_endpoint(settings, model_version: str) -> None:
    w = WorkspaceClient()
    full_name = f"{settings.catalog}.{settings.schema}.{MODEL_NAME_SUFFIX}"
    served_entities = [
        ServedEntityInput(
            entity_name=full_name,
            entity_version=model_version,
            workload_size="Small",
            scale_to_zero_enabled=True,
        )
    ]

    existing = [e.name for e in w.serving_endpoints.list()]
    if ENDPOINT_NAME in existing:
        w.serving_endpoints.update_config_and_wait(
            name=ENDPOINT_NAME, served_entities=served_entities
        )
    else:
        w.serving_endpoints.create_and_wait(
            name=ENDPOINT_NAME,
            config=EndpointCoreConfigInput(served_entities=served_entities),
        )


def main() -> None:
    settings = load_settings()
    version = log_and_register(settings)
    print(f"Registered model version {version}")
    deploy_endpoint(settings, version)
    print(f"OK: {ENDPOINT_NAME} is deployed, serving version {version}")


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Implement `jobs/run_deploy_agent.py`**

```python
from scripts.deploy_agent_endpoint import main

if __name__ == "__main__":
    main()
```

- [ ] **Step 3: Run it for real**

Run:
```bash
export DATABRICKS_WAREHOUSE_ID=<warehouse-id>
export DATABRICKS_CONFIG_PROFILE=<profile>
python -m scripts.deploy_agent_endpoint
```
Expected: `Registered model version 1` then `OK: vectorless_agentic_search_agent is deployed, serving version 1`. This step will likely surface real SDK/library friction (exact `unitycatalog-ai` API, MLflow `ChatAgent` logging signature) — fix forward against the actual installed package APIs and record every fix in `BUGFIXES.md` (Task 12).

- [ ] **Step 4: Verify end-to-end**

Run: `databricks serving-endpoints get vectorless_agentic_search_agent --profile <profile>`
Expected: `"state": {"ready": "READY", ...}`.

Run:
```bash
databricks api post /api/2.0/serving-endpoints/vectorless_agentic_search_agent/invocations \
  --profile <profile> \
  --json '{"messages": [{"role": "user", "content": "What happened with the climate bill?"}]}'
```
Expected: a JSON response whose final assistant message text references the sample climate-bill article (headline and/or `article_id`), proving the endpoint answers end-to-end with a citation.

- [ ] **Step 5: Commit**

```bash
git add scripts/deploy_agent_endpoint.py jobs/run_deploy_agent.py
git commit -m "feat: add agent model registration and scale-to-zero endpoint deploy"
```

---

### Task 10: MLflow evaluation and benchmark of the deployed agent

**Files:**
- Create: `scripts/evaluate_agent.py`
- Test: `tests/scripts/test_evaluate_agent.py`

**Interfaces:**
- Consumes: `ENDPOINT_NAME` (Task 9's `scripts/deploy_agent_endpoint.py`), `SAMPLE_ARTICLES` (Task 5's `scripts/bootstrap_sample_data.py`, for grounding-truth headline fragments), `load_settings()` (Task 2).
- Produces: `EVAL_DATASET: list[dict]`, `build_eval_dataset(sample_articles: list[dict]) -> list[dict]`, `query_endpoint(question: str, endpoint_name: str, client=None) -> tuple[str, float]` (returns response text and latency in seconds), `score_response(response_text: str, expected_fragment: str) -> bool`, `main() -> None`.

This task exists because after Task 9 there is a live agent endpoint but no recorded evidence of
how well it actually answers questions or how fast — this task establishes that evidence as a
reproducible MLflow run, so any future change to the prompt, tools, or model can be compared
against a real baseline instead of a vibe check.

- [ ] **Step 1: Write the failing test for the pure logic (dataset construction + scoring — no live call, no MLflow)**

`tests/scripts/test_evaluate_agent.py`:

```python
from scripts.evaluate_agent import build_eval_dataset, score_response


def test_build_eval_dataset_derives_from_sample_articles():
    sample_articles = [
        {"headline": "Senate Passes Sweeping Climate Bill After Marathon Session", "category": "POLITICS"},
        {"headline": "Local Startup Raises $40M To Build Cheaper Solar Panels", "category": "BUSINESS"},
    ]

    dataset = build_eval_dataset(sample_articles)

    assert len(dataset) == 2
    assert all({"question", "expected_fragment"}.issubset(row) for row in dataset)
    assert dataset[0]["expected_fragment"] in sample_articles[0]["headline"]


def test_score_response_is_case_insensitive_containment():
    assert score_response("The Senate passed a Climate Bill this week.", "Climate Bill") is True
    assert score_response("Nothing relevant here.", "Climate Bill") is False
```

- [ ] **Step 2: Run it, confirm it fails**

Run: `pytest tests/scripts/test_evaluate_agent.py -v`
Expected: FAIL — `ModuleNotFoundError: No module named 'scripts.evaluate_agent'`

- [ ] **Step 3: Implement `scripts/evaluate_agent.py`**

```python
"""Runs a small, deterministic grounding + latency benchmark against the
live vectorless_agentic_search_agent endpoint and logs it as an MLflow run.
This run is the baseline: re-run after any change to the prompt, tool set,
or model and compare metrics against this experiment's history."""
from __future__ import annotations

import statistics
import time
from typing import Optional

import mlflow
from databricks.sdk import WorkspaceClient

from scripts.bootstrap_sample_data import SAMPLE_ARTICLES
from vectorless_agentic_search.agent.chat_agent import ENDPOINT_NAME
from vectorless_agentic_search.common.config import load_settings

EXPERIMENT_PATH_SUFFIX = "vectorless_agentic_search_eval"

# One representative headline fragment per question, drawn straight from
# SAMPLE_ARTICLES so this stays in sync with whatever bootstrap seeds.
QUESTION_TEMPLATES = [
    ("What happened with the climate bill?", "Climate Bill"),
    ("What's new with solar panel manufacturing?", "Solar Panels"),
    ("What did the Senate do about rural broadband?", "Rural Broadband"),
    ("Tell me about the new AI regulation.", "AI Regulation"),
    ("What's the latest exoplanet discovery?", "Exoplanet"),
]


def build_eval_dataset(sample_articles: list[dict]) -> list[dict]:
    headlines = {a["headline"] for a in sample_articles}
    dataset = []
    for question, fragment in QUESTION_TEMPLATES:
        if any(fragment in h for h in headlines):
            dataset.append({"question": question, "expected_fragment": fragment})
    return dataset


def score_response(response_text: str, expected_fragment: str) -> bool:
    return expected_fragment.lower() in response_text.lower()


def query_endpoint(question: str, endpoint_name: str, client: Optional[WorkspaceClient] = None) -> tuple[str, float]:
    w = client or WorkspaceClient()
    start = time.perf_counter()
    response = w.serving_endpoints.query(
        name=endpoint_name, messages=[{"role": "user", "content": question}]
    )
    elapsed = time.perf_counter() - start
    text = response.choices[0].message.content if response.choices else ""
    return text, elapsed


def main() -> None:
    settings = load_settings()
    w = WorkspaceClient()
    user_email = w.current_user.me().user_name
    mlflow.set_experiment(f"/Users/{user_email}/{EXPERIMENT_PATH_SUFFIX}")

    dataset = build_eval_dataset(SAMPLE_ARTICLES)
    if not dataset:
        raise RuntimeError("eval dataset is empty — SAMPLE_ARTICLES no longer matches QUESTION_TEMPLATES")

    rows = []
    with mlflow.start_run(run_name="vectorless-agentic-search-baseline"):
        for case in dataset:
            text, latency = query_endpoint(case["question"], ENDPOINT_NAME, client=w)
            passed = score_response(text, case["expected_fragment"])
            rows.append({
                "question": case["question"],
                "expected_fragment": case["expected_fragment"],
                "passed": passed,
                "latency_seconds": round(latency, 3),
                "response_excerpt": text[:200],
            })

        pass_rate = sum(r["passed"] for r in rows) / len(rows)
        latencies = [r["latency_seconds"] for r in rows]
        mlflow.log_metric("pass_rate", pass_rate)
        mlflow.log_metric("avg_latency_seconds", statistics.mean(latencies))
        mlflow.log_metric("max_latency_seconds", max(latencies))
        mlflow.log_table(data=rows, artifact_file="eval_results.json")

    print(f"OK: pass_rate={pass_rate:.0%}, avg_latency={statistics.mean(latencies):.2f}s over {len(rows)} questions")
    for r in rows:
        status = "PASS" if r["passed"] else "FAIL"
        print(f"  [{status}] {r['question']} ({r['latency_seconds']}s)")


if __name__ == "__main__":
    main()
```

Note: `ENDPOINT_NAME` is imported from `chat_agent.py` in the plan text above for convenience, but Task 9 actually
defines `ENDPOINT_NAME` in `scripts/deploy_agent_endpoint.py`, not `chat_agent.py`. Import it from
`scripts.deploy_agent_endpoint` instead: `from scripts.deploy_agent_endpoint import ENDPOINT_NAME`. Use the real
definition site, not this note's first draft.

- [ ] **Step 4: Run the test, confirm it passes**

Run: `pytest tests/scripts/test_evaluate_agent.py -v`
Expected: `2 passed`

- [ ] **Step 5: Run it for real against the live endpoint deployed in Task 9**

Run:
```bash
export DATABRICKS_WAREHOUSE_ID=<warehouse-id>
export DATABRICKS_CONFIG_PROFILE=<profile>
python -m scripts.evaluate_agent
```
Expected: an `OK: pass_rate=...` summary line followed by one `[PASS]`/`[FAIL]` line per question. A `[FAIL]` here is
real signal, not a bug in the eval script — if it happens, inspect the actual response text in the printed excerpt;
if the agent is answering reasonably but the fragment match is too strict (e.g. it paraphrased the headline), loosen
`score_response` or the fragment, and say so in `BUGFIXES.md`. Do not force a pass by trimming the question set.

- [ ] **Step 6: Verify the run landed in MLflow**

Run: `databricks experiments list --profile <profile> 2>&1 | grep vectorless_agentic_search_eval`
Expected: the experiment path is listed, confirming the baseline run was recorded and is available for future
comparison.

- [ ] **Step 7: Commit**

```bash
git add scripts/evaluate_agent.py tests/scripts/test_evaluate_agent.py
git commit -m "feat: add MLflow-logged grounding and latency baseline for the deployed agent"
```

---

### Task 11: Databricks Asset Bundle

**Files:**
- Create: `databricks.yml`
- Create: `resources/jobs.yml`

**Interfaces:**
- Consumes: `jobs/run_setup.py`, `jobs/run_ingestion.py`, `jobs/run_register_tools.py`, `jobs/run_deploy_agent.py` (Tasks 4, 6, 7, 9) as `python_file` task targets.
- Produces: a bundle deployable with `databricks bundle deploy -t dev` and runnable with `databricks bundle run vectorless_agentic_search_pipeline -t dev`.

- [ ] **Step 1: Write `databricks.yml`**

```yaml
bundle:
  name: vectorless_agentic_search

variables:
  warehouse_id:
    description: SQL warehouse used for all UC operations (Free Edition Serverless Starter Warehouse)
    default: "<warehouse-id>"
  catalog:
    description: Unity Catalog catalog for this project
    default: "vectorless_agentic_search"
  schema:
    description: Unity Catalog schema for this project
    default: "news_search"
  fm_model:
    description: Foundation Model API endpoint used by the agent
    default: "databricks-meta-llama-3-3-70b-instruct"

include:
  - resources/*.yml

targets:
  dev:
    mode: development
    default: true
    workspace:
      host: https://<your-workspace>.cloud.databricks.com
```

- [ ] **Step 2: Write `resources/jobs.yml`**

```yaml
resources:
  jobs:
    vectorless_agentic_search_pipeline:
      name: vectorless_agentic_search_pipeline
      max_concurrent_runs: 1
      environments:
        - environment_key: default
          spec:
            client: "1"
            dependencies:
              - databricks-sdk>=0.40.0
              - mlflow>=2.18.0
              - "unitycatalog-ai[databricks]>=0.1.0"
              - openai>=1.50.0
              - kaggle>=1.6.17
      tasks:
        - task_key: setup_uc_resources
          environment_key: default
          spark_python_task:
            python_file: ../jobs/run_setup.py
          libraries: []
        - task_key: run_ingestion
          depends_on:
            - task_key: setup_uc_resources
          environment_key: default
          spark_python_task:
            python_file: ../jobs/run_ingestion.py
        - task_key: register_search_functions
          depends_on:
            - task_key: run_ingestion
          environment_key: default
          spark_python_task:
            python_file: ../jobs/run_register_tools.py
        - task_key: deploy_agent_endpoint
          depends_on:
            - task_key: register_search_functions
          environment_key: default
          spark_python_task:
            python_file: ../jobs/run_deploy_agent.py
```

Note: this job's `run_ingestion` task requires `KAGGLE_USERNAME`/`KAGGLE_KEY` to be available to the job (a Databricks secret scope referenced from the task, documented in `docs/SETUP.md`, Task 12) — it is not runnable end-to-end via `bundle run` without that one-time secret setup, consistent with "Kaggle credentials never hardcoded." Running `python -m scripts.bootstrap_sample_data` locally remains the credential-free path to a working demo.

- [ ] **Step 3: Validate against the live workspace**

Run: `databricks bundle validate -t dev --profile <profile>`
Expected: `Validation OK!`. If it errors on `environments`/`spark_python_task` schema keys, adjust to whatever this CLI version's schema actually accepts (check `databricks bundle schema` output) and record the correction in `BUGFIXES.md`.

- [ ] **Step 4: Deploy the bundle**

Run: `databricks bundle deploy -t dev --profile <profile>`
Expected: deploy succeeds, prints the workspace path the bundle was uploaded to.

- [ ] **Step 5: Commit**

```bash
git add databricks.yml resources/jobs.yml
git commit -m "feat: add Databricks Asset Bundle wiring setup/ingest/register/deploy job chain"
```

---

### Task 12: Docs, CLAUDE.md, BUGFIXES.md, README

**Files:**
- Create: `docs/ARCHITECTURE.md`
- Create: `docs/SETUP.md`
- Create: `docs/COST_ANALYSIS.md`
- Create: `README.md`
- Create: `CLAUDE.md`
- Create: `BUGFIXES.md`

**Interfaces:**
- Consumes: every prior task's real, verified behavior (including any corrections logged along the way) — this task is where those corrections get written up, not invented fresh.

- [ ] **Step 1: Write `docs/ARCHITECTURE.md`**

Cover: the vectorless design decision and why (SQL keyword/relevance search via ILIKE + window functions is enough for a well-scoped news corpus and avoids the Vector Search/embedding infra entirely); the UC layout diagram from the design spec; how each Free Edition constraint (serverless-only, one 2X-Small warehouse, ≤5 concurrent tasks, CPU-only pay-per-token serving, one standing endpoint) maps to a concrete design choice made in Tasks 1–10; the tool-calling loop in `chat_agent.py`.

- [ ] **Step 2: Write `docs/SETUP.md`**

Click-by-click: `databricks auth login` (profile setup), Kaggle credential setup (`~/.kaggle/kaggle.json` permissions `600`, or `KAGGLE_USERNAME`/`KAGGLE_KEY`), creating the job's Kaggle secret scope for the bundle path (`databricks secrets create-scope vectorless_agentic_search` + `databricks secrets put-secret ...`), `pip install -e ".[dev]"`, `databricks bundle validate/deploy/run -t dev`, running `python -m scripts.bootstrap_sample_data` for the credential-free demo path, opening Databricks Playground and selecting the Managed MCP source for `vectorless_agentic_search.news_search`, calling the deployed endpoint directly with `curl`/`databricks api post`.

- [ ] **Step 3: Write `docs/COST_ANALYSIS.md`**

Explain: exactly one standing resource (the serving endpoint), scale-to-zero, $0 while idle; the SQL warehouse is also serverless/auto-suspends and is shared with nothing else costed; FM API calls are pay-per-token only when the endpoint is actually invoked; job runs are on-demand serverless compute, not always-on. Contrast with what a Vector Search index would have cost (a second always-on-ish service) to make the "why vectorless" cost argument concrete.

- [ ] **Step 4: Write `README.md`**

What this is (one paragraph), quickstart (`pip install -e ".[dev]"`, `databricks bundle deploy -t dev`), the 8-tool table (name, one-line purpose, read/write), how to test in Playground via Managed MCP, how to call the deployed endpoint directly (the same `curl`/`databricks api post` example from `SETUP.md`), a link to `docs/ARCHITECTURE.md` and `docs/COST_ANALYSIS.md`.

- [ ] **Step 5: Write `CLAUDE.md`**

Working notes for future Claude Code sessions: the UC catalog/schema names, the warehouse id, the FM model name, where each of the 8 tools is defined (`src/vectorless_agentic_search/tools/definitions.py`), the idempotency contract (`article_id = sha2(link, 256)`, `CREATE OR REPLACE` everywhere), how to re-run verification (`.claude/skills/verify-deployment.md`), and a pointer to `BUGFIXES.md` for known SDK-version gotchas hit during the build.

- [ ] **Step 6: Write `BUGFIXES.md`**

Populate with every real fix made during Tasks 6–10's live-execution steps (the `log_search_event` procedure syntax, `SHOW PROCEDURES` command name, `unitycatalog-ai`/`mlflow.types.agent` exact API, `databricks bundle` schema key names) — one entry each: what broke, the exact error, the fix, why. If a step never hit friction, write "no deviation from the plan" for that area rather than inventing a fake bug.

- [ ] **Step 7: Cross-check referenced paths**

Run: `grep -oE '\`[a-zA-Z0-9_./]+\.(py|yml|md|toml)\`' README.md docs/*.md CLAUDE.md | sed "s/.*\`\(.*\)\`/\1/" | sort -u | while read f; do [ -f "$f" ] || echo "MISSING: $f"; done`
Expected: no output (every referenced file path actually exists).

- [ ] **Step 8: Commit**

```bash
git add docs/ARCHITECTURE.md docs/SETUP.md docs/COST_ANALYSIS.md README.md CLAUDE.md BUGFIXES.md
git commit -m "docs: add architecture, setup, cost-analysis, README, CLAUDE.md, and bugfix log"
```

---

### Task 13: Claude Code skills and agents for this repo

**Files:**
- Create: `.claude/skills/add-search-tool.md`
- Create: `.claude/skills/deploy-bundle.md`
- Create: `.claude/skills/verify-deployment.md`
- Create: `.claude/agents/databricks-sql-tool-author.md`
- Create: `.claude/agents/bundle-deploy-verifier.md`

**Interfaces:**
- Consumes: real facts from Tasks 4–10 (exact catalog/schema, warehouse id, verification commands, the corrected `SHOW PROCEDURES`-equivalent command from `BUGFIXES.md`) — these files must reference what actually works, not the plan's first guess.

- [ ] **Step 1: Write `.claude/skills/add-search-tool.md`**

```markdown
---
name: add-search-tool
description: Scaffold a new Unity Catalog SQL search tool for this project, following the vectorless pattern (keyword/ILIKE + window-function relevance, no embeddings).
---

# Add a search tool

1. Add a new entry to `FUNCTION_DEFINITIONS` (or `PROCEDURE_DEFINITIONS` if it writes) in
   `src/vectorless_agentic_search/tools/definitions.py`. Follow the existing style: `p_`-prefixed
   parameters (avoids column-name collisions), a `RETURNS TABLE(...)` shape, a `COMMENT`, and a
   `RETURN` body using only ILIKE / regexp_like / window functions — never an embedding call.
2. Add the new name to the relevant `EXPECTED_FUNCTIONS`/`EXPECTED_PROCEDURES` set in
   `tests/tools/test_definitions.py` and run `pytest tests/tools/ -v`.
3. Run `python -m scripts.register_search_functions` to (re)register everything, including the
   new tool, against the live warehouse.
4. Verify with `SHOW FUNCTIONS IN vectorless_agentic_search.news_search` and a manual `SELECT * FROM
   vectorless_agentic_search.news_search.<new_tool>(...)` against real data.
5. Add a row to the tool table in `README.md`.
6. Commit: `git commit -m "feat: add <tool_name> search tool"`.
```

- [ ] **Step 2: Write `.claude/skills/deploy-bundle.md`**

```markdown
---
name: deploy-bundle
description: Validate, deploy, and run this project's Databricks Asset Bundle against the dev target on Free Edition.
---

# Deploy the bundle

1. Confirm the warehouse is reachable: `databricks warehouses list --profile <profile>` — Free
   Edition has exactly one (`Serverless Starter Warehouse`, 2X-Small). Start it if `STOPPED`:
   `databricks warehouses start <warehouse_id> --profile <profile>`.
2. `databricks bundle validate -t dev --profile <profile>`
3. `databricks bundle deploy -t dev --profile <profile>`
4. `databricks bundle run vectorless_agentic_search_pipeline -t dev --profile <profile>`
5. Free Edition allows at most 5 concurrent job tasks and one active pipeline per pipeline type —
   this bundle defines exactly one job with 4 sequential (not parallel) tasks, so it always fits.
6. If `run_ingestion` fails for missing Kaggle credentials, that's expected until the one-time
   secret-scope setup in `docs/SETUP.md` is done; `python -m scripts.bootstrap_sample_data` is the
   credential-free fallback for a working demo.
```

- [ ] **Step 3: Write `.claude/skills/verify-deployment.md`**

```markdown
---
name: verify-deployment
description: Run this project's Step 7 verification checklist end-to-end and report pass/fail per item.
---

# Verify deployment

Run each and report pass/fail:

1. `databricks bundle validate -t dev --profile <profile>` — must print `Validation OK!`.
2. `databricks api post /api/2.0/sql/statements --profile <profile> --json '{"warehouse_id":"<id>","statement":"SELECT COUNT(*) FROM vectorless_agentic_search.news_search.articles"}'` — row count must be > 0.
3. `SHOW FUNCTIONS IN vectorless_agentic_search.news_search` — must list all 7 search functions.
4. The BUGFIXES.md-recorded procedure-introspection command — must list `log_search_event`.
5. `databricks serving-endpoints get vectorless_agentic_search_agent --profile <profile>` — `state.ready` must be `READY`.
6. `databricks api post /api/2.0/serving-endpoints/vectorless_agentic_search_agent/invocations --profile <profile> --json '{"messages":[{"role":"user","content":"What happened with the climate bill?"}]}'` — response must cite an article_id/headline.
7. Confirm no code path calls an embedding model or Vector Search API: `grep -ril "vector_search\|embedding" src/ | grep -v test` should be empty.
```

- [ ] **Step 4: Write `.claude/agents/databricks-sql-tool-author.md`**

```markdown
---
name: databricks-sql-tool-author
description: Authors and reviews Unity Catalog SQL functions/procedures for this project's vectorless search tool set. Use when adding or modifying a search tool.
tools: Read, Edit, Bash
---

You author and review Unity Catalog SQL functions and procedures for a vectorless (no
embeddings, no vector index) search tool set over `vectorless_agentic_search.news_search.articles`.

Rules you enforce:
- Every function is idempotent (`CREATE OR REPLACE FUNCTION`/`PROCEDURE`).
- Relevance scoring uses only ILIKE / regexp_like / token-overlap counted via window functions —
  never an embedding, vector index, or AI/Vector Search call. Reject any tool that introduces one.
- Function parameters are `p_`-prefixed to avoid colliding with column names of the same name.
- Reads are `RETURNS TABLE` functions; the one write path is a `PROCEDURE` (`log_search_event`),
  because UC SQL functions cannot perform writes.
- After writing a tool, register it (`python -m scripts.register_search_functions`) and prove it
  works with a real `SELECT`/`CALL` against the live warehouse — don't declare it done from static
  review alone.
```

- [ ] **Step 5: Write `.claude/agents/bundle-deploy-verifier.md`**

```markdown
---
name: bundle-deploy-verifier
description: Runs the Databricks Asset Bundle deploy + full verification checklist for this project and reports back tersely. Use before declaring the project's deployment "done."
tools: Bash, Read
---

You deploy and verify this project's Databricks Asset Bundle end-to-end, then report back in
under 200 words: what passed, what failed, and the exact command output for any failure.

Steps: follow `.claude/skills/deploy-bundle.md` then `.claude/skills/verify-deployment.md` in
full. Do not report success on any checklist item without having actually run its command and
read its output this session.
```

- [ ] **Step 6: Commit**

```bash
git add .claude/skills .claude/agents
git commit -m "chore: add Claude Code skills and agents for tool authoring, deploy, and verification"
```

---

## Self-Review Notes

- **Spec coverage:** Step 1 (dataset) → Task 6; Step 2 (idempotent MERGE table) → Tasks 3–6; Step 3 (6–8 UC functions incl. one write) → Task 7 (7 functions + 1 procedure = 8 tools); Step 4 (Managed MCP + Model Serving agent) → Task 7 (MCP is auto-exposure of Task 7's functions, no extra code) + Tasks 8–9; Step 5 (bundle) → Task 11; Step 6 (repo structure/docs) → Tasks 1, 12, 13; Step 7 (verification) → Task 4 Step 4-5, Task 5 Step 6, Task 7 Steps 9-10, Task 9 Step 5, Task 10 (MLflow baseline), and consolidated in `.claude/skills/verify-deployment.md`.
- **Task 10 (MLflow evaluation/benchmark) added mid-build** at the user's explicit request ("test the agents and do mlflow validation to baseline and benchmark"), inserted after Task 9 because it needs the live endpoint. It intentionally uses only the stable `mlflow.start_run`/`log_metric`/`log_table` API rather than the newer, faster-moving GenAI-evaluate surface, to keep the same "fix-forward against the real installed API" risk contained to one well-understood corner rather than two.
- **Kaggle-credential gap is explicit, not hidden:** Task 6 states plainly that live Kaggle execution isn't possible from this dev environment and routes verification through Task 5's sample-data bootstrap instead, with the real pipeline queued as a documented manual step.
- **Known SDK-signature risk is called out, not glossed over:** Tasks 8, 9, and 11 each include an explicit "fix forward against the real installed API, log it in BUGFIXES.md" step rather than asserting the first-draft code is certainly correct — this is the honest-build spirit the user asked for in `BUGFIXES.md`.
- **No live-deploy confirmation gate:** Task 9's original draft included a stop-and-confirm checkpoint before creating the serving endpoint; the user clarified Free Edition carries no billing, so that checkpoint is dropped — proceed straight through Task 9's live steps.
