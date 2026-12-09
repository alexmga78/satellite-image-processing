"""Write DATASETS.md from the tier manifests (A · sprint 1).

    python -m pipeline.data.datasets                 the manifests in the bucket
    python -m pipeline.data.datasets --root DIR      the manifests under a local root
    python -m pipeline.data.datasets --offline       without asking the catalogue for its counts

DATASETS.md is a deliverable: it must let a reader find every Sentinel-2 product
the project used and repeat the search. Its scene table comes from the manifests,
never from typing. Unless --offline, the catalogue is searched again (it needs no
key) for the per-tile counts of the selection section; a search that no longer
picks the scenes of the manifests is reported, because the manifests are the record.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date

from pipeline.common import config, storage
from pipeline.common.cli import run_main
from pipeline.data import search

OUT = config.ROOT / "DATASETS.md"
TILE_NAMES = {"35TMK": "Bucharest", "35TLK": "west", "35TMJ": "south", "35TNK": "east"}


def _gigabytes(nbytes: int) -> str:
    return f"{nbytes / 1e9:.2f} GB"


def query_body(data: dict, tile: str) -> dict:
    """The exact STAC search request that search.py sends for one tile."""
    return {
        "collections": [data["collection"]],
        "datetime": f"{data['date_start']}T00:00:00Z/{data['date_end']}T23:59:59Z",
        "filter-lang": "cql2-json",
        "filter": {
            "op": "and",
            "args": [
                {"op": "=", "args": [{"property": "grid:code"}, f"MGRS-{tile}"]},
                {"op": "<=", "args": [{"property": "eo:cloud_cover"}, data["max_cloud_cover"]]},
            ],
        },
        "limit": 100,
    }


def render(
    tiers: dict[int, list[dict]], data: dict, generated: str, counts: dict | None = None
) -> str:
    """The text of DATASETS.md."""
    largest = tiers[max(tiers)]
    smallest = search.smallest_tiers(tiers)
    tiles = list(data["tiles"])
    named = ", ".join(
        f"{tile} ({TILE_NAMES[tile]})" if tile in TILE_NAMES else tile for tile in tiles
    )
    years = sorted({entry["datetime"][:4] for entry in largest})
    lines = [
        "# Datasets",
        "",
        (
            f"Owner: A (George). Generated on {generated} by `python -m pipeline.data.datasets` from the "
            "four tier manifests; change the generator, not this file."
        ),
        "",
        (
            "All data is open data from the [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/): "
            f"Sentinel-2 Level-2A, collection `{data['collection']}`. Any figure made from it must say "
            f'"Contains modified Copernicus Sentinel data {", ".join(years)}".'
        ),
        "",
        "## Query",
        "",
        "| Setting | Value |",
        "| --- | --- |",
        f"| Catalogue | `{data['stac_url']}` (STAC API; searching needs no account) |",
        f"| Collection | `{data['collection']}` |",
        f"| Tiles | {named} |",
        f"| Dates | {data['date_start']} to {data['date_end']}, UTC |",
        f"| Cloud cover | At most {data['max_cloud_cover']}% (`eo:cloud_cover`, filtered by the catalogue) |",
        f"| Coverage | At most {data['max_nodata']}% of the tile without data (`statistics.nodata`) |",
        f"| Selection | The {data['scenes_per_tile']} clearest scenes of each tile |",
        "",
        f"The request for one tile, here {tiles[0]}; the others differ only in the tile:",
        "",
        "```sh",
        f"curl -s -X POST {data['stac_url']}/search -H 'Content-Type: application/json' \\",
        f"  -d '{json.dumps(query_body(data, tiles[0]))}'",
        "```",
        "",
        "`python -m pipeline.data.search --dry-run` repeats the whole search and prints the selection.",
        "",
        "## How the scenes were chosen",
        "",
        (
            "1. The catalogue returns every Level-2A scene of the tile in the date range with at most "
            f"{data['max_cloud_cover']}% cloud."
        ),
        (
            f"2. Scenes with more than {data['max_nodata']}% of the tile without data are dropped. Three "
            "satellite passes cross 35TMK, and two of them only graze it: their scenes are 85% to 97% empty, "
            "yet report almost no cloud, because cloud cover is measured on the pixels that exist. Chosen by "
            "cloud cover alone, they would fill the dataset. In this area a scene is either at most 2% empty "
            "or at least 8%, so the limit separates the two cleanly."
        ),
        "3. If one acquisition was processed twice, the newest product is kept.",
        (
            f"4. The {data['scenes_per_tile']} scenes with the least cloud are kept per tile; a tie goes to "
            "the earlier date."
        ),
        (
            "5. The tiers are nested. The tiles take turns, each giving first its clearest scene, then the "
            "scene farthest in time from those it already gave. So tier 1 is the clearest scene of "
            f"{tiles[0]}, tier 4 is the clearest scene of every tile, tier 16 is four scenes of every tile "
            "spread over the season, and tier 64 is everything."
        ),
        "",
    ]
    if counts:
        lines += [
            "| Tile | Scenes found | Dropped: partial | Dropped: older duplicate | Candidates | Kept |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for tile in tiles:
            c = counts.get(tile, {})
            kept = sum(entry["tile"] == tile for entry in largest)
            lines.append(
                f"| {tile} | {c.get('found', '')} | {c.get('partial', '')} | "
                f"{c.get('duplicates', '')} | {c.get('candidates', '')} | {kept} |"
            )
        lines.append("")

    lines += [
        "## Tiers",
        "",
        (
            "Sizes are those of the staged rasters, B04 + B08 + SCL; each scene's MTD_MSIL2A.xml adds "
            "about 55 kB. Manifests live under `manifests/` in the bucket."
        ),
        "",
        "| Tier | Scenes | Scenes per tile | Size | Manifest |",
        "| --- | ---: | --- | ---: | --- |",
    ]
    for size in sorted(tiers):
        per_tile = ", ".join(
            f"{tile} {sum(entry['tile'] == tile for entry in tiers[size])}" for tile in tiles
        )
        total = sum(entry["bytes"] for entry in tiers[size])
        lines.append(
            f"| {size} | {len(tiers[size])} | {per_tile} | {_gigabytes(total)} | "
            f"`manifests/tier_{size:02d}.json` |"
        )

    lines += [
        "",
        (
            "Only bands B04 (red) and B08 (near infrared) at 10 m, the scene classification layer (SCL) "
            "at 20 m and the product metadata are staged."
        ),
        "",
        "## Scenes",
        "",
        (
            "One row per scene, sorted by tile and date. The link is the scene's catalogue record, which "
            "opens without an account and lists every file of the product with its S3 path."
        ),
        "",
        "| Scene | Tile | Date | Cloud cover | No data | Smallest tier | Link |",
        "| --- | --- | --- | ---: | ---: | ---: | --- |",
    ]
    for entry in largest:
        link = entry.get("source", {}).get("item") or ""
        nodata = entry.get("nodata")
        lines.append(
            f"| {entry['scene_id']} | {entry['tile']} | {entry['datetime'][:10]} | "
            f"{entry['cloud_cover']:.2f}% | {'' if nodata is None else f'{nodata:.2f}%'} | "
            f"{smallest[entry['scene_id']]} | {f'[catalogue]({link})' if link else ''} |"
        )
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.data.datasets", description="Write DATASETS.md from the manifests."
    )
    parser.add_argument("--root", default=None, help="storage root; default: the bucket")
    parser.add_argument("--offline", action="store_true", help="skip the catalogue counts")
    args = parser.parse_args(argv)

    cfg = config.load_config()
    data = config.get(cfg, "data")
    root = args.root or storage.bucket_root(cfg)
    tiers = {
        size: storage.read_manifest(storage.manifest_uri(root, size)) for size in data["tiers"]
    }

    counts = None
    if not args.offline:
        counts = {}
        again = search.select_clearest(
            search.search_scenes(cfg, root, counts), data["scenes_per_tile"]
        )
        stored = {entry["scene_id"] for entry in tiers[max(tiers)]}
        if {entry["scene_id"] for entry in again} != stored:
            print(
                "datasets: the catalogue would now pick other scenes than the manifests hold; "
                "the page describes the manifests",
                file=sys.stderr,
            )
    OUT.write_text(render(tiers, data, date.today().isoformat(), counts), encoding="utf-8")
    print(f"datasets: wrote {OUT.relative_to(config.ROOT)} with {len(tiers[max(tiers)])} scenes")
    return 0


if __name__ == "__main__":
    run_main(main)
