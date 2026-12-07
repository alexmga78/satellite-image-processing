"""The repository's own rules: layout, commit hooks, attribution settings (B)."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
HOOKS = ROOT / ".githooks"

SH = shutil.which("sh")
GIT = shutil.which("git")
needs_sh_and_git = pytest.mark.skipif(SH is None or GIT is None, reason="needs sh and git")

AI_LINES = (
    "Co-Authored-By: Claude <noreply@anthropic.com>\n"
    "Claude-Session: https://claude.ai/code/session_123\n"
    "Generated with [Claude Code](https://claude.com/claude-code)\n"
    "Co-authored-by: Copilot <copilot@users.noreply.github.com>\n"
)


def _pattern(path: Path) -> str:
    found = re.search(r"^pattern='(.*)'$", path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert found, f"no pattern line in {path.name}"
    return found.group(1)


def test_layout_matches_the_plan():
    expected = [
        "README.md", "CLAUDE.md", "AGENTS.md", "Makefile", ".env.example", "DATASETS.md",
        "requirements.txt", "config/project.yaml",
        "infra/cluster_up.sh", "infra/cluster_down.sh", "infra/cluster_status.sh",
        "infra/submit.sh", "infra/doctor.sh", "infra/init/install_deps.sh",
        "pipeline/data/search.py", "pipeline/data/ingest.py",
        "pipeline/ndvi/process.py", "pipeline/ndvi/job.py", "pipeline/ndvi/aggregate.py",
        "pipeline/common/config.py", "pipeline/common/contracts.py",
        "pipeline/common/storage.py", "pipeline/common/timing.py",
        "benchmarks/run_experiments.py", "benchmarks/experiments", "benchmarks/results",
        "notebooks/01_explore_data.ipynb", "notebooks/02_pipeline_demo.ipynb",
        "notebooks/03_benchmark_analysis.ipynb", "notebooks/04_ndvi_results.ipynb",
        "tests/fixtures/make_fixture.py",
        "report/essays", "report/sections", "report/figures", "slides",
        "docs/PLAN.md", "docs/COSTS.md", "docs/course",
        ".claude/settings.json", ".githooks/commit-msg", ".githooks/pre-commit",
        ".githooks/check-history", ".github/workflows/checks.yml",
    ]  # fmt: skip
    missing = [path for path in expected if not (ROOT / path).exists()]
    assert not missing


def test_notebooks_are_valid():
    notebooks = sorted((ROOT / "notebooks").glob("*.ipynb"))
    assert [path.name[:2] for path in notebooks] == ["01", "02", "03", "04"]
    for path in notebooks:
        notebook = json.loads(path.read_text(encoding="utf-8"))
        assert notebook["nbformat"] == 4
        assert all(cell["cell_type"] in {"markdown", "code"} for cell in notebook["cells"])


# --- no AI attribution ---------------------------------------------------------


def test_claude_settings_turn_attribution_off():
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert settings["attribution"] == {"commit": "", "pr": "", "sessionUrl": False}


def test_agent_rules_carry_the_rule():
    for name in ("AGENTS.md", "CLAUDE.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "carry no AI attribution" in text
        assert "never change `user.name` or `user.email`" in text


def test_hook_and_history_check_share_one_pattern():
    assert _pattern(HOOKS / "commit-msg") == _pattern(HOOKS / "check-history")


def test_the_plan_shows_the_hook_that_is_installed():
    plan = (ROOT / "docs" / "PLAN.md").read_text(encoding="utf-8")
    assert (HOOKS / "commit-msg").read_text(encoding="utf-8").strip() in plan


def test_env_example_holds_names_only():
    lines = (ROOT / ".env.example").read_text(encoding="utf-8").splitlines()
    pairs = dict(line.split("=", 1) for line in lines if line and not line.startswith("#"))
    assert set(pairs) == {
        "GCP_PROJECT_ID",
        "GCS_BUCKET",
        "GOOGLE_APPLICATION_CREDENTIALS",
        "CDSE_S3_ACCESS_KEY",
        "CDSE_S3_SECRET_KEY",
    }
    assert set(pairs.values()) == {""}


def _git(repo: Path, *args: str, check: bool = True, **env: str) -> subprocess.CompletedProcess:
    """Run git in a scratch repository, cut off from the machine's own git settings."""
    empty = repo / ".empty-gitconfig"
    empty.touch()
    environment = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(empty),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test Person",
        "GIT_AUTHOR_EMAIL": "person@example.com",
        "GIT_COMMITTER_NAME": "Test Person",
        "GIT_COMMITTER_EMAIL": "person@example.com",
        **env,
    }
    return subprocess.run(
        [GIT, "-C", str(repo), *args], env=environment, check=check, capture_output=True, text=True
    )


