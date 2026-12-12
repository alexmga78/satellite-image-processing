# Rules for agents working in this repository

These rules are for every coding agent, and they are a fair summary for people too. The full plan is `docs/PLAN.md`. Before changing anything, read its section 5 (contracts), the card of the person you work for in section 6, and section 10 (git rules).

## Whose work is this

Ask the person you work for which letter they are, and stay in that owner's files.

| Letter | Person | Role | Owns |
| --- | --- | --- | --- |
| A | George | Data | `pipeline/data/`, `notebooks/01_*`, `notebooks/04_*`, `DATASETS.md`, `tests/test_data.py` |
| B | Alex | Platform | `infra/`, `pipeline/common/`, `config/`, `.github/`, `.githooks/`, `.claude/`, `tests/fixtures/`, `tests/conftest.py`, `tests/test_common.py`, `tests/test_fixture.py`, `tests/test_infra.py`, `tests/test_repo.py`, and the files in the repository root except `DATASETS.md` and `requirements.txt` |
| C | Andrei | Processing | `pipeline/ndvi/`, `notebooks/02_*`, `tests/test_ndvi.py` |
| D | Alexa | Benchmarks | `benchmarks/`, `notebooks/03_*`, `tests/test_benchmarks.py` |

Everyone shares `requirements.txt` (add lines under your own heading), `report/`, `slides/` and `docs/COSTS.md`. A change to another owner's files, or to a contract, goes in its own small pull request.

## Git rules

- Commits and pull requests in this repository carry no AI attribution: no Co-Authored-By trailer naming an AI tool, no "Generated with" line, no session link. Commit as the configured git user and never change `user.name` or `user.email`.
- At the start of a session run `make setup` (it turns on the commit hooks) and `make doctor`. If the git identity is missing or belongs to a tool, stop and ask the person for theirs.
- Work on one branch per sprint, named `<letter>/<topic>` (`a/ingest`, `c/ndvi-job`), and open a pull request to `main`. Merge it when the checks pass; no review is required.
- End the pull request description with a handoff note: what works, how to run it, what is left.
- Do not push tags, do not force-push `main`, and do not delete branches.

## How to work

- `make test` must pass before every commit. It needs no cloud access: build against the fixture.
- A part that is not built yet raises `NotImplementedError` and names its owner. The tests marked `xfail` say when it is done: build the function, then delete the mark.
- The contracts are code in `pipeline/common/contracts.py`. Check what you read and write against them; `pipeline/common/storage.py` does it for manifests and run records.
- Read settings with `pipeline.common.config`. Never hard-code a project ID, bucket, region or machine type.
- Build storage paths with `pipeline.common.storage`.
- Spark settings come from the submit command, never from code.
- Run records (`benchmarks/results/`) and figures (`report/figures/`) are committed. Satellite data never is.

## Commands

| Command | What it does |
| --- | --- |
| `make setup` | Creates `.venv`, installs the packages, turns on the commit hooks |
| `make test` | Unit tests on the synthetic fixture |
| `make smoke` | The whole pipeline on the fixture in Spark local mode |
| `make doctor` | Checks tools, git identity, hooks, settings and the cloud login |
| `make data-verify` | Checks that every manifest and every file it names is in the bucket |
| `make cluster-status`, `make cluster-up`, `make cluster-down` | Lists, creates and deletes the cluster |
| `make submit MANIFEST=… WINDOW=… EXECUTORS=… CORES=…` | Submits one run |
| `make bench EXP=e1` | Runs one experiment file, skipping finished runs; `DRY_RUN=1` only lists them |
| `make check-commits` | Fails on AI attribution or tool accounts in the history |

## Secrets

- `.env` holds the keys and is git-ignored. `.env.example` lists the names only. This repository is public.
- Never print, log, commit or paste a key, and never leave one in a notebook output.
- A service-account key file stays outside the repository or under `secrets/`, which is git-ignored.

## Cloud and cost

- The project runs on a free trial limited to 8 vCPUs. Never upgrade the billing account, and never ask for more quota.
- Create a cluster only with `make cluster-up`, after `make cluster-status` shows none. Delete it with `make cluster-down` when the work is done.
- Do not change machine types, worker counts, disks or the region, and do not use Spot or preemptible workers.
- Benchmarks read the staged files in our bucket, never Copernicus.
