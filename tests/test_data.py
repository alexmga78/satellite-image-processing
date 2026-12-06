"""pipeline.data: scene selection, tiers, verification (A).

The tests marked TODO_A are the acceptance tests of sprint 1. They show up as
"xfailed" while the function is a stub. When you build it, delete the mark:
the test must then pass.
"""

from __future__ import annotations

import pytest

from pipeline.common import contracts, storage
from pipeline.data import ingest, search
from tests.fixtures import make_fixture

TODO_A = pytest.mark.xfail(
    raises=NotImplementedError, reason="A · sprint 1: build it, then delete this mark"
)

TILES = ("35TLK", "35TMJ", "35TMK", "35TNK")


def _candidates(per_tile: int = 20) -> list[dict]:
    """Made-up catalogue results: per_tile scenes for each of four tiles."""
    scenes = []
    for t, tile in enumerate(TILES):
        for d in range(per_tile):
            scene_id = f"S2_T{tile}_D{d:02d}"
            scenes.append(
                {
                    "scene_id": scene_id,
                    "tile": tile,
                    "datetime": f"2026-{4 + d // 5:02d}-{1 + 5 * (d % 5):02d}T09:20:00Z",
                    "cloud_cover": float((7 * d + 3 * t) % 20),
                    "b04": storage.raw_uri("gs://bucket", scene_id, "B04.jp2"),
                    "b08": storage.raw_uri("gs://bucket", scene_id, "B08.jp2"),
                    "scl": storage.raw_uri("gs://bucket", scene_id, "SCL.jp2"),
                    "boa_offset": -1000,
                    "bytes": 250_000_000,
                }
            )
    return scenes


def test_command_lines_parse():
    args = search.build_parser().parse_args(["--dry-run"])
    assert args.dry_run and args.out is None

    args = ingest.build_parser().parse_args([])
    assert (args.tier, args.streams, args.verify) == (64, None, False)
    args = ingest.build_parser().parse_args(["--tier", "4", "--streams", "8"])
    assert (args.tier, args.streams) == (4, 8)
    assert ingest.build_parser().parse_args(["--verify"]).verify
    with pytest.raises(SystemExit):
        ingest.build_parser().parse_args(["--tier", "5"])


def test_made_up_candidates_follow_the_contract():
    contracts.validate_manifest(_candidates())


@TODO_A
def test_select_clearest_keeps_the_clearest_scenes_of_every_tile():
    candidates = _candidates()
    selected = search.select_clearest(candidates, per_tile=16)

    assert len(selected) == 64
    chosen = {scene["scene_id"] for scene in selected}
    for tile in TILES:
        kept = [s["cloud_cover"] for s in selected if s["tile"] == tile]
        dropped = [
            s["cloud_cover"]
            for s in candidates
            if s["tile"] == tile and s["scene_id"] not in chosen
        ]
        assert len(kept) == 16 and len(dropped) == 4
        assert max(kept) <= min(dropped)
    assert selected == sorted(selected, key=lambda s: (s["tile"], s["datetime"]))
    assert search.select_clearest(list(reversed(candidates)), per_tile=16) == selected


@TODO_A
def test_build_tiers_is_nested_and_deterministic():
    scenes = search.select_clearest(_candidates(), per_tile=16)
    tiers = search.build_tiers(scenes)

    assert sorted(tiers) == [1, 4, 16, 64]
    for entries in tiers.values():
        contracts.validate_manifest(entries)
    contracts.validate_nested_tiers(tiers)
    assert {s["scene_id"] for s in tiers[64]} == {s["scene_id"] for s in scenes}
    assert search.build_tiers(list(reversed(scenes))) == tiers


@TODO_A
def test_verify_accepts_the_fixture_and_names_a_missing_file(tmp_path):
    make_fixture.write_fixture(tmp_path)
    assert ingest.verify(tmp_path.as_posix(), tiers=(1, 4)) == []

    entry = storage.read_manifest(storage.manifest_uri(tmp_path, 4))[2]
    (tmp_path / "raw" / entry["scene_id"] / "B08.tif").unlink()
    problems = ingest.verify(tmp_path.as_posix(), tiers=(1, 4))
    assert problems and any(entry["scene_id"] in problem for problem in problems)

    (tmp_path / "manifests" / "tier_01.json").unlink()
    assert any(
        "tier_01.json" in problem for problem in ingest.verify(tmp_path.as_posix(), tiers=(1, 4))
    )
