"""NDVI for one window of one scene (C · sprint 1).

Plan: docs/PLAN.md, section 6 (card C) and section 14 (processing steps).

Two layers
    to_reflectance, cloud_mask, ndvi, window_grid    pure functions on numbers and arrays
    tile_uri                                         where the tile of a window goes
    process_window                                   reads one window, writes one tile,
                                                     returns one statistics row

process_window is the function Spark runs on the executors, once per
(scene, window) task, so it must be importable there and must not need the
project settings. rasterio opens local paths and gs:// URIs alike.
"""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

import numpy as np
import rasterio
from rasterio import windows
from rasterio.io import MemoryFile

from pipeline.common import storage
from pipeline.common.timing import timed

# Scene classification classes that are masked: no data, saturated or defective,
# cloud shadow, cloud medium probability, cloud high probability, thin cirrus.
MASKED_SCL_CLASSES = (0, 1, 3, 8, 9, 10)

# reflectance = (DN + boa_offset) / QUANTIFICATION; a DN of NODATA_DN is no data.
QUANTIFICATION = 10000.0
NODATA_DN = 0

# One statistics row per (scene, window). Sums and counts, not means, so that
# rows add up exactly to scene and tile statistics.
STATS_FIELDS = (
    "scene_id",
    "tile",
    "datetime",
    "col_off",  # window position and size in 10 m pixels
    "row_off",
    "width",
    "height",
    "n_pixels",  # width * height
    "n_valid",  # pixels left after the mask
    "ndvi_sum",  # over the valid pixels; 0.0 when there are none
    "ndvi_min",  # None when there is no valid pixel
    "ndvi_max",  # None when there is no valid pixel
    "t_read_s",
    "t_compute_s",
    "t_write_s",
)

# A window is (col_off, row_off, width, height) in 10 m pixels.
Window = tuple[int, int, int, int]

# How an NDVI tile is stored: float32 with NaN as no data, compressed with
# deflate. Predictor 3 is the one made for floating-point values.
TILE_PROFILE = {
    "driver": "GTiff",
    "count": 1,
    "dtype": "float32",
    "nodata": np.nan,
    "compress": "deflate",
    "predictor": 3,
    "tiled": True,
    "blockxsize": 256,
    "blockysize": 256,
}


def to_reflectance(dn, boa_offset: float, quantification: float = QUANTIFICATION):
    """Digital numbers to surface reflectance: (DN + boa_offset) / quantification.

    Returns float32. A DN of NODATA_DN becomes NaN. boa_offset comes from the
    manifest entry and is never hard-coded. Convert to float before adding it:
    the bands are unsigned integers and the offset is negative.
    """
    dn = np.asarray(dn)
    # In uint16, 500 - 1000 would wrap around to 65,036 instead of giving -500.
    reflectance = (dn.astype(np.float32) + np.float32(boa_offset)) / np.float32(quantification)
    reflectance[dn == NODATA_DN] = np.nan
    return reflectance


def cloud_mask(scl, classes: Sequence[int] = MASKED_SCL_CLASSES):
    """Boolean array, True where the scene classification says to drop the pixel."""
    return np.isin(scl, classes)


def ndvi(red, nir):
    """(nir - red) / (nir + red) as float32; NaN unless both reflectances are above 0.

    A reflectance at or below 0 is not a measurement. The atmospheric correction
    leaves dark pixels, water most of all, slightly below 0, and their NDVI
    would leave [-1, 1]: on a real 2048 px window it ran from -33 to 47. With
    both bands above 0 the result stays strictly inside (-1, 1), and the sum is
    never 0.
    """
    red = np.asarray(red, dtype=np.float32)
    nir = np.asarray(nir, dtype=np.float32)
    measured = (red > 0) & (nir > 0)  # False where an input is NaN, too
    # The pixels that are not measured may divide by 0; they become NaN anyway.
    with np.errstate(divide="ignore", invalid="ignore"):
        result = (nir - red) / (nir + red)
    result[~measured] = np.nan
    return result


def window_grid(width: int, height: int, window: int) -> list[Window]:
    """Cut a width x height raster into windows of at most window x window pixels.

    The windows cover the raster exactly once, row by row; the last ones in each
    direction are smaller. A 10,980 px scene gives 9 windows at 4096, 36 at
    2048, 121 at 1024 and 484 at 512. The window size must be even, so that the
    20 m classification layer lines up with the 10 m bands.
    """
    if window <= 0 or window % 2:
        raise ValueError(f"the window must be a positive even number of pixels, got {window}")
    if width <= 0 or height <= 0:
        raise ValueError(f"the raster must have a positive size, got {width} x {height}")
    return [
        (col_off, row_off, min(window, width - col_off), min(window, height - row_off))
        for row_off in range(0, height, window)
        for col_off in range(0, width, window)
    ]


