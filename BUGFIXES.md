# Bugfixes

An honest, running log of real issues hit while building this project against a live Databricks
Free Edition workspace, and how they were actually fixed. Entries are in the order they were hit,
not by severity. If a step never hit friction, it isn't listed here — this file only records real
deviations from the plan.

## Databricks SQL treats `''` as adjacent string-literal concatenation, not ANSI escaped-quote

**Where:** `scripts/bootstrap_sample_data.py`, `_escape()`

**What broke:** The original plan called for standard ANSI SQL doubled-single-quote escaping
(`value.replace("'", "''")`) when building `VALUES (...)` literals for the sample-data MERGE. Two
sample headlines containing an apostrophe (`Local Startup Raises...`, `Underdog Startup's App
Hits...`) landed corrupted in the live table — the apostrophe was silently dropped.

**Root cause:** This Databricks SQL warehouse (DBSQL 2026.15) parses `'a''b'` as *implicit adjacent
string-literal concatenation* — `'a''b'` tokenizes as `'a'` immediately followed by `'b'`, which
Databricks' documented literal-chaining feature concatenates to `"ab"` — not as an ANSI escaped
quote. Verified cleanly via `run_sql("SELECT 'a''b' AS result", ...)` (a real Python call, no shell
JSON quoting involved) after an earlier attempt using a hand-typed `databricks api post --json`
shell command produced an unreliable read on this — nesting quotes inside a bash single-quoted JSON
argument is its own source of corruption, so the first "verification" wasn't trustworthy.

**Fix:** Escape with backslash instead (`value.replace("\\", "\\\\").replace("'", "\\'")`),
critically escaping literal backslashes *first* — reversing the order would double the backslash
that quote-escaping just inserted, corrupting `\'` into `\\'` (a literal backslash plus an
unescaped quote that terminates the string early). Verified live: unhardened backslash-only
escaping was actually corrupting values containing literal backslash characters
(`\b`→backspace, `\s`→consumed) before the fix.

**Applies to:** any future code building SQL string literals by hand against this warehouse
(`scripts/bootstrap_sample_data.py::_escape`).

## UC SQL functions: parameterized `LIMIT`/`QUALIFY ... <= p_limit_n` don't resolve

**Where:** `src/vectorless_agentic_search/tools/definitions.py` — `search_articles`,
`browse_by_category`, `browse_by_date_range`, `top_categories`

**What broke:** The plan's original SQL used `QUALIFY ROW_NUMBER() OVER (...) <= p_limit_n` (and
plain `LIMIT p_limit_n` for the simpler browse functions) to cap result counts using the function's
own integer parameter. Both failed live with an unresolved/unfoldable parameter error when the
function was registered and called.

**Fix:** Replaced with an inner `SELECT ... , ROW_NUMBER() OVER (...) AS rn FROM (...)` subquery,
then an outer `WHERE rn <= p_limit_n`. Logically identical to the original `QUALIFY` intent, just
expressed as a subquery instead of a `QUALIFY` clause, which does resolve.

## UC SQL functions: correlated aggregate `CASE` mixing outer/local references

**Where:** `compare_articles`

**What broke:** The original design used a single aggregate CTE with
`max(CASE WHEN article_id = p_article_id_a THEN category END)`-style expressions to build a
one-row-per-comparison result. This failed live.

**Fix:** Rewrote as two single-row CTEs (one per input article id) cross-joined together, instead
of an aggregate. Produces one row per input article (2 rows total), each carrying the same
`same_category`/`days_apart` fields — same output shape as originally intended.

**Known, accepted edge cases (not fixed, low-value for this dataset):** if
`p_article_id_a == p_article_id_b`, this emits 2 identical rows instead of 1 (`UNION ALL` doesn't
dedupe); if one id doesn't exist, the cross join yields 0 rows instead of a partial result. Neither
matters for the tool's realistic usage (comparing two distinct, real articles).

## `CREATE PROCEDURE` requires an explicit `SQL SECURITY` clause

**Where:** `log_search_event`

**What broke:** `CREATE OR REPLACE PROCEDURE ... LANGUAGE SQL BEGIN ... END` without a `SQL
SECURITY` clause failed to register.

**Fix:** Added `SQL SECURITY DEFINER`. Low-risk here — the procedure only performs one fixed-shape
`INSERT` into `search_events`, so `DEFINER` just grants callers the ability to log an event without
needing direct `INSERT` privilege on the table, not any broader access.

## `uuid()` is unevaluable inside `INSERT ... VALUES`

**Where:** `log_search_event`

