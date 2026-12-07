#!/bin/sh
# make doctor: is this machine, or this agent session, ready to work?
#
# Built:          tools, Python packages, git identity, commit hooks, .env, settings.
# B · sprint 1:   the cloud checks at the bottom.
. "$(dirname "$0")/_common.sh"
load_env

failed=0
ok() { printf '  ok    %s\n' "$*"; }
note() { printf '  note  %s\n' "$*"; }
bad() {
  printf '  FAIL  %s\n' "$*"
  failed=1
}
has() { command -v "$1" >/dev/null 2>&1; }

echo "Tools"
for tool in git make; do
  if has "$tool"; then ok "$tool"; else bad "$tool is not installed"; fi
done
if version=$("$PY" -c 'import sys; print("%d.%d.%d" % sys.version_info[:3]); raise SystemExit(sys.version_info < (3, 11))' 2>/dev/null); then
  ok "python $version"
else
  bad "Python 3.11 or newer is needed at $PY (run: make setup)"
fi
if "$PY" -c 'import numpy, rasterio, yaml' >/dev/null 2>&1; then
  ok "python packages"
else
  bad "python packages are missing (run: make setup)"
fi
java_bin=$(spark_java)
if [ -z "$java_bin" ]; then
  note "java is not installed: make smoke and the Spark tests will be skipped"
else
  major=$(java_major "$java_bin")
  if [ -z "$major" ]; then
    note "java did not report a version (is a JDK installed?): make smoke and the Spark tests will be skipped"
  elif [ "$major" -gt "$SPARK_MAX_JAVA" ]; then
    note "java $major is too new for Spark 3.5: make smoke and the Spark tests will not run. Install JDK 17 or 21 and point JAVA_HOME at it"
  else
    ok "java $major, for make smoke and the Spark tests"
  fi
fi
if has gcloud; then
  ok "gcloud"
else
  note "gcloud is not installed: no bucket or cluster commands from this machine"
fi
if has gh; then
  ok "gh"
else
  note "gh is not installed: open pull requests in the browser instead"
fi

echo "Git"
if identity=$(sh .githooks/check-history --identity 2>&1); then
  ok "commits will be authored by $identity"
else
  bad "$identity"
fi
if [ "$(git config core.hooksPath || true)" = ".githooks" ]; then
  ok "commit hooks are on"
else
  bad "commit hooks are off (run: make setup)"
fi

echo "Settings"
if [ -f .env ]; then
  ok ".env exists"
else
  note ".env is missing (cp .env.example .env, then fill it in)"
fi
for key in gcp.project_id gcp.bucket; do
  if value=$(cfg_required "$key" 2>/dev/null); then
    ok "$key = $value"
  else
    note "$key is not set yet (config/project.yaml or .env)"
  fi
done

echo "Cloud"
note "not checked yet (B · sprint 1): cloud login, bucket, CPU quota, Copernicus"
# B · sprint 1: add these, each as ok or FAIL.
#   - gcloud has an active account:
#       gcloud auth list --filter=status:ACTIVE --format="value(account)"
#     In a cloud agent session, where GOOGLE_APPLICATION_CREDENTIALS is set, first run
#       gcloud auth activate-service-account --key-file "$GOOGLE_APPLICATION_CREDENTIALS"
#   - the bucket answers:
#       gcloud storage ls "gs://$(cfg_required gcp.bucket)"
#   - the CPU quota covers the cluster, (cluster.num_workers + 1) x 2 vCPUs. The
#     limit that binds is the project-wide CPUS_ALL_REGIONS; the regional CPUS and
#     E2_CPUS lines are higher:
#       gcloud compute project-info describe --flatten=quotas \
#         --format="value(quotas.metric,quotas.limit,quotas.usage)"
#       gcloud compute regions describe "$(cfg gcp.region)" --flatten=quotas \
#         --format="value(quotas.metric,quotas.limit,quotas.usage)"
#   - Python can write and read the bucket (done once by hand on day 0, when it
#     passed; doctor repeats it for every machine):
#       storage.write_json, then storage.read_json, on gs://<bucket>/results/_doctor.json
#   - only when CDSE_S3_ACCESS_KEY is set (A): the catalogue at data.stac_url
#     answers, and the S3 endpoint lists one prefix of the data.s3_bucket bucket

if [ "$failed" -eq 0 ]; then
  echo "doctor: ready for local work"
else
  echo "doctor: fix the FAIL lines above"
fi
exit "$failed"
