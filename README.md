# Satellite image processing on a Spark cluster

A cloud pipeline that turns Copernicus Sentinel-2 scenes into NDVI vegetation maps with PySpark, and measures how it scales with data volume, number of nodes and Spark configuration. It is a university project by a team of four.

The plan, with every decision, contract and task, is [docs/PLAN.md](docs/PLAN.md).

## Status

This is the scaffold: the layout, the contracts, a synthetic test dataset, the tests and the commands are in place. The modules themselves are stubs that name who builds them. `make test` passes, and its `xfailed` lines are the list of what is left.

## Quick start

```sh
git clone https://github.com/alexmga78/satellite-image-processing.git
cd satellite-image-processing
git config user.name "Your Name"            # the name on your GitHub account
git config user.email "you@example.com"     # an email of your GitHub account
make setup                                  # .venv, packages, commit hooks
make test                                   # needs no cloud access
cp .env.example .env                        # then fill in what you were sent
make doctor
```

You need Python 3.11 or newer, `git` and `make`. Java 17 or 21 is needed only for `make smoke` and the Spark tests. Spark 3.5 cannot start on Java 23 or newer, so if that is your default, install JDK 17 and point `JAVA_HOME` at it; `make doctor` tells you. `gcloud` is needed only for the bucket and the cluster. Python 3.11 is the safest choice, because the cluster runs it: `make setup PYTHON=python3.11`. On Windows, work in WSL or Git Bash.

## Who owns what

| | Person | Role | Files |
| --- | --- | --- | --- |
| A | George | Data | `pipeline/data/`, notebooks 01 and 04, `DATASETS.md` |
| B | Alex | Platform | `infra/`, `pipeline/common/`, `config/`, `Makefile`, checks |
| C | Andrei | Processing | `pipeline/ndvi/`, notebook 02 |
| D | Alexa | Benchmarks | `benchmarks/`, notebook 03 |

Your tasks are your card in section 6 of the plan. Your acceptance tests are in `tests/test_<your module>.py`: build a function, delete the `xfail` mark above its test, and run `make test`.

## Commands

| Command | What it does | Needs |
| --- | --- | --- |
| `make setup` | Creates `.venv`, installs the packages, turns on the commit hooks | Python |
| `make test` | Unit tests on the synthetic fixture | Nothing else |
| `make smoke` | The whole pipeline on the fixture in Spark local mode | Java |
| `make doctor` | Checks tools, git identity, hooks and settings, then the cloud login, the bucket and the CPU quota | Nothing else; a cloud login for the cloud part |
| `make data-verify` | Checks that every manifest and every file it names is in the bucket | Cloud login |
| `make cluster-status` | Shows whether a cluster is running | Cloud login |
| `make cluster-up`, `make cluster-down` | Creates and deletes the cluster | Cloud login |
| `make submit MANIFEST=… WINDOW=… EXECUTORS=… CORES=…` | Submits one run | Cluster up |
| `make bench EXP=e1` | Runs one experiment file, skipping finished runs | Cluster up |
| `make check-commits` | Fails on AI attribution or tool accounts in the history | Nothing else |

`make help` lists them all. A command whose part is not built yet prints `not implemented yet:` with the owner's letter, and fails.

## Credentials

Nothing secret is in this repository, and nothing secret may enter it: it is public.

- `config/project.yaml` holds the shared settings that are not secret.
- `.env.example` lists the names of the per-person values and keys. Copy it to `.env`, which is git-ignored, and fill it in.
- The project ID and the bucket name are in `config/project.yaml`, so leave `GCP_PROJECT_ID` and `GCS_BUCKET` empty in your `.env`. George creates the Copernicus S3 keys. Keys travel privately, never through the repository.
- On your own computer you log in to Google Cloud once with `gcloud auth login` and `gcloud auth application-default login`. No key file is needed.

## Git rules

- Your commits carry your name and no AI attribution. `make setup` turns on two hooks: one removes attribution lines of AI tools from commit messages, the other refuses to commit under a tool's account. The checks repeat both on every pull request.
- One branch per sprint (`a/ingest`, `c/ndvi-job`), one pull request to `main`, merged by you when the checks pass.
- End the pull request description with a handoff note: what works, how to run it, what is left.

Section 10 of the plan has the details. Agents read [AGENTS.md](AGENTS.md).

## Layout

```text
config/project.yaml     shared settings: project, region, bucket, cluster, data
infra/                  cluster and submit scripts, doctor, day-0 checklist      B
pipeline/common/        config, contracts, storage, timing                       B
pipeline/data/          search.py, ingest.py                                     A
pipeline/ndvi/          process.py, job.py, aggregate.py                         C
benchmarks/             run_experiments.py, experiments/, results/               D
notebooks/              01 A · 02 C · 03 D · 04 A
tests/                  fixture generator and one test file per module
report/                 essays/, sections/, figures/
slides/                 link to the Google Slides deck and its .pptx export
docs/                   PLAN.md, COSTS.md, course/
DATASETS.md             the query and a link for every scene used                A
```
