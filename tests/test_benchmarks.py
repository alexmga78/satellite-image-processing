"""benchmarks: experiment files, harness and sample records (D)."""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from benchmarks import run_experiments as harness
from benchmarks import sample_records
from pipeline.common import cli, contracts, storage

BASELINE = {"tier": 16, "window": 2048, "executors": 3, "executor_cores": 2}


def _settings(run: dict) -> dict:
    return {key: run[key] for key in BASELINE}


def _make_record(run: dict, *, status: str = "ok", t_total_s: float = 120.0) -> dict:
    return {
        **contracts.EXAMPLE_RUN_RECORD,
        "run_id": run["run_id"],
        "n_scenes": run["tier"],
        "executors": run["executors"],
        "executor_cores": run["executor_cores"],
        "window": run["window"],
        "t_total_s": t_total_s,
        "status": status,
    }


def test_experiment_names_resolve():
    assert harness.find_experiment("e1").name == "e1_nodes.yaml"
    assert harness.find_experiment("e2_volume").name == "e2_volume.yaml"
    path = harness.find_experiment("e3")
    assert harness.find_experiment(str(path)) == path
    with pytest.raises(FileNotFoundError):
        harness.find_experiment("e9")
    with pytest.raises(FileNotFoundError):
        harness.find_experiment("e")  # matches no file exactly and is not a unique prefix


def test_experiment_files_follow_the_plan():
    e1, e2, e3 = (harness.load_experiment(name) for name in ("e1", "e2", "e3"))

    # E1: 16 scenes at 2048 px with 1, 2 and 3 executors of 2 cores, 3 repeats
    assert [run["executors"] for run in e1] == [1, 2, 3]
    assert all(run["repeats"] == 3 and run["executor_cores"] == 2 for run in e1)
    assert _settings(e1[-1]) == BASELINE

    # E2: the other three tiers on the baseline layout, 3 repeats
    assert [run["tier"] for run in e2] == [1, 4, 64]
    assert all(run["repeats"] == 3 and {**_settings(run), "tier": 16} == BASELINE for run in e2)

    # E3: four windows x two layouts, minus the baseline, 2 repeats
    combinations = {(run["window"], run["executors"], run["executor_cores"]) for run in e3}
    wanted = {(w, e, c) for w in (512, 1024, 2048, 4096) for e, c in ((3, 2), (6, 1))}
    assert combinations == wanted - {(2048, 3, 2)}
    assert all(run["repeats"] == 2 and run["tier"] == 16 for run in e3)

    # a layout never asks for more cores than the three 2-vCPU workers have
    for run in e1 + e2 + e3:
        assert run["executors"] * run["executor_cores"] <= 6
        assert run["tier"] in contracts.TIERS

    # 9 + 9 + 14 runs on the cluster; with E4's 8 ingestion runs the plan's 40
    assert [sum(run["repeats"] for run in runs) for runs in (e1, e2, e3)] == [9, 9, 14]


def test_command_line_parses():
    args = harness.build_parser().parse_args(["--experiment", "e1", "--dry-run"])
    assert (args.experiment, args.dry_run) == ("e1", True)
    with pytest.raises(SystemExit):
        harness.build_parser().parse_args([])


def test_plan_runs_interleaves_the_repeats():
    planned = harness.plan_runs("e1", harness.load_experiment("e1"))

    assert len(planned) == 9
    assert [run["executors"] for run in planned] == [1, 2, 3] * 3
    assert [run["repeat"] for run in planned] == [1, 1, 1, 2, 2, 2, 3, 3, 3]
    for run in planned:
        assert {**_settings(run), "executors": 3} == BASELINE
        assert run["run_id"].startswith("e1-")
    assert len({run["run_id"] for run in planned}) == 9
    assert harness.plan_runs("e1", harness.load_experiment("e1")) == planned


def test_plan_runs_handles_uneven_repeats():
    runs = [
        {"tier": 1, "window": 2048, "executors": 3, "executor_cores": 2, "repeats": 3},
        {"tier": 4, "window": 2048, "executors": 3, "executor_cores": 2, "repeats": 1},
    ]
    planned = harness.plan_runs("gate", runs)
    assert [(r["tier"], r["repeat"]) for r in planned] == [(1, 1), (4, 1), (1, 2), (1, 3)]
    assert [r["run_id"] for r in planned] == [
        "gate-t01-w2048-x3c2-r1",
        "gate-t04-w2048-x3c2-r1",
        "gate-t01-w2048-x3c2-r2",
        "gate-t01-w2048-x3c2-r3",
    ]


def test_run_ids_differ_between_experiments():
    ids = set()
    for name in ("e1", "e2", "e3"):
        ids |= {run["run_id"] for run in harness.plan_runs(name, harness.load_experiment(name))}
    assert len(ids) == 32


def test_dry_run_lists_the_plan_and_submits_nothing(monkeypatch, capsys, tmp_path):
    def no_submission(*args, **kwargs):
        raise AssertionError("a dry run must not start a process")

    monkeypatch.setattr(subprocess, "run", no_submission)
    monkeypatch.setattr(subprocess, "Popen", no_submission)
    monkeypatch.setattr(harness, "RESULTS_DIR", tmp_path / "results")

    planned = harness.plan_runs("e1", harness.load_experiment("e1"))
    storage.write_json(
        harness.result_path(planned[0]["run_id"]), _make_record(planned[0], status="ok")
    )

    assert harness.main(["--experiment", "e1", "--dry-run"]) == 0
    printed = capsys.readouterr().out
    for run in planned:
        assert run["run_id"] in printed
    assert f"[done] {planned[0]['run_id']}" in printed
    assert f"[todo] {planned[1]['run_id']}" in printed
    assert "1 done, 8 to run" in printed


