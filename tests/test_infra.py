"""infra/: the cluster, submit and doctor scripts (B).

The scripts run for real, against a gcloud that only records what it is asked
and answers from a few files. So every flag and every Spark property is
checked without a cloud login and without a cluster.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from infra import cluster_check, spark_properties
from pipeline.common import config, contracts, storage
from pipeline.ndvi import job

ROOT = Path(__file__).resolve().parents[1]
SH = shutil.which("sh")
BASH = shutil.which("bash")
needs_sh = pytest.mark.skipif(SH is None, reason="needs sh")
needs_bash = pytest.mark.skipif(BASH is None, reason="needs bash")

PROJECT = "test-project"
BUCKET = "test-bucket"
ROOT_URI = f"gs://{BUCKET}"

# What `gcloud dataproc clusters describe --format=json` reports, cut to what we read.
# The numbers are those of an e2-standard-2 worker.
CLUSTER = {
    "clusterName": "sat-cluster",
    "status": {"state": "RUNNING"},
    "config": {
        "workerConfig": {
            "numInstances": 3,
            "machineTypeUri": "https://www.googleapis.com/compute/v1/projects/p/zones/z/machineTypes/e2-standard-2",
        },
        "softwareConfig": {
            "imageVersion": "2.3.7-debian12",
            "properties": {
                "yarn:yarn.nodemanager.resource.memory-mb": "6554",
                "yarn:yarn.nodemanager.resource.cpu-vcores": "2",
                "yarn:yarn.scheduler.minimum-allocation-mb": "1",
                "spark:spark.yarn.am.memory": "640m",
            },
        },
    },
}

FAKE_GCLOUD = r'''#!{python}
"""A gcloud for the tests: it records each call and answers from files in $FAKE_GCLOUD."""
import json
import os
import shutil
import sys
from pathlib import Path

state = Path(os.environ["FAKE_GCLOUD"])
BOOLEAN = {{"--quiet", "--enable-component-gateway"}}

words, flags, job_args = [], {{}}, []
args = sys.argv[1:]
while args:
    arg = args.pop(0)
    if arg == "--":
        job_args, args = args, []
    elif arg.startswith("--") and "=" in arg:
        name, _, value = arg.partition("=")
        flags[name] = value
    elif arg in BOOLEAN:
        flags[arg] = True
    elif arg.startswith("--"):
        flags[arg] = args.pop(0)
    else:
        words.append(arg)
with open(state / "calls.jsonl", "a", encoding="utf-8") as log:
    log.write(json.dumps({{"words": words, "flags": flags, "job_args": job_args}}) + "\n")


def read(name, default=""):
    path = state / name
    return path.read_text(encoding="utf-8") if path.exists() else default


command = " ".join(words)
for failing in read("fail").splitlines():
    if failing and command.startswith(failing):
        print(f"ERROR: (gcloud) the test made this fail: {{failing}}", file=sys.stderr)
        raise SystemExit(1)

clusters = read("clusters").split()
form = str(flags.get("--format", ""))
if command == "dataproc clusters list":
    wanted = flags.get("--filter")
    names = [name for name in clusters if not wanted or wanted == f"clusterName={{name}}"]
    if form.startswith("value"):
        print("".join(name + "\n" for name in names), end="")
    elif names:
        print("NAME  STATE  SINCE  WORKERS")
        for name in names:
            print(f"{{name}}  RUNNING  2026-12-07T00:10:00.000Z  3")
elif command.startswith("dataproc clusters describe"):
    if words[3] not in clusters:
        print("ERROR: NOT_FOUND", file=sys.stderr)
        raise SystemExit(1)
    if form == "json":
        print(read("cluster.json"))
    elif "JupyterLab" in form:
        print("https://gateway.test/jupyter/lab/")
    elif "stateStartTime" in form:
        print("2026-12-07T00:10:00.000Z\t2026-12-07T00:00:00.000Z;2026-12-07T00:05:00.000Z")
elif command.startswith("dataproc clusters create"):
    (state / "clusters").write_text("\n".join([*clusters, words[3]]), encoding="utf-8")
elif command.startswith("dataproc clusters delete"):
    (state / "clusters").write_text("\n".join(c for c in clusters if c != words[3]), encoding="utf-8")
elif command.startswith("compute machine-types describe"):
    print(read("guest_cpus", "2").strip())
elif command == "compute project-info describe":
    print(read("project_quotas", "CPUS_ALL_REGIONS\t12.0\nNETWORKS\t5.0\n"), end="")
elif command.startswith("compute regions describe"):
    print(read("region_quotas", "CPUS\t200.0\nE2_CPUS\t24.0\n"), end="")
elif command == "auth list":
    print(read("account"), end="")
elif command.startswith("storage cp"):
    uploads = state / "uploads"
    uploads.mkdir(exist_ok=True)
    for source in words[2:-1]:
        shutil.copy(source, uploads / Path(source).name)
elif command.startswith("dataproc jobs submit pyspark"):
    print("the job's own output would be here")
    raise SystemExit(int(read("job_exit", "0")))
'''

FAKE_PYTHON = """#!/bin/sh
# The project's Python, except that the doctor checks which need the network only leave a note.
if [ "$1 $2" = "-m infra.doctor_checks" ]; then
  echo "$3" >>"$FAKE_GCLOUD/python_checks"
  exit 0
