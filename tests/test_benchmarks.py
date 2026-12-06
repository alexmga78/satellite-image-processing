"""benchmarks: experiment files and the harness (D).

The tests marked TODO_D are the acceptance tests of sprint 1. They show up as
"xfailed" while the function is a stub. When you build it, delete the mark:
the test must then pass.
"""

from __future__ import annotations

import subprocess

import pytest

from benchmarks import run_experiments as harness
from pipeline.common import contracts

TODO_D = pytest.mark.xfail(
    raises=NotImplementedError, reason="D · sprint 1: build it, then delete this mark"
)

BASELINE = {"tier": 16, "window": 2048, "executors": 3, "executor_cores": 2}


def _settings(run: dict) -> dict:
    return {key: run[key] for key in BASELINE}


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


@TODO_D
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


@TODO_D
def test_run_ids_differ_between_experiments():
    ids = set()
    for name in ("e1", "e2", "e3"):
        ids |= {run["run_id"] for run in harness.plan_runs(name, harness.load_experiment(name))}
    assert len(ids) == 32


@TODO_D
def test_dry_run_lists_the_plan_and_submits_nothing(monkeypatch, capsys):
    def no_submission(*args, **kwargs):
        raise AssertionError("a dry run must not start a process")

    monkeypatch.setattr(subprocess, "run", no_submission)
    monkeypatch.setattr(subprocess, "Popen", no_submission)

    assert harness.main(["--experiment", "e1", "--dry-run"]) == 0
    printed = capsys.readouterr().out
    for run in harness.plan_runs("e1", harness.load_experiment("e1")):
        assert run["run_id"] in printed
