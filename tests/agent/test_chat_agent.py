import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from vectorless_agentic_search.agent.chat_agent import (
    VectorlessSearchAgent,
    _fix_optional_params,
    _strip_fake_tool_call_text,
)


def _tool(name, prop_type, description, required=True):
    prop = {"type": prop_type, "description": description}
    properties = {name: prop}
    required_list = [name] if required else []
    return {
        "type": "function",
        "function": {"parameters": {"properties": properties, "required": required_list}},
    }


def _param(tool, name):
    return tool["function"]["parameters"]["properties"][name]


def _required(tool):
    return tool["function"]["parameters"]["required"]


def test_fix_optional_params_removes_null_defaulted_param_from_required():
    tool = _tool("p_category", "string", "Optional filter (Default: NULL)")

    _fix_optional_params([tool])

    assert "p_category" not in _required(tool)


def test_fix_optional_params_wraps_null_default_type_as_nullable():
    tool = _tool("p_category", "string", "Optional filter (Default: NULL)")

    _fix_optional_params([tool])

    prop = _param(tool, "p_category")
    assert "type" not in prop
    assert prop["anyOf"] == [{"type": "string"}, {"type": "null"}]


def test_fix_optional_params_leaves_existing_anyof_untouched():
    tool = _tool("p_category", "string", "Optional filter (Default: NULL)")
    _param(tool, "p_category")["anyOf"] = [{"type": "string"}, {"type": "null"}]
    del _param(tool, "p_category")["type"]

    _fix_optional_params([tool])

    prop = _param(tool, "p_category")
    assert prop["anyOf"] == [{"type": "string"}, {"type": "null"}]


def test_fix_optional_params_non_null_default_removes_required_but_keeps_type():
    tool = _tool("p_limit_n", "integer", "Max rows to return (Default: 10)")

    _fix_optional_params([tool])

    assert "p_limit_n" not in _required(tool)
    prop = _param(tool, "p_limit_n")
    assert prop["type"] == "integer"
    assert "anyOf" not in prop


def test_fix_optional_params_ignores_params_with_no_default_in_description():
    tool = _tool("p_query", "string", "Free-text keyword search query")

    _fix_optional_params([tool])

    assert "p_query" in _required(tool)
    assert _param(tool, "p_query")["type"] == "string"


def test_strip_fake_tool_call_text_removes_leaked_function_tag():
    # Observed live: when tool_choice="none" forces a final answer, the
    # model sometimes still "calls" log_search_event by writing it as
    # literal text instead of a real tool call, leaking a raw
    # <function=...>{...}</function> fragment into the visible answer.
    text = (
        'According to article abc123, the Senate passed a climate bill. \n'
        '<function=vectorless_agentic_search__news_search__log_search_event>'
        '{ "p_query": "climate bill", "p_num_results": 10 }</function>'
    )

    result = _strip_fake_tool_call_text(text)

    assert "<function=" not in result
    assert "</function>" not in result
    assert result == "According to article abc123, the Senate passed a climate bill."


def test_strip_fake_tool_call_text_leaves_clean_text_untouched():
    text = "The Senate passed a climate bill (abc123)."

    assert _strip_fake_tool_call_text(text) == text


def test_strip_fake_tool_call_text_handles_none():
    assert _strip_fake_tool_call_text(None) is None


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
    # Databricks AI Playground validates responses against a schema that
    # requires a top-level "id" — mlflow's own ChatAgentResponse doesn't
    # define one, so the response must be the _ChatAgentResponseWithId
    # subclass carrying a real id through, not the bare base class.
    assert response.id == "r2"


def test_predict_forces_final_answer_on_last_round_instead_of_fallback():
    from vectorless_agentic_search.agent.chat_agent import MAX_TOOL_ROUNDS

    agent = VectorlessSearchAgent.__new__(VectorlessSearchAgent)
    agent.catalog = "vectorless_agentic_search"
    agent.schema = "news_search"
    agent.fm_model = "databricks-meta-llama-3-3-70b-instruct"
    agent._toolkit = SimpleNamespace(tools=[{"type": "function", "function": {"name": "search_articles"}}])

    agent._uc_client = MagicMock()
    agent._uc_client.execute_function.return_value = SimpleNamespace(
        value="article_id=abc123, headline=Senate Passes Climate Bill", error=None
    )

    # The model insists on calling a tool every round — a real, observed
    # live failure mode where a smaller model ignores the system prompt's
    # decisiveness instructions and never stops on its own.
    tool_call_responses = [
        SimpleNamespace(id=f"r{i}", choices=[SimpleNamespace(message=_tool_call_message(
            "search_articles", {"p_query": "climate bill"}, call_id=f"call-{i}"
        ))])
        for i in range(MAX_TOOL_ROUNDS - 1)
    ]
    # tool_choice="none" blocks a real log_search_event call on this round,
    # so the model leaks it as literal text instead — predict() must strip
    # this before returning the answer.
    final_response = SimpleNamespace(id="r-final", choices=[SimpleNamespace(message=_final_message(
        "The Senate passed a climate bill (abc123). "
        '<function=vectorless_agentic_search__news_search__log_search_event>'
        '{ "p_query": "climate bill" }</function>'
    ))])
    fake_client = MagicMock()
    fake_client.chat.completions.create.side_effect = tool_call_responses + [final_response]
    agent._openai_client = fake_client

    from vectorless_agentic_search.agent.chat_agent import ChatAgentMessage

    response = agent.predict(messages=[ChatAgentMessage(role="user", content="What happened with the climate bill?", id="u1")])

    assert fake_client.chat.completions.create.call_count == MAX_TOOL_ROUNDS
    last_call_kwargs = fake_client.chat.completions.create.call_args_list[-1].kwargs
    assert last_call_kwargs["tool_choice"] == "none"
    assert response.messages[-1].content == "The Senate passed a climate bill (abc123)."
    assert response.messages[-1].id != "fallback"
