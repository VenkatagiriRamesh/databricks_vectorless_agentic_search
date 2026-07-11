import pytest
from vectorless_agentic_search.ingestion.kaggle_client import (
    DATASET_REF,
    DatasetTooLargeError,
    check_dataset_size,
)


def test_dataset_ref_is_huffpost():
    assert DATASET_REF == "rmisra/news-category-dataset"


def test_check_dataset_size_passes_under_budget():
    check_dataset_size(size_bytes=90 * 1024 * 1024, max_bytes=250 * 1024 * 1024)


def test_check_dataset_size_raises_over_budget():
    with pytest.raises(DatasetTooLargeError):
        check_dataset_size(size_bytes=300 * 1024 * 1024, max_bytes=250 * 1024 * 1024)
