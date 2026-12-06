"""Shared test fixtures.

Acceptance tests for parts that are not built yet carry an xfail mark that
names the owner. They show up as "xfailed" until the function exists; then the
owner deletes the mark and the test must pass.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path

import pytest

from pipeline.common import storage
from tests.fixtures import make_fixture


@pytest.fixture(scope="session")
def fixture_root(tmp_path_factory) -> Path:
    """The synthetic dataset, written once per test session. Treat it as read-only."""
    root = tmp_path_factory.mktemp("fixture")
    make_fixture.write_fixture(root)
    return root


@pytest.fixture(scope="session")
def manifest(fixture_root) -> list[dict]:
    """The four-scene manifest of the fixture."""
    return storage.read_manifest(storage.manifest_uri(fixture_root, 4))


@pytest.fixture(scope="session")
def spark():
    """A local Spark session; tests that ask for it are skipped without Java or pyspark."""
    if shutil.which("java") is None:
        pytest.skip("Java is not installed, so the Spark tests are skipped")
    pytest.importorskip("pyspark")
    from pyspark.sql import SparkSession

    # Spark's workers must run the interpreter of the tests, not whatever python3
    # is on PATH, and must find the pipeline package from any working directory.
    os.environ.setdefault("PYSPARK_PYTHON", sys.executable)
    root = str(Path(__file__).resolve().parents[1])
    os.environ["PYTHONPATH"] = os.pathsep.join(filter(None, [root, os.environ.get("PYTHONPATH")]))
    session = (
        SparkSession.builder.master("local[2]")
        .appName("tests")
        .config("spark.ui.enabled", "false")
        .config("spark.sql.shuffle.partitions", "2")
        .getOrCreate()
    )
    yield session
    session.stop()
