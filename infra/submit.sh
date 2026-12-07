#!/bin/sh
# make submit: run the NDVI job once on the cluster.
#
#   infra/submit.sh --manifest <uri> --window <px> --executors <n> --cores <n> [--run-id <id>]
#
# The Makefile always passes all five options; an empty --run-id means "make one
# up": manual-<UTC date>-<UTC time>.
#
# What it does
#   1. Stops when gcp.project_id, gcp.bucket or --manifest is missing, and when
#      no cluster is running.
#   2. Zips the pipeline/ package and uploads it, with the main file, to
#      gs://<bucket>/code/.
#   3. Submits the job and waits for it:
#        gcloud dataproc jobs submit pyspark gs://<bucket>/code/<main>.py \
#          --py-files gs://<bucket>/code/pipeline.zip --properties <the list below> \
#          -- --manifest <uri> --window <px> --out gs://<bucket> --run-id <id>
#   4. Prints the path of the run record: gs://<bucket>/results/<run_id>.json
#
# Properties: the job never sets these itself. infra/spark_properties.py builds
# the list from the live cluster and explains the memory sizing.
#   spark.executor.instances, spark.executor.cores
#   spark.dynamicAllocation.enabled=false     a fixed executor count is the point of E1
#   spark.executor.memory, spark.executor.memoryOverhead
#   spark.satpipe.*                           the cluster facts for the run record
#                                             (contracts.SUBMIT_PROPERTIES)
#
# SUBMIT_MAIN=<file> submits another main file with the same arguments. The
# default, infra/job_main.py, only calls pipeline.ndvi.job.main();
# infra/cluster_check.py checks the cluster without the job.
. "$(dirname "$0")/_common.sh"
load_env

usage() {
  echo "usage: infra/submit.sh --manifest <uri> --window <px> --executors <n> --cores <n> [--run-id <id>]" >&2
  exit 2
}

manifest="" window="" executors="" cores="" run_id=""
while [ $# -gt 0 ]; do
  [ $# -ge 2 ] || usage
  case "$1" in
    --manifest) manifest=$2 ;;
    --window) window=$2 ;;
    --executors) executors=$2 ;;
    --cores) cores=$2 ;;
    --run-id) run_id=$2 ;;
    *) usage ;;
  esac
  shift 2
done

if [ -z "$manifest" ]; then
  echo "the manifest is missing: make submit MANIFEST=gs://<bucket>/manifests/tier_01.json" >&2
  exit 2
fi
for pair in "window:$window" "executors:$executors" "cores:$cores"; do
  case "${pair#*:}" in
    '' | *[!0-9]* | 0*)
      echo "--${pair%%:*} should be a whole number above 0, got '${pair#*:}'" >&2
      exit 2
      ;;
  esac
done
[ -n "$run_id" ] || run_id="manual-$(date -u +%Y%m%d-%H%M%S)"
case "$run_id" in
  *[!A-Za-z0-9._-]*)
    echo "the run id names files, so it may only hold letters, digits, '.', '_' and '-': $run_id" >&2
    exit 2
    ;;
esac

need_gcloud
project=$(cfg_required gcp.project_id)
root=$(bucket_uri)
region=$(cfg gcp.region)
name=$(cfg cluster.name)
main=${SUBMIT_MAIN:-infra/job_main.py}
if [ ! -f "$main" ]; then
  echo "the main file does not exist: $main" >&2
  exit 2
fi
if ! cluster_exists "$name"; then
  echo "no cluster named $name is running: make cluster-up" >&2
  exit 1
fi

# The run record names the commit that ran, so say when the code differs from it.
commit=$(git rev-parse --short HEAD)
[ -z "$(git status --porcelain -- pipeline "$main")" ] || commit="$commit-dirty"

properties=$(gcloud dataproc clusters describe "$name" --project "$project" --region "$region" --format=json |
  "$PY" -m infra.spark_properties --executors "$executors" --cores "$cores" \
    --git-commit "$commit" --region "$region")

work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
"$PY" - "$work/pipeline.zip" <<'EOF'
import sys
import zipfile
from pathlib import Path

with zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED) as archive:
    for path in sorted(Path("pipeline").rglob("*.py")):
        archive.write(path, path.as_posix())
EOF
code="$root/code"
gcloud storage cp "$work/pipeline.zip" "$main" "$code/" --project "$project"

record="$root/results/$run_id.json"
echo "submitting run $run_id: $executors executors of $cores cores, window $window, commit $commit"
status=0
gcloud dataproc jobs submit pyspark "$code/$(basename "$main")" \
  --project "$project" --region "$region" --cluster "$name" \
  --py-files "$code/pipeline.zip" \
  --properties "$properties" \
  -- --manifest "$manifest" --window "$window" --out "$root" --run-id "$run_id" || status=$?
if [ "$status" -ne 0 ]; then
  echo "the job failed. If it got far enough, its record with status failed is at $record" >&2
  exit "$status"
fi
echo "run record: $record"
