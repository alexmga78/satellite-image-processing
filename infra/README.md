# infra

Scripts behind the cloud commands of the `Makefile`. Owner: B (Alex).

| File | Command | What it does |
| --- | --- | --- |
| `doctor.sh`, `doctor_checks.py` | `make doctor` | Checks this machine, then the cloud login, the bucket, the CPU quota and, with keys in `.env`, Copernicus |
| `cluster_status.sh` | `make cluster-status` | Lists the clusters in our region, or prints `no cluster is running` |
| `cluster_up.sh` | `make cluster-up` | Creates the cluster of `config/project.yaml`; it deletes itself when idle |
| `cluster_down.sh` | `make cluster-down` | Deletes the cluster and prints the line for `docs/COSTS.md` |
| `submit.sh`, `spark_properties.py`, `job_main.py` | `make submit …` | Uploads the code, sizes the executors from the live cluster, runs the job and waits |
| `cluster_check.py` | `SUBMIT_MAIN=infra/cluster_check.py make submit …` | A stand-in for the job that checks the cluster itself |
| `init/install_deps.sh` | runs on every cluster node | Installs rasterio and the notebook packages with pip |
| `bootstrap.sh` | none, day 0 only | The checklist of day 0 with its commands |
| `_common.sh` | sourced by all of them | `cfg`, `load_env` and the helpers the scripts share |

`tests/test_infra.py` runs these scripts against a `gcloud` that only records its calls, so the flags and the Spark properties are checked without a cluster.

## Checking the cluster without the job

`infra/cluster_check.py` takes the job's arguments and writes a run record, but reads no scene. It checks that the packages import on every node, that Spark started the executors that were asked for, that every executor ran tasks, and that the bucket takes a run record.

```sh
SUBMIT_MAIN=infra/cluster_check.py make submit MANIFEST=gs://<bucket>/manifests/tier_01.json EXECUTORS=3 CORES=2
```

## What the cluster is

Measured on the first cluster, 7 December 2026:

- Image `2.3-debian12` resolved to 2.3.39: Spark 3.5.3, Python 3.11, Java 11.
- Each worker gives YARN 6,554 MB and 2 cores. The executors are sized from those numbers at every submit, by `spark_properties.py`.
- The nodes have internal addresses only and no route to the internet. They reach the bucket and Google's APIs.
- The boot disks are `pd-standard`, the default, at 50 GB each.
- `make cluster-up` takes about 6 minutes, `make cluster-down` about 1.

## Conventions

- Start every script with `. "$(dirname "$0")/_common.sh"`. It moves to the repository root and gives you `cfg`, `cfg_required`, `load_env` and the cluster helpers.
- Read every value with `cfg <key>` from `config/project.yaml`. Never type a project, bucket, region or machine type into a script.
- Name the project in every `gcloud` call. A teammate's own default project must never receive our commands.
- Write POSIX `sh`, so the scripts also run in Git Bash. Only `init/install_deps.sh` is bash, because it runs on the cluster nodes.
- A script that creates something paid prints how to delete it.
