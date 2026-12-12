"""The Spark properties of one run, sized from what the live cluster reports.

infra/submit.sh pipes the cluster's description into it and hands the line it
prints to `gcloud dataproc jobs submit pyspark --properties`:

    gcloud dataproc clusters describe <name> --format=json |
      python -m infra.spark_properties --executors 3 --cores 2 \
        --git-commit 0123abc --region europe-west1

Executor memory. YARN gives every worker a fixed amount of memory for
containers. Room for Spark's small application master is kept free on every
worker, so the sizing holds wherever YARN places it. (On image 2.3 it runs
inside the driver and takes no container, so that room stays unused.) The
executors that fit on a worker by their cores share the rest equally. On our
2-vCPU workers one 2-core executor therefore fills a worker and two 1-core
executors share one, so 6 executors of 1 core get half the memory each of 3
executors of 2 cores. An executor's share is split in two: the JVM heap
(spark.executor.memory, 1 GB per core) and the rest
(spark.executor.memoryOverhead), which is where the Python workers and their
numpy arrays live.

The cluster facts for the run record (contracts.SUBMIT_PROPERTIES) are read
from the same description, so a record names the workers, machine type and
exact image version of the cluster that ran it.
"""

from __future__ import annotations

import argparse
import json
import sys
from typing import Any

from pipeline.common import contracts

HEAP_MB_PER_CORE = 1024
MIN_OVERHEAD_MB = 384  # Spark's own minimum for spark.executor.memoryOverhead
DEFAULT_AM_MEMORY = "512m"  # Spark's default for spark.yarn.am.memory

NODE_MEMORY = "yarn:yarn.nodemanager.resource.memory-mb"
NODE_CORES = "yarn:yarn.nodemanager.resource.cpu-vcores"
MIN_ALLOCATION = "yarn:yarn.scheduler.minimum-allocation-mb"
AM_MEMORY = "spark:spark.yarn.am.memory"


class ClusterError(ValueError):
    """The cluster cannot run what was asked for. The message says why."""


def megabytes(text: str) -> int:
    """A memory setting as megabytes: "640m" and "640" are 640, "2g" is 2048."""
    text = str(text).strip().lower()
    for suffix, factor in (("mb", 1), ("m", 1), ("gb", 1024), ("g", 1024)):
        if text.endswith(suffix):
            return int(text[: -len(suffix)]) * factor
    return int(text)


def application_master_mb(properties: dict[str, str]) -> int:
    """The container of the application master: its memory plus Spark's 10 %, at least 384 MB."""
    memory = megabytes(properties.get(AM_MEMORY, DEFAULT_AM_MEMORY))
    return memory + max(MIN_OVERHEAD_MB, memory // 10)


def executor_memory(
    properties: dict[str, str], workers: int, executors: int, cores: int
) -> tuple[int, int]:
    """Heap and overhead in MB for one executor, or ClusterError when the run does not fit."""
    for key in (NODE_MEMORY, NODE_CORES):
        if key not in properties:
            raise ClusterError(f"the cluster does not report {key.split(':', 1)[1]}")
    node_mb = int(properties[NODE_MEMORY])
    node_cores = int(properties[NODE_CORES])
    step = max(1, int(properties.get(MIN_ALLOCATION, 1)))  # YARN grants multiples of this

    per_worker = node_cores // cores
    if per_worker < 1:
        raise ClusterError(f"an executor of {cores} cores does not fit on a worker of {node_cores}")
    if executors > workers * per_worker:
        raise ClusterError(
            f"{executors} executors of {cores} cores do not fit: "
            f"{workers} workers of {node_cores} cores hold {workers * per_worker}"
        )
    master = -(-application_master_mb(properties) // step) * step
    share = (node_mb - master) // per_worker // step * step
    heap = HEAP_MB_PER_CORE * cores
    overhead = share - heap
    if overhead < MIN_OVERHEAD_MB:
        raise ClusterError(
            f"a worker gives an executor of {cores} cores {share} MB, "
            f"too little for {heap} MB of heap and {MIN_OVERHEAD_MB} MB beside it"
        )
    return heap, overhead


def spark_properties(
    cluster: dict[str, Any], executors: int, cores: int, git_commit: str, region: str
) -> dict[str, str]:
    """Every property of one run, in the order they are printed."""
    state = cluster.get("status", {}).get("state", "UNKNOWN")
    if state != "RUNNING":
        raise ClusterError(f"the cluster is in state {state}, not RUNNING")
    config = cluster.get("config", {})
    worker_config = config.get("workerConfig", {})
    software = config.get("softwareConfig", {})
    workers = int(worker_config.get("numInstances", 0))
    heap, overhead = executor_memory(software.get("properties", {}), workers, executors, cores)
    facts = {
        "git_commit": git_commit,
        "workers": str(workers),
        "machine_type": worker_config.get("machineTypeUri", "unknown").rsplit("/", 1)[-1],
        "region": region,
        "image_version": software.get("imageVersion", "unknown"),
    }
    properties = {
        "spark.executor.instances": str(executors),
        "spark.executor.cores": str(cores),
        "spark.dynamicAllocation.enabled": "false",  # a fixed executor count is the point of E1
        "spark.executor.memory": f"{heap}m",
        "spark.executor.memoryOverhead": f"{overhead}m",
    }
    for name, key in contracts.SUBMIT_PROPERTIES.items():
        properties[key] = facts[name]
    return properties


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m infra.spark_properties",
        description="Print the --properties value of one run; the cluster's JSON comes on stdin.",
    )
    parser.add_argument("--executors", required=True, type=int)
    parser.add_argument("--cores", required=True, type=int)
    parser.add_argument("--git-commit", required=True)
    parser.add_argument("--region", required=True)
    args = parser.parse_args(argv)
    try:
        cluster = json.loads(sys.stdin.read() or "null")
        if not isinstance(cluster, dict):
            raise ClusterError("no cluster description arrived")
        properties = spark_properties(
            cluster, args.executors, args.cores, args.git_commit, args.region
        )
    except (ClusterError, json.JSONDecodeError) as exc:
        print(f"cannot size the run: {exc}", file=sys.stderr)
        return 1
    print(",".join(f"{key}={value}" for key, value in properties.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