fi
exec "{python}" "$@"
"""


class Cloud:
    """A fake gcloud on the PATH, its state folder, and the calls it recorded."""

    def __init__(self, tmp_path: Path):
        self.state = tmp_path / "gcloud"
        self.state.mkdir()
        self.bin = tmp_path / "bin"
        self.bin.mkdir()
        for name, text in (("gcloud", FAKE_GCLOUD), ("python", FAKE_PYTHON)):
            script = self.bin / name
            script.write_text(text.format(python=sys.executable), encoding="utf-8")
            script.chmod(0o755)
        self.set("cluster.json", json.dumps(CLUSTER))

    def set(self, name: str, text: str) -> None:
        (self.state / name).write_text(text, encoding="utf-8")

    def env(self, **extra: str) -> dict[str, str]:
        return {
            **os.environ,
            "PATH": f"{self.bin}{os.pathsep}{os.environ['PATH']}",
            "FAKE_GCLOUD": str(self.state),
            "PY": str(self.bin / "python"),
            "GCP_PROJECT_ID": PROJECT,
            "GCS_BUCKET": BUCKET,
            **extra,
        }

    def run(self, script: str, *args: str, **extra: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [SH, str(ROOT / "infra" / script), *args],
            env=self.env(**extra),
            check=False,
            capture_output=True,
            text=True,
        )

    @property
    def calls(self) -> list[dict]:
        log = self.state / "calls.jsonl"
        if not log.exists():
            return []
        return [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]

    def named(self, *words: str) -> list[dict]:
        """The recorded calls of one command, for example named("dataproc", "clusters", "create")."""
        return [call for call in self.calls if call["words"][: len(words)] == list(words)]


@pytest.fixture
def cloud(tmp_path):
    fake = Cloud(tmp_path)
    yield fake
    # Whatever a test ran: a different default project on someone's machine must not
    # receive our commands, so every call names the project itself.
    for call in fake.calls:
        if call["words"][:2] not in (["auth", "list"], ["projects", "describe"]):
            assert call["flags"].get("--project") == PROJECT, call


@pytest.fixture(scope="module")
def cfg() -> dict:
    return config.load_config(env=False)


# --- every script ------------------------------------------------------------------


@needs_sh
def test_the_shell_scripts_parse():
    scripts = sorted((ROOT / "infra").glob("*.sh"))
    assert {"cluster_up.sh", "cluster_down.sh", "cluster_status.sh", "submit.sh", "doctor.sh"} <= {
        script.name for script in scripts
    }
    for script in scripts:
        result = subprocess.run(
            [SH, "-n", str(script)], check=False, capture_output=True, text=True
        )
        assert result.returncode == 0, f"{script.name}: {result.stderr}"


# --- make cluster-status -------------------------------------------------------------


@needs_sh
def test_cluster_status_says_when_nothing_runs(cloud, cfg):
    result = cloud.run("cluster_status.sh")
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "no cluster is running"
    assert (
        cloud.named("dataproc", "clusters", "list")[0]["flags"]["--region"] == cfg["gcp"]["region"]
    )

    cloud.set("clusters", "sat-cluster")
    result = cloud.run("cluster_status.sh")
    assert result.returncode == 0, result.stderr
    assert "sat-cluster" in result.stdout and "RUNNING" in result.stdout
    assert "no cluster is running" not in result.stdout


@needs_sh
def test_cluster_status_fails_when_gcloud_fails(cloud):
    cloud.set("fail", "dataproc clusters list")
    result = cloud.run("cluster_status.sh")
    assert result.returncode != 0
    assert "no cluster is running" not in result.stdout


# --- make cluster-up -----------------------------------------------------------------


@needs_sh
def test_cluster_up_creates_the_cluster_of_the_settings(cloud, cfg):
    result = cloud.run("cluster_up.sh")
    assert result.returncode == 0, result.stderr

    cluster = cfg["cluster"]
    init = f"{ROOT_URI}/code/install_deps.sh"
    (create,) = cloud.named("dataproc", "clusters", "create")
    assert create["words"][3] == cluster["name"]
    # Exactly these flags: nothing that adds Spot or preemptible workers, or another machine.
    assert create["flags"] == {
        "--project": PROJECT,
        "--region": cfg["gcp"]["region"],
        "--zone": cfg["gcp"]["zone"],
        "--image-version": cluster["image_version"],
        "--master-machine-type": cluster["master_machine_type"],
        "--worker-machine-type": cluster["worker_machine_type"],
        "--num-workers": str(cluster["num_workers"]),
        "--master-boot-disk-size": f"{cluster['boot_disk_gb']}GB",
        "--worker-boot-disk-size": f"{cluster['boot_disk_gb']}GB",
        "--optional-components": "JUPYTER",
        "--enable-component-gateway": True,
        "--service-account": f"{cluster['vm_service_account']}@{PROJECT}.iam.gserviceaccount.com",
        "--initialization-actions": init,
        "--delete-max-idle": "30m",
        "--delete-max-age": "10h",
    }

    # The node setup script is uploaded before the cluster that runs it is created.
    upload = cloud.named("storage", "cp")[0]
    assert upload["words"][2:] == ["infra/init/install_deps.sh", init]
    assert cloud.calls.index(upload) < cloud.calls.index(create)
    uploaded = (cloud.state / "uploads" / "install_deps.sh").read_text(encoding="utf-8")
    assert uploaded == (ROOT / "infra" / "init" / "install_deps.sh").read_text(encoding="utf-8")

    assert "JupyterLab: https://gateway.test/jupyter/lab/" in result.stdout
    assert "make cluster-down" in result.stdout
    assert "30m" in result.stdout and "10h" in result.stdout


@needs_sh
def test_cluster_up_refuses_a_second_cluster(cloud):
    cloud.set("clusters", "somebody-elses-cluster")
    result = cloud.run("cluster_up.sh")
    assert result.returncode == 1
    assert "somebody-elses-cluster" in result.stderr
    assert "make cluster-down" in result.stderr
    assert not cloud.named("dataproc", "clusters", "create")
    assert not cloud.named("storage", "cp")


@needs_sh
def test_cluster_up_refuses_more_vcpus_than_the_quota(cloud, cfg):
    cloud.set("guest_cpus", "8")  # as if the settings named a larger machine
    result = cloud.run("cluster_up.sh")
    assert result.returncode == 1
    wanted = 8 * (cfg["cluster"]["num_workers"] + 1)
    assert f"{wanted} vCPUs" in result.stderr and str(cfg["cluster"]["cpu_quota"]) in result.stderr
    assert not cloud.named("dataproc", "clusters", "create")


@needs_sh
def test_cluster_up_says_what_to_do_when_creation_fails(cloud):
    cloud.set("fail", "dataproc clusters create")
    result = cloud.run("cluster_up.sh")
    assert result.returncode == 1
    assert "was not created" in result.stderr
    assert "make cluster-down" in result.stderr
    assert "JupyterLab" not in result.stdout


# --- make cluster-down ---------------------------------------------------------------


@needs_sh
def test_cluster_down_deletes_and_is_safe_to_repeat(cloud, cfg):
    name = cfg["cluster"]["name"]
    cloud.set("clusters", name)
    result = cloud.run("cluster_down.sh")
    assert result.returncode == 0, result.stderr
    (delete,) = cloud.named("dataproc", "clusters", "delete")
    assert delete["words"][3] == name
    assert delete["flags"]["--quiet"] is True
    assert delete["flags"]["--region"] == cfg["gcp"]["region"]
    # proof that nothing is left, and the line for docs/COSTS.md
    assert result.stdout.strip().endswith("no cluster is running")
    assert re.search(
        r"^\| \d{4}-\d{2}-\d{2} \| .+ \| <what for> \| \d+\.\d \| yes \|$",
        result.stdout,
        re.MULTILINE,
    )

    again = cloud.run("cluster_down.sh")
    assert again.returncode == 0, again.stderr
    assert again.stdout.strip() == "no cluster is running"
    assert len(cloud.named("dataproc", "clusters", "delete")) == 1


@needs_sh
def test_cluster_down_leaves_other_clusters_alone_and_shows_them(cloud):
    cloud.set("clusters", "somebody-elses-cluster")
    result = cloud.run("cluster_down.sh")
    assert result.returncode == 0, result.stderr
    assert not cloud.named("dataproc", "clusters", "delete")
    assert "somebody-elses-cluster" in result.stdout


# --- make submit ---------------------------------------------------------------------

RUN = ("--manifest", f"{ROOT_URI}/manifests/tier_16.json", "--window", "2048")


def _properties(call: dict) -> dict[str, str]:
    return dict(pair.split("=", 1) for pair in call["flags"]["--properties"].split(","))


@needs_sh
def test_submit_runs_the_job_the_plan_describes(cloud, cfg):
    cloud.set("clusters", cfg["cluster"]["name"])
    run_id = "e1-t16-w2048-x3c2-r1"
    result = cloud.run("submit.sh", *RUN, "--executors", "3", "--cores", "2", "--run-id", run_id)
    assert result.returncode == 0, result.stderr

    (submit,) = cloud.named("dataproc", "jobs", "submit", "pyspark")
    assert submit["words"][4] == f"{ROOT_URI}/code/job_main.py"
    assert submit["flags"]["--region"] == cfg["gcp"]["region"]
    assert submit["flags"]["--cluster"] == cfg["cluster"]["name"]
    assert submit["flags"]["--py-files"] == f"{ROOT_URI}/code/pipeline.zip"

    # The arguments are the frozen job interface, with the bucket as the storage root.
    args = job.build_parser().parse_args(submit["job_args"])
    assert vars(args) == {
        "manifest": f"{ROOT_URI}/manifests/tier_16.json",
        "window": 2048,
        "out": ROOT_URI,
        "run_id": run_id,
    }

    properties = _properties(submit)
    commit = properties.pop(contracts.SUBMIT_PROPERTIES["git_commit"])
    assert re.fullmatch(r"[0-9a-f]{7,}(-dirty)?", commit)
    assert properties == {
        "spark.executor.instances": "3",
        "spark.executor.cores": "2",
        "spark.dynamicAllocation.enabled": "false",
        "spark.executor.memory": "2048m",
        "spark.executor.memoryOverhead": "3482m",
        contracts.SUBMIT_PROPERTIES["workers"]: "3",
        contracts.SUBMIT_PROPERTIES["machine_type"]: "e2-standard-2",
        contracts.SUBMIT_PROPERTIES["region"]: cfg["gcp"]["region"],
        contracts.SUBMIT_PROPERTIES["image_version"]: "2.3.7-debian12",
    }

    # The code is uploaded before it is submitted: the package as a zip, and the main file.
    upload = cloud.named("storage", "cp")[0]
    assert upload["words"][-1] == f"{ROOT_URI}/code/"
    assert cloud.calls.index(upload) < cloud.calls.index(submit)
    main = (cloud.state / "uploads" / "job_main.py").read_text(encoding="utf-8")
    assert "from pipeline.ndvi.job import main" in main
    with zipfile.ZipFile(cloud.state / "uploads" / "pipeline.zip") as archive:
        names = archive.namelist()
    on_disk = sorted(
        path.relative_to(ROOT).as_posix() for path in (ROOT / "pipeline").rglob("*.py")
    )
    assert sorted(names) == on_disk
    assert {"pipeline/__init__.py", "pipeline/common/storage.py", "pipeline/ndvi/job.py"} <= set(
        names
    )

    record = storage.result_uri(ROOT_URI, run_id)
    assert result.stdout.strip().splitlines()[-1] == f"run record: {record}"


@needs_sh
def test_submit_gives_six_small_executors_less_memory_each(cloud, cfg):
    cloud.set("clusters", cfg["cluster"]["name"])
    result = cloud.run("submit.sh", *RUN, "--executors", "6", "--cores", "1", "--run-id", "e3")
    assert result.returncode == 0, result.stderr
    properties = _properties(cloud.named("dataproc", "jobs", "submit", "pyspark")[0])
    assert properties["spark.executor.instances"] == "6"
    assert properties["spark.executor.cores"] == "1"
    assert properties["spark.executor.memory"] == "1024m"
    assert properties["spark.executor.memoryOverhead"] == "1741m"


@needs_sh
def test_submit_makes_up_a_run_id(cloud, cfg):
    cloud.set("clusters", cfg["cluster"]["name"])
    result = cloud.run("submit.sh", *RUN, "--executors", "3", "--cores", "2", "--run-id", "")
    assert result.returncode == 0, result.stderr
    args = job.build_parser().parse_args(cloud.named("dataproc", "jobs", "submit")[0]["job_args"])
    assert re.fullmatch(r"manual-\d{8}-\d{6}", args.run_id)
    assert result.stdout.strip().endswith(f"/results/{args.run_id}.json")


@needs_sh
def test_submit_can_send_the_cluster_check_instead_of_the_job(cloud, cfg):
    cloud.set("clusters", cfg["cluster"]["name"])
    result = cloud.run(
        "submit.sh", *RUN, "--executors", "3", "--cores", "2", SUBMIT_MAIN="infra/cluster_check.py"
    )
    assert result.returncode == 0, result.stderr
    submit = cloud.named("dataproc", "jobs", "submit", "pyspark")[0]
    assert submit["words"][4] == f"{ROOT_URI}/code/cluster_check.py"
    assert (cloud.state / "uploads" / "cluster_check.py").exists()


@needs_sh
@pytest.mark.parametrize(
    ("args", "message"),
    [
        (("--window", "2048", "--executors", "3", "--cores", "2"), "manifest is missing"),
        (
            ("--manifest", "", "--window", "2048", "--executors", "3", "--cores", "2"),
            "manifest is missing",
        ),
        (("--manifest", "m", "--window", "big", "--executors", "3", "--cores", "2"), "--window"),
        (
            ("--manifest", "m", "--window", "2048", "--executors", "0", "--cores", "2"),
            "--executors",
        ),
        (("--manifest", "m", "--window", "2048", "--executors", "3", "--cores", ""), "--cores"),
        (("--manifest", "m", "--window", "2048", "--executors", "3"), "--cores"),
        ((*RUN, "--executors", "3", "--cores", "2", "--run-id", "a/b"), "run id"),
        ((*RUN, "--executors", "3", "--cores", "2", "--nodes", "3"), "usage"),
        ((*RUN, "--executors", "3", "--cores"), "usage"),
    ],
)
def test_submit_refuses_bad_input_before_it_touches_the_cloud(cloud, args, message):
    cloud.set("clusters", "sat-cluster")
    result = cloud.run("submit.sh", *args)
    assert result.returncode == 2
    assert message in result.stderr
    assert not cloud.calls


@needs_sh
def test_submit_needs_a_running_cluster(cloud, cfg):
    result = cloud.run("submit.sh", *RUN, "--executors", "3", "--cores", "2")
    assert result.returncode == 1
    assert "make cluster-up" in result.stderr
    assert not cloud.named("storage", "cp") and not cloud.named("dataproc", "jobs")

    cloud.set("clusters", cfg["cluster"]["name"])
    cloud.set("cluster.json", json.dumps({**CLUSTER, "status": {"state": "CREATING"}}))
    result = cloud.run("submit.sh", *RUN, "--executors", "3", "--cores", "2")
    assert result.returncode == 1
    assert "CREATING" in result.stderr
    assert not cloud.named("storage", "cp") and not cloud.named("dataproc", "jobs")


@needs_sh
def test_submit_refuses_a_layout_that_does_not_fit(cloud, cfg):
    cloud.set("clusters", cfg["cluster"]["name"])
    result = cloud.run("submit.sh", *RUN, "--executors", "4", "--cores", "2")
    assert result.returncode == 1
    assert "do not fit" in result.stderr
    assert not cloud.named("dataproc", "jobs")


@needs_sh
def test_submit_passes_a_failed_job_on(cloud, cfg):
    cloud.set("clusters", cfg["cluster"]["name"])
    cloud.set("job_exit", "1")
    result = cloud.run("submit.sh", *RUN, "--executors", "3", "--cores", "2", "--run-id", "r1")
    assert result.returncode == 1
    assert "the job failed" in result.stderr
    assert storage.result_uri(ROOT_URI, "r1") in result.stderr
    assert "run record:" not in result.stdout


# --- the properties of a run ---------------------------------------------------------

YARN = CLUSTER["config"]["softwareConfig"]["properties"]


def test_memory_settings_are_read_in_megabytes():
    assert spark_properties.megabytes("640m") == 640
    assert spark_properties.megabytes("640") == 640
    assert spark_properties.megabytes("2g") == 2048
    assert spark_properties.megabytes(" 1GB ") == 1024
    # Spark gives the application master 10 % on top, and at least 384 MB
    assert spark_properties.application_master_mb({"spark:spark.yarn.am.memory": "640m"}) == 1024
    assert spark_properties.application_master_mb({}) == 512 + 384
    assert (
        spark_properties.application_master_mb({"spark:spark.yarn.am.memory": "8g"}) == 8192 + 819
    )


@pytest.mark.parametrize(
    ("node_mb", "node_cores", "step", "workers", "executors", "cores"),
    [
        (6554, 2, 1, 3, 1, 2),  # E1: one, two or three executors that each fill a worker
        (6554, 2, 1, 3, 2, 2),
        (6554, 2, 1, 3, 3, 2),
        (6554, 2, 1, 3, 6, 1),  # E3: two small executors on every worker
        (6554, 2, 1024, 3, 3, 2),  # a scheduler that rounds requests up to whole gigabytes
        (6554, 2, 512, 3, 6, 1),
        (13108, 4, 1, 5, 10, 2),  # another machine and another cluster size
        (13108, 4, 1, 5, 5, 3),
    ],
)
def test_the_executors_and_the_application_master_fit_on_the_workers(
    node_mb, node_cores, step, workers, executors, cores
):
    yarn = {
        **YARN,
        spark_properties.NODE_MEMORY: str(node_mb),
        spark_properties.NODE_CORES: str(node_cores),
        spark_properties.MIN_ALLOCATION: str(step),
    }
    heap, overhead = spark_properties.executor_memory(yarn, workers, executors, cores)
    container = heap + overhead
    master = -(-spark_properties.application_master_mb(yarn) // step) * step
    on_one_worker = node_cores // cores

    assert heap == 1024 * cores
    assert overhead >= spark_properties.MIN_OVERHEAD_MB
    assert container % step == 0
    # the fullest worker holds its executors and the application master ...
    assert on_one_worker * container + master <= node_mb
    # ... and has no room for one executor more, so the executors spread as planned
    assert (on_one_worker + 1) * container > node_mb


def test_six_executors_of_one_core_get_half_the_memory_of_three_of_two():
    large = sum(spark_properties.executor_memory(YARN, 3, 3, 2))
    small = sum(spark_properties.executor_memory(YARN, 3, 6, 1))
    assert small == large // 2
    # the memory of an executor depends on its cores only, so the points of E1 compare fairly
    assert {spark_properties.executor_memory(YARN, 3, n, 2) for n in (1, 2, 3)} == {(2048, 3482)}


@pytest.mark.parametrize(
    ("change", "executors", "cores", "message"),
    [
        ({}, 4, 2, "do not fit"),
        ({}, 7, 1, "do not fit"),
        ({}, 1, 4, "does not fit on a worker"),
        ({spark_properties.NODE_MEMORY: "3000"}, 3, 2, "too little"),
        ({spark_properties.NODE_MEMORY: None}, 3, 2, "does not report"),
        ({spark_properties.NODE_CORES: None}, 3, 2, "does not report"),
    ],
)
def test_a_run_that_does_not_fit_is_refused(change, executors, cores, message):
    yarn = {key: value for key, value in {**YARN, **change}.items() if value is not None}
    with pytest.raises(spark_properties.ClusterError, match=message):
        spark_properties.executor_memory(yarn, 3, executors, cores)


def test_the_cluster_facts_come_from_the_live_cluster():
    properties = spark_properties.spark_properties(CLUSTER, 3, 2, "0123abc", "europe-west1")
    facts = {name: properties[key] for name, key in contracts.SUBMIT_PROPERTIES.items()}
    assert facts == {
        "git_commit": "0123abc",
        "workers": "3",
        "machine_type": "e2-standard-2",
        "region": "europe-west1",
        "image_version": "2.3.7-debian12",
    }
    # a cluster resized to two workers is recorded as two workers
    resized = json.loads(json.dumps(CLUSTER))
    resized["config"]["workerConfig"]["numInstances"] = 2
    properties = spark_properties.spark_properties(resized, 2, 2, "0123abc", "europe-west1")
    assert properties[contracts.SUBMIT_PROPERTIES["workers"]] == "2"
    with pytest.raises(spark_properties.ClusterError, match="do not fit"):
        spark_properties.spark_properties(resized, 3, 2, "0123abc", "europe-west1")

    for state in ("CREATING", "ERROR", "DELETING"):
        with pytest.raises(spark_properties.ClusterError, match=state):
            spark_properties.spark_properties(
                {**CLUSTER, "status": {"state": state}}, 3, 2, "0123abc", "europe-west1"
            )


def test_spark_properties_command_line(monkeypatch, capsys):
    import io

    arguments = ["--executors", "3", "--cores", "2", "--git-commit", "0123abc", "--region", "r"]
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(CLUSTER)))
    assert spark_properties.main(arguments) == 0
    line = capsys.readouterr().out.strip()
    assert line.startswith("spark.executor.instances=3,spark.executor.cores=2,")
    assert "\n" not in line and " " not in line

    for nothing in ("", "null", "not json"):
        monkeypatch.setattr(sys, "stdin", io.StringIO(nothing))
        assert spark_properties.main(arguments) == 1
        assert "cannot size the run" in capsys.readouterr().err


# --- the cluster check, a stand-in for the job ---------------------------------------


def test_cluster_check_takes_the_arguments_of_the_job():
    assert cluster_check.build_parser is job.build_parser


def test_cluster_check_writes_a_run_record_in_local_mode(spark, tmp_path, capsys):
    record = cluster_check.run(
        spark, "gs://bucket/manifests/tier_01.json", 256, str(tmp_path), "check"
    )
    out = capsys.readouterr().out
    assert "FAIL" not in out, out
    assert "cluster check: passed" in out
    assert record["status"] == "ok"
    assert record["n_tasks"] > 0 and record["window"] == 256
    assert record["manifest"] == "gs://bucket/manifests/tier_01.json"
    # a local run has no cluster facts
    assert {
        name: str(record[name]) for name in contracts.SUBMIT_DEFAULTS
    } == contracts.SUBMIT_DEFAULTS
    assert storage.read_run_record(storage.result_uri(tmp_path, "check")) == record


def test_cluster_check_fails_when_the_storage_root_refuses(spark, tmp_path, capsys):
    blocked = tmp_path / "a-file"
    blocked.write_text("not a folder", encoding="utf-8")
    record = cluster_check.run(spark, "m", 64, str(blocked), "check")
    out = capsys.readouterr().out
    assert record["status"] == "failed"
    assert "FAIL  the storage root did not take the run record" in out
    assert "1 check(s) FAILED" in out


# --- node setup ----------------------------------------------------------------------

FAKE_NODE_PYTHON = """#!/bin/sh
# Stands in for the cluster's Python on a node. It records every call. The first
# import check exits with $IMAGE_HAS_PACKAGES (0 is yes), later ones pass.
echo "$*" >>"$NODE_LOG"
case "$*" in
  *"-c import "*)
    if [ ! -f "$NODE_LOG.checked" ]; then
      touch "$NODE_LOG.checked"
      exit "${IMAGE_HAS_PACKAGES:-1}"
    fi ;;
  "-m pip list"*) printf 'numpy==1.26.4\\npandas==2.1.4\\nrequests==2.31.0\\n' ;;
  "-m pip install"*)
    for arg in "$@"; do previous=${current:-}; current=$arg
      if [ "$previous" = "--constraint" ]; then cp "$arg" "$NODE_LOG.constraints"; fi
    done
    exit "${PIP_EXIT:-0}" ;;
