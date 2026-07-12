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
