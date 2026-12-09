from __future__ import annotations

import argparse
import math
import random
from pathlib import Path

from benchmarks import run_experiments as harness
from pipeline.common import config, contracts, storage
from pipeline.common.cli import run_main

SCENE_EDGE_PX = 10_980
BYTES_PER_SCENE = 251_000_000
E4_SCENES = 4
E4_STREAMS = (1, 2, 4, 8)
E4_REPEATS = 2

_WINDOW_FACTORS: dict[int, tuple[float, float]] = {
    512: (1.38, 1.05),
    1024: (1.08, 1.01),
    2048: (1.00, 1.00),
    4096: (0.94, 1.14),
}


def tasks_per_scene(window: int) -> int:
    return math.ceil(SCENE_EDGE_PX / window) ** 2


def build_sample_record(run: dict, cfg: dict, rng: random.Random) -> dict:
    n_scenes = run["tier"]
    window = run["window"]
    executors = run["executors"]
    executor_cores = run["executor_cores"]
    total_slots = executors * executor_cores

    io_factor, balance_factor = _WINDOW_FACTORS.get(window, (1.0, 1.0))
    layout_factor = 1.06 if (executors == 6 and executor_cores == 1) else 1.0
    contention = 1.0 + 0.03 * max(0, executors - 1)

    def jitter(spread: float = 0.03) -> float:
        return rng.uniform(1.0 - spread, 1.0 + spread)

    t_read_s = n_scenes * 55.6 * io_factor * contention * jitter()
    t_compute_s = n_scenes * 18.9 * layout_factor * jitter()
    t_write_s = n_scenes * 28.5 * io_factor * contention * jitter()
    t_aggregate_s = (2.2 + 0.26 * n_scenes) * (1.0 + 0.04 * executors) * jitter(0.05)

    startup_s = (26.0 + (4.5 if executor_cores == 1 else 0.0)) * jitter(0.04)
    parallel_work_s = (t_read_s + t_compute_s + t_write_s) / total_slots
    t_total_s = startup_s + parallel_work_s * balance_factor * layout_factor + t_aggregate_s

    bucket = config.get(cfg, "gcp.bucket", "sample-bucket")
    root = f"gs://{str(bucket).removeprefix('gs://').strip('/')}"

    record = {
        **contracts.EXAMPLE_RUN_RECORD,
        "run_id": run["run_id"],
        "git_commit": "sample0",
        "manifest": storage.manifest_uri(root, n_scenes),
        "n_scenes": n_scenes,
        "input_bytes": n_scenes * BYTES_PER_SCENE,
        "workers": int(config.get(cfg, "cluster.num_workers")),
        "executors": executors,
        "executor_cores": executor_cores,
        "window": window,
        "n_tasks": n_scenes * tasks_per_scene(window),
        "machine_type": str(config.get(cfg, "cluster.worker_machine_type")),
        "region": str(config.get(cfg, "gcp.region")),
        "image_version": str(config.get(cfg, "cluster.image_version")),
        "t_total_s": round(t_total_s, 1),
        "t_read_s": round(t_read_s, 1),
        "t_compute_s": round(t_compute_s, 1),
        "t_write_s": round(t_write_s, 1),
        "t_aggregate_s": round(t_aggregate_s, 1),
        "status": "ok",
    }
    return contracts.validate_run_record(record)


def build_sample_e4(streams: int, rng: random.Random) -> dict:
    total_bytes = E4_SCENES * BYTES_PER_SCENE
    total_files = E4_SCENES * len(storage.RAW_FILES)
    effective_mb_s = min(streams, 4) * 19.2 * (0.96 if streams > 4 else 1.0)
    seconds = (total_bytes / 1e6) / effective_mb_s * rng.uniform(0.96, 1.04)
    return {
        "files": total_files,
        "copied": total_files,
        "skipped": 0,
        "bytes": total_bytes,
        "seconds": round(seconds, 2),
        "streams": streams,
    }


def generate(out_dir: str | Path, *, seed: int = 42) -> tuple[list[Path], list[Path]]:
    out = Path(out_dir)
    if out.resolve() == harness.RESULTS_DIR.resolve():
        raise ValueError("refusing to write sample records into benchmarks/results/")

    out.mkdir(parents=True, exist_ok=True)
    e4_dir = out / "e4"
    e4_dir.mkdir(parents=True, exist_ok=True)

    cfg = config.load_config(env=False)
    rng = random.Random(seed)

    record_paths: list[Path] = []
    for exp_name in ("e1", "e2", "e3"):
        planned = harness.plan_runs(exp_name, harness.load_experiment(exp_name))
        for run in planned:
            record = build_sample_record(run, cfg, rng)
            dest = out / f"{record['run_id']}.json"
            storage.write_json(dest, record)
            record_paths.append(dest)

    e4_paths: list[Path] = []
    for repeat in range(1, E4_REPEATS + 1):
        for streams in E4_STREAMS:
            summary = build_sample_e4(streams, rng)
            dest = e4_dir / f"streams-{streams}-run-{repeat}.json"
            storage.write_json(dest, summary)
            e4_paths.append(dest)

    return record_paths, e4_paths


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m benchmarks.sample_records",
        description="Write synthetic E1-E4 sample benchmark records for notebook 03.",
    )
    parser.add_argument(
        "--out",
        required=True,
        help="target directory for sample JSON files (must not be benchmarks/results)",
    )
    parser.add_argument("--seed", type=int, default=42, help="random seed (default: 42)")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    records, e4 = generate(args.out, seed=args.seed)
    print(f"wrote {len(records)} sample run records and {len(e4)} E4 summaries to {args.out}")
    return 0


if __name__ == "__main__":
    run_main(main)
