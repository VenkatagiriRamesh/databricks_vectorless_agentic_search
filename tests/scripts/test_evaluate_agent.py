from scripts.evaluate_agent import build_eval_dataset, score_response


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
