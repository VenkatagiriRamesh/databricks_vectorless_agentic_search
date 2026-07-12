"""Registers the ChatAgent to the UC Model Registry and deploys it as a
scale-to-zero, CPU-only Model Serving endpoint. Idempotent: re-running logs
a new model version and updates the existing endpoint in place rather than
creating a second one."""
from __future__ import annotations

import os

import mlflow
from databricks.sdk import WorkspaceClient
from databricks.sdk.service.serving import EndpointCoreConfigInput, ServedEntityInput
from mlflow.models.resources import DatabricksFunction, DatabricksServingEndpoint

from vectorless_agentic_search.common.config import load_settings
from vectorless_agentic_search.tools.tool_registry import ALL_FUNCTION_NAMES

MODEL_NAME_SUFFIX = "search_agent"
ENDPOINT_NAME = "vectorless_agentic_search_agent"
# A repo-root-relative literal here resolves against whatever the process's
# cwd happens to be, which is NOT the repo root when this script runs via
# the bundle job chain (jobs/run_deploy_agent.py) — confirmed live:
# mlflow.pyfunc.log_model failed looking for
# ".../files/jobs/src/vectorless_agentic_search/agent/chat_agent.py", i.e.
# cwd was the executing script's own directory (jobs/), not the bundle
# root. This module (unlike the top-level job files, which Databricks
# exec()s without setting __file__) is loaded via a normal `import`, so
# __file__ is reliable — derive an absolute path from it instead of
# depending on cwd. See BUGFIXES.md.
AGENT_SOURCE = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
    "src", "vectorless_agentic_search", "agent", "chat_agent.py",
)


EXPERIMENT_PATH_SUFFIX = "vectorless_agentic_search_agent_registration"


def log_and_register(settings) -> str:
    mlflow.set_registry_uri("databricks-uc")
    # A serverless spark_python_task has no notebook/job-scoped default
    # MLflow experiment the way a notebook task does, so mlflow.start_run()
    # below fails with RestException: RESOURCE_DOES_NOT_EXIST: Could not
    # find experiment with ID None if the tracking URI/experiment aren't set
    # explicitly first (confirmed live, running via `bundle run` — the local
    # CLI invocation of this same script never hit it, since MLflow's local
    # default tracking store papered over the missing experiment). Same root
    # cause as scripts/evaluate_agent.py's tracking-URI bug — see BUGFIXES.md.
    mlflow.set_tracking_uri("databricks")
    w = WorkspaceClient()
    user_email = w.current_user.me().user_name
    mlflow.set_experiment(f"/Users/{user_email}/{EXPERIMENT_PATH_SUFFIX}")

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
            config=EndpointCoreConfigInput(
                name=ENDPOINT_NAME, served_entities=served_entities
            ),
        )


def main() -> None:
    settings = load_settings()
    version = log_and_register(settings)
    print(f"Registered model version {version}")
    deploy_endpoint(settings, version)
    print(f"OK: {ENDPOINT_NAME} is deployed, serving version {version}")


if __name__ == "__main__":
    main()
