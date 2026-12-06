# Datasets

Owner: A (George). This file is a deliverable: it must let a reader find every Sentinel-2 product the project used.

All data is open data from the [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/): Sentinel-2 Level-2A, collection `sentinel-2-l2a`.

## Query

To fill in during sprint 1: the exact catalogue query, so that anyone can repeat it.

| Setting | Value |
| --- | --- |
| Catalogue | `https://stac.dataspace.copernicus.eu/v1` |
| Collection | `sentinel-2-l2a` |
| Tiles | 35TMK and three neighbours (to fill in) |
| Dates | 2026-04-01 to 2026-09-30 |
| Cloud cover | At most 20% |
| Selection | The 16 clearest scenes of each tile |

## Tiers

| Tier | Scenes | Size of the staged files | Manifest |
| --- | --- | --- | --- |
| 1 | 1 | to fill in | `manifests/tier_01.json` |
| 4 | 4 | to fill in | `manifests/tier_04.json` |
| 16 | 16 | to fill in | `manifests/tier_16.json` |
| 64 | 64 | to fill in | `manifests/tier_64.json` |

Only bands B04 and B08 (10 m), the scene classification layer (20 m) and the product metadata are staged.

## Scenes

One row per scene, with a link that works. Generate this table from the 64-scene manifest instead of typing it.

| Scene | Tile | Date | Cloud cover | Smallest tier | Link |
| --- | --- | --- | --- | --- | --- |
| to fill in | | | | | |
