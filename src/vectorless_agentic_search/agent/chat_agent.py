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
        self.catalog = catalog
        self.schema = schema
        self.fm_model = fm_model
        # UC client/toolkit and the OpenAI client are all constructed lazily
        # (see _ensure_tools / _client) so that simply instantiating this
        # class — which happens at import time via mlflow.models.set_model()
        # below — never requires live Databricks credentials or a network
        # call. That only happens on the first predict() call.
        self._uc_client = None
        self._toolkit = None
        self._openai_client = None

    def _ensure_tools(self):
        if self._toolkit is None:
            from unitycatalog.ai.core.databricks import DatabricksFunctionClient
            from unitycatalog.ai.openai.toolkit import UCFunctionToolkit

            self._uc_client = DatabricksFunctionClient()
            self._toolkit = UCFunctionToolkit(
                function_names=[f"{self.catalog}.{self.schema}.*"], client=self._uc_client
            )
        return self._toolkit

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
        toolkit = self._ensure_tools()
        tools = toolkit.tools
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
                    ChatAgentMessage(
                        role="tool",
                        content=content,
                        id=tc.id,
                        name=tc.function.name,
                        tool_call_id=tc.id,
                    )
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
