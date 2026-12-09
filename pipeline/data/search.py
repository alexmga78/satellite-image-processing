"""Find the scenes and write the four tier manifests (A · sprint 1).

    python -m pipeline.data.search              search, select, write the manifests to the bucket
    python -m pipeline.data.search --out DIR    write them under a local folder instead
    python -m pipeline.data.search --dry-run    print the selection, write nothing

Plan: docs/PLAN.md, section 6 (card A) and section 14 (Copernicus access facts).

Flow
    search_scenes()             catalogue query -> one candidate entry per scene   (network)
    select_clearest()           the clearest scenes of every tile                  (pure)
    build_tiers()               nested tiers of 1, 4, 16 and 64 scenes             (pure)
    storage.write_manifests()   checks the contract, writes manifests/tier_NN.json

Rules
  - The catalogue filters by tile, dates and cloud cover; the search needs no key.
  - A scene must cover its tile: at most data.max_nodata percent of it without
    data. Where a satellite pass only grazes a tile, the scene is mostly empty,
    yet its cloud cover (measured on the few pixels it has) reads near 0, so a
    choice by cloud cover alone would take exactly those scenes.
  - One product per acquisition: if a scene was processed twice, the newest wins.
  - "bytes" comes from the catalogue's file sizes. "boa_offset" here follows the
    processing baseline (-1000 from 04.00 on, 0 before) and "boa_offset_from"
    says so; ingest.py replaces both with what each product's MTD_MSIL2A.xml says.
  - Extra keys, which readers ignore: "nodata", "boa_offset_from" and "source"
    (the catalogue item, orbit, footprint, quicklook, and the Copernicus path,
    size and checksum of every file that ingest.py copies).
  - Manifests are written once. A rerun that selects the same scenes writes
    nothing, so it never undoes what ingest.py completed; a rerun that selects
    other scenes stops unless --force is given.

tests/test_data.py holds the acceptance tests.
"""

from __future__ import annotations

import argparse
import sys
from collections import defaultdict
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

from pipeline.common import config, storage
from pipeline.common.cli import run_main
from pipeline.common.contracts import TIERS

# The file names in our storage, and the catalogue asset each one comes from.
SOURCE_ASSETS = {
    "B04.jp2": "B04_10m",
    "B08.jp2": "B08_10m",
    "SCL.jp2": "SCL_20m",
    "MTD_MSIL2A.xml": "product_metadata",
}
RASTERS = ("B04.jp2", "B08.jp2", "SCL.jp2")  # what the contract's "bytes" adds up

# From processing baseline 04.00 (January 2022) on, L2A digital numbers carry an
# offset: reflectance = (DN + BOA_ADD_OFFSET) / 10000, with BOA_ADD_OFFSET = -1000.
OFFSET_BASELINE = (4, 0)
BASELINE_OFFSET = -1000

PROVISIONAL = "processing baseline"  # boa_offset_from until ingest.py reads the metadata


# --- Catalogue -----------------------------------------------------------------


def _open_catalogue(url: str):
    """The STAC client; a function of its own so that the tests can replace it."""
    from pystac_client import Client

    return Client.open(url)


def search_scenes(cfg: dict, root: str | None = None, counts: dict | None = None) -> list[dict]:
    """Query the catalogue and return one candidate entry per scene.

    Everything comes from the "data" section of config/project.yaml: stac_url,
    collection, tiles, date_start, date_end, max_cloud_cover and max_nodata. The
    b04, b08 and scl paths point under root, the bucket by default. Prints one
    line per tile to stderr: how many scenes the catalogue had and how many are kept;
    a counts dict, if given, receives the same numbers by tile.
    """
    data = config.get(cfg, "data")
    root = root or storage.bucket_root(cfg)
    max_nodata = float(data["max_nodata"])
    catalogue = _open_catalogue(data["stac_url"])
    window = f"{data['date_start']}T00:00:00Z/{data['date_end']}T23:59:59Z"

    candidates: list[dict] = []
    for tile in data["tiles"]:
        found = catalogue.search(
            collections=[data["collection"]],
            datetime=window,
            filter={
                "op": "and",
                "args": [
                    {"op": "=", "args": [{"property": "grid:code"}, f"MGRS-{tile}"]},
                    {"op": "<=", "args": [{"property": "eo:cloud_cover"}, data["max_cloud_cover"]]},
                ],
            },
            filter_lang="cql2-json",
            limit=100,
        )
        entries = [scene_entry(item, root) for item in found.items_as_dicts()]
        covering = [entry for entry in entries if entry["nodata"] <= max_nodata]
        kept = newest_per_acquisition(covering)
        print(
            f"search: {tile}: {len(entries)} scenes with at most {data['max_cloud_cover']}% cloud, "
            f"{len(entries) - len(covering)} dropped for more than {max_nodata:g}% no data, "
            f"{len(covering) - len(kept)} older duplicates dropped, {len(kept)} candidates",
            file=sys.stderr,
        )
        if counts is not None:
            counts[tile] = {
                "found": len(entries),
                "partial": len(entries) - len(covering),
                "duplicates": len(covering) - len(kept),
                "candidates": len(kept),
            }
        candidates += kept
    return candidates


