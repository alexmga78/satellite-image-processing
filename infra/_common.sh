# Shared helpers for the infra scripts. Use:   . "$(dirname "$0")/_common.sh"
# POSIX sh without bashisms, so it also runs in dash and in Git Bash.

set -eu

ROOT=$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)
cd "$ROOT"

# The project's Python: PY from the Makefile, else the venv of `make setup`, else python3.
if [ -z "${PY:-}" ]; then
  if [ -x "$ROOT/.venv/bin/python" ]; then
    PY="$ROOT/.venv/bin/python"
  elif [ -x "$ROOT/.venv/Scripts/python.exe" ]; then
    PY="$ROOT/.venv/Scripts/python.exe"
  else
    PY=python3
  fi
fi

# cfg <key>            print a setting of config/project.yaml, .env overrides applied
# cfg_required <key>   the same, but stop while the value is missing or still CHANGE_ME
cfg() { "$PY" -m pipeline.common.config get "$1"; }
cfg_required() { "$PY" -m pipeline.common.config require "$1"; }

# load_env   export the KEY=value lines of .env. A variable that is already set
#            wins and empty values are skipped: the rules of config.load_env().
load_env() {
  [ -f "$ROOT/.env" ] || return 0
  while IFS= read -r line || [ -n "$line" ]; do
    line=$(printf '%s' "$line" | tr -d '\r')
    case "$line" in
      '' | '#'*) continue ;;
      *=*) ;;
      *) continue ;;
    esac
    key=${line%%=*}
    value=${line#*=}
    case "$key" in
      '' | [0-9]* | *[!A-Za-z0-9_]*) continue ;;
    esac
    case "$value" in
      \"*\") value=${value#\"} && value=${value%\"} ;;
      \'*\') value=${value#\'} && value=${value%\'} ;;
    esac
    [ -n "$value" ] || continue
    eval "current=\${$key:-}"
    [ -n "$current" ] || export "$key=$value"
  done <"$ROOT/.env"
}

# spark_java          print the java that Spark's launcher starts: JAVA_HOME's when that
#                     is set, else the one on PATH; print nothing when there is none
# java_major <java>   print its major version: 8 for "1.8.0_392", 21 for "21.0.2"
# Spark 3.5 runs on Java 8, 11 and 17, and in practice up to SPARK_MAX_JAVA. From
# Java 23 on it cannot start. tests/conftest.py has the same rules for the tests.
SPARK_MAX_JAVA=22
spark_java() {
  if [ -n "${JAVA_HOME:-}" ]; then
    if [ -x "$JAVA_HOME/bin/java" ]; then printf '%s\n' "$JAVA_HOME/bin/java"; fi
  elif command -v java >/dev/null 2>&1; then
    command -v java
  fi
}
java_major() {
  "$1" -version 2>&1 | sed -n 's/.* version "\(1\.\)\{0,1\}\([0-9]*\).*/\2/p' | head -n 1
}

# need_gcloud            stop when gcloud is not installed
# bucket_uri             print the bucket as gs://<bucket>, like storage.bucket_root()
# cluster_table          print one row per cluster in our region, nothing when there is none
# cluster_status         print that table, or "no cluster is running"
# cluster_exists <name>  succeed when a cluster of that name is in our region
# Every gcloud call names the project and the region itself, so a different
# default project on someone's machine cannot send a command to the wrong place.
need_gcloud() {
  if ! command -v gcloud >/dev/null 2>&1; then
    echo "gcloud is not installed: install the Google Cloud SDK, then run: gcloud auth login" >&2
    exit 1
  fi
}
bucket_uri() {
  bucket=$(cfg_required gcp.bucket)
  bucket=${bucket#gs://}
  printf 'gs://%s\n' "${bucket%/}"
}
cluster_table() {
  gcloud dataproc clusters list \
    --project "$(cfg_required gcp.project_id)" --region "$(cfg gcp.region)" \
    --format="table(clusterName:label=NAME,status.state:label=STATE,status.stateStartTime:label=SINCE,config.workerConfig.numInstances:label=WORKERS)"
}
cluster_status() {
  table=$(cluster_table)
  if [ -z "$table" ]; then
    echo "no cluster is running"
  else
    printf '%s\n' "$table"
  fi
}
cluster_exists() {
  # "|| exit": inside an `if`, a failing gcloud would otherwise read as "no cluster".
  found=$(gcloud dataproc clusters list \
    --project "$(cfg_required gcp.project_id)" --region "$(cfg gcp.region)" \
    --filter="clusterName=$1" --format="value(clusterName)") || exit 1
  [ -n "$found" ]
}

# todo <owner and what>   stop with exit code 3, the code for "not built yet"
todo() {
  echo "not implemented yet: $*" >&2
  exit 3
}
