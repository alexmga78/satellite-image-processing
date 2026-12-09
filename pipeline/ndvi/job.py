"""The Spark job: a manifest in; NDVI tiles, statistics and a run record out (C · sprint 1).

The interface is frozen (docs/PLAN.md, section 5):

    python -m pipeline.ndvi.job --manifest <path> --window <px> --out <path> --run-id <id>

--out is the storage root: the bucket ("gs://<bucket>") or a local folder.
Under it the job writes

    outputs/<run_id>/ndvi/     one GeoTIFF per (scene, window)    storage.ndvi_prefix
    outputs/<run_id>/stats/    Parquet, one row per task           storage.stats_prefix
    outputs/<run_id>/series/   Parquet, one row per (tile, date)   series_prefix
    results/<run_id>.json      the run record                      storage.write_run_record

Rules
  - No Spark setting is set in this file. Executors, cores and memory arrive
    as submit properties; read them back from the Spark configuration for the
    run record (spark.executor.instances, spark.executor.cores).
  - The cluster facts of the run record arrive the same way, under the names in
    contracts.SUBMIT_PROPERTIES; a local run has none and uses SUBMIT_DEFAULTS.
  - Do not read config/project.yaml here: on the cluster the package is a zip
    without it.
  - Every run is a fresh Spark application: cache nothing between runs.
  - Without a master set, Spark runs in local mode, which is what `make smoke`
    and the tests use.
"""

from __future__ import annotations

import argparse
import functools
import time

import rasterio

from pipeline.common import contracts, storage
from pipeline.common.cli import run_main
from pipeline.common.timing import timed
from pipeline.ndvi import aggregate, process

# The statistics rows as Spark DDL, in the order of process.STATS_FIELDS. Spark
# is given the types rather than left to guess them from the first rows:
# guessing would run those tasks an extra time, and ndvi_min and ndvi_max are
# null for a window without a valid pixel, which leaves nothing to guess from.
STATS_SCHEMA = (
    "scene_id string, tile string, datetime string, "
    "col_off bigint, row_off bigint, width bigint, height bigint, n_pixels bigint, n_valid bigint, "
    "ndvi_sum double, ndvi_min double, ndvi_max double, "
    "t_read_s double, t_compute_s double, t_write_s double"
)


def series_prefix(root: str, run_id: str) -> str:
    """Where the job writes the time series: next to the statistics."""
    return storage.join(storage.output_prefix(root, run_id), "series")


def run(manifest: str, window: int, out: str, run_id: str) -> dict:
    """Run the whole job and return the run record, which is also written under out.

    1. Read the manifest. The raster size comes from the first scene's b04
       header, so the fixture works too.
    2. Cut every scene into windows with process.window_grid: one Spark task
       per (scene, window), each in its own partition.
    3. Each task runs process.process_window, which writes its NDVI tile and
       returns a statistics row; the rows are written as Parquet.
    4. aggregate.time_series() on those statistics, written as Parquet next
       to them. That stage, the one with the shuffle, is t_aggregate_s.
    5. The run record, with t_read_s, t_compute_s and t_write_s summed over
       the tasks. It is written whatever happens: when a step raises, with
       status "failed", and the error then goes on to the caller.

    Use SparkSession.builder.getOrCreate() and leave the session open: main()
    stops it, and the tests pass their own.
    """
    # Imported here, as in aggregate.py, so that the tests without Spark run without pyspark.
    from pyspark.sql import SparkSession
    from pyspark.sql import functions as F

    started = time.perf_counter()
    spark = SparkSession.builder.getOrCreate()
    record = _new_record(spark, manifest, window, run_id)
    try:
        entries = storage.read_manifest(manifest)
        record["n_scenes"] = len(entries)
        record["input_bytes"] = sum(entry["bytes"] for entry in entries)

        width, height = _raster_size(entries[0]["b04"])
        tasks = [(e, w) for e in entries for w in process.window_grid(width, height, window)]
        record["n_tasks"] = len(tasks)

        task_rows = spark.sparkContext.parallelize(tasks, len(tasks)).map(
            functools.partial(_process, out_prefix=storage.ndvi_prefix(out, run_id))
        )
        stats_uri = storage.stats_prefix(out, run_id)
        # One Parquet file, not one per task. repartition rather than coalesce:
        # coalesce would run every window inside that one task.
        stats = spark.createDataFrame(task_rows, STATS_SCHEMA).repartition(1)
        stats.write.mode("overwrite").parquet(stats_uri)

        # From here on the statistics come from the file: using the DataFrame
        # above again would run every window again.
        stats = spark.read.parquet(stats_uri)
        timings: dict[str, float] = {}
        with timed(timings, "t_aggregate_s"):
            series = aggregate.time_series(stats)
            series.write.mode("overwrite").parquet(series_prefix(out, run_id))
        record["t_aggregate_s"] = timings["t_aggregate_s"]

        phases = ("t_read_s", "t_compute_s", "t_write_s")
        record.update(stats.agg(*(F.sum(name).alias(name) for name in phases)).first().asDict())
        record["status"] = "ok"
    finally:
        record["t_total_s"] = time.perf_counter() - started
        storage.write_run_record(out, record)
    return record


