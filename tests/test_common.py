"""pipeline.common: settings, contracts, storage paths, timing (B)."""

from __future__ import annotations

import copy
import time
from typing import ClassVar

import pytest

from pipeline.common import cli, config, contracts, storage
from pipeline.common.timing import timed

# --- config ------------------------------------------------------------------


def test_project_settings_have_what_the_plan_fixes():
    cfg = config.load_config(env=False)
    assert config.get(cfg, "gcp.region") == "europe-west1"
    assert config.get(cfg, "cluster.num_workers") == 3
    assert config.get(cfg, "cluster.master_machine_type") == "e2-standard-2"
    assert config.get(cfg, "cluster.worker_machine_type") == "e2-standard-2"
    assert config.get(cfg, "cluster.max_idle") == "30m"
    assert config.get(cfg, "cluster.max_age") == "10h"
    assert config.get(cfg, "data.collection") == "sentinel-2-l2a"
    assert tuple(config.get(cfg, "data.tiers")) == contracts.TIERS
    assert config.get(cfg, "data.max_parallel_streams") == 4


def test_cluster_fits_the_cpu_quota():
    cfg = config.load_config(env=False)
    vcpus_per_vm = 2  # e2-standard-2
    wanted = (config.get(cfg, "cluster.num_workers") + 1) * vcpus_per_vm
    assert wanted <= config.get(cfg, "cluster.cpu_quota")


def test_get_default_and_missing_key():
    cfg = {"a": {"b": 1}}
    assert config.get(cfg, "a.b") == 1
    assert config.get(cfg, "a.missing", default=None) is None
    with pytest.raises(config.ConfigError):
        config.get(cfg, "a.missing")


def test_require_rejects_placeholders():
    cfg = {"gcp": {"bucket": config.PLACEHOLDER, "region": "europe-west1", "zone": ""}}
    assert config.require(cfg, "gcp.region") == "europe-west1"
    with pytest.raises(config.ConfigError):
        config.require(cfg, "gcp.bucket")
    with pytest.raises(config.ConfigError):
        config.require(cfg, "gcp.zone")


def test_environment_overrides_the_file(monkeypatch):
    monkeypatch.setenv("GCS_BUCKET", "bucket-from-env")
    monkeypatch.setenv("GCP_PROJECT_ID", "project-from-env")
    cfg = config.load_config()
    assert config.get(cfg, "gcp.bucket") == "bucket-from-env"
    assert config.get(cfg, "gcp.project_id") == "project-from-env"


def test_load_env_rules(tmp_path, monkeypatch):
    env_file = tmp_path / ".env"
    env_file.write_text(
        "# a comment\n"
        "\n"
        "SAT_TEST_PLAIN=value-1\n"
        'SAT_TEST_QUOTED="value 2"\n'
        "SAT_TEST_EMPTY=\n"
        "SAT_TEST_ALREADY_SET=from-file\n"
        "SAT_TEST_EQUALS=a=b\n"
        "not a pair\n",
        encoding="utf-8",
    )
    environment = {"SAT_TEST_ALREADY_SET": "from-shell"}
    monkeypatch.setattr(config.os, "environ", environment)

    pairs = config.load_env(env_file)

    assert pairs == {
        "SAT_TEST_PLAIN": "value-1",
        "SAT_TEST_QUOTED": "value 2",
        "SAT_TEST_ALREADY_SET": "from-file",
        "SAT_TEST_EQUALS": "a=b",
    }
    assert environment == {
        "SAT_TEST_PLAIN": "value-1",
        "SAT_TEST_QUOTED": "value 2",
        "SAT_TEST_ALREADY_SET": "from-shell",
        "SAT_TEST_EQUALS": "a=b",
    }


def test_load_env_without_a_file(tmp_path):
    assert config.load_env(tmp_path / "missing.env") == {}


def test_config_command_line(capsys):
    assert config.main(["get", "gcp.region"]) == 0
    assert capsys.readouterr().out.strip() == "europe-west1"
    assert config.main(["get", "data.tiers"]) == 0
    assert capsys.readouterr().out.strip() == "1 4 16 64"
    assert config.main(["get", "no.such.key"]) == 1


# --- contracts ---------------------------------------------------------------


def test_examples_follow_their_contracts():
    contracts.validate_manifest([contracts.EXAMPLE_MANIFEST_ENTRY])
    contracts.validate_run_record(contracts.EXAMPLE_RUN_RECORD)
    assert set(contracts.SUBMIT_PROPERTIES) == set(contracts.SUBMIT_DEFAULTS)
    assert set(contracts.SUBMIT_PROPERTIES) <= set(contracts.RUN_RECORD_FIELDS)


