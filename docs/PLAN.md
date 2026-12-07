# Satellite Imagery Big Data Project — Team Plan

Last updated 7 December 2026 · Alex

Four people each own one pipeline module and work in two day-long sprints on one shared Google Cloud trial project. Frozen contracts between the modules replace meetings, and the planned cloud use costs about $10 of the $300 trial credit.

George is A (Data), Alex is B (Platform), Andrei is C (Processing) and Alexa is D (Benchmarks). The rest of the plan uses the letters.

## 1. Decisions

Ten decisions are fixed so that nobody has to ask before starting.

| Topic | Decision | Why |
| --- | --- | --- |
| Use case | NDVI vegetation maps from Sentinel-2 Level-2A over southern Romania, April–September 2026 | One formula, maps that explain themselves, and the workload grows by adding scenes |
| Engine | PySpark on a [Managed Service for Apache Spark](https://docs.cloud.google.com/managed-spark/docs/reference) cluster (formerly Dataproc), with JupyterLab on the master | Executors, cores and partitions are explicit knobs to benchmark |
| Cloud account | One Google Cloud free-trial project, opened by B and never upgraded to a paid account | [$300 of credit for 90 days, and a trial account is not billed](https://docs.cloud.google.com/free) |
| Cluster | 1 master and 3 workers, all e2-standard-2: 8 vCPUs in total | Google limits a free-trial project to [8 CPUs](https://docs.cloud.google.com/dataproc/quotas), and a trial cannot raise quotas; one user reports 12 ([issue](https://www.github.com/GoogleCloudPlatform/data-science-on-gcp/issues/163)) |
| Region | `europe-west1` for the bucket and the cluster | One region, so no cross-region transfer |
| Data | 64 scenes staged once into our bucket, as nested tiers of 1, 4, 16 and 64 | Copernicus allows an account 4 connections at 20 MB/s, so benchmarks must not read from it |
| Development | Code is built and tested on a small synthetic fixture; the cluster is for real runs only | No cost and no queueing while building |
| Work mode | Day 0 by B, then two day-long sprints each; everyone merges their own pull requests once the checks pass | Nobody waits for a review or a meeting |
| Commits | Authored by the teammate, with no AI attribution lines | Section 10 |
| Report format | The Word layout from the brief: A4, 2 cm margins, Times New Roman 12 pt, 1.15 spacing | Four .docx files merge without anyone learning LaTeX |

Alex is B because day 0 needs the owner of the GitHub repo and of the trial.

## 2. Pipeline architecture

![Pipeline architecture: Copernicus data is staged once, and every benchmark reads from our own bucket](img/architecture.png)

Stages 1–2 touch Copernicus once per tier; every experiment then reads from our bucket, so the Copernicus download cap never distorts the benchmarks.

## 3. How the work is cut

![Sprint map: day 0 unblocks the build days, and the gate unblocks sprint 2](img/sprint-map.png)

Day 0 is B's alone and takes about three hours. The four build days are independent, because every module is tested against the fixture and the contracts of section 5. Inside sprint 2, A reruns notebook 04 once D's 64-scene run exists, and B assembles last.

- **Your own branch and pull request.** One branch per sprint (`a/ingest`, `c/ndvi-job`); merge it yourself when the checks pass. Reviews are welcome but never block.
- **Your own folders.** Edit only the folders section 5 gives you. `README.md`, `Makefile` and `config/project.yaml` belong to B and change through small pull requests.
- **A handoff note per sprint.** End the pull request description with what works, how to run it and what is left; the next person's agent reads it.
- **One cluster at a time.** Run `make cluster-status` before `make cluster-up`, and say in the group chat when you start and stop.
- **Contracts change in the open.** If a contract in section 5 must change, do it in a pull request that touches only the contract, and tell the group.
- **One call.** Two hours at the end for assembly and two timed rehearsals; no other meetings.

## 4. Day 0: bootstrap (B, about 3 hours)

Day 0 is done when a teammate can clone the repo and see `make test` pass without asking anyone anything.

**Accounts and access**

- [ ] Open the Google Cloud free trial on a personal Google account. The presentation is at most 80 days away, by 24 February 2027, so the trial's 90 days cover it.
- [x] Create the project, enable the Dataproc, Compute Engine and Cloud Storage APIs, and fix the region to `europe-west1`.
- [ ] Read the regional CPU quota. Keep 3 workers at 8 vCPUs; use 5 workers if the quota is 12 or more. Write the number into `config/project.yaml`.
- [x] Create the bucket with the layout of section 5.
- [x] Create the `spark-vm` service account with the Dataproc Worker role (roles/dataproc.worker); cluster VMs run as it.
- [ ] Add the three teammates to the project (Editor and Service Account User) and to the GitHub repo (collaborator).
- [ ] Only if someone runs agents in the cloud: create the `agent-runner` service account of section 9 and one key for it.
- [x] Set budget alerts at $25 and $50. They only inform; a trial cannot charge.

**Repo**

- [x] Plan commit: this plan as `docs/PLAN.md`.
- [x] Scaffold commit: the layout of section 5 with stub modules, `config/project.yaml`, the `Makefile`, the fixture generator and one passing test per module.
- [x] The same commit adds `CLAUDE.md`, `AGENTS.md`, `.claude/settings.json`, the commit hook and the checks workflow of section 10.
- [x] Make `main` from the `plan` branch, then protect it: pull requests only, with the checks `tests` and `commits` required, and no approval required.
- [ ] Put the Moodle brief and essay guidelines in `docs/course/`.

**Hand-out**

- [ ] Post the project ID and bucket name in the group chat. Send any key privately, never in the chat or the repo.

## 5. Contracts between modules

These interfaces are frozen on day 0, so each side can be written and tested before the other exists.

### Repository layout and owners

```text
satellite-image-processing/
├── README.md                     what this is, quick start, who owns what  B
├── CLAUDE.md, AGENTS.md          rules every agent reads                   B
├── Makefile                      every command in the table below          B
├── .env.example                  credential names; copy to .env, fill in   B
├── config/project.yaml           project, region, bucket, cluster,
│                                 area, dates, cloud-cover limit            B
├── infra/                        cluster up, down, status; node setup      B
├── pipeline/data/                search.py, ingest.py                      A
├── pipeline/ndvi/                process.py, job.py, aggregate.py          C
├── pipeline/common/              config, contracts, storage, timing        B
├── benchmarks/                   run_experiments.py, experiments/,
│                                 results/                                  D
├── notebooks/                    01 A · 02 C · 03 D · 04 A
├── tests/                        fixture generator, one file per module
├── report/                       essays/, sections/, figures/
├── slides/                       link to the Google Slides deck, .pptx export
├── docs/                         PLAN.md, COSTS.md, course/
├── DATASETS.md                   query and links for every scene           A
├── .claude/settings.json         agent attribution off                     B
├── .githooks/                    commit-msg hook, history check            B
└── .github/workflows/checks.yml  tests, smoke run, commit check            B
```

### Bucket layout

```text
gs://<bucket>/
├── raw/<scene_id>/         B04.jp2, B08.jp2, SCL.jp2, MTD_MSIL2A.xml
├── manifests/              tier_01.json to tier_64.json, one per tier
├── outputs/<run_id>/       ndvi/ (GeoTIFF tiles), stats/ (Parquet)
├── results/<run_id>.json   one run record per run
└── code/                   job files uploaded by make submit
```

### Data shapes

| Contract | Written by | Read by | Shape |
| --- | --- | --- | --- |
| Manifest | A | C, D | JSON list with one entry per scene: `scene_id`, `tile`, `datetime`, `cloud_cover`, `b04`, `b08`, `scl` (bucket paths), `boa_offset`, `bytes`. Tiers are nested: 1 ⊂ 4 ⊂ 16 ⊂ 64 |
| Job interface | C | B, D | `python -m pipeline.ndvi.job --manifest <path> --window <px> --out <path> --run-id <id>`. The output path is the storage root: the bucket, or a local folder with the same layout. Spark settings and the cluster facts for the run record arrive as submit properties and are never hard-coded |
| Run record | C's job | D | One JSON per run: `run_id`, `git_commit`, `manifest`, `n_scenes`, `input_bytes`, `workers`, `executors`, `executor_cores`, `window`, `n_tasks`, `machine_type`, `region`, `image_version`, `t_total_s`, `t_read_s`, `t_compute_s`, `t_write_s`, `t_aggregate_s`, `status` |
| Experiment file | D | D's harness | YAML list of runs: `tier`, `window`, `executors`, `executor_cores`, `repeats` |
| Project config | B | Everyone | `config/project.yaml`; nothing in it is secret |

### Commands

| Command | What it does | Needs |
| --- | --- | --- |
| `make setup` | Installs the Python packages and turns on the commit hook | Python |
| `make test` | Unit tests on the fixture | Nothing else |
| `make smoke` | The whole pipeline on the fixture in Spark local mode | Java; the checks also run it on every pull request |
| `make doctor` | Verifies the cloud login, bucket access, CPU quota and, for A, that Copernicus answers | Cloud login |
| `make data-verify` | Confirms every manifest path exists in the bucket | Cloud login |
| `make cluster-up`, `cluster-down`, `cluster-status` | Creates, deletes and lists the cluster | Cloud login |
| `make submit MANIFEST=… WINDOW=… EXECUTORS=… CORES=…` | Submits one run | Cluster up |
| `make bench EXP=e1` | Runs one experiment file, skipping runs that already have a record | Cluster up |

## 6. Sprint cards

Each card is a complete brief: hand it to your agent together with sections 5 and 10.

| Role | Who | Module | Report part | Slides | Essay |
| --- | --- | --- | --- | --- | --- |
| A · Data | George | Search, ingestion, tiers, notebooks 01 and 04 | Introduction | 1–3, 10 | Cloud-native access to satellite data |
| B · Platform | Alex | Day 0, cluster scripts, checks, final assembly | Implementation (architecture half), Bibliography | 4, 5, 11 | What cloud elasticity buys remote sensing |
| C · Processing | Andrei | NDVI job, aggregation, demo notebook 02 | Implementation (processing half) | 6, then the demo | Spark or Dask for raster processing |
| D · Benchmarks | Alexa | Harness, experiments, notebook 03 | Abstract, Conclusions, results figure | 7–9 | Why distributed pipelines stop scaling |

Everyone also writes their essay (1.5–2 pages, 3–5 papers), reads one other essay (A with B, C with D) and joins the final call.

### A · Data (George)

**Sprint 1: build.** Needs day 0 and a Copernicus account.

- [ ] Register at the Copernicus Data Space, generate S3 keys, and keep them in a git-ignored `.env`.
- [ ] `search.py`: query the `sentinel-2-l2a` collection for tile 35TMK and three neighbours, 1 April to 30 September 2026, at most 20% cloud. Keep the 16 clearest scenes per tile and write the four nested manifests.
- [ ] `ingest.py`: copy B04, B08, SCL and the metadata file of all 64 scenes into `raw/`, with at most 4 parallel streams, streaming straight to the bucket and skipping files already there.
- [ ] Record each scene's `BOA_ADD_OFFSET` in the manifest.
- [ ] `DATASETS.md`: the exact query, one working link per scene, and the size of each tier.
- [ ] Notebook 01: scene footprints on a map, one quicklook, and a cloud-cover chart.
- [ ] Experiment E4: time the 4-scene tier with 1, 2, 4 and 8 streams, twice each.

Done when `make data-verify` passes for all four tiers.

**Sprint 2: write.** Needs D's 64-scene run for the final figures.

- [ ] Notebook 04: NDVI maps and a per-tile time series. Build it on the gate run's output, then rerun it on the 64-scene output.
- [ ] Introduction, slides 1–3 and 10, essay.
- [ ] Book the presentation slot on Moodle when it opens.

Done when notebook 04 runs top to bottom and the Introduction and slides are in the repo.

### B · Platform (Alex)

**Day 0** is section 4.

**Sprint 1: build.** Needs day 0.

- [x] `make cluster-up`: 1 master and the configured workers, the Jupyter component with the Component Gateway, the `spark-vm` account, 50 GB boot disks, and rasterio installed on every node.
- [x] The same command sets `--delete-max-idle=30m` and `--delete-max-age=10h` (section 8).
- [x] `make cluster-down`, `make cluster-status`, `make submit` and `make doctor`.
- [ ] Run the smoke job on the cluster and open JupyterLab through the gateway.
- [x] README: setup in ten lines, every make target, and what a quota error looks like.
- [x] `docs/COSTS.md`: one line per cluster session (who, how long).

Done when `make cluster-up`, one `make submit` and `make cluster-down` work from a clean clone, and the cluster is gone afterwards.

**Sprint 2: assemble.** Needs D's figure and everyone's text.

- [ ] Implementation page (architecture half) and the merged Bibliography in IEEE numbering.
- [ ] Assemble the PDF and the Google Slides deck in the order of section 12, then export the deck to .pptx.
- [ ] Slides 4, 5 and 11, essay.
- [ ] Tag `v1.0` by hand once results freeze.

Done when the PDF, the deck and the upload list of section 11 are complete.

### C · Processing (Andrei)

**Sprint 1: build.** Needs day 0 only. The last task also needs A's data and B's cluster scripts; if they are not ready, it moves to the gate.

- [ ] `process.py`: one scene window in; reflectance with the offset, cloud mask and NDVI out. It writes one tile and returns a statistics row with its read, compute and write seconds.
- [ ] `job.py`: turns a manifest into (scene, window) tasks and writes the run record of section 5.
- [ ] `aggregate.py`: a per-tile time series from the statistics with Spark DataFrames; monthly maximum-NDVI composites only if the day allows.
- [ ] Test: the Spark result on the fixture equals a plain numpy reference.
- [ ] Notebook 02, the live-demo notebook: search, run 2–4 scenes, show the map.
- [ ] One real run of the 1-scene tier on the cluster with `make submit`.

Done when `make test` and `make smoke` pass and one real run writes a valid run record.

**Sprint 2: demo.** Needs the gate.

- [ ] Rehearse notebook 02 on the cluster and record a screen capture as the backup.
- [ ] Implementation page (processing half), slide 6, essay.

Done when the demo fits in 5 minutes twice in a row.

### D · Benchmarks (Alexa)

**Sprint 1: build.** Needs day 0 only; it uses sample records and no cluster.

- [ ] `run_experiments.py`: reads an experiment file, submits each run with `make submit`, waits, and checks the run record. It skips runs that already have a record, and `--dry-run` lists the plan.
- [ ] Experiment files for E1, E2 and E3 (section 7).
- [ ] Notebook 03: speedup, efficiency, throughput and cost, built on sample records from a small generator script.
- [ ] Essay, since this sprint has time to spare.

Done when the dry run lists the planned runs and notebook 03 renders from the sample records.

**Sprint 2: benchmark day.** Needs A's four tiers, B's cluster scripts and C's job on `main`.

- [ ] Gate run: the 1-scene tier end to end through the harness.
- [ ] Run E1, E2 and E3, and commit the run records to `benchmarks/results/`.
- [ ] Rerun notebook 03 on the real records, export the figures, and capture the Spark UI (task spread, shuffle).
- [ ] Abstract, Conclusions, the results figure for B, slides 7–9.

Done when every planned run has a record with `status: ok`, the figures are in `report/figures/`, and the cluster is deleted.

## 7. Benchmark plan

Three experiments on the cluster and one on ingestion, 40 runs in total, answer the brief's three questions in roughly 3 hours of cluster time.

The baseline is the 16-scene tier, 2048 px windows, and one 2-core executor on each of the 3 workers.

| Experiment | Varies | Fixed | Runs | Answers |
| --- | --- | --- | --- | --- |
| E1 · Nodes | Active workers: 1, 2, 3 | 16 scenes, 2048 px | 3 × 3 = 9 | Does adding nodes cut the runtime? |
| E2 · Data volume | Tier: 1, 4, 16, 64 scenes | 3 workers, 2048 px | 9 new; the 16-scene point is E1's | Does runtime grow in line with data? |
| E3 · Configuration | Window 512, 1024, 2048 or 4096 px × layout (3 executors of 2 cores, or 6 of 1 core) | 16 scenes, 3 workers | 14 new; the baseline is E1's | Which settings matter most? |
| E4 · Ingestion (A, no cluster) | Parallel streams: 1, 2, 4, 8 | 4 scenes | 4 × 2 = 8 | Where does the Copernicus limit bite? |

**How E1 varies nodes.** The cluster stays at 3 workers all day. Each run caps Spark at 1, 2 or 3 executors with dynamic allocation off, and each executor fills one worker, so the other workers sit idle. Resizing cannot give the first point: a standard cluster [needs at least two primary workers](https://cloud.google.com/dataproc/docs/guides/create-zero-scale-cluster). If time allows, resize once to 2 real workers and repeat that point; it should agree within noise. With a quota of 12 vCPUs or more, run 5 workers and five points.

**Task sizes.** A 10,980 px scene gives 9 tasks at 4096 px, 36 at 2048 px, 121 at 1024 px and 484 at 512 px.

**Metrics**

```math
S(n) = \frac{T(1)}{T(n)} \qquad E(n) = \frac{S(n)}{n} \qquad \text{throughput} = \frac{\text{input GB}}{T}
```

- Wall-clock time per run, split into read, compute, write and aggregate.
- Speedup S(n) and efficiency E(n), where T(n) is the runtime with n active workers.
- Throughput in scenes per minute and GB per minute.
- Cost per run: the cluster's hourly price (section 8) times the runtime.

**Protocol**

1. One machine type, one region and one image version for every run; the run record stores them.
2. Every run is a fresh Spark application, so nothing is cached between runs.
3. Three repeats for E1 and E2, two for E3; report the median and the range.
4. Interleave the repeats instead of running them back to back.
5. No Spot or preemptible workers: one preemption ruins a timing.
6. After any failure, rerun the same `make bench` command; finished runs are skipped.

The 3 hours are an estimate: time the gate run first and let the dry run rescale the plan. Expect near-linear speedup in the per-window stage, a flat part from job startup and aggregation, and no ingestion gain past 4 streams. Report what the runs show, including where they differ from this.

## 8. Cost guardrails

The plan uses about $10 of the trial credit, and no real money can be charged while the account stays a trial.

| Item | Rate | Planned use | Cost |
| --- | --- | --- | --- |
| Cluster VMs, 4 × e2-standard-2 | About [$0.074 per VM-hour](https://gcloud-compute.com/e2-standard-2.html) in `europe-west1` | 20 cluster-hours | About $6 |
| Managed Spark fee | [$0.010 per vCPU-hour](https://cloud.google.com/products/managed-service-for-apache-spark/pricing) × 8 vCPUs | 20 cluster-hours | $1.60 |
| Boot disks, the bucket (about 20 GB for two months), downloads | Small; approximate | The whole project | Under $3 |
| **Total** |  |  | **About $10** |

The 20 cluster-hours are B 2, C 3, D's benchmark day 6, reruns 4, rehearsal and demo 3, and slack 2. A running cluster costs about $0.40 an hour.

1. **Never upgrade the billing account.** A trial is not billed; when the credit or the 90 days run out, its resources stop.
2. **Create clusters only with `make cluster-up`.** It sets `--delete-max-idle=30m` and `--delete-max-age=10h`, so a forgotten cluster deletes itself ([scheduled deletion](https://docs.cloud.google.com/dataproc/docs/concepts/scheduled-deletion)).
3. **Close notebooks when done.** A notebook holding a Spark session keeps a YARN application running, which counts as activity; the 10-hour limit is the backstop.
4. **One cluster at a time,** and `make cluster-down` before you leave.
5. **Keep disks small.** A default cluster asks for [12 vCPUs and 1,500 GB of disk](https://docs.cloud.google.com/dataproc/quotas), more than the 8 CPUs a trial project gets; ours asks for 8 vCPUs and 200 GB.
6. **Results live in Git.** Commit run records and figures the day they are produced; a closed trial stops everything in the project.
7. **Delete the project after grading.**

## 9. What an agent needs to work alone

An agent needs four things: write access to the repo as you, a Google Cloud identity, the Copernicus S3 keys (A only) and the rules in the repo. No other API key exists in this project.

| Resource | Who provides it | How the agent gets it | Used for |
| --- | --- | --- | --- |
| Write access to [the repo](https://github.com/alexmga78/satellite-image-processing) | The owner adds each teammate as a collaborator | On your computer: your own `gh auth login` or SSH key. In a cloud session: your connected GitHub account | Branches and pull requests |
| Git identity | You | `git config user.name` and `user.email` set to your GitHub name and email | Commits that show as yours |
| Project ID, region, bucket, cluster name | B, on day 0 | `config/project.yaml` in the repo | Every cloud command |
| Google Cloud login | B adds you to the project | On your computer: `gcloud auth login` and `gcloud auth application-default login`, once. In a cloud session: the `agent-runner` key | Bucket, cluster, jobs |
| Copernicus S3 access key and secret | A, in the [S3 keys manager](https://eodata-s3keysmanager.dataspace.copernicus.eu/panel/s3-credentials) | A git-ignored `.env`, or environment variables in A's own cloud environment | Ingestion only |
| Copernicus catalogue | Nobody | No key: the STAC search is open | Scene search |
| Tools | You, once per machine | Python, Java, `gcloud`, `gh`, `git` and `make` installed where the agent runs; `make setup` adds the Python packages | Tests and runs |
| The rules | B, on day 0 | `CLAUDE.md`, `AGENTS.md`, `docs/PLAN.md`, `.claude/settings.json` | Contracts and git rules |
| Course documents | Each of you, from Moodle | `docs/course/` in the repo; an agent cannot log in to Moodle | Report format |

**The `agent-runner` service account** gets four roles and nothing else: Dataproc Editor (roles/dataproc.editor), Storage Object Admin (roles/storage.objectAdmin), Compute Viewer (roles/compute.viewer), and Service Account User (roles/iam.serviceAccountUser) on `spark-vm`. Its reach is then stored objects and clusters inside the 8-vCPU quota.

**If the agent runs on your computer,** it inherits your logins and needs nothing more. This is the simplest setup for anything that touches the cloud.

**If the agent runs in a Claude cloud session,** six documented limits apply ([cloud environments](https://code.claude.com/docs/en/cloud-environments), [cloud sessions](https://code.claude.com/docs/en/claude-code-on-the-web)):

- **Network.** The default allowed list includes Google's APIs but no Copernicus host. A adds `stac.dataspace.copernicus.eu` and `eodata.dataspace.copernicus.eu` to the environment's allowed domains.
- **Google login.** Browser logins do not work there, so `gcloud` needs the `agent-runner` key, passed as an environment variable.
- **Secrets.** Anyone who uses an environment can read its variables. Keep keys in a personal environment, never a shared one.
- **Tools.** `gcloud` is not on the list of pre-installed tools, so the environment's setup script must install it.
- **Size and time.** The VM has about 4 vCPUs, 16 GB of memory and 30 GB of disk, and pauses after a few idle minutes. Ingestion must stream, and the harness must be resumable.
- **GitHub.** Sessions push through your connected GitHub account and cannot push tags or delete branches, so B tags releases by hand. If a push fails, the repo owner installs the Claude GitHub App on the repo, or you connect with `/web-setup`.

Run `make doctor` first in any new agent session. A Claude cloud workspace tested on 6 December 2026 reached GitHub and PyPI, but Google's APIs and both Copernicus hosts refused it.

**Only a person can do these:**

- Open the Google Cloud trial, which asks for a payment card, and set the budget alerts.
- Register at Copernicus and generate the S3 keys.
- Add collaborators and protect `main` on GitHub.
- Book the slot, upload to Moodle, present.
- Write the essay. The brief calls it individual work, so check the course's rules on AI help before using an agent for it.

**Never give an agent** the Owner role on the project, billing access or an account password, and never paste a key into a chat or a commit.

## 10. Git rules: your name on your commits, no AI attribution

Three layers keep AI attribution out of the history: a setting that stops Claude Code adding it, a hook that strips it from any tool's commits, and a check that fails a pull request containing it. The rules have held since the repo's first commit.

**1. Setting.** Commit this as `.claude/settings.json`. It hides the commit trailer, the pull-request line and the session link ([settings reference](https://code.claude.com/docs/en/settings-reference)), and a cloud session on this repo [reads the same file](https://code.claude.com/docs/en/settings.md).

```json
{
  "attribution": { "commit": "", "pr": "", "sessionUrl": false }
}
```

**2. Rule for every agent.** Put this in `CLAUDE.md` and `AGENTS.md`:

> Commits and pull requests in this repository carry no AI attribution: no Co-Authored-By trailer naming an AI tool, no “Generated with” line, no session link. Commit as the configured git user and never change `user.name` or `user.email`.

**3. Hook.** Save this as `.githooks/commit-msg`; `make setup` turns it on with `git config core.hooksPath .githooks`. It removes the attribution lines of common AI tools and leaves human co-authors alone. A second hook, `pre-commit`, refuses to commit while the git identity is a tool's account.

```sh
#!/bin/sh
# Drop AI attribution lines from the commit message.
pattern='^co-authored-by:.*(claude|anthropic|copilot|cursor|codex|openai|gemini|aider|devin)|^claude-session:|generated with .*(claude|copilot|cursor|codex|gemini|aider)'
grep -viE "$pattern" "$1" > "$1.clean" || true
mv "$1.clean" "$1"
```

**4. Check.** The checks workflow runs the same pattern over every commit message of a pull request and fails on a match. It also fails when an author or committer is a bot account, which no message rule can hide.

Before your first commit on any machine, set `git config user.name` and `git config user.email` to your GitHub identity. Avoid tools that push under their own bot account.

These rules change commit metadata only. If the course asks you to declare AI assistance, declare it in the report or the README.

## 11. What we hand in

Seven items are due; the four essays live inside the report PDF, not as separate uploads.

| Deliverable | What exactly | Owner | Status |
| --- | --- | --- | --- |
| Source code | Public Git repo: notebooks, pipeline and infra scripts, README with run steps | B sets up, all commit | Not started |
| Dataset links | `DATASETS.md`: the STAC query plus a working link for every Sentinel-2 product used | A | Not started |
| Report (one PDF) | Title, Abstract (200–300 words), Introduction (2–3 paragraphs), Opinion (the 4 essays), Implementation (1 page), Conclusions (1 paragraph), Bibliography | B assembles, all write | Not started |
| Individual essays | 1.5–2 pages each including references; 3–5 research papers in IEEE or APA style; figures and tables at most 10% of the length | Each person | Not started |
| Slide deck | Built in Google Slides and uploaded to Moodle as a .pptx export; 10 minutes, 11 slides, each person presents their own part | B assembles, all write | Not started |
| Live demo | 5 minutes in a hybrid session, with a recorded backup | C | Not started |
| Presentation slot | Book our interval on Moodle once it is published (currently TBA) | A | Not started |

The brief makes the Moodle essay guidelines mandatory reading, so all four of us read them before writing a line.

## 12. Report, slides and demo

The report runs about 10–11 pages: four essays of up to 2 pages plus 2–3 pages of shared sections. The talk is 11 slides in 10 minutes, then a 5-minute demo.

### Report

| Section | Length | Owner | Content |
| --- | --- | --- | --- |
| Title and authors | — | B | Project title and the four names |
| Abstract | 200–300 words | D | Problem, data, pipeline, headline numbers, conclusion |
| Introduction | 2–3 paragraphs | A | Why satellite archives need distributed processing; our goal; what we built |
| Opinion | 4 × 1.5–2 pages | Each person | The four essays, concatenated |
| Implementation | 1 page | B and C | Architecture figure, stack, pipeline steps, experiment setup, one results figure from D |
| Conclusions | 1 paragraph | D | What scaled, what did not, and why |
| Bibliography | — | B | Merged references in IEEE numbering |

Each essay follows a scientific-report shape: title, introduction stating its question, background from 3–5 papers, the author's argued position (the Opinion), conclusion, references. It holds at most one small figure or table, numbered and referenced in the text.

### Slides

The deck lives in Google Slides so all four can edit it at once. The brief asks for a PowerPoint file, so B uploads a .pptx export to Moodle.

| # | Slide | Speaker | Time |
| --- | --- | --- | --- |
| 1 | Title and team | A | 0:15 |
| 2 | Why Copernicus data needs distributed processing | A | 1:00 |
| 3 | Data: Sentinel-2 L2A, area, dataset tiers | A | 1:15 |
| 4 | Architecture | B | 1:15 |
| 5 | Infrastructure: cluster, scaling, cost | B | 1:00 |
| 6 | Processing pipeline and partitioning | C | 1:30 |
| 7 | Experiment design | D | 0:45 |
| 8 | Results: scaling with nodes | D | 1:00 |
| 9 | Results: data volume, configuration, ingestion cap | D | 1:00 |
| 10 | NDVI results for our region | A | 0:30 |
| 11 | Lessons and conclusions | B | 0:30 |

### Demo (5 minutes, C drives)

1. 0:00–0:45: the cluster console showing its workers, and JupyterLab on the master.
2. 0:45–2:00: notebook 02 runs a STAC search for a small area and maps the footprints.
3. 2:00–3:30: the NDVI job runs on 2–4 staged scenes while the Spark UI shows tasks spreading across workers.
4. 3:30–4:15: the resulting NDVI map.
5. 4:15–5:00: notebook 03's precomputed speedup plot, explained by D.

Backup plan for the hybrid session: start the cluster 20 minutes early, keep the demo scenes staged and all notebook outputs saved, and have a screen recording ready in case the network fails.

## 13. Essay topics and starter papers

Each essay takes a position on one question tied to its author's part of the pipeline, so the four never overlap. Check every paper in Google Scholar, add one of your own, and format the list in IEEE style.

### A · Has cloud-native access made “download first, process later” obsolete for satellite imagery?

STAC catalogues, COG and Zarr formats and data cubes versus downloading whole SAFE archives; ESA's move to EOPF Zarr is a live example.

- Sudmanns et al. (2020). [Big Earth data: disruptive changes in Earth observation data management and analysis?](https://doi.org/10.1080/17538947.2019.1585976) International Journal of Digital Earth.
- Gorelick et al. (2017). Google Earth Engine: Planetary-scale geospatial analysis for everyone. Remote Sensing of Environment.
- Abernathey et al. (2021). Cloud-native repositories for big scientific data. Computing in Science & Engineering.
- Lewis et al. (2017). The Australian Geoscience Data Cube: foundations and lessons learned. Remote Sensing of Environment.

### B · What does cloud elasticity really buy remote-sensing workloads?

Managed versus self-built clusters, scaling out versus up, and what it costs.

- Armbrust et al. (2010). A view of cloud computing. Communications of the ACM.
- Ma et al. (2015). [Remote sensing big data computing: Challenges and opportunities](https://doi.org/10.1016/j.future.2014.10.029). Future Generation Computer Systems.
- Sun et al. (2019). [An efficient and scalable framework for processing remotely sensed big data in cloud computing environments](https://www2.umbc.edu/rssipl/people/aplaza/Papers/Journals/2019.TGRS.Cloud.pdf). IEEE Transactions on Geoscience and Remote Sensing.
- Guo, Huang and Hou (2022). [A scalable computing resources system for remote sensing big data processing using GeoPySpark based on Spark on K8s](https://doi.org/10.3390/rs14030521). Remote Sensing.

### C · Spark or Dask for satellite raster processing?

In-memory data-parallel engines, cutting rasters into strips, tiles or windows, and Python overheads.

- Dean and Ghemawat (2008). MapReduce: Simplified data processing on large clusters. Communications of the ACM.
- Zaharia et al. (2016). Apache Spark: A unified engine for big data processing. Communications of the ACM.
- Rocklin (2015). Dask: Parallel computation with blocked algorithms and task scheduling. Proceedings of the 14th Python in Science Conference.
- Huang et al. (2017). [In-memory parallel processing of massive remotely sensed data using an Apache Spark on Hadoop YARN model](https://modarch.gsfc.nasa.gov/sci_team/pubs/abstract_new.php?id=25698). IEEE Journal of Selected Topics in Applied Earth Observations and Remote Sensing.

### D · Why do distributed pipelines stop scaling?

Amdahl versus Gustafson, I/O and shuffle bottlenecks, and how to benchmark honestly.

- Amdahl (1967). Validity of the single processor approach to achieving large scale computing capabilities. AFIPS Spring Joint Computer Conference.
- Gustafson (1988). Reevaluating Amdahl's law. Communications of the ACM.
- Ousterhout et al. (2015). Making sense of performance in data analytics frameworks. USENIX NSDI.
- Mehta et al. (2017). [Comparative evaluation of big-data systems on scientific image analytics workloads](https://www.vldb.org/pvldb/vol10/p1226-mehta.pdf). Proceedings of the VLDB Endowment.

Spare topic if someone prefers it: notebooks and reproducibility, starting from Kluyver et al. (2016) on Jupyter as a publishing format, Pimentel et al. (2019) on notebook reproducibility, and Rule et al. (2018) on exploration versus explanation in notebooks.

## 14. Pipeline reference

The pipeline turns Sentinel-2 Level-2A scenes into NDVI maps and statistics with PySpark. This section holds the details every module shares.

### Use case

Vegetation and drought monitoring over farmland in southern Romania, for example Sentinel-2 tile 35TMK (Bucharest area) and its neighbours, April–September 2026. NDVI is one formula, the maps explain themselves in a 10-minute talk, and the workload grows simply by adding dates and tiles.

### Processing steps per scene

1. Read B04 (red) and B08 (near-infrared) at 10 m, and the SCL scene-classification layer at 20 m.
2. Convert to reflectance: (DN + BOA_ADD_OFFSET) / 10000. Products since processing baseline 04.00 (January 2022) carry an offset of −1000, so read it from the product metadata rather than hard-coding it.
3. Mask no-data, saturated, cloud-shadow, cloud and cirrus pixels (SCL classes 0, 1, 3, 8, 9 and 10).
4. Compute NDVI = (B08 − B04) / (B08 + B04).
5. Write each NDVI tile as a Cloud-Optimized GeoTIFF (COG) and its statistics as Parquet rows.
6. Aggregate a per-tile NDVI time series from the statistics, and monthly maximum-NDVI composites if time allows; the time series is the step that shuffles data between nodes.

### Stack

| Layer | Choice | Why |
| --- | --- | --- |
| Catalogue search | pystac-client on the CDSE STAC API, collection `sentinel-2-l2a` | Filters by area, date and cloud cover |
| Bulk transfer | boto3 or s3fs on CDSE S3 | The route from Copernicus into our bucket |
| Raster I/O | rasterio (GDAL) and numpy | Windowed reads of JP2, writes COG |
| Distributed engine | PySpark | Executors, cores, memory and partitions are explicit knobs to benchmark |
| Notebooks | JupyterLab on the cluster's master node | Required by the brief; drives runs and plots |
| Maps and plots | matplotlib plus folium or leafmap | Enough for the slides and the demo |

### Copernicus access facts that shape the design

- Every account generates S3 keys in the [CDSE S3 keys manager](https://eodata-s3keysmanager.dataspace.copernicus.eu/panel/s3-credentials); the endpoint is `eodata.dataspace.copernicus.eu`.
- With GDAL or rasterio, set `AWS_S3_ENDPOINT` to `eodata.dataspace.copernicus.eu` without `https://` and `AWS_VIRTUAL_HOSTING` to `FALSE` ([forum fix](https://forum.dataspace.copernicus.eu/t/help-configuring-gdal-rasterio-for-direct-vsis3-access-to-eodata-bucket/3062)). Paths must use [single slashes since 17 September 2025](https://dataspace.copernicus.eu/node/2580).
- A general account gets 4 concurrent S3 connections at 20 MB/s each, 2,000 requests per minute and 12 TB per rolling 30 days ([quotas](https://documentation.dataspace.copernicus.eu/Quotas.html)).
- So a cluster reading straight from Copernicus tops out near 80 MB/s, and extra nodes would show no speedup. We stage the needed bands into our own bucket once and benchmark from there.
- The [new STAC catalogue](https://dataspace.copernicus.eu/node/2153) supports filter, query and sort; the older OpenSearch API is being retired.

## 15. Conflicting requirements and open questions

The two requirement texts disagree in five places. Until the TA answers, we follow the stricter reading.

| Topic | Guidelines say | Moodle note says | Our default |
| --- | --- | --- | --- |
| Slides | PowerPoint is mandatory | PowerPoint is optional | Build the deck in Google Slides and upload a .pptx export |
| References | 3–5 research papers per essay | 1–2 references per student in the final Bibliography | Each essay cites 3–5 papers; the final Bibliography merges them, numbered IEEE style |
| Essay length | 1.5–2 pages including bibliography | 1–2 pages per student | Aim for 1.5–2 pages, which satisfies both |
| Results | Not mentioned | No Results section in the structure | One compact results figure or table in the Implementation page; full results in the slides and the repo |
| Format | IEEE template, or Word: A4, 2 cm margins, Times New Roman 12 pt, 1.15 spacing, title 14 pt bold, subtitle 12 pt bold | Not mentioned | The Word layout for everyone (section 1) |

Message to send the TA:

> Could you confirm three points for our project report? (1) Should each essay keep its own 3–5 references inside the merged PDF, or do we use one combined bibliography? (2) May benchmark results go in the Implementation section, since the structure has no Results section? (3) Do you prefer the IEEE template or the Word layout for the whole document?

**Still open**

- [ ] The exact presentation slot, still TBA on Moodle; it falls within 80 days of 6 December 2026.
- [ ] The TA's answers to the three questions above.
- [ ] Merge anything the earlier Romanian plan decided differently.

## Sources

- [Copernicus: quotas and limitations](https://documentation.dataspace.copernicus.eu/Quotas.html)
- [Copernicus: data download and S3 access](https://dataspace.copernicus.eu/node/1989)
- [Copernicus forum: GDAL and rasterio settings for the EODATA bucket](https://forum.dataspace.copernicus.eu/t/help-configuring-gdal-rasterio-for-direct-vsis3-access-to-eodata-bucket/3062)
- [Copernicus: changes to the S3 endpoint (single slashes)](https://dataspace.copernicus.eu/node/2580)
- [Copernicus: new STAC catalogue](https://dataspace.copernicus.eu/node/2153)
- [Google Cloud: free trial](https://docs.cloud.google.com/free)
- [Google Cloud: Managed Service for Apache Spark (formerly Dataproc)](https://docs.cloud.google.com/managed-spark/docs/reference)
- [Google Cloud: Managed Spark pricing](https://cloud.google.com/products/managed-service-for-apache-spark/pricing)
- [Google Cloud: quotas, the free-trial CPU limit and default cluster resources](https://docs.cloud.google.com/dataproc/quotas)
- [Google Cloud: Jupyter component](https://docs.cloud.google.com/dataproc/docs/concepts/components/jupyter)
- [Google Cloud: cluster scheduled deletion](https://docs.cloud.google.com/dataproc/docs/concepts/scheduled-deletion)
- [Google Cloud: zero-scale clusters, which states the two-worker minimum of standard clusters](https://cloud.google.com/dataproc/docs/guides/create-zero-scale-cluster)
- [Google Cloud: cluster service accounts](https://docs.cloud.google.com/dataproc/docs/concepts/service-accounts)
- [GitHub issue: a free-trial project with a quota of 12 CPUs](https://www.github.com/GoogleCloudPlatform/data-science-on-gcp/issues/163)
- [gcloud-compute.com: e2-standard-2 prices by region](https://gcloud-compute.com/e2-standard-2.html)
- [Claude Code: cloud environments](https://code.claude.com/docs/en/cloud-environments)
- [Claude Code: cloud sessions](https://code.claude.com/docs/en/claude-code-on-the-web)
- [Claude Code: settings files](https://code.claude.com/docs/en/settings.md)
- [Claude Code: settings reference](https://code.claude.com/docs/en/settings-reference)
