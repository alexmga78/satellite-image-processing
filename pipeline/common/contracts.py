"""The contracts between modules (docs/PLAN.md, section 5) as code.

Each side checks what it writes and what it reads, so a mismatch fails at the
boundary with a clear message instead of in the middle of a cluster run.
Change a contract only in a pull request that touches docs/PLAN.md and this
file together, and nothing else.

Check a file from a shell:

    python -m pipeline.common.contracts manifest   .fixture/manifests/tier_04.json
    python -m pipeline.common.contracts run-record benchmarks/results/<run_id>.json
    python -m pipeline.common.contracts experiment benchmarks/experiments/e1_nodes.yaml

This module imports nothing outside the standard library, so the Spark job can
use it on the cluster.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

NUMBER = (int, float)

# Dataset tiers by number of scenes. Each tier contains the one before it.
TIERS = (1, 4, 16, 64)

# --- Manifest: written by A, read by C and D ---------------------------------
# A JSON list with one entry per scene. Extra keys are allowed (A can keep the
# Copernicus source paths there); readers ignore them.
MANIFEST_FIELDS: dict[str, Any] = {
    "scene_id": str,  # unique per scene; also the folder name under raw/
    "tile": str,  # MGRS tile, for example "35TMK"
    "datetime": str,  # acquisition time in UTC, ISO 8601: "2026-05-10T09:20:31Z"
    "cloud_cover": NUMBER,  # percent of the scene, 0 to 100
    "b04": str,  # red band at 10 m: a path or gs:// URI in OUR storage
    "b08": str,  # near-infrared band at 10 m
    "scl": str,  # scene classification layer at 20 m
    "boa_offset": NUMBER,  # the product's BOA_ADD_OFFSET, usually -1000
    "bytes": int,  # size of the three raster files together
}

EXAMPLE_MANIFEST_ENTRY = {
    "scene_id": "S2B_MSIL2A_20260510T092031_N0511_R093_T35TMK_20260510T121530",
    "tile": "35TMK",
    "datetime": "2026-05-10T09:20:31Z",
    "cloud_cover": 3.1,
    "b04": "gs://<bucket>/raw/<scene_id>/B04.jp2",
    "b08": "gs://<bucket>/raw/<scene_id>/B08.jp2",
    "scl": "gs://<bucket>/raw/<scene_id>/SCL.jp2",
    "boa_offset": -1000,
    "bytes": 251000000,
}

# --- Run record: written by C's job, read by D -------------------------------
# One JSON object per run, at results/<run_id>.json.
RUN_RECORD_FIELDS: dict[str, Any] = {
    "run_id": str,
    "git_commit": str,  # commit of the code that ran
    "manifest": str,  # the manifest path the job was given
    "n_scenes": int,
    "input_bytes": int,  # sum of "bytes" over the manifest
    "workers": int,  # worker VMs in the cluster; 0 for a local run
    "executors": int,  # spark.executor.instances
    "executor_cores": int,  # spark.executor.cores
    "window": int,  # window edge in 10 m pixels
    "n_tasks": int,  # (scene, window) pairs processed
    "machine_type": str,  # "local" for a local run
    "region": str,  # "local" for a local run
    "image_version": str,  # "local" for a local run
    "t_total_s": NUMBER,  # wall-clock seconds of the whole job
    "t_read_s": NUMBER,  # summed over tasks, so it can exceed t_total_s
    "t_compute_s": NUMBER,  # summed over tasks
    "t_write_s": NUMBER,  # summed over tasks
    "t_aggregate_s": NUMBER,  # wall-clock seconds of the aggregation stage
    "status": str,  # one of RUN_STATUSES
}
RUN_STATUSES = ("ok", "failed")

EXAMPLE_RUN_RECORD = {
    "run_id": "e1-t16-w2048-x3c2-r1",
    "git_commit": "0123abc",
    "manifest": "gs://<bucket>/manifests/tier_16.json",
    "n_scenes": 16,
    "input_bytes": 4016000000,
    "workers": 3,
    "executors": 3,
    "executor_cores": 2,
    "window": 2048,
    "n_tasks": 576,
    "machine_type": "e2-standard-2",
    "region": "europe-west1",
    "image_version": "2.3-debian12",
    "t_total_s": 312.4,
    "t_read_s": 890.2,
    "t_compute_s": 301.7,
    "t_write_s": 455.9,
    "t_aggregate_s": 6.3,
    "status": "ok",
}

# Cluster facts for the run record. `make submit` sets them as Spark properties
# and the job copies them into the record. A local run sets none of them and
# gets the defaults.
SUBMIT_PROPERTIES = {
    "git_commit": "spark.satpipe.git_commit",
    "workers": "spark.satpipe.workers",
    "machine_type": "spark.satpipe.machine_type",
    "region": "spark.satpipe.region",
    "image_version": "spark.satpipe.image_version",
}
SUBMIT_DEFAULTS = {
    "git_commit": "unknown",
    "workers": "0",
    "machine_type": "local",
    "region": "local",
    "image_version": "local",
}

# --- Experiment file: written by D, read by D's harness ------------------------
# A YAML list of runs. Extra keys are allowed.
EXPERIMENT_FIELDS: dict[str, Any] = {
    "tier": int,  # one of TIERS
    "window": int,  # even, so the 20 m layer lines up with the 10 m bands
    "executors": int,
    "executor_cores": int,
    "repeats": int,
}


class ContractError(ValueError):
    """Data does not match a contract. The message lists every problem found."""


def _kind(expected: Any) -> str:
    return "a number" if expected is NUMBER else f"of type {expected.__name__}"


def _problems(item: Any, fields: dict[str, Any], where: str) -> list[str]:
    if not isinstance(item, dict):
        return [f"{where}: expected an object, got {type(item).__name__}"]
    found = []
    for name, expected in fields.items():
        if name not in item:
            found.append(f"{where}: field {name!r} is missing")
        elif isinstance(item[name], bool) or not isinstance(item[name], expected):
            found.append(f"{where}: field {name!r} should be {_kind(expected)}, got {item[name]!r}")
    return found


def _check(what: str, problems: list[str]) -> None:
    if problems:
        raise ContractError(f"invalid {what}:\n  " + "\n  ".join(problems))


def validate_manifest(entries: Any) -> list[dict]:
    """Check a manifest, a non-empty list of scene entries, and return it."""
    if not isinstance(entries, list) or not entries:
        raise ContractError("invalid manifest: expected a non-empty list of scenes")
    problems: list[str] = []
    for index, entry in enumerate(entries):
        problems += _problems(entry, MANIFEST_FIELDS, f"scene {index}")
    ids = [entry.get("scene_id") for entry in entries if isinstance(entry, dict)]
    for scene_id in sorted({s for s in ids if isinstance(s, str) and ids.count(s) > 1}):
        problems.append(f"scene_id appears more than once: {scene_id}")
    _check("manifest", problems)
    return entries


def validate_nested_tiers(manifests: dict[int, list[dict]]) -> None:
    """Check that tier N holds exactly N scenes and contains every smaller tier."""
    problems: list[str] = []
    smaller: set[str] = set()
    for tier in sorted(manifests):
        ids = {entry["scene_id"] for entry in manifests[tier]}
        if len(manifests[tier]) != tier:
            problems.append(f"tier {tier}: has {len(manifests[tier])} scenes, expected {tier}")
        if not smaller <= ids:
            problems.append(f"tier {tier}: does not contain every scene of the smaller tier")
        smaller = ids
    _check("tiers", problems)


def validate_run_record(record: Any) -> dict:
    """Check one run record and return it."""
    problems = _problems(record, RUN_RECORD_FIELDS, "run record")
    if isinstance(record, dict):
        status = record.get("status")
        if isinstance(status, str) and status not in RUN_STATUSES:
            problems.append(f"run record: status should be one of {RUN_STATUSES}, got {status!r}")
    _check("run record", problems)
    return record


def validate_experiment(runs: Any) -> list[dict]:
    """Check an experiment, a non-empty list of run settings, and return it."""
    if not isinstance(runs, list) or not runs:
        raise ContractError("invalid experiment: expected a non-empty list of runs")
    problems: list[str] = []
    for index, run in enumerate(runs):
        where = f"run {index}"
        found = _problems(run, EXPERIMENT_FIELDS, where)
        if not found:
            if run["tier"] not in TIERS:
                found.append(f"{where}: tier should be one of {TIERS}, got {run['tier']}")
            if run["window"] <= 0 or run["window"] % 2:
                found.append(f"{where}: window should be a positive even number")
            for name in ("executors", "executor_cores", "repeats"):
                if run[name] < 1:
                    found.append(f"{where}: {name} should be at least 1")
        problems += found
    _check("experiment", problems)
    return runs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.common.contracts",
        description="Check a file against its contract.",
    )
    parser.add_argument("kind", choices=["manifest", "run-record", "experiment"])
    parser.add_argument("path", help="a local path, or a gs:// URI for manifests and run records")
    args = parser.parse_args(argv)
    try:
        if args.kind == "experiment":
            import yaml

            with open(args.path, encoding="utf-8") as handle:
                runs = validate_experiment(yaml.safe_load(handle))
            total = sum(run["repeats"] for run in runs)
            print(f"ok: {len(runs)} configuration(s), {total} run(s)")
        else:
            from pipeline.common import storage

            data = storage.read_json(args.path)
            if args.kind == "manifest":
                print(f"ok: manifest with {len(validate_manifest(data))} scene(s)")
            else:
                record = validate_run_record(data)
                print(f"ok: run record {record['run_id']} with status {record['status']}")
    except ContractError as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