def scene_entry(item: dict, root: str) -> dict:
    """Turn one catalogue item (a STAC item as a dict) into a manifest entry."""
    scene_id = item["id"]
    props = item["properties"]
    files = {}
    for name, asset_key in SOURCE_ASSETS.items():
        asset = item.get("assets", {}).get(asset_key)
        if not asset or not asset.get("href", "").startswith("s3://") or "file:size" not in asset:
            raise ValueError(f"{scene_id}: the catalogue gives no S3 path and size for {asset_key}")
        files[name] = {
            "href": asset["href"],
            "bytes": int(asset["file:size"]),
            "checksum": asset.get("file:checksum"),
        }
    nodata = props.get("statistics", {}).get("nodata")
    if nodata is None:
        raise ValueError(f"{scene_id}: the catalogue gives no no-data percentage")
    baseline = str(props["processing:version"])
    self_link = next(
        (link["href"] for link in item.get("links", []) if link["rel"] == "self"), None
    )
    return {
        "scene_id": scene_id,
        "tile": str(props["grid:code"]).removeprefix("MGRS-"),
        "datetime": utc_second(props["datetime"]),
        "cloud_cover": float(props["eo:cloud_cover"]),
        "b04": storage.raw_uri(root, scene_id, "B04.jp2"),
        "b08": storage.raw_uri(root, scene_id, "B08.jp2"),
        "scl": storage.raw_uri(root, scene_id, "SCL.jp2"),
        "boa_offset": offset_for_baseline(baseline),
        "bytes": sum(files[name]["bytes"] for name in RASTERS),
        "nodata": float(nodata),
        "boa_offset_from": f"{PROVISIONAL} {baseline}",
        "source": {
            "item": self_link,
            "platform": props.get("platform"),
            "relative_orbit": props.get("sat:relative_orbit"),
            "processing_baseline": baseline,
            "footprint": item.get("geometry"),
            "quicklook": item.get("assets", {}).get("thumbnail", {}).get("href"),
            "files": files,
        },
    }


def utc_second(stamp: str) -> str:
    """ "2026-09-28T09:13:31.024000Z" -> "2026-09-28T09:13:31Z", the contract's form."""
    moment = datetime.fromisoformat(stamp)
    if moment.utcoffset() is None or moment.utcoffset().total_seconds() != 0:
        raise ValueError(f"not a UTC time: {stamp}")
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def offset_for_baseline(baseline: str) -> int:
    """The BOA_ADD_OFFSET that a processing baseline such as "05.12" implies."""
    major, _, minor = baseline.partition(".")
    return BASELINE_OFFSET if (int(major), int(minor or 0)) >= OFFSET_BASELINE else 0


def newest_per_acquisition(entries: list[dict]) -> list[dict]:
    """Keep one entry per (tile, acquisition time): the newest processing.

    A product's name ends with its processing time, so for one baseline the
    larger scene_id is the newer product.
    """
    best: dict[tuple[str, str], dict] = {}
    for entry in entries:
        key = (entry["tile"], entry["datetime"])
        rank = (_baseline_key(entry), entry["scene_id"])
        if key not in best or rank > (_baseline_key(best[key]), best[key]["scene_id"]):
            best[key] = entry
    return sorted(best.values(), key=lambda e: (e["tile"], e["datetime"], e["scene_id"]))


def _baseline_key(entry: dict) -> tuple[int, int]:
    major, _, minor = str(entry.get("source", {}).get("processing_baseline", "0.0")).partition(".")
    return int(major), int(minor or 0)


# --- Selection and tiers --------------------------------------------------------


def _clearest_first(scene: dict) -> tuple:
    return scene["cloud_cover"], scene["datetime"], scene["scene_id"]


def _by_tile_and_date(scene: dict) -> tuple:
    return scene["tile"], scene["datetime"], scene["scene_id"]


def select_clearest(candidates: list[dict], per_tile: int) -> list[dict]:
    """Keep the per_tile scenes with the lowest cloud cover of every tile.

    Ties go to the earlier datetime, so every run makes the same choice. The
    result is sorted by tile, then by datetime. A tile with fewer candidates
    keeps them all; main() refuses a selection that comes up short.
    """
    by_tile: dict[str, list[dict]] = defaultdict(list)
    for scene in candidates:
        by_tile[scene["tile"]].append(scene)
    chosen = []
    for scenes in by_tile.values():
        chosen += sorted(scenes, key=_clearest_first)[:per_tile]
    return sorted(chosen, key=_by_tile_and_date)


def _days(scene: dict) -> float:
    return datetime.fromisoformat(scene["datetime"]).timestamp() / 86400


def _gap(scene: dict, taken: list[dict]) -> float:
    """Days between a scene and the nearest scene already taken."""
    return min(abs(_days(scene) - _days(other)) for other in taken)