def tile_uri(out_prefix: str, scene_id: str, window: Window) -> str:
    """Where the NDVI tile of one window goes: <out_prefix>/<scene_id>_<row_off>_<col_off>.tif."""
    col_off, row_off = window[0], window[1]
    return storage.join(out_prefix, f"{scene_id}_{row_off}_{col_off}.tif")


def process_window(entry: dict, window: Window, out_prefix: str) -> dict:
    """Process one window of one scene and return its statistics row.

    entry        one manifest entry (contracts.MANIFEST_FIELDS)
    window       (col_off, row_off, width, height) in 10 m pixels
    out_prefix   where the NDVI tiles of this run go: storage.ndvi_prefix(root, run_id)

    Steps: read the window of b04 and b08, and of scl at half the offsets and
    sizes, repeated 2 x 2 up to 10 m; convert to reflectance; mask; compute
    NDVI; write it as <out_prefix>/<scene_id>_<row_off>_<col_off>.tif with the
    window's georeferencing and NaN as no data; return a row with every key of
    STATS_FIELDS. Time the three phases with pipeline.common.timing.timed.
    """
    window = tuple(int(value) for value in window)  # plain ints, also when Spark sends others
    col_off, row_off, width, height = window
    timings: dict[str, float] = {}

    with timed(timings, "t_read_s"):
        red_dn, transform, crs = _read(entry["b04"], window)
        nir_dn, _, _ = _read(entry["b08"], window)
        scl = _read_scl_at_10m(entry["scl"], window)

    with timed(timings, "t_compute_s"):
        red = to_reflectance(red_dn, entry["boa_offset"])
        nir = to_reflectance(nir_dn, entry["boa_offset"])
        values = ndvi(red, nir)
        values[cloud_mask(scl)] = np.nan
        valid = values[~np.isnan(values)]

    with timed(timings, "t_write_s"):
        _write_tile(tile_uri(out_prefix, entry["scene_id"], window), values, transform, crs)

    return {
        "scene_id": entry["scene_id"],
        "tile": entry["tile"],
        "datetime": entry["datetime"],
        "col_off": col_off,
        "row_off": row_off,
        "width": width,
        "height": height,
        "n_pixels": width * height,
        "n_valid": int(valid.size),
        "ndvi_sum": float(valid.sum(dtype=np.float64)),
        "ndvi_min": float(valid.min()) if valid.size else None,
        "ndvi_max": float(valid.max()) if valid.size else None,
        "t_read_s": timings["t_read_s"],
        "t_compute_s": timings["t_compute_s"],
        "t_write_s": timings["t_write_s"],
    }


def _read(uri: str, window: Window):
    """One window of the first band of a raster, with that window's transform and CRS."""
    col_off, row_off, width, height = window
    area = windows.Window(col_off, row_off, width, height)
    with rasterio.open(uri) as source:
        return source.read(1, window=area), source.window_transform(area), source.crs


def _read_scl_at_10m(uri: str, window: Window):
    """The classification layer under a 10 m window.

    Its pixels are 20 m, so read the window at half the offsets and sizes, then
    repeat every pixel 2 x 2.
    """
    col_off, row_off, width, height = window
    half = (col_off // 2, row_off // 2, (width + 1) // 2, (height + 1) // 2)
    scl, _, _ = _read(uri, half)
    return scl.repeat(2, axis=0).repeat(2, axis=1)[:height, :width]


def _write_tile(uri: str, values, transform, crs) -> None:
    """Write an NDVI array as a GeoTIFF, to a local path or a gs:// URI.

    A GeoTIFF is written with random access, which a bucket object does not
    allow, so the file is built in memory and its bytes are stored afterwards.
    """
    height, width = values.shape
    with MemoryFile() as memory:
        with memory.open(
            width=width, height=height, crs=crs, transform=transform, **TILE_PROFILE
        ) as tile:
            tile.write(values, 1)
        data = memory.read()
    if storage.is_remote(uri):
        # storage.py writes text only; its bucket client takes bytes as well.
        storage._blob(uri).upload_from_string(data, content_type="image/tiff")
    else:
        path = Path(uri)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
