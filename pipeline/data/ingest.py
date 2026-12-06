"""Copy the scenes of a manifest from Copernicus into our storage, once (A · sprint 1).

    python -m pipeline.data.ingest --tier 64              stage every file the manifest names
    python -m pipeline.data.ingest --tier 4 --streams 8   experiment E4 varies the streams
    python -m pipeline.data.ingest --verify               what `make data-verify` runs

Plan: docs/PLAN.md, section 6 (card A) and section 14 (Copernicus access facts).

Rules
  - Per scene, copy B04, B08, SCL and MTD_MSIL2A.xml to raw/<scene_id>/ (storage.raw_uri).
  - Outside experiment E4, use at most data.max_parallel_streams copies at once:
    Copernicus gives one account 4 connections.
  - Stream from the Copernicus S3 endpoint straight into our storage; never
    through a full local copy.
  - Skip a file that is already there with the right size, so a rerun resumes.
  - Read BOA_ADD_OFFSET from MTD_MSIL2A.xml, then complete "boa_offset" and
    "bytes" in the manifests (storage.write_manifests).

Keys: CDSE_S3_ACCESS_KEY and CDSE_S3_SECRET_KEY from .env; config.load_config()
puts them in os.environ. Endpoint and bucket: data.s3_endpoint and
data.s3_bucket in config/project.yaml.

tests/test_data.py holds the acceptance tests: make them pass, then delete
their xfail marks.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from pipeline.common.cli import run_main
from pipeline.common.contracts import TIERS


def ingest(manifest: list[dict], root: str, streams: int = 4) -> dict:
    """Copy every file the manifest needs into <root>/raw/ and return a summary.

    The summary is what experiment E4 records:
    {"files": n, "copied": n, "skipped": n, "bytes": n, "seconds": t, "streams": streams}.
    Save each E4 summary as benchmarks/results/e4/streams-<n>-run-<k>.json; they
    are not run records, so they stay out of benchmarks/results/ itself.
    """
    raise NotImplementedError("A · sprint 1: pipeline.data.ingest.ingest")


def verify(root: str, tiers: Sequence[int] = TIERS) -> list[str]:
    """Return every problem found under <root>; an empty list means the data is ready.

    For each tier: the manifest exists and passes the contract
    (storage.read_manifest), every b04, b08 and scl path exists
    (storage.exists), and the tiers are nested (contracts.validate_nested_tiers).
    It works on a local root too, which is how the test runs it on the fixture.
    """
    raise NotImplementedError("A · sprint 1: pipeline.data.ingest.verify")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.data.ingest",
        description="Stage the scenes of a tier in our storage, or verify what is there.",
    )
    parser.add_argument(
        "--tier", type=int, choices=TIERS, default=TIERS[-1], help="manifest to stage (default: 64)"
    )
    parser.add_argument(
        "--streams",
        type=int,
        default=None,
        help="parallel copies; default: data.max_parallel_streams",
    )
    parser.add_argument(
        "--root", default=None, help="storage root; default: the bucket of the settings"
    )
    parser.add_argument(
        "--verify", action="store_true", help="check all tiers instead of copying anything"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Stage one tier and print the summary, or with --verify print the problems.

    Return 0 when everything is fine and 1 when verify() found problems.
    """
    build_parser().parse_args(argv)
    raise NotImplementedError("A · sprint 1: pipeline.data.ingest.main")


if __name__ == "__main__":
    run_main(main)
