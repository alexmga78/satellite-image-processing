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
"""

from __future__ import annotations

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

import yaml

from pipeline.common import cli, config, contracts, storage
from pipeline.common.cli import run_main

EXPERIMENTS_DIR = Path(__file__).resolve().parent / "experiments"
RESULTS_DIR = Path(__file__).resolve().parent / "results"


class RunSubmissionError(RuntimeError):
    def __init__(self, message: str, *, returncode: int) -> None:
        super().__init__(message)
        self.returncode = returncode


def _short_name(experiment: str) -> str:
    stem = Path(experiment).stem
    head, sep, _ = stem.partition("_")
    if sep and re.fullmatch(r"e\d+", head):
        return head
    return stem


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
    checked = contracts.validate_experiment(runs)
    prefix = _short_name(experiment)
    max_repeats = max(run["repeats"] for run in checked)

    planned: list[dict] = []
    seen_ids: set[str] = set()
    for repeat in range(1, max_repeats + 1):
        for run in checked:
            if repeat > run["repeats"]:
                continue
            run_id = (
                f"{prefix}-t{run['tier']:02d}-w{run['window']}"
                f"-x{run['executors']}c{run['executor_cores']}-r{repeat}"
            )
            if run_id in seen_ids:
                raise ValueError(f"duplicate planned run_id: {run_id}")
            seen_ids.add(run_id)
            planned.append(
                {
                    "run_id": run_id,
                    "tier": run["tier"],
                    "window": run["window"],
                    "executors": run["executors"],
                    "executor_cores": run["executor_cores"],
                    "repeat": repeat,
                }
            )
    return planned


def result_path(run_id: str) -> Path:
    return RESULTS_DIR / f"{run_id}.json"


def is_finished(run_id: str) -> bool:
    path = result_path(run_id)
    if not path.is_file():
        return False
    try:
        record = storage.read_run_record(path)
    except (OSError, json.JSONDecodeError, contracts.ContractError) as exc:
        print(f"warning: ignoring invalid local record {path}: {exc}", file=sys.stderr)
        return False
    return record["run_id"] == run_id and record["status"] == "ok"


def _load_ok_records() -> list[dict]:
    if not RESULTS_DIR.is_dir():
        return []
    records: list[dict] = []
    for path in sorted(RESULTS_DIR.glob("*.json")):
        try:
            record = storage.read_run_record(path)
        except (OSError, json.JSONDecodeError, contracts.ContractError):
            continue
        if record["status"] == "ok":
            records.append(record)
    return records


def _estimate_seconds(planned_todo: list[dict], existing: list[dict]) -> float | None:
    if not planned_todo or not existing:
        return None
    rates = [
        rec["t_total_s"] * (rec["executors"] * rec["executor_cores"]) / rec["n_scenes"]
        for rec in existing
        if rec["n_scenes"] > 0 and rec["executors"] * rec["executor_cores"] > 0
    ]
    if not rates:
        return None
    rates.sort()
    sec_per_scene_core = rates[len(rates) // 2]
    return sum(
        sec_per_scene_core * run["tier"] / (run["executors"] * run["executor_cores"])
        for run in planned_todo
    )


def _record_read_errors() -> tuple[type[BaseException], ...]:
    errors: list[type[BaseException]] = [
        OSError,
        json.JSONDecodeError,
        contracts.ContractError,
        ValueError,
    ]
    try:
        from google.api_core.exceptions import GoogleAPIError
        from google.auth.exceptions import GoogleAuthError
    except ImportError:
        pass
    else:
        errors.extend([GoogleAPIError, GoogleAuthError])
    return tuple(errors)


def submit_run(run: dict, root: str) -> dict:
    run_id = run["run_id"]
    manifest = storage.manifest_uri(root, run["tier"])
    cmd = [
        "make",
        "submit",
        f"MANIFEST={manifest}",
        f"WINDOW={run['window']}",
        f"EXECUTORS={run['executors']}",
        f"CORES={run['executor_cores']}",
        f"RUN_ID={run_id}",
    ]
    result = subprocess.run(cmd, cwd=config.ROOT, check=False)
    if result.returncode != 0:
        raise RunSubmissionError(
            f"make submit exited with code {result.returncode}",
            returncode=result.returncode,
        )

    remote_uri = storage.result_uri(root, run_id)
    record = storage.read_run_record(remote_uri)
    if record["run_id"] != run_id:
        raise contracts.ContractError(
            f"run record at {remote_uri} has run_id={record['run_id']!r}, expected {run_id!r}"
        )
    storage.write_json(result_path(run_id), record)
    return record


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
    args = build_parser().parse_args(argv)
    exp_path = find_experiment(args.experiment)
    exp_name = _short_name(exp_path.name)
    runs = load_experiment(str(exp_path))
    planned = plan_runs(exp_name, runs)

    if args.dry_run:
        done = 0
        todo: list[dict] = []
        for run in planned:
            finished = is_finished(run["run_id"])
            status = "done" if finished else "todo"
            if finished:
                done += 1
            else:
                todo.append(run)
            print(
                f"[{status}] {run['run_id']:<26} "
                f"tier={run['tier']:<2} window={run['window']:<4} "
                f"layout={run['executors']}x{run['executor_cores']} repeat={run['repeat']}"
            )
        summary = f"Summary ({exp_name}): {len(planned)} planned, {done} done, {len(todo)} to run"
        estimate_s = _estimate_seconds(todo, _load_ok_records())
        if estimate_s is not None:
            summary += f" (est. ~{estimate_s / 60:.1f} min)"
        print(summary)
        return 0

    cfg = config.load_config()
    root = storage.bucket_root(cfg)

    skipped = 0
    succeeded = 0
    failures: list[str] = []

    for index, run in enumerate(planned, start=1):
        run_id = run["run_id"]
        if is_finished(run_id):
            print(f"[{index}/{len(planned)}] skip {run_id} (already ok)")
            skipped += 1
            continue

        print(
            f"[{index}/{len(planned)}] submit {run_id} "
            f"(tier={run['tier']}, window={run['window']}, "
            f"layout={run['executors']}x{run['executor_cores']}, repeat={run['repeat']})"
        )
        try:
            record = submit_run(run, root)
        except RunSubmissionError as exc:
            print(f"error: {run_id}: {exc}", file=sys.stderr)
            failures.append(run_id)
            if exc.returncode == cli.EXIT_NOT_IMPLEMENTED:
                break
            continue
        except _record_read_errors() as exc:
            print(f"error: {run_id}: could not verify run record: {exc}", file=sys.stderr)
            failures.append(run_id)
            continue

        if record["status"] == "ok":
            print(f"  ok: {run_id} finished in {record['t_total_s']:.1f}s")
            succeeded += 1
        else:
            print(f"error: {run_id} finished with status={record['status']!r}", file=sys.stderr)
            failures.append(run_id)

    print(
        f"Done ({exp_name}): {succeeded} ok, {skipped} skipped, {len(failures)} failed "
        f"(of {len(planned)} planned)"
    )
    return 0 if not failures else 1


if __name__ == "__main__":
    run_main(main)
