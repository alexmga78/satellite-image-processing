"""A stand-in for the NDVI job that checks the cluster itself.

    SUBMIT_MAIN=infra/cluster_check.py make submit MANIFEST=<uri> WINDOW=2048 EXECUTORS=3 CORES=2

It takes the job's arguments and ends the way the job does, with a run record
at <out>/results/<run_id>.json. So `make submit` can be tried before the job
exists, and the cluster can be checked without it. It reads no scene: the
manifest is only named in the record, and n_scenes and input_bytes are 0.

It prints one line per check and exits with 0 when all of them pass:
  - the packages of infra/init/install_deps.sh import on the driver and on
    every executor, and so does the pipeline package that came as a zip
  - Spark started the executors that were asked for, with dynamic allocation
    off, and every one of them ran tasks
  - each task held the arrays of one window in memory, as a task of the job does
  - the cluster facts for the run record arrived as Spark properties
  - the storage root takes a run record and gives it back
"""

from __future__ import annotations

import importlib
import os
import socket
import time

from pipeline.common import contracts, storage
from pipeline.ndvi.job import build_parser

JOB_MODULES = ("rasterio", "numpy", "google.cloud.storage")
NOTEBOOK_MODULES = ("matplotlib", "folium", "pandas")
TASKS_PER_CORE = 4
EXECUTOR_WAIT_S = 120


def versions(modules: tuple[str, ...]) -> dict[str, str]:
    """Import each module and return its version; a missing one raises ImportError."""
    return {name: getattr(importlib.import_module(name), "__version__", "?") for name in modules}


def probe(window: int) -> dict:
    """What one task of the job needs: the packages, the zip, and room for one window."""
    import numpy as np

    start = time.perf_counter()
    found = versions(JOB_MODULES)
    importlib.import_module("pipeline.common.storage")
    # Two uint16 bands in, float reflectances and NDVI out, as in the job.
    red = np.full((window, window), 3000, dtype=np.uint16)
    nir = np.full((window, window), 5000, dtype=np.uint16)
    red_r = (red.astype(np.float32) - 1000) / 10000
    nir_r = (nir.astype(np.float32) - 1000) / 10000
    ndvi = (nir_r - red_r) / (nir_r + red_r)
    try:
        import resource

        peak_mb = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss // 1024
    except ImportError:  # no resource module on Windows
        peak_mb = 0
    return {
        "host": socket.gethostname(),
        "executor": os.environ.get(
            "CONTAINER_ID", "local"
        ),  # YARN names every executor's container
        "versions": found,
        "ndvi": float(ndvi.mean()),
        "peak_mb": peak_mb,
        "seconds": time.perf_counter() - start,
    }


def registered_executors(sc) -> int:
    """How many executors have joined the application; the driver is not counted."""
    return sc._jsc.sc().getExecutorMemoryStatus().size() - 1


def run(spark, manifest: str, window: int, out: str, run_id: str) -> dict:
    """Run every check, write the run record under out and return it."""
    started = time.perf_counter()
    sc = spark.sparkContext
    conf = sc.getConf()
    on_cluster = not sc.master.startswith("local")
    executors = int(conf.get("spark.executor.instances", "0"))
    cores = int(conf.get("spark.executor.cores", "1"))
    facts = {
        name: conf.get(key, contracts.SUBMIT_DEFAULTS[name])
        for name, key in contracts.SUBMIT_PROPERTIES.items()
    }
    failed = []

    def check(passed: bool, text: str) -> None:
        print(("ok    " if passed else "FAIL  ") + text, flush=True)
        if not passed:
            failed.append(text)

    try:
        found = versions(JOB_MODULES + NOTEBOOK_MODULES)
        check(True, "driver: " + ", ".join(f"{name} {version}" for name, version in found.items()))
    except ImportError as exc:
        check(False, f"driver: {exc}")

    deadline = time.monotonic() + EXECUTOR_WAIT_S
    while on_cluster and registered_executors(sc) < executors and time.monotonic() < deadline:
        time.sleep(2)
    joined = registered_executors(sc)
    if on_cluster:
        memory = conf.get("spark.executor.memory", "?")
        overhead = conf.get("spark.executor.memoryOverhead", "?")
        check(
            joined == executors,
            f"{joined} of {executors} executors started, "
            f"each with {cores} cores, {memory} of heap and {overhead} beside it",
        )
        check(
            conf.get("spark.dynamicAllocation.enabled", "true") == "false",
            "dynamic allocation is off",
        )
        missing = [
            name for name, value in facts.items() if value == contracts.SUBMIT_DEFAULTS[name]
        ]
        check(not missing, "cluster facts: " + ", ".join(f"{k}={v}" for k, v in facts.items()))

    n_tasks = max(1, executors * cores if on_cluster else sc.defaultParallelism) * TASKS_PER_CORE
    try:
        results = sc.parallelize([window] * n_tasks, n_tasks).map(probe).collect()
    except Exception as exc:  # noqa: BLE001 - whatever stops the tasks is a failed check
        results = []
        check(False, f"the tasks failed: {str(exc).splitlines()[0]}")
    for host in sorted({result["host"] for result in results}):
        mine = [result for result in results if result["host"] == host]
        packages = ", ".join(f"{name} {version}" for name, version in mine[0]["versions"].items())
        print(
            f"      {host}: {len({result['executor'] for result in mine})} executor(s), "
            f"{len(mine)} tasks, peak {max(result['peak_mb'] for result in mine)} MB "
            f"per task process; {packages}",
            flush=True,
        )
    if results:
        check(
            all(abs(result["ndvi"] - 1 / 3) < 1e-3 for result in results),
            f"{len(results)} tasks each held a {window} px window in memory",
        )
    if results and on_cluster:
        busy = len({result["executor"] for result in results})
        check(busy == executors, f"{busy} of {executors} executors ran tasks")

    record = {
        "run_id": run_id,
        "git_commit": facts["git_commit"],
        "manifest": manifest,
        "n_scenes": 0,
        "input_bytes": 0,
        "workers": int(facts["workers"]),
        "executors": executors,
        "executor_cores": cores,
        "window": window,
        "n_tasks": len(results),
        "machine_type": facts["machine_type"],
        "region": facts["region"],
        "image_version": facts["image_version"],
        "t_total_s": round(time.perf_counter() - started, 3),
        "t_read_s": 0.0,
        "t_compute_s": round(sum(result["seconds"] for result in results), 3),
        "t_write_s": 0.0,
        "t_aggregate_s": 0.0,
        "status": "failed" if failed else "ok",
    }
    try:
        uri = storage.write_run_record(out, record)
        check(storage.read_run_record(uri) == record, f"the run record came back from {uri}")
    except Exception as exc:  # noqa: BLE001 - whatever stops the write is a failed check
        check(False, f"the storage root did not take the run record: {str(exc).splitlines()[0]}")
    record["status"] = "failed" if failed else "ok"
    print(f"cluster check: {f'{len(failed)} check(s) FAILED' if failed else 'passed'}", flush=True)
    return record


def main(argv: list[str] | None = None) -> int:
    from pyspark.sql import SparkSession

    args = build_parser().parse_args(argv)
    spark = SparkSession.builder.getOrCreate()
    try:
        record = run(spark, args.manifest, args.window, args.out, args.run_id)
    finally:
        spark.stop()
    return 0 if record["status"] == "ok" else 1


if __name__ == "__main__":
    raise SystemExit(main())
