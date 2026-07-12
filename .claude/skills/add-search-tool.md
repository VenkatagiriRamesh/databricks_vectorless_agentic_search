---
name: add-search-tool
description: Scaffold a new Unity Catalog SQL search tool for this project, following the vectorless pattern (keyword/ILIKE + window-function relevance, no embeddings).
---

# Add a search tool

1. Add a new entry to `FUNCTION_DEFINITIONS` (or `PROCEDURE_DEFINITIONS` if it writes) in
   `src/vectorless_agentic_search/tools/definitions.py`. Follow the existing style: `p_`-prefixed
   parameters (avoids column-name collisions), a `RETURNS TABLE(...)` shape, a `COMMENT`, and a
   `RETURN` body using only `ILIKE`/`regexp_like`/window functions — never an embedding call.
   Before relying on `QUALIFY ... <= p_limit_n` or a correlated aggregate `CASE`, read
   `BUGFIXES.md` — both patterns fail live on this warehouse; use the documented subquery/CTE
   workarounds instead.
2. Add the new name to `ALL_FUNCTION_NAMES`/`ALL_PROCEDURE_NAMES`'s implicit source
   (`FUNCTION_DEFINITIONS`/`PROCEDURE_DEFINITIONS` dict keys in `tools/definitions.py` — the
   registry functions in `tools/tool_registry.py` derive from these automatically) and to the
   `EXPECTED_FUNCTIONS`/`EXPECTED_PROCEDURES` set in `tests/tools/test_definitions.py`, then run
   `pytest tests/tools/ -v`.
3. Run `python -m scripts.register_search_functions` to (re)register everything, including the
   new tool, against the live warehouse.
4. Verify with `SHOW FUNCTIONS IN news_search` (set `catalog`/`schema` via the Statement Execution
   API's context params, not a two-part name — see `BUGFIXES.md`) and a manual
   `SELECT * FROM vectorless_agentic_search.news_search.<new_tool>(...)` against real data — a
   passing static review is not enough, prove it against the live warehouse.
5. **If an agent endpoint is already deployed:** re-registering functions can invalidate its
   auto-provisioned UC execute access (see `BUGFIXES.md`). Redeploy afterward:
   `python -m scripts.deploy_agent_endpoint`.
6. Add a row to the tool table in `README.md`.
7. Commit: `git commit -m "feat: add <tool_name> search tool"`.