def spread_in_time(scenes: list[dict]) -> list[dict]:
    """Order one tile's scenes so that every prefix spreads across the season.

    The clearest scene comes first. Each next one is the scene farthest in time
    from those already taken (farthest-first traversal); ties go to the clearer,
    then the earlier scene.
    """
    remaining = sorted(scenes, key=_clearest_first)
    order = remaining[:1]
    remaining = remaining[1:]
    while remaining:
        best = min(remaining, key=lambda scene: (-_gap(scene, order), *_clearest_first(scene)))
        order.append(best)
        remaining.remove(best)
    return order


def build_tiers(
    scenes: list[dict],
    tiers: Sequence[int] = TIERS,
    tile_order: Sequence[str] | None = None,
) -> dict[int, list[dict]]:
    """Cut the selected scenes into nested tiers: {1: [...], 4: [...], 16: [...], 64: [...]}.

    Tier N holds exactly N scenes and contains every smaller tier; the largest
    tier is all the scenes. The tiles take turns, each giving its scenes in the
    order of spread_in_time(), so with four tiles of 16 scenes:

        tier  1   the clearest scene of the first tile
        tier  4   the clearest scene of every tile: the whole area once
        tier 16   four scenes of every tile, spread over the season
        tier 64   everything

    tile_order names the first tile and the turn order (config data.tiles); the
    tiles it leaves out follow in name order. Each tier is sorted by tile, then date.
    """
    sizes = sorted(tiers)
    if len(scenes) != sizes[-1]:
        raise ValueError(
            f"the largest tier needs {sizes[-1]} scenes, the selection has {len(scenes)}"
        )
    by_tile: dict[str, list[dict]] = defaultdict(list)
    for scene in scenes:
        by_tile[scene["tile"]].append(scene)
    queues = {tile: spread_in_time(group) for tile, group in by_tile.items()}
    preferred = [tile for tile in (tile_order or []) if tile in queues]
    turns = preferred + sorted(tile for tile in queues if tile not in preferred)

    ranking: list[dict] = []
    while len(ranking) < len(scenes):
        for tile in turns:
            if queues[tile]:
                ranking.append(queues[tile].pop(0))
    return {size: sorted(ranking[:size], key=_by_tile_and_date) for size in sizes}


def smallest_tiers(tiers: dict[int, list[dict]]) -> dict[str, int]:
    """For every scene, the smallest tier that holds it."""
    smallest: dict[str, int] = {}
    for size in sorted(tiers, reverse=True):
        for entry in tiers[size]:
            smallest[entry["scene_id"]] = size
    return smallest


# --- Command line ---------------------------------------------------------------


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
    parser.add_argument(
        "--force",
        action="store_true",
        help="replace manifests that already hold a different selection",
    )
    return parser


def _print_selection(tiers: dict[int, list[dict]]) -> None:
    smallest = smallest_tiers(tiers)
    print(f"{'tile':6} {'date':10} {'cloud%':>6} {'nodata%':>7} {'orbit':>5} {'tier':>4}  scene")
    for entry in tiers[max(tiers)]:
        print(
            f"{entry['tile']:6} {entry['datetime'][:10]} {entry['cloud_cover']:6.2f} "
            f"{entry.get('nodata', 0):7.2f} {entry.get('source', {}).get('relative_orbit', ''):>5} "
            f"{smallest[entry['scene_id']]:4d}  {entry['scene_id']}"
        )


def _stored_selection(root: str, sizes: Sequence[int]) -> dict[int, list[str]]:
    """The scene IDs of the manifests already under root, by tier."""
    stored = {}
    for size in sizes:
        uri = storage.manifest_uri(root, size)
        if storage.exists(uri):
            stored[size] = sorted(entry["scene_id"] for entry in storage.read_json(uri))
    return stored


def main(argv: list[str] | None = None) -> int:
    """Load the settings, run the flow above and report what was written."""
    args = build_parser().parse_args(argv)
    cfg = config.load_config()
    data = config.get(cfg, "data")
    root = Path(args.out).resolve().as_posix() if args.out else storage.bucket_root(cfg)
    per_tile = int(data["scenes_per_tile"])

    selected = select_clearest(search_scenes(cfg, root), per_tile)
    counts = {tile: sum(scene["tile"] == tile for scene in selected) for tile in data["tiles"]}
    short = {tile: count for tile, count in counts.items() if count < per_tile}
    if short:
        print(
            f"search: too few usable scenes, {per_tile} needed per tile: {short}", file=sys.stderr
        )
        return 1
    tiers = build_tiers(selected, data["tiers"], tile_order=data["tiles"])
    _print_selection(tiers)
    if args.dry_run:
        return 0

    wanted = {size: sorted(entry["scene_id"] for entry in tiers[size]) for size in tiers}
    stored = _stored_selection(root, sorted(tiers))
    if stored == wanted:
        print(f"search: the manifests under {root} already hold this selection; nothing written")
        return 0
    if stored and not args.force:
        print(
            f"search: the manifests under {root} hold a different selection; "
            "rerun with --force to replace them (the staged data and results then no longer match)",
            file=sys.stderr,
        )
        return 1
    for uri in storage.write_manifests(root, tiers):
        print(f"search: wrote {uri}")
    return 0


if __name__ == "__main__":
    run_main(main)
