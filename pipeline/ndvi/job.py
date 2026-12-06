"""The Spark job: a manifest in; NDVI tiles, statistics and a run record out (C · sprint 1).

The interface is frozen (docs/PLAN.md, section 5):

    python -m pipeline.ndvi.job --manifest <path> --window <px> --out <path> --run-id <id>

--out is the storage root: the bucket ("gs://<bucket>") or a local folder.
Under it the job writes

    outputs/<run_id>/ndvi/     one GeoTIFF per (scene, window)    storage.ndvi_prefix
    outputs/<run_id>/stats/    Parquet, one row per task           storage.stats_prefix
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

tests/test_ndvi.py holds the acceptance tests: make them pass, then delete
their xfail marks.
"""

from __future__ import annotations

import argparse

from pipeline.common.cli import run_main


def run(manifest: str, window: int, out: str, run_id: str) -> dict:
    """Run the whole job and return the run record, which is also written under out.

    1. Read the manifest (storage.read_manifest).
    2. Build the (entry, window) tasks with process.window_grid; take the
       raster size from the first scene's b04 header, so the fixture works too.
    3. Run process.process_window over the tasks, one task per partition, and
       write the statistics rows as Parquet.
    4. aggregate.time_series() on the statistics; time it as t_aggregate_s.
    5. Fill every field of contracts.RUN_RECORD_FIELDS; t_read_s, t_compute_s
       and t_write_s are sums over the statistics rows. Write it with
       storage.write_run_record. If the job fails, still write a record with
       status "failed", then raise.

    Use SparkSession.builder.getOrCreate() and leave the session open: main()
    stops it, and the tests pass their own.
    """
    raise NotImplementedError("C · sprint 1: pipeline.ndvi.job.run")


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
    record = run(args.manifest, args.window, args.out, args.run_id)
    # C · sprint 1: stop the Spark session here, once run() creates one.
    return 0 if record["status"] == "ok" else 1


if __name__ == "__main__":
    run_main(main)
