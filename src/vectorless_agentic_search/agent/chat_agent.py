"""MLflow ChatAgent that answers questions using only the vectorless UC
search tools plus a Databricks pay-per-token Foundation Model for
reasoning/tool-calling — no embeddings anywhere in this path."""
from __future__ import annotations

import json
import re
import uuid
from typing import Any, Optional

import mlflow
from mlflow.pyfunc import ChatAgent
from mlflow.types.agent import ChatAgentMessage, ChatAgentResponse, ChatContext

_DEFAULT_DESCRIPTION_RE = re.compile(r"\(Default: (.+?)\)")
_FAKE_TOOL_CALL_RE = re.compile(r"<function=.*?>.*?</function>", re.DOTALL)


class _ChatAgentResponseWithId(ChatAgentResponse):
    """MLflow's own ChatAgentResponse has no top-level `id` field (confirmed
    against the installed mlflow version — a plain `ChatAgentResponse(...,
    id=...)` call silently drops the extra kwarg, since pydantic ignores
    unrecognized constructor arguments by default). Databricks AI Playground
    still validates responses against a schema that requires one: querying
    this endpoint directly in Playground surfaced `"id is a required
    field"` against every candidate schema it tried, including
    ChatAgentResponseSchema — the closest match. Subclassing (rather than
    passing an unsupported kwarg) makes `id` a real, defined pydantic field
    so it survives `.model_dump()`, while `isinstance(..., ChatAgentResponse)`
    checks elsewhere still pass since this is a genuine subclass. Root cause
    is a real limitation of the ChatAgent interface Databricks itself is
    phasing out in favor of ResponsesAgent — see BUGFIXES.md."""

    id: Optional[str] = None


def _response_with_id(messages: list[ChatAgentMessage], response_id: str) -> ChatAgentResponse:
    return _ChatAgentResponseWithId(messages=messages, id=response_id)


def _strip_fake_tool_call_text(content: Optional[str]) -> Optional[str]:
    """Forcing tool_choice="none" on the last round (see predict()) blocks
    the model from making a real tool call there — but observed live, it
    sometimes still "calls" one (typically log_search_event) by writing it
    as literal text instead, leaking a raw <function=...>{...}</function>
    fragment into the otherwise-grounded final answer. Strips it out rather
    than showing users what looks like a broken/leaked internal detail."""
    if content is None:
        return None
    cleaned = _FAKE_TOOL_CALL_RE.sub("", content)
    return re.sub(r"[ \t]+\n", "\n", cleaned).strip()


def _fix_optional_params(tools: list[dict]) -> list[dict]:
    """UCFunctionToolkit marks every UC function parameter as JSON-schema
    "required" even when the underlying SQL parameter has a DEFAULT,
    encoding the default only as text in the description (e.g. "(Default:
    NULL)") rather than as real schema optionality — and a NULL-defaulted
    string parameter is typed as a plain, non-nullable "string". A
    tool-calling model faced with a required parameter it has no real value
    for guesses one instead of omitting it: observed live, the model called
    search_articles with p_category="climate bill" (there is no such
    category), silently filtering every result out, even though the
    equivalent p_category=NULL call finds the right article. This patches
    the generated schema so defaulted parameters are genuinely optional and
    NULL-defaulted ones accept null."""
    for tool in tools:
        properties = tool.get("function", {}).get("parameters", {}).get("properties", {})
        required = tool.get("function", {}).get("parameters", {}).get("required", [])
        for name, prop in properties.items():
            match = _DEFAULT_DESCRIPTION_RE.search(prop.get("description", ""))
            if match is None:
                continue
            if name in required:
                required.remove(name)
            if match.group(1).strip().upper() == "NULL" and "anyOf" not in prop:
                original_type = prop.pop("type", None)
                prop["anyOf"] = [{"type": original_type}, {"type": "null"}] if original_type else [{"type": "null"}]
    return tools

