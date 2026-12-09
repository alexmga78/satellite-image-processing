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

    The mean is the sum of NDVI over the sum of valid pixels. A mean of the
    window means would give a window with 10 valid pixels the same weight as
    one with 10,000. A (tile, date) with no valid pixel at all, fully cloudy,
    has no mean: ndvi_mean is null.
    """
    # Imported here, as conftest.py does, so that the tests without Spark run without pyspark.
    from pyspark.sql import functions as F

    per_date = stats.groupBy("tile", F.substring("datetime", 1, 10).alias("date")).agg(
        # The size of the set of scene ids rather than count_distinct, which would
        # add a second shuffle, keyed by scene. A date has only a scene or two.
        F.size(F.collect_set("scene_id")).alias("n_scenes"),
        F.sum("n_pixels").alias("n_pixels"),
        F.sum("n_valid").alias("n_valid"),
        F.sum("ndvi_sum").alias("ndvi_sum"),
    )
    return per_date.select(
        "tile",
        "date",
        "n_scenes",
        "n_pixels",
        "n_valid",
        F.when(F.col("n_valid") > 0, F.col("ndvi_sum") / F.col("n_valid")).alias("ndvi_mean"),
        (F.col("n_valid") / F.col("n_pixels")).alias("valid_fraction"),
    ).orderBy("tile", "date")


def monthly_max(stats):
    """Optional, only if the day allows: monthly maximum-NDVI composites per tile."""
    raise NotImplementedError("C · optional: pipeline.ndvi.aggregate.monthly_max")
