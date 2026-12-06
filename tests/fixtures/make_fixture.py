"""A tiny synthetic Sentinel-2 dataset for the tests and for `make smoke` (B).

    python -m tests.fixtures.make_fixture --out .fixture

It writes four scenes (two tiles, two dates) in the storage layout of
docs/PLAN.md, section 5, with the manifests tier_01.json and tier_04.json:

    <out>/raw/<scene_id>/B04.tif, B08.tif, SCL.tif
    <out>/manifests/tier_01.json, tier_04.json

The files are GeoTIFFs instead of JPEG 2000; the code under test opens
whatever path the manifest names. Every number is chosen so that the right
answer is known in closed form: see expected_stats().

One scene, in 10 m pixels (SIZE x SIZE); the classification layer has half the
resolution:

    columns   0..127                vegetation, class 4
    columns 128..255                bare soil, class 5
    rows   0..31, columns 192..255  cloud, class 9       masked
    rows 240..255                   no data, class 0     masked, band value 0
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import rasterio
from rasterio.transform import from_origin

from pipeline.common import storage

SIZE = 256  # pixels per side at 10 m
HALF = SIZE // 2
CLOUD_ROWS, CLOUD_COLS = 32, 64  # top-right block, inside the soil half
NODATA_ROWS = 16  # bottom strip
BOA_OFFSET = -1000
QUANTIFICATION = 10000
SOIL_RED, SOIL_NIR = 0.25, 0.30
CRS = "EPSG:32635"  # UTM zone 35N, the zone of tile 35TMK


@dataclass(frozen=True)
class SceneSpec:
    scene_id: str
    tile: str
    datetime: str
    west: float  # easting of the upper-left corner, metres
    veg_red: float  # reflectance of the vegetation half
    veg_nir: float


SCENES = (
    SceneSpec("FIXTURE_T35TMK_20260510", "35TMK", "2026-05-10T09:20:31Z", 399960, 0.05, 0.45),
    SceneSpec("FIXTURE_T35TMK_20260719", "35TMK", "2026-07-19T09:20:31Z", 399960, 0.08, 0.32),
    SceneSpec("FIXTURE_T35TLK_20260510", "35TLK", "2026-05-10T09:20:35Z", 299960, 0.06, 0.42),
    SceneSpec("FIXTURE_T35TLK_20260719", "35TLK", "2026-07-19T09:20:35Z", 299960, 0.10, 0.30),
)
NORTH = 5000040.0  # northing of the upper-left corner, metres
TIERS = (1, 4)  # the fixture's manifests: the first scene, and all four


def _dn(reflectance: float) -> int:
    """The digital number that to_reflectance() turns back into this reflectance."""
    return round(reflectance * QUANTIFICATION) - BOA_OFFSET


def scene_arrays(spec: SceneSpec) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """The red band, the near-infrared band (10 m) and the classification layer (20 m)."""
    red = np.empty((SIZE, SIZE), dtype=np.uint16)
    nir = np.empty((SIZE, SIZE), dtype=np.uint16)
    red[:, :HALF], nir[:, :HALF] = _dn(spec.veg_red), _dn(spec.veg_nir)
    red[:, HALF:], nir[:, HALF:] = _dn(SOIL_RED), _dn(SOIL_NIR)
    red[SIZE - NODATA_ROWS :, :] = 0
    nir[SIZE - NODATA_ROWS :, :] = 0

    scl = np.empty((HALF, HALF), dtype=np.uint8)
    scl[:, : HALF // 2] = 4
    scl[:, HALF // 2 :] = 5
    scl[: CLOUD_ROWS // 2, HALF - CLOUD_COLS // 2 :] = 9
    scl[HALF - NODATA_ROWS // 2 :, :] = 0
    return red, nir, scl


def expected_stats(spec: SceneSpec) -> dict:
    """The NDVI statistics of one whole scene, from the layout alone."""
    valid_rows = SIZE - NODATA_ROWS
    n_veg = valid_rows * HALF
    n_soil = valid_rows * HALF - CLOUD_ROWS * CLOUD_COLS
    veg = (spec.veg_nir - spec.veg_red) / (spec.veg_nir + spec.veg_red)
    soil = (SOIL_NIR - SOIL_RED) / (SOIL_NIR + SOIL_RED)
    ndvi_sum = n_veg * veg + n_soil * soil
    return {
        "n_pixels": SIZE * SIZE,
        "n_valid": n_veg + n_soil,
        "ndvi_sum": ndvi_sum,
        "ndvi_mean": ndvi_sum / (n_veg + n_soil),
        "ndvi_min": min(veg, soil),
        "ndvi_max": max(veg, soil),
    }


def _write(path: Path, data: np.ndarray, west: float, pixel: float) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    with rasterio.open(
        path,
        "w",
        driver="GTiff",
        height=data.shape[0],
        width=data.shape[1],
        count=1,
        dtype=data.dtype,
        crs=CRS,
        transform=from_origin(west, NORTH, pixel, pixel),
        nodata=0,
        compress="deflate",
    ) as dataset:
        dataset.write(data, 1)
    return path.stat().st_size


def write_fixture(out: str | Path) -> dict[int, str]:
    """Write the dataset under out and return {tier: manifest path}."""
    out = Path(out).resolve()
    entries = []
    for spec in SCENES:
        red, nir, scl = scene_arrays(spec)
        paths = {
            "b04": Path(storage.raw_uri(out.as_posix(), spec.scene_id, "B04.tif")),
            "b08": Path(storage.raw_uri(out.as_posix(), spec.scene_id, "B08.tif")),
            "scl": Path(storage.raw_uri(out.as_posix(), spec.scene_id, "SCL.tif")),
        }
        size = _write(paths["b04"], red, spec.west, 10.0)
        size += _write(paths["b08"], nir, spec.west, 10.0)
        size += _write(paths["scl"], scl, spec.west, 20.0)
        entries.append(
            {
                "scene_id": spec.scene_id,
                "tile": spec.tile,
                "datetime": spec.datetime,
                "cloud_cover": round(100 * CLOUD_ROWS * CLOUD_COLS / (SIZE * SIZE), 3),
                "b04": paths["b04"].as_posix(),
                "b08": paths["b08"].as_posix(),
                "scl": paths["scl"].as_posix(),
                "boa_offset": BOA_OFFSET,
                "bytes": size,
            }
        )
    tiers = {tier: entries[:tier] for tier in TIERS}
    written = storage.write_manifests(out.as_posix(), tiers)
    return dict(zip(sorted(tiers), written))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m tests.fixtures.make_fixture",
        description="Write the synthetic test dataset.",
    )
    parser.add_argument("--out", default=".fixture", help="folder to write under")
    args = parser.parse_args(argv)
    for tier, path in write_fixture(args.out).items():
        print(f"fixture: tier {tier} -> {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
