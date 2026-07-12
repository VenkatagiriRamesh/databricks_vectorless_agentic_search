---
name: verify-deployment
description: Run this project's Step 7 verification checklist end-to-end and report pass/fail per item.
---

# Verify deployment

Run each and report pass/fail. Use `<profile>`/`<warehouse_id>` = your
`DATABRICKS_CONFIG_PROFILE`/`DATABRICKS_WAREHOUSE_ID` (this repo's own dev values:
`<profile>` / `<warehouse-id>`).

1. **Bundle validates:**
   `databricks bundle validate -t dev --profile <profile>` — must print `Validation OK!`.

2. **Articles table is populated:**
   ```bash
   databricks api post /api/2.0/sql/statements --profile <profile> \
     --json '{"warehouse_id":"<warehouse_id>","statement":"SELECT COUNT(*) FROM vectorless_agentic_search.news_search.articles"}'
   ```
   Row count must be > 0.

3. **Search functions are registered:**
   ```bash
   databricks api post /api/2.0/sql/statements --profile <profile> \
     --json '{"warehouse_id":"<warehouse_id>","statement":"SHOW FUNCTIONS IN news_search","catalog":"vectorless_agentic_search","schema":"news_search"}'
   ```
   Must list all 7 search functions. (Two-part `catalog.schema` names in the statement itself are
   rejected — set `catalog`/`schema` as top-level request fields instead, per `BUGFIXES.md`.)

4. **Write procedure is registered:**
   `SHOW PROCEDURES` errors on this warehouse version (`[UNSUPPORTED_DATATYPE]` — see
   `BUGFIXES.md`). Use instead:
   ```bash
   databricks api post /api/2.0/sql/statements --profile <profile> \
     --json '{"warehouse_id":"<warehouse_id>","statement":"DESCRIBE PROCEDURE vectorless_agentic_search.news_search.log_search_event"}'
   ```
   Must succeed and describe `log_search_event`'s parameters.

5. **Endpoint is ready:**
   `databricks serving-endpoints get vectorless_agentic_search_agent --profile <profile>` —
   `state.ready` (or the served entity's `state.deployment`) must show ready/`DEPLOYMENT_READY`.

6. **Endpoint answers, grounded:**
   ```bash
   databricks api post /serving-endpoints/vectorless_agentic_search_agent/invocations \
     --profile <profile> \
     --json '{"messages":[{"role":"user","content":"What happened with the climate bill?"}]}'
   ```
   Note: no `/api/2.0` prefix — invocations use a different route than other CLI `api` calls. The
   final assistant message must cite a real `article_id`/headline. First call after idle time can
   take 1-3 minutes to cold-start (scale-to-zero) and may exceed the CLI's own inactivity timeout —
   a `request timed out` on the very first attempt usually just means it's still waking up; retry
   once before treating it as a real failure.

7. **No embeddings anywhere in the code path:**
   `pytest tests/tools/test_definitions.py::test_no_embeddings_anywhere -v` — must pass. (A raw
   `grep -ril "vector_search\|embedding" src/` is **not** a reliable substitute: it also matches
   this project's own doc comments stating that it avoids embeddings, e.g. in `chat_agent.py`'s and
   `definitions.py`'s module docstrings — false positives, not real usage. The pytest check greps
   only the actual `FUNCTION_DEFINITIONS` SQL text.)

8. **Evaluation baseline exists (optional but recommended):**
   `databricks experiments get-by-name "/Users/<your-email>/vectorless_agentic_search_eval"
   --profile <profile>` — must return the experiment. (`databricks experiments list` doesn't exist
   on the installed CLI; the subcommand is `list-experiments`, and even that doesn't reliably
   surface every experiment in its default listing — `get-by-name` is the reliable check.)
