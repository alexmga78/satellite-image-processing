"""The job's NDVI tiles read back as a picture of each scene (C).

Notebook 02 draws the demo map with these, and notebook 04 can draw its maps
the same way. They read what process_window wrote, so a local output folder
and the bucket work alike.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor

import numpy as np
import rasterio
from rasterio.enums import Resampling
from rasterio.warp import transform_bounds

from pipeline.ndvi import process


def scene_preview(entry: dict, ndvi_prefix: str, window: int, max_size: int = 1200):
    """One scene's NDVI at a reduced size, put together from its tiles; masked pixels are NaN.

    Returns (picture, step): each step x step block of pixels is averaged into
    one. step is the largest power of 2 that keeps the picture at least
    max_size pixels wide and divides the window, so the tiles still meet
    exactly. window is the one the job ran with: it says how the tiles were cut.
    """
    with rasterio.open(entry["b04"]) as raster:
        width, height = raster.width, raster.height
    step = 1
    while width // (2 * step) >= max_size and window % (2 * step) == 0:
        step *= 2
    picture = np.full((-(-height // step), -(-width // step)), np.nan, dtype=np.float32)

    def read(cell: process.Window):
        col_off, row_off, cell_width, cell_height = cell
        shape = (-(-cell_height // step), -(-cell_width // step))
        with rasterio.open(process.tile_uri(ndvi_prefix, entry["scene_id"], cell)) as tile:
            values = tile.read(1, out_shape=shape, resampling=Resampling.average)
        return row_off // step, col_off // step, values

    # Reading waits on storage more than on the processor, so several tiles at a time.
    with ThreadPoolExecutor(max_workers=8) as pool:
        for row, col, values in pool.map(read, process.window_grid(width, height, window)):
            picture[row : row + values.shape[0], col : col + values.shape[1]] = values
    return picture, step


def footprint(entry: dict) -> dict:
    """The scene's outline as a GeoJSON polygon in longitude and latitude.

    The catalogue's footprint where the manifest kept it (A's "source" key),
    otherwise the bounds of the raster, as for the fixture.
    """
    kept = entry.get("source", {}).get("footprint")
    if kept:
        return kept
    with rasterio.open(entry["b04"]) as raster:
        west, south, east, north = transform_bounds(raster.crs, "EPSG:4326", *raster.bounds)
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "Polygon", "coordinates": [ring]}
