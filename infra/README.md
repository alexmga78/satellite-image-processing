# infra

Scripts behind the cloud commands of the `Makefile`. Owner: B (Alex).

| Script | Command | State |
| --- | --- | --- |
| `doctor.sh` | `make doctor` | Local checks built; cloud checks are B · sprint 1 |
| `bootstrap.sh` | none, day 0 only | Checklist with the commands, run by hand |
| `cluster_up.sh` | `make cluster-up` | Stub: B · sprint 1 |
| `cluster_down.sh` | `make cluster-down` | Stub: B · sprint 1 |
| `cluster_status.sh` | `make cluster-status` | Stub: B · sprint 1 |
| `submit.sh` | `make submit …` | Stub: B · sprint 1 |
| `init/install_deps.sh` | runs on every cluster node | Stub: B · sprint 1 |
| `_common.sh` | sourced by all of them | Built |

A stub prints `not implemented yet: …` and exits with code 3. Its header comment says what it has to do and sketches the `gcloud` command.

## Conventions

- Start every script with `. "$(dirname "$0")/_common.sh"`. It moves to the repository root and gives you `cfg`, `cfg_required`, `load_env` and `todo`.
- Read every value with `cfg <key>` from `config/project.yaml`. Never type a project, bucket, region or machine type into a script.
- Write POSIX `sh`, so the scripts also run in Git Bash. Only `init/install_deps.sh` is bash, because it runs on the cluster nodes.
- A script that creates something paid prints how to delete it.