SYSTEM_PROMPT = (
    "You are a news research assistant over the HuffPost-style article "
    "archive. Answer only using the search tools provided — never invent "
    "article content. Always cite article_id and headline for any fact you "
    "state.\n\n"
    "Be decisive: call search_articles or summarize_search_results ONCE for "
    "the user's question, call get_article_by_id at most once per article "
    "you need full detail on, then STOP calling tools and write your final "
    "natural-language answer. Never call the same tool with the same "
    "arguments twice. Do not use both search_articles and "
    "summarize_search_results for the same query — pick one.\n\n"
    "Call log_search_event exactly once, as your very last tool call before "
    "your final answer, with the query you used and how many results you "
    "found — then immediately give your final answer with no further tool "
    "calls."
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
            _fix_optional_params(self._toolkit.tools)
        return self._toolkit

    def _client(self):
        if self._openai_client is None:
            from databricks.sdk import WorkspaceClient
            from openai import OpenAI

            w = WorkspaceClient()
            # w.config.token is only populated for static PAT auth. This
            # workspace/profile uses OAuth (auth_type="databricks-cli"), so
            # w.config.token is None and the OpenAI client would reject the
            # api_key. w.config.authenticate() runs the SDK's real default
            # credential strategy (PAT, OAuth, or the token Model Serving
            # injects automatically at run time) and returns the resulting
            # "Authorization: Bearer <token>" header, from which we extract
            # the live token — this works locally and once deployed.
            token = w.config.authenticate()["Authorization"].removeprefix("Bearer ")
            self._openai_client = OpenAI(
                base_url=f"{w.config.host}/serving-endpoints",
                api_key=token,
            )
        return self._openai_client

    def predict(
        self,
        messages: list[ChatAgentMessage],
        context: Optional[ChatContext] = None,
        custom_inputs: Optional[dict[str, Any]] = None,
    ) -> ChatAgentResponse:
        # Imported lazily, like _ensure_tools()/_client(), so this module can
        # be imported (e.g. by mlflow.models.set_model() at import time) with
        # no unitycatalog dependency resolved until a real predict() call.
        from unitycatalog.ai.core.utils.function_processing_utils import (
            construct_original_function_name,
        )

        client = self._client()
        toolkit = self._ensure_tools()
        tools = toolkit.tools
        convo: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]
        convo += [{"role": m.role, "content": m.content} for m in messages]
        output_messages: list[ChatAgentMessage] = []

        for round_idx in range(MAX_TOOL_ROUNDS):
            # Observed live: this model does not reliably self-terminate the
            # tool loop from prompt instructions alone (it keeps re-issuing
            # near-duplicate search calls instead of answering). Forcing
            # tool_choice="none" on the last permitted round guarantees a
            # real text answer grounded in the tool results already in
            # `convo`, instead of exhausting MAX_TOOL_ROUNDS and returning
            # the "could not complete" fallback.
            is_last_round = round_idx == MAX_TOOL_ROUNDS - 1
            resp = client.chat.completions.create(
                model=self.fm_model,
                messages=convo,
                tools=tools,
                tool_choice="none" if is_last_round else "auto",
            )
            choice = resp.choices[0].message

            if not choice.tool_calls:
                output_messages.append(
                    ChatAgentMessage(
                        role="assistant",
                        content=_strip_fake_tool_call_text(choice.content),
                        id=resp.id,
                    )
                )
                return _response_with_id(output_messages, resp.id)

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
                # UCFunctionToolkit sanitizes "catalog.schema.function" into
                # "catalog__schema__function" for OpenAI's tool-name charset
                # (no dots allowed). The FM API echoes that sanitized name
                # back in tool_calls, but UC's execute_function requires the
                # original dotted form — convert it back before executing.
                # Falls back to the raw name if it isn't in the sanitized
                # 3-part form (e.g. a non-UC tool, or a test double).
                try:
                    uc_function_name = construct_original_function_name(tc.function.name)
                except ValueError:
                    uc_function_name = tc.function.name
                result = self._uc_client.execute_function(uc_function_name, args)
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
        return _response_with_id(output_messages, str(uuid.uuid4()))


mlflow.models.set_model(
    VectorlessSearchAgent(
        catalog="vectorless_agentic_search",
        schema="news_search",
        fm_model="databricks-meta-llama-3-3-70b-instruct",
    )
)