**What broke:** `INSERT INTO search_events (...) VALUES (uuid(), p_query, ...)` failed — `uuid()`
isn't evaluable as a literal inside an inline `VALUES` row in this context.

**Fix:** Switched to `INSERT INTO search_events (...) SELECT uuid(), p_query, ...` — the same
expression is fine inside a `SELECT` list.

## Two-part `SHOW FUNCTIONS`/`SHOW PROCEDURES IN catalog.schema` is unsupported

**Where:** verification step for Task 7 (tool registration)

**What broke:** `SHOW FUNCTIONS IN vectorless_agentic_search.news_search` (and the equivalent for
procedures) rejected the two-part catalog.schema form.

**Fix:** Set catalog/schema via the Statement Execution API's own `catalog`/`schema` context
parameters on `execute_statement(...)`, then use the single-part form: `SHOW FUNCTIONS IN
news_search` works. `SHOW PROCEDURES IN news_search` does not — confirmed later (while writing
Task 12/13 docs) that it fails outright on this warehouse version with `[UNSUPPORTED_DATATYPE]
Unsupported data type "UNKNOWN_COLUMN_TYPE_NAME"`, not just the two-part-name issue. The command
that actually works for confirming a procedure exists is `DESCRIBE PROCEDURE
vectorless_agentic_search.news_search.log_search_event` (or, to list every routine including
procedures at once, `SELECT routine_name, routine_type FROM
vectorless_agentic_search.information_schema.routines WHERE routine_schema = 'news_search'`).

## `unitycatalog-ai[databricks]` doesn't include `UCFunctionToolkit`

**Where:** `src/vectorless_agentic_search/agent/chat_agent.py`

**What broke:** `from unitycatalog.ai.openai.toolkit import UCFunctionToolkit` — `ImportError`. The
plan assumed this class shipped inside the `unitycatalog-ai[databricks]` extra.

**Fix:** `UCFunctionToolkit` lives in a separate PyPI package, `unitycatalog-openai`. Added it to
`pyproject.toml` alongside `unitycatalog-ai[databricks]`.

## `ChatAgentMessage(role="tool", ...)` requires `name` and `tool_call_id`

**Where:** `chat_agent.py::predict`, installed `mlflow==3.14.0`

**What broke:** Constructing a tool-role `ChatAgentMessage` with only `content`/`id` (as the plan's
draft code did) raised a validation error at runtime.

**Fix:** Also pass `name=tc.function.name` and `tool_call_id=tc.id` on every tool-role message.

## Eager UC/toolkit construction crashes at import time (no credentials guaranteed then)

**Where:** `chat_agent.py::VectorlessSearchAgent.__init__`

**What broke:** The module ends with `mlflow.models.set_model(VectorlessSearchAgent(...))`, which
runs at *import* time — including when MLflow's models-from-code mechanism reloads the file inside
the served model's own runtime, before any request has arrived and before live Databricks
credentials are necessarily available. Eagerly constructing `DatabricksFunctionClient()` /
`UCFunctionToolkit(...)` in `__init__` (as the first draft did) crashed on plain import without
credentials.

**Fix:** Deferred `DatabricksFunctionClient`/`UCFunctionToolkit` construction to a lazy
`_ensure_tools()` helper, called on the first real `predict()` — mirroring the pattern already used
for the OpenAI client (`_client()`). `set_model()` only needs a valid instance reference at import
time, not fully-initialized live clients, so this doesn't interfere with MLflow logging or serving.

## `w.config.token` is `None` under OAuth CLI auth — use `w.config.authenticate()`

**Where:** `chat_agent.py::_client`

**What broke:** `OpenAI(api_key=w.config.token, ...)` — `w.config.token` is only populated for
static PAT auth. This workspace's profile uses OAuth (`auth_type: databricks-cli`), so `token` is
`None` and the OpenAI client rejected the (missing) API key.

**Fix:** Call `w.config.authenticate()`, which runs the SDK's actual default credential strategy
(PAT, OAuth, or the token Model Serving injects automatically at request time) and returns an
`Authorization: Bearer <token>` header — extract the token from that instead. Works both locally
(OAuth) and once deployed (serving-injected token).

## FM API echoes the *sanitized* UC function name back in `tool_calls`, but `execute_function` needs the dotted form

**Where:** `chat_agent.py::predict`

**What broke:** `UCFunctionToolkit` sanitizes `catalog.schema.function` into
`catalog__schema__function` for the OpenAI tool-name charset (dots aren't allowed in OpenAI
function names). The Foundation Model API echoes that sanitized name back in `tool_calls`, but
`DatabricksFunctionClient.execute_function` requires the original dotted form — calling it with the
sanitized name failed with `Invalid function name: ..., expecting format
<catalog>.<schema>.<function>`.