def test_real_run_submits_validates_saves_and_skips_completed(monkeypatch, tmp_path):
    bucket_root = tmp_path / "bucket"
    results_dir = tmp_path / "results"
    monkeypatch.setattr(harness, "RESULTS_DIR", results_dir)
    monkeypatch.setattr(harness.storage, "bucket_root", lambda cfg: str(bucket_root))

    planned = harness.plan_runs("e1", harness.load_experiment("e1"))
    storage.write_json(
        harness.result_path(planned[0]["run_id"]), _make_record(planned[0], status="ok")
    )
    storage.write_json(
        harness.result_path(planned[1]["run_id"]), _make_record(planned[1], status="failed")
    )

    submitted_cmds: list[list[str]] = []
    by_id = {run["run_id"]: run for run in planned}

    def fake_submit(cmd, **kwargs):
        submitted_cmds.append(list(cmd))
        kv = dict(arg.split("=", 1) for arg in cmd[2:])
        run_id = kv["RUN_ID"]
        run = by_id[run_id]
        assert kv["MANIFEST"] == storage.manifest_uri(bucket_root, run["tier"])
        assert kv["WINDOW"] == str(run["window"])
        assert kv["EXECUTORS"] == str(run["executors"])
        assert kv["CORES"] == str(run["executor_cores"])
        storage.write_run_record(bucket_root, _make_record(run, status="ok"))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", fake_submit)

    assert harness.main(["--experiment", "e1"]) == 0
    assert len(submitted_cmds) == 8
    for run in planned:
        saved = storage.read_run_record(harness.result_path(run["run_id"]))
        assert saved["run_id"] == run["run_id"]
        assert saved["status"] == "ok"

    submitted_cmds.clear()
    assert harness.main(["--experiment", "e1"]) == 0
    assert submitted_cmds == []


def test_real_run_returns_nonzero_on_failure_and_is_resumable(monkeypatch, tmp_path):
    bucket_root = tmp_path / "bucket"
    results_dir = tmp_path / "results"
    monkeypatch.setattr(harness, "RESULTS_DIR", results_dir)
    monkeypatch.setattr(harness.storage, "bucket_root", lambda cfg: str(bucket_root))

    planned = harness.plan_runs("e1", harness.load_experiment("e1"))
    by_id = {run["run_id"]: run for run in planned}
    failing_id = planned[2]["run_id"]
    bad_status_id = planned[4]["run_id"]

    def flaky_submit(cmd, **kwargs):
        kv = dict(arg.split("=", 1) for arg in cmd[2:])
        run_id = kv["RUN_ID"]
        if run_id == failing_id:
            return subprocess.CompletedProcess(cmd, 1)
        status = "failed" if run_id == bad_status_id else "ok"
        storage.write_run_record(bucket_root, _make_record(by_id[run_id], status=status))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", flaky_submit)
    assert harness.main(["--experiment", "e1"]) == 1
    assert harness.is_finished(planned[0]["run_id"])
    assert not harness.is_finished(failing_id)
    assert not harness.is_finished(bad_status_id)

    retried: list[str] = []

    def recover_submit(cmd, **kwargs):
        kv = dict(arg.split("=", 1) for arg in cmd[2:])
        run_id = kv["RUN_ID"]
        retried.append(run_id)
        storage.write_run_record(bucket_root, _make_record(by_id[run_id], status="ok"))
        return subprocess.CompletedProcess(cmd, 0)

    monkeypatch.setattr(subprocess, "run", recover_submit)
    assert harness.main(["--experiment", "e1"]) == 0
    assert retried == [failing_id, bad_status_id]


def test_real_run_stops_immediately_when_submit_is_a_stub(monkeypatch, tmp_path):
    monkeypatch.setattr(harness, "RESULTS_DIR", tmp_path / "results")
    monkeypatch.setattr(harness.storage, "bucket_root", lambda cfg: str(tmp_path / "bucket"))

    calls = 0

    def stub_submit(cmd, **kwargs):
        nonlocal calls
        calls += 1
        return subprocess.CompletedProcess(cmd, cli.EXIT_NOT_IMPLEMENTED)

    monkeypatch.setattr(subprocess, "run", stub_submit)
    assert harness.main(["--experiment", "e1"]) == 1
    assert calls == 1


def test_sample_records_generator_builds_valid_e1_to_e4(tmp_path):
    records, e4 = sample_records.generate(tmp_path / "sample", seed=7)
    assert len(records) == 32
    assert len(e4) == 8

    seen_ids = set()
    for path in records:
        rec = storage.read_run_record(path)
        assert rec["status"] == "ok"
        seen_ids.add(rec["run_id"])

    expected_ids = {
        run["run_id"]
        for name in ("e1", "e2", "e3")
        for run in harness.plan_runs(name, harness.load_experiment(name))
    }
    assert seen_ids == expected_ids

    for path in e4:
        summary = storage.read_json(path)
        assert set(summary) == {"files", "copied", "skipped", "bytes", "seconds", "streams"}
        assert summary["seconds"] > 0

    with pytest.raises(ValueError, match="refusing"):
        sample_records.generate(Path(harness.RESULTS_DIR))
