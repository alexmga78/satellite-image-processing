# Datasets

Owner: A (George). Generated on 2026-12-09 by `python -m pipeline.data.datasets` from the four tier manifests; change the generator, not this file.

All data is open data from the [Copernicus Data Space Ecosystem](https://dataspace.copernicus.eu/): Sentinel-2 Level-2A, collection `sentinel-2-l2a`. Any figure made from it must say "Contains modified Copernicus Sentinel data 2026".

## Query

| Setting | Value |
| --- | --- |
| Catalogue | `https://stac.dataspace.copernicus.eu/v1` (STAC API; searching needs no account) |
| Collection | `sentinel-2-l2a` |
| Tiles | 35TMK (Bucharest), 35TLK (west), 35TMJ (south), 35TNK (east) |
| Dates | 2026-04-01 to 2026-09-30, UTC |
| Cloud cover | At most 20% (`eo:cloud_cover`, filtered by the catalogue) |
| Coverage | At most 5% of the tile without data (`statistics.nodata`) |
| Selection | The 16 clearest scenes of each tile |

The request for one tile, here 35TMK; the others differ only in the tile:

```sh
curl -s -X POST https://stac.dataspace.copernicus.eu/v1/search -H 'Content-Type: application/json' \
  -d '{"collections": ["sentinel-2-l2a"], "datetime": "2026-04-01T00:00:00Z/2026-09-30T23:59:59Z", "filter-lang": "cql2-json", "filter": {"op": "and", "args": [{"op": "=", "args": [{"property": "grid:code"}, "MGRS-35TMK"]}, {"op": "<=", "args": [{"property": "eo:cloud_cover"}, 20]}]}, "limit": 100}'
```

`python -m pipeline.data.search --dry-run` repeats the whole search and prints the selection.

## How the scenes were chosen

1. The catalogue returns every Level-2A scene of the tile in the date range with at most 20% cloud.
2. Scenes with more than 5% of the tile without data are dropped. Three satellite passes cross 35TMK, and two of them only graze it: their scenes are 85% to 97% empty, yet report almost no cloud, because cloud cover is measured on the pixels that exist. Chosen by cloud cover alone, they would fill the dataset. In this area a scene is either at most 2% empty or at least 8%, so the limit separates the two cleanly.
3. If one acquisition was processed twice, the newest product is kept.
4. The 16 scenes with the least cloud are kept per tile; a tie goes to the earlier date.
5. The tiers are nested. The tiles take turns, each giving first its clearest scene, then the scene farthest in time from those it already gave. So tier 1 is the clearest scene of 35TMK, tier 4 is the clearest scene of every tile, tier 16 is four scenes of every tile spread over the season, and tier 64 is everything.

| Tile | Scenes found | Dropped: partial | Dropped: older duplicate | Candidates | Kept |
| --- | ---: | ---: | ---: | ---: | ---: |
| 35TMK | 74 | 53 | 0 | 21 | 16 |
| 35TLK | 45 | 22 | 0 | 23 | 16 |
| 35TMJ | 80 | 60 | 0 | 20 | 16 |
| 35TNK | 62 | 37 | 0 | 25 | 16 |

## Tiers

Sizes are those of the staged rasters, B04 + B08 + SCL; each scene's MTD_MSIL2A.xml adds about 55 kB. Manifests live under `manifests/` in the bucket.

| Tier | Scenes | Scenes per tile | Size | Manifest |
| --- | ---: | --- | ---: | --- |
| 1 | 1 | 35TMK 1, 35TLK 0, 35TMJ 0, 35TNK 0 | 0.26 GB | `manifests/tier_01.json` |
| 4 | 4 | 35TMK 1, 35TLK 1, 35TMJ 1, 35TNK 1 | 1.00 GB | `manifests/tier_04.json` |
| 16 | 16 | 35TMK 4, 35TLK 4, 35TMJ 4, 35TNK 4 | 3.98 GB | `manifests/tier_16.json` |
| 64 | 64 | 35TMK 16, 35TLK 16, 35TMJ 16, 35TNK 16 | 15.96 GB | `manifests/tier_64.json` |

Only bands B04 (red) and B08 (near infrared) at 10 m, the scene classification layer (SCL) at 20 m and the product metadata are staged.

## Scenes

One row per scene, sorted by tile and date. The link is the scene's catalogue record, which opens without an account and lists every file of the product with its S3 path.

| Scene | Tile | Date | Cloud cover | No data | Smallest tier | Link |
| --- | --- | --- | ---: | ---: | ---: | --- |
| S2B_MSIL2A_20260527T092019_N0512_R093_T35TLK_20260527T114151 | 35TLK | 2026-05-27 | 0.05% | 1.35% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260527T092019_N0512_R093_T35TLK_20260527T114151) |
| S2B_MSIL2A_20260626T092029_N0512_R093_T35TLK_20260626T114154 | 35TLK | 2026-06-26 | 0.69% | 1.50% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260626T092029_N0512_R093_T35TLK_20260626T114154) |
| S2C_MSIL2A_20260711T092031_N0512_R093_T35TLK_20260711T125414 | 35TLK | 2026-07-11 | 0.33% | 1.70% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260711T092031_N0512_R093_T35TLK_20260711T125414) |
| S2B_MSIL2A_20260726T092029_N0512_R093_T35TLK_20260726T114212 | 35TLK | 2026-07-26 | 0.90% | 1.71% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260726T092029_N0512_R093_T35TLK_20260726T114212) |
| S2C_MSIL2A_20260731T092031_N0512_R093_T35TLK_20260731T124714 | 35TLK | 2026-07-31 | 0.00% | 1.83% | 4 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260731T092031_N0512_R093_T35TLK_20260731T124714) |
| S2A_MSIL2A_20260802T092051_N0512_R093_T35TLK_20260802T155719 | 35TLK | 2026-08-02 | 3.42% | 1.64% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260802T092051_N0512_R093_T35TLK_20260802T155719) |
| S2B_MSIL2A_20260805T092029_N0512_R093_T35TLK_20260805T114234 | 35TLK | 2026-08-05 | 1.75% | 1.65% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260805T092029_N0512_R093_T35TLK_20260805T114234) |
| S2A_MSIL2A_20260812T092231_N0512_R093_T35TLK_20260812T141454 | 35TLK | 2026-08-12 | 2.17% | 1.57% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260812T092231_N0512_R093_T35TLK_20260812T141454) |
| S2B_MSIL2A_20260815T092029_N0512_R093_T35TLK_20260820T124910 | 35TLK | 2026-08-15 | 5.64% | 1.50% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260815T092029_N0512_R093_T35TLK_20260820T124910) |
| S2C_MSIL2A_20260820T092031_N0512_R093_T35TLK_20260820T124608 | 35TLK | 2026-08-20 | 0.01% | 1.56% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260820T092031_N0512_R093_T35TLK_20260820T124608) |
| S2A_MSIL2A_20260822T092041_N0512_R093_T35TLK_20260822T155803 | 35TLK | 2026-08-22 | 0.00% | 1.54% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260822T092041_N0512_R093_T35TLK_20260822T155803) |
| S2B_MSIL2A_20260825T092029_N0512_R093_T35TLK_20260825T114156 | 35TLK | 2026-08-25 | 4.29% | 1.50% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260825T092029_N0512_R093_T35TLK_20260825T114156) |
| S2A_MSIL2A_20260901T092231_N0512_R093_T35TLK_20260901T160320 | 35TLK | 2026-09-01 | 9.57% | 1.71% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260901T092231_N0512_R093_T35TLK_20260901T160320) |
| S2B_MSIL2A_20260904T092029_N0512_R093_T35TLK_20260904T132141 | 35TLK | 2026-09-04 | 6.24% | 1.71% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260904T092029_N0512_R093_T35TLK_20260904T132141) |
| S2C_MSIL2A_20260909T092031_N0512_R093_T35TLK_20260909T125506 | 35TLK | 2026-09-09 | 0.00% | 1.90% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260909T092031_N0512_R093_T35TLK_20260909T125506) |
| S2B_MSIL2A_20260924T092029_N0513_R093_T35TLK_20260924T133044 | 35TLK | 2026-09-24 | 5.77% | 1.71% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260924T092029_N0513_R093_T35TLK_20260924T133044) |
| S2A_MSIL2A_20260610T091331_N0512_R050_T35TMJ_20260610T142009 | 35TMJ | 2026-06-10 | 0.16% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260610T091331_N0512_R050_T35TMJ_20260610T142009) |
| S2C_MSIL2A_20260618T090551_N0512_R050_T35TMJ_20260618T125010 | 35TMJ | 2026-06-18 | 6.18% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260618T090551_N0512_R050_T35TMJ_20260618T125010) |
| S2A_MSIL2A_20260620T091041_N0512_R050_T35TMJ_20260620T143109 | 35TMJ | 2026-06-20 | 5.64% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260620T091041_N0512_R050_T35TMJ_20260620T143109) |
| S2C_MSIL2A_20260628T090551_N0512_R050_T35TMJ_20260628T124815 | 35TMJ | 2026-06-28 | 0.00% | 0.00% | 4 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260628T090551_N0512_R050_T35TMJ_20260628T124815) |
| S2A_MSIL2A_20260710T091041_N0512_R050_T35TMJ_20260710T142759 | 35TMJ | 2026-07-10 | 1.24% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260710T091041_N0512_R050_T35TMJ_20260710T142759) |
| S2C_MSIL2A_20260718T090601_N0512_R050_T35TMJ_20260718T124353 | 35TMJ | 2026-07-18 | 6.27% | 0.00% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260718T090601_N0512_R050_T35TMJ_20260718T124353) |
| S2C_MSIL2A_20260728T090601_N0512_R050_T35TMJ_20260728T125320 | 35TMJ | 2026-07-28 | 5.91% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260728T090601_N0512_R050_T35TMJ_20260728T125320) |
| S2A_MSIL2A_20260730T091331_N0512_R050_T35TMJ_20260730T140208 | 35TMJ | 2026-07-30 | 0.40% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260730T091331_N0512_R050_T35TMJ_20260730T140208) |
| S2B_MSIL2A_20260802T090559_N0512_R050_T35TMJ_20260802T131119 | 35TMJ | 2026-08-02 | 0.00% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260802T090559_N0512_R050_T35TMJ_20260802T131119) |
| S2A_MSIL2A_20260809T091041_N0512_R050_T35TMJ_20260809T142109 | 35TMJ | 2026-08-09 | 5.37% | 0.00% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260809T091041_N0512_R050_T35TMJ_20260809T142109) |
| S2B_MSIL2A_20260812T090549_N0512_R050_T35TMJ_20260812T113253 | 35TMJ | 2026-08-12 | 0.00% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260812T090549_N0512_R050_T35TMJ_20260812T113253) |
| S2C_MSIL2A_20260817T090551_N0512_R050_T35TMJ_20260817T124254 | 35TMJ | 2026-08-17 | 0.00% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260817T090551_N0512_R050_T35TMJ_20260817T124254) |
| S2B_MSIL2A_20260822T090549_N0512_R050_T35TMJ_20260822T113240 | 35TMJ | 2026-08-22 | 0.00% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260822T090549_N0512_R050_T35TMJ_20260822T113240) |
| S2A_MSIL2A_20260829T091041_N0512_R050_T35TMJ_20260829T160126 | 35TMJ | 2026-08-29 | 0.14% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260829T091041_N0512_R050_T35TMJ_20260829T160126) |
| S2B_MSIL2A_20260911T090549_N0512_R050_T35TMJ_20260911T113151 | 35TMJ | 2026-09-11 | 0.00% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260911T090549_N0512_R050_T35TMJ_20260911T113151) |
| S2A_MSIL2A_20260918T091041_N0512_R050_T35TMJ_20260918T124133 | 35TMJ | 2026-09-18 | 7.41% | 0.00% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260918T091041_N0512_R050_T35TMJ_20260918T124133) |
| S2A_MSIL2A_20260610T091331_N0512_R050_T35TMK_20260610T142009 | 35TMK | 2026-06-10 | 10.95% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260610T091331_N0512_R050_T35TMK_20260610T142009) |
| S2C_MSIL2A_20260618T090551_N0512_R050_T35TMK_20260618T125010 | 35TMK | 2026-06-18 | 9.01% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260618T090551_N0512_R050_T35TMK_20260618T125010) |
| S2A_MSIL2A_20260620T091041_N0512_R050_T35TMK_20260620T143109 | 35TMK | 2026-06-20 | 10.75% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260620T091041_N0512_R050_T35TMK_20260620T143109) |
| S2C_MSIL2A_20260628T090551_N0512_R050_T35TMK_20260628T124815 | 35TMK | 2026-06-28 | 0.00% | 0.00% | 1 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260628T090551_N0512_R050_T35TMK_20260628T124815) |
| S2A_MSIL2A_20260630T091331_N0512_R050_T35TMK_20260630T141910 | 35TMK | 2026-06-30 | 0.23% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260630T091331_N0512_R050_T35TMK_20260630T141910) |
| S2A_MSIL2A_20260710T091041_N0512_R050_T35TMK_20260710T142759 | 35TMK | 2026-07-10 | 2.63% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260710T091041_N0512_R050_T35TMK_20260710T142759) |
| S2C_MSIL2A_20260718T090601_N0512_R050_T35TMK_20260718T124353 | 35TMK | 2026-07-18 | 7.72% | 0.00% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260718T090601_N0512_R050_T35TMK_20260718T124353) |
| S2A_MSIL2A_20260730T091331_N0512_R050_T35TMK_20260730T140208 | 35TMK | 2026-07-30 | 0.00% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260730T091331_N0512_R050_T35TMK_20260730T140208) |
| S2B_MSIL2A_20260802T090559_N0512_R050_T35TMK_20260802T131119 | 35TMK | 2026-08-02 | 0.02% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260802T090559_N0512_R050_T35TMK_20260802T131119) |
| S2B_MSIL2A_20260812T090549_N0512_R050_T35TMK_20260812T113253 | 35TMK | 2026-08-12 | 4.16% | 0.00% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260812T090549_N0512_R050_T35TMK_20260812T113253) |
| S2C_MSIL2A_20260817T090551_N0512_R050_T35TMK_20260817T124254 | 35TMK | 2026-08-17 | 0.00% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260817T090551_N0512_R050_T35TMK_20260817T124254) |
| S2B_MSIL2A_20260822T090549_N0512_R050_T35TMK_20260822T113240 | 35TMK | 2026-08-22 | 0.00% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260822T090549_N0512_R050_T35TMK_20260822T113240) |
| S2A_MSIL2A_20260829T091041_N0512_R050_T35TMK_20260829T160126 | 35TMK | 2026-08-29 | 3.21% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260829T091041_N0512_R050_T35TMK_20260829T160126) |
| S2B_MSIL2A_20260911T090549_N0512_R050_T35TMK_20260911T113151 | 35TMK | 2026-09-11 | 3.49% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260911T090549_N0512_R050_T35TMK_20260911T113151) |
| S2C_MSIL2A_20260916T090611_N0512_R050_T35TMK_20260916T125314 | 35TMK | 2026-09-16 | 8.98% | 0.00% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260916T090611_N0512_R050_T35TMK_20260916T125314) |
| S2A_MSIL2A_20260918T091041_N0512_R050_T35TMK_20260918T124133 | 35TMK | 2026-09-18 | 10.75% | 0.00% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260918T091041_N0512_R050_T35TMK_20260918T124133) |
| S2C_MSIL2A_20260628T090551_N0512_R050_T35TNK_20260628T124815 | 35TNK | 2026-06-28 | 0.00% | 1.37% | 4 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260628T090551_N0512_R050_T35TNK_20260628T124815) |
| S2A_MSIL2A_20260630T091331_N0512_R050_T35TNK_20260630T141910 | 35TNK | 2026-06-30 | 0.30% | 1.26% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260630T091331_N0512_R050_T35TNK_20260630T141910) |
| S2C_MSIL2A_20260708T090551_N0512_R050_T35TNK_20260708T124811 | 35TNK | 2026-07-08 | 5.83% | 1.46% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260708T090551_N0512_R050_T35TNK_20260708T124811) |
| S2A_MSIL2A_20260710T091041_N0512_R050_T35TNK_20260710T142759 | 35TNK | 2026-07-10 | 7.94% | 1.18% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260710T091041_N0512_R050_T35TNK_20260710T142759) |
| S2A_MSIL2A_20260720T091041_N0512_R050_T35TNK_20260720T143412 | 35TNK | 2026-07-20 | 3.78% | 1.37% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260720T091041_N0512_R050_T35TNK_20260720T143412) |
| S2C_MSIL2A_20260728T090601_N0512_R050_T35TNK_20260728T125320 | 35TNK | 2026-07-28 | 5.40% | 1.62% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260728T090601_N0512_R050_T35TNK_20260728T125320) |
| S2A_MSIL2A_20260730T091331_N0512_R050_T35TNK_20260730T140208 | 35TNK | 2026-07-30 | 1.28% | 1.43% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260730T091331_N0512_R050_T35TNK_20260730T140208) |
| S2B_MSIL2A_20260802T090559_N0512_R050_T35TNK_20260802T131119 | 35TNK | 2026-08-02 | 0.12% | 1.55% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260802T090559_N0512_R050_T35TNK_20260802T131119) |
| S2A_MSIL2A_20260809T091041_N0512_R050_T35TNK_20260809T142109 | 35TNK | 2026-08-09 | 1.08% | 1.38% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260809T091041_N0512_R050_T35TNK_20260809T142109) |
| S2B_MSIL2A_20260812T090549_N0512_R050_T35TNK_20260812T113253 | 35TNK | 2026-08-12 | 0.00% | 1.31% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260812T090549_N0512_R050_T35TNK_20260812T113253) |
| S2C_MSIL2A_20260817T090551_N0512_R050_T35TNK_20260817T124254 | 35TNK | 2026-08-17 | 0.00% | 1.39% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2C_MSIL2A_20260817T090551_N0512_R050_T35TNK_20260817T124254) |
| S2B_MSIL2A_20260822T090549_N0512_R050_T35TNK_20260822T113240 | 35TNK | 2026-08-22 | 0.00% | 1.24% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260822T090549_N0512_R050_T35TNK_20260822T113240) |
| S2A_MSIL2A_20260829T091041_N0512_R050_T35TNK_20260829T160126 | 35TNK | 2026-08-29 | 0.02% | 1.43% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260829T091041_N0512_R050_T35TNK_20260829T160126) |
| S2B_MSIL2A_20260901T090549_N0512_R050_T35TNK_20260901T113328 | 35TNK | 2026-09-01 | 4.74% | 1.43% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260901T090549_N0512_R050_T35TNK_20260901T113328) |
| S2B_MSIL2A_20260911T090549_N0512_R050_T35TNK_20260911T113151 | 35TNK | 2026-09-11 | 0.15% | 1.33% | 64 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2B_MSIL2A_20260911T090549_N0512_R050_T35TNK_20260911T113151) |
| S2A_MSIL2A_20260918T091041_N0512_R050_T35TNK_20260918T124133 | 35TNK | 2026-09-18 | 1.02% | 1.52% | 16 | [catalogue](https://stac.dataspace.copernicus.eu/v1/collections/sentinel-2-l2a/items/S2A_MSIL2A_20260918T091041_N0512_R050_T35TNK_20260918T124133) |
