# Cost Analysis

## The goal: exactly one standing service, $0 while idle

This project is designed so that Databricks Free Edition's fair-usage limits are never at risk of
being exceeded, and so that nothing runs — and nothing costs anything — unless something is
actively using it.

## Inventory of every resource this project creates

| Resource | Standing? | Cost while idle | Cost while used |
|---|---|---|---|
| SQL warehouse (`Serverless Starter Warehouse`) | No — reused, not created by this project | $0 (auto-suspends) | Serverless DBU consumption only while a query runs |
| UC catalog/schema/volume/tables | No compute of their own | $0 (storage only, negligible for an 83MB dataset) | N/A |
| 7 UC SQL functions + 1 procedure | No compute of their own — they execute inside a SQL warehouse query, same as any other SQL | $0 | Same as any SQL query against the warehouse |
| Managed MCP exposure of the UC functions | Databricks-managed, no dedicated compute this project provisions | $0 | Negligible — it's a routing layer in front of the same SQL warehouse calls |
| Model Serving endpoint (`vectorless_agentic_search_agent`) | **Yes — this is the one standing service** | **$0** — `scale_to_zero_enabled=True`, CPU workload size `Small` scales to zero after inactivity | Pay-per-token on the underlying `databricks-meta-llama-3-3-70b-instruct` FM API call, plus a small amount of CPU serving time per request |
| Databricks Job (setup → ingest → register → deploy) | No — runs on-demand serverless compute, not a standing cluster | $0 between runs | Serverless job compute only for the duration of the run |

Nothing else in the architecture is provisioned. In particular, this project never creates: a
cluster, a GPU instance, a Vector Search endpoint/index, a provisioned-throughput model deployment,
or a second SQL warehouse.

## Why this stays cheap even under real use

- **Scale-to-zero is the load-bearing property of the one standing resource.** The agent endpoint
  costs nothing between requests. A demo, a portfolio review, or intermittent real use all cost
  roughly the same: near-zero, because idle time is free.
- **Pay-per-token, not provisioned throughput.** `databricks-meta-llama-3-3-70b-instruct` is billed
  per token actually processed, not per hour of a reserved GPU. There's no minimum spend to keep the
  model "warm."
- **No embedding costs, ever.** A vector-search-based version of this project would pay for
  embedding computation on every ingested row and on every query. This project's entire retrieval
  layer is SQL running on the same serverless warehouse used for everything else — zero embedding
  API calls anywhere in the code path (enforced by `tests/tools/test_definitions.py::
  test_no_embeddings_anywhere`).
- **Ingestion is a one-shot job, not a pipeline.** There's no streaming ingestion, no
  continuously-running Delta Live Tables pipeline, and no scheduled micro-batch job by default — the
  dataset is small and mostly static, so ingestion is an on-demand, idempotent job run.

## What would change the cost picture

- Turning on a schedule for the ingestion job (e.g. nightly) would add small, regular serverless job
  compute charges — still bounded and predictable, not a standing cost.
- Raising the endpoint's `workload_size` above `Small`, or disabling `scale_to_zero_enabled`, would
  turn the one standing resource into an actually-standing cost. Neither is done here, and neither
  is necessary for a portfolio-scale project.
- Adding a Vector Search index at any point would introduce exactly the always-on-ish service this
  project is designed to avoid — see `docs/ARCHITECTURE.md` for why that trade wasn't made.
