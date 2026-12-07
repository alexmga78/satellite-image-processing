"""Shared test fixtures.

Acceptance tests for parts that are not built yet carry an xfail mark that
names the owner. They show up as "xfailed" until the function exists; then the
owner deletes the mark and the test must pass.
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pipeline.common import storage
from tests.fixtures import make_fixture

# Spark 3.5 runs on Java 8, 11 and 17, and in practice up to 22. From Java 23 on
# it cannot start: Hadoop calls Subject.getSubject, which those releases refuse.
# infra/_common.sh has the same rules for make doctor.
SPARK_MAX_JAVA = 22


def java_major(version_output: str) -> int | None:
    """The major version in the output of `java -version`: 8 for "1.8.0_392", 21 for "21.0.2"."""
    found = re.search(r'version "(\d+)(?:\.(\d+))?', version_output)
    if not found:
        return None
    first, second = int(found.group(1)), found.group(2)
    return int(second) if first == 1 and second else first


def spark_java() -> str | None:
    """The java that Spark's launcher starts: JAVA_HOME's when that is set, else the PATH's."""
    home = os.environ.get("JAVA_HOME")
    if home:
        return shutil.which("java", path=str(Path(home) / "bin"))
    return shutil.which("java")


def _no_spark(reason: str) -> None:
    """Skip the Spark tests, or fail where they must run: the checks set REQUIRE_SPARK."""
    if os.environ.get("REQUIRE_SPARK"):
        pytest.fail(f"the Spark tests cannot run: {reason}", pytrace=False)
    pytest.skip(f"the Spark tests are skipped: {reason}")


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
    """A local Spark session; tests that ask for it are skipped without a usable Java or pyspark."""
    java = spark_java()
    if java is None:
        _no_spark("Java is not installed")
    shown = subprocess.run([java, "-version"], capture_output=True, text=True, check=False)
    major = java_major(shown.stderr + shown.stdout)
    if major is None:
        _no_spark("java did not report a version (is a JDK installed?)")
    if major > SPARK_MAX_JAVA:
        _no_spark(
            f"Java {major} is too new for Spark 3.5; install JDK 17 or 21 and point JAVA_HOME at it"
        )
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
