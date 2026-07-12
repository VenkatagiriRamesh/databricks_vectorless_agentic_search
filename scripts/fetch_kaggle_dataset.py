"""Optional alternative to scripts/land_local_file.py: for users who have
Kaggle API credentials configured (~/.kaggle/kaggle.json or
KAGGLE_USERNAME/KAGGLE_KEY). Fetches the dataset via the Kaggle API, lands
it in the UC Volume, and refreshes `articles_raw` — same end state as
manually downloading the file and running land_local_file, just sourced
from the Kaggle API instead. Not part of the bundle job chain, so the job
itself never requires Kaggle credentials; run this by hand first if you
want the job to pull fresh data via Kaggle."""
from __future__ import annotations

import tempfile

from scripts.land_local_file import main as land_local_file
from vectorless_agentic_search.ingestion.kaggle_client import (
    DATASET_REF,
    download_dataset,
    fetch_dataset_info,
)


def main() -> None:
    info = fetch_dataset_info(DATASET_REF)
    print(f"Dataset {info.ref}: {info.size_bytes} bytes, license={info.license_name}")
    with tempfile.TemporaryDirectory() as tmp:
        local_path = download_dataset(DATASET_REF, tmp)
        land_local_file(local_path)


if __name__ == "__main__":
    main()
