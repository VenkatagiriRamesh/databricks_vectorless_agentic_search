"""Fetches and validates the HuffPost News Category Dataset from Kaggle.
Requires Kaggle credentials in ~/.kaggle/kaggle.json or the KAGGLE_USERNAME /
KAGGLE_KEY environment variables — never hardcoded here."""
from __future__ import annotations

from dataclasses import dataclass

DATASET_REF = "rmisra/news-category-dataset"
MAX_DATASET_BYTES = 250 * 1024 * 1024  # Free Edition fair-usage budget


class DatasetTooLargeError(RuntimeError):
    pass


@dataclass(frozen=True)
class DatasetInfo:
    ref: str
    size_bytes: int
    license_name: str


def check_dataset_size(size_bytes: int, max_bytes: int = MAX_DATASET_BYTES) -> None:
    if size_bytes > max_bytes:
        raise DatasetTooLargeError(
            f"Dataset is {size_bytes} bytes, exceeds Free Edition budget of {max_bytes} bytes"
        )


def _kaggle_api():
    # Imported lazily: importing the kaggle package eagerly authenticates
    # against ~/.kaggle/kaggle.json at import time, which breaks tests that
    # never touch the network.
    from kaggle.api.kaggle_api_extended import KaggleApi

    api = KaggleApi()
    api.authenticate()
    return api


def fetch_dataset_info(ref: str = DATASET_REF) -> DatasetInfo:
    api = _kaggle_api()
    search_term = ref.split("/")[1]
    matches = [d for d in api.dataset_list(search=search_term) if d.ref == ref]
    if not matches:
        raise ValueError(f"dataset {ref} not found via Kaggle API search")
    match = matches[0]
    info = DatasetInfo(ref=ref, size_bytes=int(match.totalBytes), license_name=str(match.licenseName))
    check_dataset_size(info.size_bytes)
    return info


def download_dataset(ref: str, dest_dir: str) -> str:
    """Downloads and unzips the dataset into dest_dir, returns the path to
    the single JSON file it contains."""
    import os

    api = _kaggle_api()
    api.dataset_download_files(ref, path=dest_dir, unzip=True, quiet=False)
    json_files = [f for f in os.listdir(dest_dir) if f.endswith(".json")]
    if len(json_files) != 1:
        raise RuntimeError(f"expected exactly one JSON file in {dest_dir}, found {json_files}")
    return os.path.join(dest_dir, json_files[0])
