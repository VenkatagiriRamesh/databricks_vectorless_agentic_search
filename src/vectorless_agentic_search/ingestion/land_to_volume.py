"""Uploads a local file into the project's UC Volume."""
from __future__ import annotations

import os

from databricks.sdk import WorkspaceClient


def upload_to_volume(local_path: str, catalog: str, schema: str, client: WorkspaceClient | None = None) -> str:
    w = client or WorkspaceClient()
    filename = os.path.basename(local_path)
    volume_path = f"/Volumes/{catalog}/{schema}/raw_files/{filename}"
    with open(local_path, "rb") as f:
        w.files.upload(volume_path, f, overwrite=True)
    return volume_path
