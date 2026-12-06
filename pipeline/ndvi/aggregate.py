"""From per-window statistics to per-tile results, with Spark DataFrames (C · sprint 1).

Plan: docs/PLAN.md, section 6 (card C) and section 14, step 6. This is the
stage that shuffles data between nodes, which the benchmarks want to see.

tests/test_ndvi.py holds the acceptance test: make it pass, then delete its
xfail mark.
"""

from __future__ import annotations

# One row per (tile, date) of the time series. A reads it in notebook 04.
TIME_SERIES_FIELDS = (
    "tile",
    "date",  # "YYYY-MM-DD", the first ten characters of the scene datetime
    "n_scenes",
    "n_pixels",
    "n_valid",
    "ndvi_mean",  # sum(ndvi_sum) / sum(n_valid): weighted by valid pixels, not a mean of means
    "valid_fraction",  # n_valid / n_pixels
)


def time_series(stats):
    """Per-tile NDVI time series from the statistics DataFrame.

    stats has the columns of process.STATS_FIELDS. Return a DataFrame with the
    columns of TIME_SERIES_FIELDS, one row per (tile, date), sorted by both.
    """
    raise NotImplementedError("C · sprint 1: pipeline.ndvi.aggregate.time_series")


def monthly_max(stats):
    """Optional, only if the day allows: monthly maximum-NDVI composites per tile."""
    raise NotImplementedError("C · optional: pipeline.ndvi.aggregate.monthly_max")