**Fix:** Convert the sanitized name back before executing:
`unitycatalog.ai.core.utils.function_processing_utils.construct_original_function_name(name)`.

## `UCFunctionToolkit`-generated tool schemas mark defaulted SQL parameters as JSON-schema "required" — and non-nullable

**Where:** `chat_agent.py` — `_fix_optional_params`

**What broke:** This is the most consequential bug found. UC SQL functions declare optional
parameters with a real SQL `DEFAULT` (e.g. `p_category STRING DEFAULT NULL`), and
`UCFunctionToolkit` correctly documents the default as text in the JSON-schema `description`
(`"... (Default: NULL)"`) — but still lists the parameter in the schema's `"required"` array, and
types a NULL-defaulted string parameter as a plain, non-nullable `"string"` (no `anyOf` null
option). A tool-calling model faced with a *required* parameter it has no real value for does not
omit it (it isn't allowed to) — it guesses one. Observed live: asked "What happened with the
climate bill?", the model called `search_articles` with `p_category="climate bill"` (there is no
such category), which correctly-but-uselessly filtered every real result out, even though the
identical query with `p_category=NULL` finds the right article immediately.

**Fix:** `_fix_optional_params()` in `chat_agent.py` post-processes the toolkit-generated tool
schemas after construction: for every parameter whose description matches `"(Default: ...)"`, it's
removed from `required`; if the stated default is `NULL` and the property isn't already nullable,
its `type` is replaced with `anyOf: [{original type}, {"type": "null"}]`. This is schema-level, so
it fixes every affected tool (`search_articles`, `browse_by_date_range`, `top_categories`,
`summarize_search_results`, `log_search_event`'s `p_user_id`) at once, not just the one query that
surfaced it.

## Re-registering UC functions (`CREATE OR REPLACE FUNCTION`) invalidates the serving endpoint's auto-provisioned EXECUTE access

**Where:** Querying `vectorless_agentic_search_agent` endpoint during Task 10

**What broke:** The endpoint answered correctly right after Task 9's deploy (verified live, citing a real article). During Task 10, `scripts/register_search_functions.py` was re-run to fix a genuinely missing function, and immediately afterward every live invocation started failing: `Permission denied: User does not have EXECUTE on Routine or Model 'vectorless_agentic_search.news_search.search_articles'. Config: ..., auth_type=model-serving, serverless_compute_id=auto`.

**Root cause:** `deploy_agent_endpoint.py` declares the UC functions as `resources=[DatabricksFunction(function_name=fqn), ...]` in `mlflow.pyfunc.log_model(...)`. Databricks' Agent Framework uses that `resources` list to auto-provision the serving endpoint's own EXECUTE access to exactly those routine objects at deploy time — no manual `GRANT` was ever needed for this to work originally. `CREATE OR REPLACE FUNCTION` recreates the routine object (new internal ID, same name), which invalidates that auto-provisioned binding even though nothing in the served model itself changed.

**First (wrong) diagnosis, corrected:** The first read on this looked like a straightforward IAM gap, so `EXECUTE` was granted explicitly to `` `account users` `` at both the schema and per-function level (with the human's explicit approval, since this is a real access-control change) — confirmed present via `SHOW GRANTS`, but the endpoint still failed the exact same way. Also granted `USE CATALOG`/`USE SCHEMA` to `` `account users` `` (again with approval) since UC requires those traversal privileges before EXECUTE applies — still no change. This ruled out "the account-users grants are the fix."

**Actual fix:** Simply redeploy (`python -m scripts.deploy_agent_endpoint`). Re-running `log_and_register()` re-declares the current (recreated) function objects as `resources`, and Databricks re-provisions the auto-granted EXECUTE binding for them. Verified live at model version 8: the same query that was failing now returns a real, grounded answer again. The manual `account users` grants made along the way are harmless (and arguably a reasonable belt-and-suspenders safety net) but were not the actual fix.

**Applies to:** any future re-run of `register_search_functions.py` after an agent endpoint is already deployed — redeploy the endpoint afterward (`deploy_agent_endpoint.py`) to keep its auto-provisioned UC access in sync with the current function objects.

## Model kept re-calling search tools instead of giving a final answer (tool-loop indecision)

**Where:** `chat_agent.py` — `SYSTEM_PROMPT`

**What broke:** Even after the schema fix above, the model would find the correct article
immediately but then keep calling `search_articles`/`summarize_search_results`/`get_article_by_id`
repeatedly (near-duplicate calls with the same effective arguments) instead of stopping to answer,
exhausting `MAX_TOOL_ROUNDS` and hitting the "I could not complete this search within the tool-call
budget" fallback. Likely aggravated by two overlapping search tools (`search_articles` and
`summarize_search_results` do almost the same thing) and an instruction to also call
`log_search_event`, without a clear stopping rule.

**Fix:** Tightened `SYSTEM_PROMPT` with explicit decisiveness rules: call each search tool at most
once per query, never repeat an identical tool call, don't use both `search_articles` and
`summarize_search_results` for the same question, call `log_search_event` exactly once as the very
last tool call, then answer immediately with no further tool calls.

## Endpoint `update_config_and_wait` can fail with `ResourceConflict` if a prior update is still in progress

**Where:** deploying a new model version to an already-`READY` endpoint

**What broke:** Re-running `scripts/deploy_agent_endpoint.py` shortly after a previous deploy (while
the endpoint's `config_update` was still `IN_PROGRESS`) raised `databricks.sdk.errors.platform.
ResourceConflict: Endpoint served entities are currently being updated`. The new model version had
already registered successfully (registration and endpoint update are separate calls); only the
endpoint-side update needed a retry.

**Fix:** No code change needed — this is an inherent property of endpoint updates, not a bug. Poll
`serving-endpoints get <name>` until `state.config_update == "NOT_UPDATING"` before retrying
`update_config_and_wait`. Worth keeping in mind for anything (e.g. a future CI/bundle-run flow) that
might redeploy this endpoint in quick succession.

## `databricks-meta-llama-3-3-70b-instruct` does not reliably self-terminate the tool-call loop from prompt instructions alone

**Where:** `chat_agent.py::predict`

**What broke:** Even with the decisive `SYSTEM_PROMPT` rules from the previous entry, live end-to-end
invocation of the deployed endpoint (`databricks api post .../invocations`) still exhausted
`MAX_TOOL_ROUNDS` and returned the "I could not complete this search within the tool-call budget"
fallback — the model kept issuing near-duplicate `search_articles`/`summarize_search_results` calls
(same arguments, same results already visible in `convo`) instead of answering, directly
contradicting its own system prompt. Prompt instructions alone are not a reliable enough control
surface for this model's tool-loop behavior.

**Fix:** Force the issue in code, not just prompt text: on the last permitted round
(`round_idx == MAX_TOOL_ROUNDS - 1`), call the chat completion with `tool_choice="none"`, which
makes the API reject any further tool call and return a text-only response. Since the full tool
history is already in `convo`, the model can — and does — answer correctly from the results already
gathered. Verified live: the same "What happened with the climate bill?" query that previously hit
the fallback now returns a real answer citing the correct headline and `article_id`.

**Follow-up (fixed):** because `tool_choice="none"` blocks real tool calls on the forced-final
round, the model cannot actually invoke `log_search_event` if it saves that call for the last round
— observed live, it instead emitted the call as literal text
(`<function=...log_search_event>{...}</function>`) inside its final answer instead of a real
tool-call. Initially left as a known, accepted edge case (the plan's actual success criterion — a
grounded final answer citing the article — was already met, and the event just goes unlogged in
this specific case). Revisited after seeing it in a real transcript: a raw XML-ish tag visible in
the user-facing answer reads as broken, not as an acceptable edge case, regardless of whether the
underlying logging gap matters. `_strip_fake_tool_call_text()` now strips any
`<function=...>...</function>` fragment from the final answer text before returning it — the
missing `log_search_event` call for this one edge case is still not fixed (a real gap, just no
longer a visible one), but the user-facing output is clean. Verified live: the same query, clean
answer, no leaked tag.

## `WorkspaceClient.serving_endpoints.query()` can't read this ChatAgent's response shape

**Where:** `scripts/evaluate_agent.py::query_endpoint`

**What broke:** The plan's original code read `response.choices[0].message.content` from
`w.serving_endpoints.query(...)`. Running it live against the real, already-fixed-and-working
endpoint produced `pass_rate=0%` on every question — not an agent-quality problem, an eval-script bug.

**Root cause:** The deployed model is an MLflow `ChatAgent`, which returns `{"messages": [...]}` (its
own `ChatAgentResponse` shape), not an OpenAI-style `{"choices": [...]}` chat-completion response.
The typed SDK helper `serving_endpoints.query()` only populates `.choices`/`.predictions`/`.data` for
response shapes it recognizes; for this endpoint all three come back empty, so
`response.choices[0]` silently produced an empty answer that could never match any expected fragment.
Confirmed directly: `w.serving_endpoints.query(...)` returned `QueryEndpointResponse(choices=[],
predictions=None, outputs=None, ...)` for a call that, via the raw REST API, actually returned a full
grounded answer.

**Fix:** Call the raw invocations API instead of the typed helper —
`w.api_client.do("POST", f"/serving-endpoints/{endpoint_name}/invocations", body={"messages": [...]})`
— and read `response["messages"][-1]["content"]` directly. Verified live: pass_rate went from 0% to
100% across all 5 eval questions with no change to the deployed model, confirming the bug was purely
in the eval script's response parsing.

## MLflow 3.x defaults to a local sqlite tracking store, not the Databricks workspace

**Where:** `scripts/evaluate_agent.py::main`

**What broke:** The first live run of `scripts/evaluate_agent.py` completed successfully (after the
fix above) but Step 6's verification — finding the run's experiment in the Databricks workspace —
turned up nothing. `mlflow.get_tracking_uri()` showed `sqlite:////.../mlflow.db`: with no tracking
URI configured, MLflow 3.x defaults to a local sqlite-backed store in the current working directory
rather than erroring or defaulting to the Databricks workspace, so the "baseline" run was recorded
somewhere no future session would ever look for it. (`deploy_agent_endpoint.py` has the same latent
gap — it sets `mlflow.set_registry_uri("databricks-uc")` for the *model registry* but never sets a
tracking URI, so its own logging runs land in the same local store too; UC model registration still
succeeds because registry and tracking are independent MLflow settings, so this hasn't broken
anything user-visible there, but its run history is equally orphaned locally. Not fixed here since
Task 9 is already complete and verified against its own success criterion — worth revisiting if a
future task needs that registration history.)

**Fix:** Call `mlflow.set_tracking_uri("databricks")` at the top of `main()`, before
`mlflow.set_experiment(...)`. Verified live: the second run correctly created
`/Users/<email>/vectorless_agentic_search_eval` in the Databricks workspace (confirmed via
`databricks experiments get-by-name`) with the run visible at the printed workspace URL.

**Applies to:** any future script that calls `mlflow.start_run()`/`mlflow.log_metric()` and expects
the result to be visible in the Databricks workspace UI, not just locally.

**Also:** the plan's Step 6 verification command (`databricks experiments list`) doesn't exist on the
installed CLI version — the subcommand is `databricks experiments list-experiments`, and even that
didn't surface the new experiment (its default listing doesn't include every experiment). Used
`databricks experiments get-by-name "<path>"` instead, which looks up the experiment directly by path
and is the more reliable check.

## Bundle job environment spec: `client` is deprecated in favor of `environment_version`

**Where:** `resources/jobs.yml` — the `default` job environment shared by all four tasks.

**What broke:** Nothing broke — `databricks bundle validate` accepted the plan's original
`spec: {client: "1", dependencies: [...]}` cleanly. But `databricks bundle schema` (CLI v1.6.0)
marks `compute.Environment.client` as `"deprecated": true` with `"deprecationMessage": "This field
is deprecated"` and `"description": "Use `environment_version` instead."`.

**Fix:** Proactively swapped to `environment_version: "2"` (same dependency list otherwise).
Re-ran `databricks bundle validate -t dev` — still `Validation OK!`. Not a forced fix (the
deprecated field would have worked), just avoiding a field this CLI's own schema already flags for
removal.

## Serverless `spark_python_task` has no per-task environment-variable field — `DATABRICKS_WAREHOUSE_ID` won't be set at job run time

**Where:** `resources/jobs.yml` — all four tasks (`setup_uc_resources`, `run_ingestion`,
`register_search_functions`, `deploy_agent_endpoint`).

**What broke:** Nothing yet — this was found by inspection, not by running the job (Task 11
deliberately validates + deploys only, per instructions, and never calls `databricks bundle run`).
`common/config.py::load_settings()` does `os.environ["DATABRICKS_WAREHOUSE_ID"]` with **no
default** — a hard `KeyError` if unset. Checked the live `databricks bundle schema` output for
`jobs.Task` and `compute.Environment` (the type behind `environments[].spec`): neither has an
`env_vars`/`environment_variables` field. `spark_env_vars` exists only on `new_cluster` (classic
cluster) specs, which don't apply here — these tasks run on serverless compute via
`environment_key`. Confirmed via web search this is a real, current API gap: serverless
`spark_python_task`/`python_wheel_task`/`dbt_task` have no supported per-task env-var injection;
the only sanctioned data-passing path is job `parameters` surfaced as `spark_python_task.parameters`
command-line args, which `load_settings()` doesn't read (it's `os.environ` only).

