import json
from types import SimpleNamespace
from unittest.mock import MagicMock

from vectorless_agentic_search.agent.chat_agent import VectorlessSearchAgent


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