def test_contracts_match_the_plan():
    assert list(contracts.MANIFEST_FIELDS) == [
        "scene_id", "tile", "datetime", "cloud_cover", "b04", "b08", "scl", "boa_offset", "bytes",
    ]  # fmt: skip
    assert list(contracts.RUN_RECORD_FIELDS) == [
        "run_id", "git_commit", "manifest", "n_scenes", "input_bytes", "workers", "executors",
        "executor_cores", "window", "n_tasks", "machine_type", "region", "image_version",
        "t_total_s", "t_read_s", "t_compute_s", "t_write_s", "t_aggregate_s", "status",
    ]  # fmt: skip
    assert list(contracts.EXPERIMENT_FIELDS) == [
        "tier", "window", "executors", "executor_cores", "repeats",
    ]  # fmt: skip


def test_manifest_problems_are_all_reported(manifest):
    assert contracts.validate_manifest(manifest) is manifest

    broken = copy.deepcopy(manifest)
    del broken[0]["boa_offset"]
    broken[1]["bytes"] = "many"
    broken[2]["scene_id"] = broken[3]["scene_id"]
    with pytest.raises(contracts.ContractError) as error:
        contracts.validate_manifest(broken)
    message = str(error.value)
    assert "scene 0: field 'boa_offset' is missing" in message
    assert "scene 1: field 'bytes'" in message
    assert "more than once" in message

    for not_a_manifest in ([], {}, None, "tier_01.json"):
        with pytest.raises(contracts.ContractError):
            contracts.validate_manifest(not_a_manifest)


def test_true_is_not_a_number(manifest):
    broken = copy.deepcopy(manifest)
    broken[0]["cloud_cover"] = True
    with pytest.raises(contracts.ContractError):
        contracts.validate_manifest(broken)


def test_extra_manifest_keys_are_allowed(manifest):
    extended = copy.deepcopy(manifest)
    extended[0]["source"] = {"b04": "s3://eodata/..."}
    contracts.validate_manifest(extended)


def test_nested_tiers(manifest):
    contracts.validate_nested_tiers({1: manifest[:1], 4: manifest})
    with pytest.raises(contracts.ContractError, match="expected 4"):
        contracts.validate_nested_tiers({1: manifest[:1], 4: manifest[:3]})
    with pytest.raises(contracts.ContractError, match="smaller tier"):
        contracts.validate_nested_tiers({1: manifest[3:], 4: manifest[:3] + manifest[:1]})


def test_run_record_problems():
    record = dict(contracts.EXAMPLE_RUN_RECORD)
    record["status"] = "done"
    with pytest.raises(contracts.ContractError, match="status"):
        contracts.validate_run_record(record)

    record = dict(contracts.EXAMPLE_RUN_RECORD)
    del record["image_version"]
    record["n_tasks"] = 12.5
    with pytest.raises(contracts.ContractError) as error:
        contracts.validate_run_record(record)
    assert "image_version" in str(error.value) and "n_tasks" in str(error.value)


def test_experiment_problems():
    good = {"tier": 16, "window": 2048, "executors": 3, "executor_cores": 2, "repeats": 3}
    assert contracts.validate_experiment([good]) == [good]
    for change in (
        {"tier": 8},
        {"window": 1001},
        {"window": 0},
        {"repeats": 0},
        {"executors": "3"},
    ):
        with pytest.raises(contracts.ContractError):
            contracts.validate_experiment([{**good, **change}])
    with pytest.raises(contracts.ContractError):
        contracts.validate_experiment([])


def test_contracts_command_line(fixture_root, tmp_path, capsys):
    assert contracts.main(["manifest", storage.manifest_uri(fixture_root, 4)]) == 0
    assert "4 scene(s)" in capsys.readouterr().out

    record_path = storage.write_run_record(tmp_path, contracts.EXAMPLE_RUN_RECORD)
    assert contracts.main(["run-record", record_path]) == 0

    storage.write_json(record_path, {"run_id": "incomplete"})
    assert contracts.main(["run-record", record_path]) == 1
    assert "is missing" in capsys.readouterr().err


# --- storage -----------------------------------------------------------------