**First fix (superseded):** each `jobs/run_*.py` briefly called
`os.environ.setdefault("DATABRICKS_WAREHOUSE_ID", "<this-workspace's-real-warehouse-id>")` before
invoking `main()`. That worked, but it meant a real, workspace-specific infrastructure identifier
was hardcoded directly into committed source — wrong for a project meant to be forked into other
people's workspaces (see the git-history-scrub note near the end of this file).

**Real fix:** use the officially-sanctioned data-passing path identified above instead of a
hardcoded fallback. `resources/jobs.yml` now sets `parameters: ["${var.warehouse_id}"]` on every
task (`${var.warehouse_id}` is a required bundle variable — no default, must be passed via
`--var="warehouse_id=<id>"` or `BUNDLE_VAR_warehouse_id`), and each `jobs/run_*.py` reads it as
`sys.argv[1]` before calling `load_settings()`, via
`os.environ.setdefault("DATABRICKS_WAREHOUSE_ID", sys.argv[1])` — still never overriding an
explicitly-set env var, still not touching `load_settings()`'s own required-value contract, but
with zero real infrastructure identifiers baked into source. Verified live: confirmed `sys.argv[0]`
resolves to the job's real file path in this execution context (see the `__file__`/`sys.argv[0]`
entry below), so `sys.argv[1]` reliably carries the first `parameters` entry too.
`UC_CATALOG`/`UC_SCHEMA`/`FM_API_MODEL` weren't at risk — they already default correctly inside
`load_settings()`.

