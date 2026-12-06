"""Paths in the storage layout (docs/PLAN.md, section 5) and small read/write helpers.

A "root" is the bucket ("gs://<bucket>") or a local folder with the same
layout. The fixture and `make smoke` use a local root, so the same code runs
with and without the cloud.

    <root>/
    ├── raw/<scene_id>/         B04.jp2, B08.jp2, SCL.jp2, MTD_MSIL2A.xml
    ├── manifests/              tier_01.json to tier_64.json, one per tier
    ├── outputs/<run_id>/       ndvi/ (GeoTIFF tiles), stats/ (Parquet)
    ├── results/<run_id>.json   one run record per run
    └── code/                   job files uploaded by make submit

Local paths work today. The gs:// branch uses google-cloud-storage and has not
run against a real bucket yet: B checks it on day 0 (see infra/doctor.sh).
Besides contracts.py, this module needs only the standard library until a
gs:// path is used, so the Spark job can import it on the cluster.
"""

from __future__ import annotations

import functools
import json
import os
from pathlib import Path
from typing import Any

from pipeline.common import contracts

RAW_FILES = ("B04.jp2", "B08.jp2", "SCL.jp2", "MTD_MSIL2A.xml")


# --- Paths ---------------------------------------------------------------------


def join(root: str | os.PathLike, *parts: str) -> str:
    """Join with "/", which suits gs:// URIs and local paths alike."""
    return "/".join([str(root).rstrip("/"), *[str(part).strip("/") for part in parts]])


def bucket_root(cfg: dict[str, Any]) -> str:
    """The bucket of the project settings as a root: "gs://<bucket>"."""
    from pipeline.common import config

    name = str(config.require(cfg, "gcp.bucket"))
    return "gs://" + name.removeprefix("gs://").strip("/")


def raw_uri(root: str | os.PathLike, scene_id: str, name: str) -> str:
    """One staged file of a scene; name is one of RAW_FILES."""
    return join(root, "raw", scene_id, name)


def manifest_uri(root: str | os.PathLike, tier: int) -> str:
    return join(root, "manifests", f"tier_{int(tier):02d}.json")


def output_prefix(root: str | os.PathLike, run_id: str) -> str:
    return join(root, "outputs", run_id)


def ndvi_prefix(root: str | os.PathLike, run_id: str) -> str:
    return join(root, "outputs", run_id, "ndvi")


def stats_prefix(root: str | os.PathLike, run_id: str) -> str:
    return join(root, "outputs", run_id, "stats")


def result_uri(root: str | os.PathLike, run_id: str) -> str:
    return join(root, "results", f"{run_id}.json")


def code_prefix(root: str | os.PathLike) -> str:
    return join(root, "code")


# --- Reading and writing -------------------------------------------------------


def is_remote(uri: str | os.PathLike) -> bool:
    return str(uri).startswith("gs://")


@functools.lru_cache(maxsize=1)
def _client():
    # Imported here so that local work needs neither the package nor a cloud login.
    from google.cloud import storage as gcs

    return gcs.Client(project=os.environ.get("GCP_PROJECT_ID") or None)


def _blob(uri: str):
    bucket, _, key = uri[len("gs://") :].partition("/")
    return _client().bucket(bucket).blob(key)


def exists(uri: str | os.PathLike) -> bool:
    if is_remote(uri):
        return _blob(str(uri)).exists()
    return Path(uri).exists()


def read_text(uri: str | os.PathLike) -> str:
    if is_remote(uri):
        return _blob(str(uri)).download_as_text(encoding="utf-8")
    return Path(uri).read_text(encoding="utf-8")


def write_text(uri: str | os.PathLike, text: str, content_type: str = "text/plain") -> None:
    if is_remote(uri):
        _blob(str(uri)).upload_from_string(text, content_type=content_type)
        return
    path = Path(uri)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def read_json(uri: str | os.PathLike) -> Any:
    return json.loads(read_text(uri))


def write_json(uri: str | os.PathLike, data: Any) -> None:
    write_text(uri, json.dumps(data, indent=2) + "\n", content_type="application/json")


# --- Contract files: checked on the way in and on the way out ---------------------


def read_manifest(uri: str | os.PathLike) -> list[dict]:
    """Read a manifest and check it against the contract."""
    return contracts.validate_manifest(read_json(uri))


def write_manifests(root: str | os.PathLike, tiers: dict[int, list[dict]]) -> list[str]:
    """Check the tiers, write <root>/manifests/tier_NN.json for each, return the paths."""
    for entries in tiers.values():
        contracts.validate_manifest(entries)
    contracts.validate_nested_tiers(tiers)
    written = []
    for tier in sorted(tiers):
        uri = manifest_uri(root, tier)
        write_json(uri, tiers[tier])
        written.append(uri)
    return written


def read_run_record(uri: str | os.PathLike) -> dict:
    """Read a run record and check it against the contract."""
    return contracts.validate_run_record(read_json(uri))


def write_run_record(root: str | os.PathLike, record: dict) -> str:
    """Check a run record, write it to <root>/results/<run_id>.json, return the path."""
    contracts.validate_run_record(record)
    uri = result_uri(root, record["run_id"])
    write_json(uri, record)
    return uri
