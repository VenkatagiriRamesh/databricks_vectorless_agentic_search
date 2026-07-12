from unittest.mock import MagicMock

from scripts.evaluate_agent import build_eval_dataset, query_endpoint, score_response


def test_build_eval_dataset_derives_from_sample_articles():
    sample_articles = [
        {"headline": "Senate Passes Sweeping Climate Bill After Marathon Session", "category": "POLITICS"},
        {"headline": "Local Startup Raises $40M To Build Cheaper Solar Panels", "category": "BUSINESS"},
    ]

    dataset = build_eval_dataset(sample_articles)

    assert len(dataset) == 2
    assert all({"question", "expected_fragment"}.issubset(row) for row in dataset)
    assert dataset[0]["expected_fragment"] in sample_articles[0]["headline"]


def test_score_response_is_case_insensitive_containment():
    assert score_response("The Senate passed a Climate Bill this week.", "Climate Bill") is True
    assert score_response("Nothing relevant here.", "Climate Bill") is False


def test_query_endpoint_reads_last_chat_agent_message():
    # The deployed model is an MLflow ChatAgent returning {"messages": [...]},
    # not an OpenAI-style {"choices": [...]} response — this locks in that
    # parsing contract after it silently regressed once (see BUGFIXES.md:
    # w.serving_endpoints.query()'s typed .choices was always empty for this
    # shape, producing a false 0% pass rate with no test to catch it).
    client = MagicMock()
    client.api_client.do.return_value = {
        "messages": [
            {"role": "tool", "content": "some tool result"},
            {"role": "assistant", "content": "The Senate passed a climate bill."},
        ]
    }

    text, elapsed = query_endpoint("What happened?", "my-endpoint", client=client)

    client.api_client.do.assert_called_once_with(
        "POST",
        "/serving-endpoints/my-endpoint/invocations",
        body={"messages": [{"role": "user", "content": "What happened?"}]},
    )
    assert text == "The Senate passed a climate bill."
    assert elapsed >= 0