esac
"""
JOB_IMPORT = "-W ignore -c import rasterio, numpy, google.cloud.storage"
MASTER_IMPORT = JOB_IMPORT + ", matplotlib, folium, pandas"


def _node_setup(
    tmp_path: Path, role: str, **extra: str
) -> tuple[subprocess.CompletedProcess, list[str]]:
    python = tmp_path / "node-python"
    python.write_text(FAKE_NODE_PYTHON, encoding="utf-8")
    python.chmod(0o755)
    log = tmp_path / f"{role}-{len(list(tmp_path.glob('*.log')))}.log"
    result = subprocess.run(
        [BASH, str(ROOT / "infra" / "init" / "install_deps.sh")],
        env={**os.environ, "PYTHON": str(python), "ROLE": role, "NODE_LOG": str(log), **extra},
        check=False,
        capture_output=True,
        text=True,
    )
    return result, log.read_text(encoding="utf-8").splitlines() if log.exists() else []


@needs_bash
def test_node_setup_only_checks_when_the_image_has_the_packages(tmp_path):
    """The nodes have no internet, so on an image that ships the packages pip must not run."""
    result, calls = _node_setup(tmp_path, "Worker", IMAGE_HAS_PACKAGES="0")
    assert result.returncode == 0, result.stderr
    assert calls == [JOB_IMPORT]
    assert "Worker node ready, the image has: rasterio numpy google-cloud-storage" in result.stdout

    result, calls = _node_setup(tmp_path, "Master", IMAGE_HAS_PACKAGES="0")
    assert result.returncode == 0, result.stderr
    assert calls == [MASTER_IMPORT]


@needs_bash
def test_node_setup_installs_what_an_image_lacks(tmp_path):
    result, calls = _node_setup(tmp_path, "Worker")
    assert result.returncode == 0, result.stderr
    (install,) = [call for call in calls if call.startswith("-m pip install")]
    assert install.split()[-3:] == ["rasterio", "numpy", "google-cloud-storage"]
    # it checks before and after the install
    assert [call for call in calls if "-c import" in call] == [JOB_IMPORT, JOB_IMPORT]
    assert calls[-1] == JOB_IMPORT
    # what the image already has keeps its version; packages we do not name are left out
    (constraints,) = tmp_path.glob("Worker-*.log.constraints")
    assert constraints.read_text(encoding="utf-8").split() == ["numpy==1.26.4", "pandas==2.1.4"]

    result, calls = _node_setup(tmp_path, "Master")
    assert result.returncode == 0, result.stderr
    (install,) = [call for call in calls if call.startswith("-m pip install")]
    assert install.split()[-6:] == [
        "rasterio", "numpy", "google-cloud-storage", "matplotlib", "folium", "pandas",
    ]  # fmt: skip
    assert calls[-1] == MASTER_IMPORT


@needs_bash
def test_node_setup_fails_the_node_when_pip_fails(tmp_path):
    result, calls = _node_setup(tmp_path, "Worker", PIP_EXIT="1")
    assert result.returncode != 0
    assert "no internet access" in result.stderr
    assert [call for call in calls if "-c import" in call] == [JOB_IMPORT]


@needs_bash
def test_node_setup_parses_as_bash():
    script = ROOT / "infra" / "init" / "install_deps.sh"
    result = subprocess.run([BASH, "-n", str(script)], check=False, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr


# --- make doctor, the cloud half -----------------------------------------------------


def _cloud_lines(result: subprocess.CompletedProcess) -> list[str]:
    lines = result.stdout.splitlines()
    return [line.strip() for line in lines[lines.index("Cloud") + 1 : -1]]


@needs_sh
def test_doctor_checks_the_cloud_when_gcloud_is_logged_in(cloud, cfg):
    cloud.set("account", "person@example.com\n")
    result = cloud.run("doctor.sh", CDSE_S3_ACCESS_KEY="key", CDSE_S3_SECRET_KEY="secret")
    needed = 2 * (cfg["cluster"]["num_workers"] + 1)
    assert _cloud_lines(result) == [
        f"ok    gcloud is logged in as person@example.com and sees project {PROJECT}",
        f"ok    the bucket {ROOT_URI} answers",
        f"ok    the CPU quota covers the cluster: it needs {needed} of 12 vCPUs",
        f"ok    Python wrote, read and deleted an object in {ROOT_URI}",
        "ok    Copernicus: the catalogue answers and the S3 keys list the data bucket",
    ]
    assert (cloud.state / "python_checks").read_text(encoding="utf-8").split() == [
        "bucket",
        "copernicus",
    ]
    assert "secret" not in result.stdout + result.stderr


@needs_sh
def test_doctor_finds_the_smallest_cpu_limit(cloud, cfg):
    cloud.set("account", "person@example.com\n")
    cloud.set("region_quotas", "CPUS\t200.0\nE2_CPUS\t6.0\n")
    result = cloud.run("doctor.sh")
    needed = 2 * (cfg["cluster"]["num_workers"] + 1)
    lines = _cloud_lines(result)
    assert (
        f"FAIL  the cluster needs {needed} vCPUs and the quota is 6: lower cluster.num_workers"
        in lines
    )
    assert any(line.startswith("note  cluster.cpu_quota says") for line in lines)
    assert result.returncode == 1
    assert result.stdout.splitlines()[-1] == "doctor: fix the FAIL lines above"


@needs_sh
def test_doctor_stops_at_a_missing_login_or_a_project_it_cannot_see(cloud):
    result = cloud.run("doctor.sh")
    assert _cloud_lines(result)[0] == "FAIL  gcloud has no active account (run: gcloud auth login)"
    assert not cloud.named("storage") and not cloud.named("compute")
    assert not (cloud.state / "python_checks").exists() or "bucket" not in (
        cloud.state / "python_checks"
    ).read_text(encoding="utf-8")

    cloud.set("account", "person@example.com\n")
    cloud.set("fail", "projects describe")
    result = cloud.run("doctor.sh")
    assert _cloud_lines(result)[0].startswith(
        f"FAIL  person@example.com cannot see project {PROJECT}"
    )
    assert not cloud.named("storage") and not cloud.named("compute")
    assert result.returncode == 1