def test_paths_follow_the_bucket_layout():
    root = "gs://bucket"
    assert storage.raw_uri(root, "SCENE", "B04.jp2") == "gs://bucket/raw/SCENE/B04.jp2"
    assert storage.manifest_uri(root, 1) == "gs://bucket/manifests/tier_01.json"
    assert storage.manifest_uri(root, 64) == "gs://bucket/manifests/tier_64.json"
    assert storage.output_prefix(root, "run-1") == "gs://bucket/outputs/run-1"
    assert storage.ndvi_prefix(root, "run-1") == "gs://bucket/outputs/run-1/ndvi"
    assert storage.stats_prefix(root, "run-1") == "gs://bucket/outputs/run-1/stats"
    assert storage.result_uri(root, "run-1") == "gs://bucket/results/run-1.json"
    assert storage.code_prefix(root) == "gs://bucket/code"
    assert storage.manifest_uri("gs://bucket/", 4) == "gs://bucket/manifests/tier_04.json"


def test_bucket_root_comes_from_the_settings():
    assert storage.bucket_root({"gcp": {"bucket": "my-bucket"}}) == "gs://my-bucket"
    assert storage.bucket_root({"gcp": {"bucket": "gs://my-bucket/"}}) == "gs://my-bucket"
    with pytest.raises(config.ConfigError):
        storage.bucket_root({"gcp": {"bucket": config.PLACEHOLDER}})


def test_json_round_trip_on_a_local_root(tmp_path):
    uri = storage.result_uri(tmp_path, "run-1")
    assert not storage.exists(uri)
    storage.write_json(uri, {"a": [1, 2], "b": "ü"})
    assert storage.exists(uri)
    assert storage.read_json(uri) == {"a": [1, 2], "b": "ü"}


def test_manifests_are_checked_when_written_and_read(manifest, tmp_path):
    written = storage.write_manifests(tmp_path, {1: manifest[:1], 4: manifest})
    assert written == [storage.manifest_uri(tmp_path, 1), storage.manifest_uri(tmp_path, 4)]
    assert storage.read_manifest(written[1]) == manifest

    with pytest.raises(contracts.ContractError):
        storage.write_manifests(tmp_path / "bad", {4: manifest[:2]})
    assert not (tmp_path / "bad").exists()


def test_run_records_are_checked_when_written_and_read(tmp_path):
    uri = storage.write_run_record(tmp_path, contracts.EXAMPLE_RUN_RECORD)
    assert uri == storage.result_uri(tmp_path, contracts.EXAMPLE_RUN_RECORD["run_id"])
    assert storage.read_run_record(uri) == contracts.EXAMPLE_RUN_RECORD
    with pytest.raises(contracts.ContractError):
        storage.write_run_record(tmp_path, {"run_id": "incomplete"})


class _FakeBlob:
    """Stands in for a google-cloud-storage blob, so no test needs the cloud."""

    objects: ClassVar[dict[str, str]] = {}

    def __init__(self, uri: str):
        self.uri = uri

    def exists(self) -> bool:
        return self.uri in self.objects

    def download_as_text(self, encoding: str = "utf-8") -> str:
        return self.objects[self.uri]

    def upload_from_string(self, text: str, content_type: str = "text/plain") -> None:
        self.objects[self.uri] = text


def test_gs_uris_go_to_the_bucket_client(monkeypatch):
    monkeypatch.setattr(storage, "_blob", _FakeBlob)
    monkeypatch.setattr(_FakeBlob, "objects", {})
    uri = storage.result_uri("gs://bucket", "run-1")
    assert storage.is_remote(uri)
    assert not storage.exists(uri)
    storage.write_json(uri, {"status": "ok"})
    assert storage.exists(uri)
    assert storage.read_json(uri) == {"status": "ok"}
    assert list(_FakeBlob.objects) == ["gs://bucket/results/run-1.json"]


# --- timing and command-line helper ------------------------------------------


def test_timed_adds_up_and_survives_errors():
    timings: dict[str, float] = {}
    with timed(timings, "t_read_s"):
        time.sleep(0.01)
    first = timings["t_read_s"]
    assert first >= 0.01
    with pytest.raises(RuntimeError), timed(timings, "t_read_s"):
        raise RuntimeError("boom")
    assert timings["t_read_s"] >= first


def test_a_stub_exits_with_code_3(capsys):
    def stub():
        raise NotImplementedError("X · sprint 1: something")

    with pytest.raises(SystemExit) as stopped:
        cli.run_main(stub)
    assert stopped.value.code == cli.EXIT_NOT_IMPLEMENTED == 3
    assert "not implemented yet: X · sprint 1: something" in capsys.readouterr().err

    with pytest.raises(SystemExit) as stopped:
        cli.run_main(lambda: None)
    assert stopped.value.code == 0
