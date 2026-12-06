"""Find the scenes and write the four tier manifests (A · sprint 1).

    python -m pipeline.data.search              search, select, write the manifests to the bucket
    python -m pipeline.data.search --out DIR    write them under a local folder instead
    python -m pipeline.data.search --dry-run    print the selection, write nothing

Plan: docs/PLAN.md, section 6 (card A) and section 14 (Copernicus access facts).

Flow
    search_scenes()             catalogue query -> one candidate entry per scene   (network)
    select_clearest()           the clearest scenes of every tile                  (pure)
    build_tiers()               nested tiers of 1, 4, 16 and 64 scenes             (pure)
    storage.write_manifests()   checks the contract, writes manifests/tier_NN.json (built)

Every entry follows contracts.MANIFEST_FIELDS (see EXAMPLE_MANIFEST_ENTRY).
Its b04, b08 and scl fields are the paths in OUR storage, built with
storage.raw_uri(), where ingest.py puts the files. Keep the Copernicus source
paths in an extra key such as "source" so that ingest.py can find them; readers
ignore extra keys. Fill "bytes" and "boa_offset" here if the catalogue gives
them, otherwise let ingest.py complete the manifests after the copy.

tests/test_data.py holds the acceptance tests: make them pass, then delete
their xfail marks.
"""

from __future__ import annotations

import argparse
from collections.abc import Sequence

from pipeline.common.cli import run_main
from pipeline.common.contracts import TIERS


def search_scenes(cfg: dict) -> list[dict]:
    """Query the catalogue and return one candidate entry per scene.

    Everything comes from the "data" section of config/project.yaml: stac_url,
    collection, tiles, date_start, date_end and max_cloud_cover. The search
    needs no key. Filter by tile and cloud cover on the server where the
    catalogue allows it, and return more candidates than select_clearest keeps.
    """
    raise NotImplementedError("A · sprint 1: pipeline.data.search.search_scenes")


def select_clearest(candidates: list[dict], per_tile: int) -> list[dict]:
    """Keep the per_tile scenes with the lowest cloud cover of every tile.

    Ties go to the earlier datetime, so every run makes the same choice. The
    result is sorted by tile, then by datetime.
    """
    raise NotImplementedError("A · sprint 1: pipeline.data.search.select_clearest")


def build_tiers(scenes: list[dict], tiers: Sequence[int] = TIERS) -> dict[int, list[dict]]:
    """Cut the selected scenes into nested tiers: {1: [...], 4: [...], 16: [...], 64: [...]}.

    Tier N holds exactly N scenes and contains every smaller tier; the largest
    tier is all the scenes. Make the choice deterministic, and keep the small
    tiers meaningful on their own. contracts.validate_nested_tiers() must
    accept the result.
    """
    raise NotImplementedError("A · sprint 1: pipeline.data.search.build_tiers")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.data.search",
        description="Search Copernicus and write the tier manifests.",
    )
    parser.add_argument(
        "--out",
        default=None,
        help="storage root to write the manifests under; default: the bucket of the settings",
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="print the selection and write nothing"
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Load the settings, run the flow above and report what was written."""
    build_parser().parse_args(argv)
    raise NotImplementedError("A · sprint 1: pipeline.data.search.main")


if __name__ == "__main__":
    run_main(main)
