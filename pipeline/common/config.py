"""Project settings: config/project.yaml, with overrides from the environment.

Nothing in config/project.yaml is secret. Keys and per-person values live in a
git-ignored .env file (see .env.example), which load_env() reads.

    from pipeline.common import config

    cfg = config.load_config()
    region = config.get(cfg, "gcp.region")
    bucket = config.require(cfg, "gcp.bucket")    # fails while it is still CHANGE_ME

From a shell:

    python -m pipeline.common.config get cluster.num_workers
    python -m pipeline.common.config require gcp.bucket

The Spark job must not use this module on the cluster: there the package
arrives as a zip without config/project.yaml. The job gets everything from its
arguments and from Spark properties.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[2]
CONFIG_PATH = ROOT / "config" / "project.yaml"
ENV_PATH = ROOT / ".env"
PLACEHOLDER = "CHANGE_ME"

# Environment variables that replace a setting when they are set and not empty.
ENV_OVERRIDES = {
    "GCP_PROJECT_ID": "gcp.project_id",
    "GCS_BUCKET": "gcp.bucket",
}

_MISSING = object()


class ConfigError(ValueError):
    """A setting is missing or still a placeholder."""


def load_env(path: str | os.PathLike = ENV_PATH) -> dict[str, str]:
    """Copy the KEY=value lines of a .env file into os.environ.

    A variable that is already set wins, empty values are skipped, and a
    missing file is fine. Returns the pairs read from the file.
    infra/_common.sh has the same rules for the shell scripts.
    """
    pairs: dict[str, str] = {}
    path = Path(path)
    if not path.is_file():
        return pairs
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key, value = key.strip(), value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        if not key.isidentifier() or not value:
            continue
        pairs[key] = value
        if not os.environ.get(key):
            os.environ[key] = value
    return pairs


def load_config(path: str | os.PathLike = CONFIG_PATH, *, env: bool = True) -> dict[str, Any]:
    """Read the project settings. With env=True, apply .env and ENV_OVERRIDES on top."""
    with open(path, encoding="utf-8") as handle:
        cfg = yaml.safe_load(handle) or {}
    if env:
        load_env()
        for name, key in ENV_OVERRIDES.items():
            value = os.environ.get(name)
            if value:
                section, _, leaf = key.rpartition(".")
                get(cfg, section)[leaf] = value
    return cfg


def get(cfg: dict[str, Any], key: str, default: Any = _MISSING) -> Any:
    """Look up a dotted key such as "cluster.num_workers"."""
    node: Any = cfg
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            if default is _MISSING:
                raise ConfigError(f"setting not found: {key}")
            return default
        node = node[part]
    return node


def require(cfg: dict[str, Any], key: str) -> Any:
    """Like get(), but fail while the value is empty or still CHANGE_ME."""
    value = get(cfg, key)
    if value is None or value == "" or value == PLACEHOLDER:
        raise ConfigError(
            f"{key} is not set: fill it in config/project.yaml or in .env (see .env.example)"
        )
    return value


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.common.config", description="Print one project setting."
    )
    parser.add_argument(
        "mode", choices=["get", "require"], help="require fails on a missing or CHANGE_ME value"
    )
    parser.add_argument("key", help='dotted key, for example "gcp.region"')
    args = parser.parse_args(argv)
    cfg = load_config()
    try:
        value = require(cfg, args.key) if args.mode == "require" else get(cfg, args.key)
    except ConfigError as exc:
        print(exc, file=sys.stderr)
        return 1
    # Lists print space-separated, ready for a shell loop.
    print(" ".join(str(item) for item in value) if isinstance(value, list) else value)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