def _scratch_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    hooks = repo / ".githooks"
    hooks.mkdir(parents=True)
    for name in ("commit-msg", "pre-commit", "check-history"):
        shutil.copy(HOOKS / name, hooks / name)
        (hooks / name).chmod(0o755)
    _git(repo, "init", "--quiet")
    _git(repo, "config", "core.hooksPath", ".githooks")
    return repo


def _commit(repo: Path, message: str, *flags: str, **env: str) -> subprocess.CompletedProcess:
    (repo / "file.txt").write_text(message, encoding="utf-8")
    _git(repo, "add", "file.txt")
    return _git(repo, "commit", "--quiet", *flags, "-m", message, check=False, **env)


def _check(repo: Path, *args: str, **env: str) -> subprocess.CompletedProcess:
    script = str(repo / ".githooks" / "check-history")
    environment = {
        **os.environ,
        "GIT_CONFIG_GLOBAL": str(repo / ".empty-gitconfig"),
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_AUTHOR_NAME": "Test Person",
        "GIT_AUTHOR_EMAIL": "person@example.com",
        "GIT_COMMITTER_NAME": "Test Person",
        "GIT_COMMITTER_EMAIL": "person@example.com",
        **env,
    }
    return subprocess.run(
        [SH, script, *args],
        cwd=repo,
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )


@needs_sh_and_git
def test_commit_hook_strips_ai_lines_and_keeps_people(tmp_path):
    repo = _scratch_repo(tmp_path)
    message = "Add ingest\n\nStreams four files at a time.\n\nCo-authored-by: George <george@example.com>\n"
    assert _commit(repo, message + AI_LINES).returncode == 0

    saved = _git(repo, "log", "-1", "--format=%B").stdout
    assert "Streams four files at a time." in saved
    assert "Co-authored-by: George <george@example.com>" in saved
    for word in ("claude", "copilot", "generated with", "anthropic"):
        assert word not in saved.lower()
    assert _check(repo).returncode == 0


@needs_sh_and_git
def test_history_check_catches_a_bypassed_hook(tmp_path):
    repo = _scratch_repo(tmp_path)
    assert _commit(repo, "A clean commit").returncode == 0
    assert _check(repo).returncode == 0

    assert _commit(repo, "Sneaky\n\n" + AI_LINES, "--no-verify").returncode == 0
    result = _check(repo)
    assert result.returncode == 1
    assert "AI attribution" in result.stdout and "Sneaky" in result.stdout
    # a range that leaves the bad commit out passes
    assert _check(repo, "HEAD~1").returncode == 0


@needs_sh_and_git
def test_tool_accounts_cannot_commit_or_pass_the_check(tmp_path):
    repo = _scratch_repo(tmp_path)
    assert _commit(repo, "By a person").returncode == 0

    tool = {"GIT_AUTHOR_NAME": "Claude", "GIT_AUTHOR_EMAIL": "noreply@anthropic.com"}
    refused = _commit(repo, "By a tool", **tool)
    assert refused.returncode != 0
    assert "commit refused" in refused.stderr
    assert _check(repo, "--identity", **tool).returncode == 1
    assert _check(repo, "--identity").stdout.strip() == "Test Person <person@example.com>"
    nobody = _check(repo, "--identity", GIT_AUTHOR_NAME="", GIT_AUTHOR_EMAIL="")
    assert nobody.returncode == 1 and "not set" in nobody.stdout

    assert _commit(repo, "By a tool", "--no-verify", **tool).returncode == 0
    result = _check(repo)
    assert result.returncode == 1
    assert "tool account" in result.stdout

    bot = {
        "GIT_COMMITTER_NAME": "some-app[bot]",
        "GIT_COMMITTER_EMAIL": "1+some-app[bot]@users.noreply.github.com",
    }
    assert _check(repo, "--identity", **bot).returncode == 1
    merged_on_github = {"GIT_COMMITTER_NAME": "GitHub", "GIT_COMMITTER_EMAIL": "noreply@github.com"}
    assert _check(repo, "--identity", **merged_on_github).returncode == 0