def _new_record(spark, manifest: str, window: int, run_id: str) -> dict:
    """The run record before the job has done anything, with status "failed".

    The steps of run() fill it in as they finish, so a record written after a
    failure holds whatever was known by then.
    """
    conf = spark.sparkContext.getConf()
    facts = {
        name: conf.get(key, contracts.SUBMIT_DEFAULTS[name])
        for name, key in contracts.SUBMIT_PROPERTIES.items()
    }
    executors, executor_cores = _executor_layout(spark)
    return {
        "run_id": run_id,
        "git_commit": facts["git_commit"],
        "manifest": manifest,
        "n_scenes": 0,
        "input_bytes": 0,
        "workers": int(facts["workers"]),
        "executors": executors,
        "executor_cores": executor_cores,
        "window": window,
        "n_tasks": 0,
        "machine_type": facts["machine_type"],
        "region": facts["region"],
        "image_version": facts["image_version"],
        "t_total_s": 0.0,
        "t_read_s": 0.0,
        "t_compute_s": 0.0,
        "t_write_s": 0.0,
        "t_aggregate_s": 0.0,
        "status": "failed",
    }


def _executor_layout(spark) -> tuple[int, int]:
    """Executors and cores per executor, as the submit command set them.

    A local run sets neither: it has one executor, the driver, with one core
    for each local thread.
    """
    context = spark.sparkContext
    if context.master.startswith("local"):
        return 1, context.defaultParallelism
    conf = context.getConf()
    executors = int(conf.get("spark.executor.instances", "0"))
    return executors, int(conf.get("spark.executor.cores", "1"))


def _raster_size(uri: str) -> tuple[int, int]:
    """Width and height in pixels, from the header of a raster."""
    with rasterio.open(uri) as raster:
        return raster.width, raster.height


def _process(task: tuple[dict, process.Window], out_prefix: str) -> tuple:
    """One Spark task: process one window and return its statistics in STATS_SCHEMA order."""
    entry, window = task
    row = process.process_window(entry, window, out_prefix)
    return tuple(row[name] for name in process.STATS_FIELDS)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.ndvi.job",
        description="Compute NDVI for every scene of a manifest with Spark.",
    )
    parser.add_argument("--manifest", required=True, help="manifest path or gs:// URI")
    parser.add_argument(
        "--window", required=True, type=int, help="window edge in 10 m pixels; even"
    )
    parser.add_argument(
        "--out", required=True, help="storage root: gs://<bucket> or a local folder"
    )
    parser.add_argument("--run-id", required=True, help="names the outputs and the run record")
    return parser


def main(argv: list[str] | None = None) -> int:
    """Parse the arguments and call run(); return 0 when the status is "ok"."""
    args = build_parser().parse_args(argv)
    try:
        record = run(args.manifest, args.window, args.out, args.run_id)
    finally:
        _stop_spark()
    print(
        f"run {record['run_id']}: {record['n_tasks']} tasks over {record['n_scenes']} scenes"
        f" in {record['t_total_s']:.1f} s, status {record['status']}"
    )
    return 0 if record["status"] == "ok" else 1


def _stop_spark() -> None:
    from pyspark.sql import SparkSession

    session = SparkSession.getActiveSession()
    if session is not None:
        session.stop()


if __name__ == "__main__":
    run_main(main)
