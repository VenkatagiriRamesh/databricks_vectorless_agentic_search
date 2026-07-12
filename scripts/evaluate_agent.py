"""Runs a small, deterministic grounding + latency benchmark against the
live vectorless_agentic_search_agent endpoint and logs it as an MLflow run.
This run is the baseline: re-run after any change to the prompt, tool set,
or model and compare metrics against this experiment's history."""
from __future__ import annotations

import statistics
import time
from typing import Optional

import mlflow
import pandas as pd
from databricks.sdk import WorkspaceClient

from scripts.bootstrap_sample_data import SAMPLE_ARTICLES
from scripts.deploy_agent_endpoint import ENDPOINT_NAME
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
    # The deployed model is an MLflow ChatAgent, not a standard chat-completions
    # model — it returns {"messages": [...]}, a shape the typed
    # WorkspaceClient.serving_endpoints.query() helper doesn't understand (its
    # QueryEndpointResponse only populates .choices/.predictions/.data for the
    # response shapes it knows; for this endpoint those are always empty).
    # Call the raw invocations API instead and read the last message directly.
    w = client or WorkspaceClient()
    start = time.perf_counter()
    response = w.api_client.do(
        "POST",
        f"/serving-endpoints/{endpoint_name}/invocations",
        body={"messages": [{"role": "user", "content": question}]},
    )
    elapsed = time.perf_counter() - start
    messages = response.get("messages", [])
    text = messages[-1]["content"] if messages else ""
    return text, elapsed


def main() -> None:
    settings = load_settings()
    # MLflow 3.x defaults to a local sqlite-backed tracking store
    # (sqlite:///mlflow.db in the cwd) when no tracking URI is set, which
    # would silently log this "baseline" run somewhere no future session can
    # find it. Point tracking explicitly at the Databricks workspace so the
    # run — and the experiment path checked in Step 6 — actually lands there.
    mlflow.set_tracking_uri("databricks")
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
        mlflow.log_table(data=pd.DataFrame(rows), artifact_file="eval_results.json")

    print(f"OK: pass_rate={pass_rate:.0%}, avg_latency={statistics.mean(latencies):.2f}s over {len(rows)} questions")
    for r in rows:
        status = "PASS" if r["passed"] else "FAIL"
        print(f"  [{status}] {r['question']} ({r['latency_seconds']}s)")


if __name__ == "__main__":
    main()
