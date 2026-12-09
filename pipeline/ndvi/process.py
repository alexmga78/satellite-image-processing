"""NDVI for one window of one scene (C · sprint 1).

Plan: docs/PLAN.md, section 6 (card C) and section 14 (processing steps).

Two layers
    to_reflectance, cloud_mask, ndvi, window_grid    pure functions on numbers and arrays
    process_window                                   reads one window, writes one tile,
                                                     returns one statistics row

process_window is the function Spark runs on the executors, once per
(scene, window) task, so it must be importable there and must not need the
project settings. rasterio opens local paths and gs:// URIs alike.

tests/test_ndvi.py holds the acceptance tests: make them pass, then delete
their xfail marks.
"""

from __future__ import annotations

from collections.abc import Sequence

import numpy as np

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
    """(nir - red) / (nir + red) as float32; NaN where the sum is 0 or an input is NaN."""
    red = np.asarray(red, dtype=np.float32)
    nir = np.asarray(nir, dtype=np.float32)
    total = nir + red
    # A zero sum gives 0/0 or x/0; NaN marks them both, so the warnings add nothing.
    with np.errstate(divide="ignore", invalid="ignore"):
        result = (nir - red) / total
    result[total == 0] = np.nan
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
    raise NotImplementedError("C · sprint 1: pipeline.ndvi.process.process_window")