@needs_sh_and_git
def test_shell_and_python_read_env_files_alike(tmp_path):
    """infra/_common.sh and pipeline.common.config follow the same .env rules."""
    from pipeline.common import config

    root = tmp_path / "root"
    (root / "infra").mkdir(parents=True)
    shutil.copy(ROOT / "infra" / "_common.sh", root / "infra" / "_common.sh")
    (root / ".env").write_text(
        '# comment\n\nSAT_A=plain\nSAT_B="two words"\nSAT_C=\nSAT_D=a=b\nSAT_E=kept\r\nbad line\n',
        encoding="utf-8",
    )
    (root / "infra" / "probe.sh").write_text(
        '. "$(dirname "$0")/_common.sh"\n'
        "load_env\n"
        'printf "%s|%s|%s|%s|%s\\n" "$SAT_A" "$SAT_B" "${SAT_C-unset}" "$SAT_D" "$SAT_E"\n',
        encoding="utf-8",
    )
    environment = {key: value for key, value in os.environ.items() if not key.startswith("SAT_")}
    environment.update(SAT_E="from-shell", PY="python-is-not-needed-here")
    result = subprocess.run(
        [SH, str(root / "infra" / "probe.sh")],
        env=environment,
        check=False,
        capture_output=True,
        text=True,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "plain|two words|unset|a=b|from-shell"

    pairs = config.load_env(root / ".env")
    assert pairs == {"SAT_A": "plain", "SAT_B": "two words", "SAT_D": "a=b", "SAT_E": "kept"}
    for name in pairs:
        os.environ.pop(name, None)


# --- the Java that Spark can start on ----------------------------------------------

JAVA_VERSION_LINES = [
    ('java version "1.8.0_392"', 8),
    ('openjdk version "11.0.21" 2023-10-17', 11),
    ('openjdk version "17.0.9" 2023-10-17 LTS', 17),
    ('openjdk version "21.0.13.1" 2026-11-17', 21),
    ('openjdk version "25" 2025-09-16', 25),
]


def _fake_java(folder: Path, version_line: str) -> Path:
    """An executable that answers `java -version` the way a JDK does, on stderr."""
    folder.mkdir(parents=True)
    java = folder / "java"
    java.write_text(f"#!/bin/sh\necho '{version_line}' >&2\n", encoding="utf-8")
    java.chmod(0o755)
    return java


@needs_sh_and_git
@pytest.mark.parametrize(("version_line", "major"), JAVA_VERSION_LINES)
def test_shell_and_python_read_the_java_version_alike(tmp_path, monkeypatch, version_line, major):
    """infra/_common.sh (make doctor) and tests/conftest.py (the Spark tests) share one rule."""
    from tests import conftest

    root = tmp_path / "root"
    (root / "infra").mkdir(parents=True)
    shutil.copy(ROOT / "infra" / "_common.sh", root / "infra" / "_common.sh")
    (root / "infra" / "probe.sh").write_text(
        '. "$(dirname "$0")/_common.sh"\n'
        'printf "%s|%s|%s\\n" "$(spark_java)" "$(java_major "$(spark_java)")" "$SPARK_MAX_JAVA"\n',
        encoding="utf-8",
    )
    on_path = _fake_java(tmp_path / "path", version_line)
    in_home = _fake_java(tmp_path / "home" / "bin", 'openjdk version "17.0.9" 2023-10-17')

    def probe() -> str:
        result = subprocess.run(
            [SH, str(root / "infra" / "probe.sh")],
            env=dict(os.environ),
            check=False,
            capture_output=True,
            text=True,
        )
        assert result.returncode == 0, result.stderr
        return result.stdout.strip()

    # without JAVA_HOME, the java on PATH counts
    monkeypatch.delenv("JAVA_HOME", raising=False)
    monkeypatch.setenv("PATH", f"{on_path.parent}{os.pathsep}{os.environ['PATH']}")
    assert conftest.spark_java() == str(on_path)
    assert conftest.java_major(version_line + "\nOpenJDK Runtime Environment\n") == major
    assert probe() == f"{on_path}|{major}|{conftest.SPARK_MAX_JAVA}"

    # JAVA_HOME wins over PATH, as in Spark's launcher
    monkeypatch.setenv("JAVA_HOME", str(in_home.parents[1]))
    assert conftest.spark_java() == str(in_home)
    assert probe() == f"{in_home}|17|{conftest.SPARK_MAX_JAVA}"


def test_java_major_gives_none_without_a_version():
    from tests import conftest

    assert conftest.java_major("Unable to locate a Java Runtime.") is None
