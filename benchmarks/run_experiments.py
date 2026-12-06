"""Benchmark harness: run every run of an experiment file exactly once (D · sprint 1).

    python -m benchmarks.run_experiments --experiment e1 --dry-run    list the plan
    python -m benchmarks.run_experiments --experiment e1              what `make bench EXP=e1` runs

Plan: docs/PLAN.md, section 6 (card D) and section 7 (benchmark plan and protocol).

For every planned run the harness
  1. skips it when benchmarks/results/<run_id>.json already holds a record with
     status "ok" (storage.read_run_record),
  2. submits it and waits:
     make submit MANIFEST=<uri> WINDOW=<px> EXECUTORS=<n> CORES=<n> RUN_ID=<id>
     where the manifest is storage.manifest_uri(storage.bucket_root(cfg), tier),
  3. reads the run record from the bucket (storage.result_uri), checks it
     against the contract and saves it to benchmarks/results/<run_id>.json,
     which is committed.
After a failure the same command is run again, and finished runs are skipped.
A dry run reads only the local files, so it needs no cloud access.

find_experiment and load_experiment are built. tests/test_benchmarks.py holds
the acceptance tests for the rest: make them pass, then delete their xfail
marks. Notebook 03 can be built before any real run exists, on sample records
made from contracts.EXAMPLE_RUN_RECORD.
"""

from __future__ import annotations

import argparse
from pathlib import Path

import yaml

from pipeline.common import contracts
from pipeline.common.cli import run_main

EXPERIMENTS_DIR = Path(__file__).resolve().parent / "experiments"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


def find_experiment(name: str) -> Path:
    """Resolve "e1", "e1_nodes" or a path to an experiment file."""
    direct = Path(name)
    if direct.is_file():
        return direct
    matches = sorted(
        path
        for path in EXPERIMENTS_DIR.glob("*.yaml")
        if path.stem == name or path.stem.startswith(f"{name}_")
    )
    if len(matches) != 1:
        found = ", ".join(path.name for path in matches) or "none"
        raise FileNotFoundError(f"experiment {name!r}: expected one file, found {found}")
    return matches[0]


def load_experiment(name: str) -> list[dict]:
    """Read an experiment file and check it against the contract."""
    with open(find_experiment(name), encoding="utf-8") as handle:
        return contracts.validate_experiment(yaml.safe_load(handle))


def plan_runs(experiment: str, runs: list[dict]) -> list[dict]:
    """Expand an experiment into the ordered list of single runs.

    experiment   the short name, "e1"; it prefixes the run ids
    runs         the checked content of the experiment file

    One planned run per (configuration, repeat), each a dict with tier, window,
    executors, executor_cores, repeat (counted from 1) and run_id. Repeats are
    interleaved (protocol rule 4): every configuration once, then every
    configuration again. run_id is deterministic and unique, so a finished run
    is recognised and skipped, for example "e1-t16-w2048-x3c2-r1".
    """
    raise NotImplementedError("D · sprint 1: benchmarks.run_experiments.plan_runs")


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmarks.run_experiments",
        description="Run one experiment file on the cluster, skipping finished runs.",
    )
    parser.add_argument(
        "--experiment", required=True, help='"e1", "e2", "e3" or a path to an experiment file'
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="print one line per planned run, marking finished ones; submit nothing",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """Plan the runs, then list them (--dry-run) or submit the unfinished ones.

    A dry run returns 0. A real run returns 0 when every planned run ends with
    a record of status "ok", and 1 otherwise.
    """
    build_parser().parse_args(argv)
    raise NotImplementedError("D · sprint 1: benchmarks.run_experiments.main")


if __name__ == "__main__":
    run_main(main)