**Applies to:** any future `jobs/run_*.py` entrypoint added to the bundle job chain — add its
warehouse id parameter to `resources/jobs.yml` and read `sys.argv[1]` the same way, never a
hardcoded literal.

## The bundle job chain never had the project's own package on `sys.path` — `ModuleNotFoundError: No module named 'scripts'`

**Where:** all four `jobs/run_*.py` entrypoints, running via `databricks bundle run`.

**What broke:** The very first real `bundle run` (after Task 11's validate/deploy-only scope) failed
immediately: `setup_uc_resources` raised `ModuleNotFoundError: No module named 'scripts'` at
`from scripts.setup_uc_resources import main`. Locally, `python -m jobs.run_setup` works because
`-m` puts the repo root (containing `scripts/`) on `sys.path[0]`, and `PYTHONPATH=src` covers the
`src/`-layout `vectorless_agentic_search` package — neither mechanism exists inside a bundle job's
own execution context.

**Fix:** Each `jobs/run_*.py` now inserts both the repo root and `<repo-root>/src` onto `sys.path`
itself, before any project-local import, derived from the script's own file location rather than
assumed from the runner's environment.

**Applies to:** any future `jobs/run_*.py` entrypoint — needs the same `sys.path` bootstrap at the
very top of the file, before its first `from scripts...`/`from vectorless_agentic_search...` import.

## Databricks `python_file` tasks execute via `exec()` and never define `__file__`

**Where:** the `sys.path` bootstrap above, in all four `jobs/run_*.py`.

**What broke:** The first version of the bootstrap used `os.path.abspath(__file__)` to find the
script's own location — this works locally, but failed live with `NameError: name '__file__' is not
defined`. The traceback revealed why: Databricks runs `python_file` tasks via
`exec(compile(source, filename, "exec"))` inside its own kernel wrapper, and `exec()` does not
inject `__file__` into the executed globals unless the caller explicitly adds it — Databricks
doesn't.

**Fix:** The same traceback showed the real synced file path
(`/Workspace/.../files/jobs/run_setup.py`) as the `compile()` filename, and Databricks does set
`sys.argv[0]` to that same path for `python_file` tasks (confirmed live) — so the bootstrap now
tries `__file__` first (for local runs) and falls back to `sys.argv[0]` on `NameError` (for the
job).

**Applies to:** any code in this project that might run as a `python_file` task and needs its own
location — never assume `__file__` is defined; use the `try/except NameError` fallback pattern from
`jobs/run_setup.py`.

## `deploy_agent_endpoint.py`'s `AGENT_SOURCE` resolved wrong under `bundle run` — job cwd is the task file's own directory, not the bundle root

**Where:** `scripts/deploy_agent_endpoint.py`, `AGENT_SOURCE`.

**What broke:** `AGENT_SOURCE = "src/vectorless_agentic_search/agent/chat_agent.py"` is
repo-root-relative, and worked every time this was verified locally (Task 9, always run from the
repo root). The first real `bundle run` failed at `mlflow.pyfunc.log_model(...)` with `The provided
model path '.../files/jobs/src/vectorless_agentic_search/agent/chat_agent.py' does not exist` —
revealing that a serverless `spark_python_task`'s cwd is the executing file's own directory
(`jobs/`), not the bundle/repo root. This was flagged as an unverified risk in the Task 6-13
whole-session code review before ever being exercised live.

**Fix:** `deploy_agent_endpoint.py` is loaded via a normal `import` (unlike the top-level job files
above, which Databricks `exec()`s), so its own `__file__` is reliable. `AGENT_SOURCE` is now derived
from `os.path.dirname(os.path.dirname(os.path.abspath(__file__)))` instead of a cwd-relative
literal, so it resolves correctly regardless of the caller's working directory.

**Applies to:** any future path in this codebase that needs to reference another repo file by
location — prefer deriving from `__file__` over a literal relative path whenever the caller's cwd
isn't guaranteed.

## `deploy_agent_endpoint.py`'s `mlflow.start_run()` has no experiment to run in in a serverless job

**Where:** `scripts/deploy_agent_endpoint.py::log_and_register`.

**What broke:** After fixing `AGENT_SOURCE` above, the same task failed differently:
`RestException: RESOURCE_DOES_NOT_EXIST: Could not find experiment with ID None`. A notebook task
gets an implicit default MLflow experiment tied to the notebook; a `spark_python_task` does not, and
this script never called `mlflow.set_experiment(...)`. Locally this was invisible — MLflow's local
sqlite tracking-store default (see the `scripts/evaluate_agent.py` entry above) papered over the
missing experiment entirely, so the bug only existed in the actual job execution path.

**Fix:** Added `mlflow.set_tracking_uri("databricks")` and `mlflow.set_experiment(f"/Users/{user}/
vectorless_agentic_search_agent_registration")` before `mlflow.start_run(...)`, mirroring the same
fix already made in `evaluate_agent.py`.

**Applies to:** any script in this project that calls `mlflow.start_run()` outside a notebook —
always set tracking URI and experiment explicitly first; never rely on an implicit default.

## The real Kaggle dataset has duplicate `link` values — un-deduplicated MERGE source silently inserts duplicates, then fails outright on re-run

**Where:** `common/merge.py::build_articles_merge`.

**What broke:** The first real ingestion of the full ~210K-row HuffPost dataset succeeded silently.
A later re-run of the exact same MERGE (as part of the bundle job chain, with `articles_raw`
unchanged) failed with `[DELTA_MULTIPLE_SOURCE_ROW_MATCHING_TARGET_ROW_IN_MERGE] Cannot perform
Merge as multiple source rows matched ... the same target row`. The real Kaggle dataset contains a
small number (41, in this run) of rows sharing the same `link` — since `article_id = sha2(link,
256)`, those rows collide on the MERGE key. Delta's ambiguity check only triggers on the `WHEN
MATCHED -> UPDATE` path; on first insert (`WHEN NOT MATCHED -> INSERT`), duplicate source rows for
a not-yet-existing target slip through silently, leaving duplicate `article_id` rows in `articles`
— which then legitimately collide as MATCHED targets on any later re-run, surfacing the error only
then.

**Fix:** `build_articles_merge`'s source subquery now adds
`QUALIFY ROW_NUMBER() OVER (PARTITION BY link ORDER BY link) = 1` before the MERGE's `ON` clause
ever runs, keeping exactly one row per link. The already-duplicated rows in the live `articles`
table (41 groups) were cleaned up once via a one-time `CREATE OR REPLACE TABLE ... SELECT ... WHERE
rn = 1` dedup (done with explicit human approval, since it rewrites the whole table).

**Applies to:** any future change to `build_articles_merge`'s source-select construction — the
dedup `QUALIFY` must stay, or re-running ingestion against real (not sample/bootstrap) data will
eventually fail the same way again.

## Search over the real ~210K-row dataset is meaningfully slower than over the 31-row sample set (not a bug, a real cost tradeoff)

**Where:** `search_articles` (and any tool that calls it, e.g. `summarize_search_results`), on the
2X-Small `Serverless Starter Warehouse`.

**What happened:** All earlier live verification (Tasks 9-10) ran against the ~31-row sample
dataset, where every tool call was near-instant. Once the real dataset was landed (~210K rows), a
single direct `search_articles(...)` call measured ~32 seconds — `ILIKE`-token-join relevance
scoring is `O(rows × tokens)` with no index, so it scales linearly with table size on this
warehouse size. A full agent conversation makes several tool calls, and their cumulative latency
can exceed the `databricks api post` CLI's 60-second *inactivity* timeout on a single slow step,
producing a `request timed out` error that looks like a failure but isn't one — the endpoint is
`READY` and the query does eventually complete; retrying (or using a client with a longer timeout,
e.g. the Python SDK directly) succeeds.

**Not a bug in the vectorless design premise** — this is the real, honest cost of choosing plain
SQL relevance scoring over an index/embedding-based approach at this specific data scale on the
smallest available warehouse. It's exactly the tradeoff `docs/ARCHITECTURE.md`'s "why vectorless"
section already argues is acceptable for a well-scoped corpus; ~210K rows on a 2X-Small warehouse
is nearer the edge of "well-scoped" than the 31-row sample set suggested.

**Not fixed here** — out of scope for this session, and there are several real options if latency
ever needs to improve (a larger warehouse size trades cost for speed; a `search_text` column
Bloom filter index or Photon-friendly rewrite could help without introducing embeddings; capping
`p_limit_n`'s default lower helps only the output size, not the scan cost). Recorded here so a
future session doesn't mistake this for a correctness regression.

**Applies to:** anyone testing this project against the real dataset (not the sample-data
bootstrap) — expect tool calls to take 10s of seconds, and give any CLI/client a longer timeout
than 60 seconds, or expect to retry once.

## Databricks AI Playground rejects the endpoint's response: `"id is a required field"`

**Where:** `chat_agent.py` — `VectorlessSearchAgent.predict()`'s return value.

**What broke:** Querying the deployed endpoint directly via the Databricks AI Playground UI (not
`databricks api post`, which worked fine all along) failed client-side with `Received an invalid
and unexpected value from the API`, listing validation errors against every response schema
Playground knows: `ResponsesResponseSchema` failed on missing `id`/`output`, `ChatAgentResponseSchema`
(the closest match) failed on missing `id` alone.

**Root cause:** Confirmed against the installed `mlflow` (3.14.0, the latest available — not a
stale-dependency issue) that `mlflow.types.agent.ChatAgentResponse` genuinely has no top-level `id`
field; passing `id=...` to its constructor is silently dropped (pydantic ignores unrecognized
kwargs by default). This matches MLflow's own official example `ChatAgentResponse` JSON in its
docstring, which also has no top-level `id`. Databricks' current docs confirm `ChatAgent` is a
*legacy* interface Databricks is phasing out in favor of `ResponsesAgent`
(https://docs.databricks.com/aws/en/generative-ai/agent-framework/agent-legacy-schema) — Playground's
validator apparently expects a field the legacy interface's own official schema doesn't provide, a
real gap in Databricks' Playground support for `ChatAgent`, not a bug in this project's code as
originally written.

**Fix (workaround, not a full migration):** `_ChatAgentResponseWithId`, a thin `ChatAgentResponse`
subclass adding a real, defined `id: Optional[str]` field. Because it's a genuine pydantic field
(not a dropped kwarg), it survives `.model_dump()` and shows up in the actual JSON response; because
it's a real subclass, any `isinstance(..., ChatAgentResponse)` check elsewhere in Databricks'
serving stack still passes. `predict()` now returns this instead of the bare `ChatAgentResponse`,
using the underlying FM completion's own `resp.id` (or a fresh `uuid.uuid4()` for the tool-budget
fallback path, which has no FM response to draw an id from). Verified live: the raw JSON response
now has a top-level `"id"` key (confirmed via `databricks api post .../invocations`).

**Known limitation of this fix:** this addresses the specific `"id is a required field"` error
reported live, but does not guarantee full Databricks AI Playground compatibility — Playground's
validator may have other expectations the `ChatAgent` interface's official schema doesn't meet
either. The fully-supported paths for this project remain: direct REST invocation (`databricks api
post .../invocations`, used throughout this whole build) and Managed MCP + a separate base chat
model in Playground (see `README.md`). A true fix — migrating from `ChatAgent` to `ResponsesAgent`,
Databricks' now-recommended interface with native Playground/streaming support — is a real rewrite
of `chat_agent.py`'s `predict()`/message-handling logic, out of scope for this session; scope it
separately if full native Playground querying of this exact endpoint becomes a requirement.

**Applies to:** any future change to `predict()`'s return value — keep returning
`_ChatAgentResponseWithId`, not the bare `ChatAgentResponse`, unless/until this migrates to
`ResponsesAgent`.
