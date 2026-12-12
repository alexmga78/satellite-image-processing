#!/bin/sh
# make doctor: is this machine, or this agent session, ready to work?
#
# It checks the tools, the Python packages, the git identity, the commit hooks
# and the settings, which need nothing but this machine. Then, with gcloud and
# a login, it checks the cloud: the account and the project, the bucket, the
# CPU quota, and a write and a read from Python. With Copernicus keys in .env
# it also checks that Copernicus answers.
#
# Each line is "ok", "note" (fine, but something is limited) or "FAIL".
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
active_account() {
  gcloud auth list --filter=status:ACTIVE --format="value(account)" 2>/dev/null | head -n 1
}
# quota_limit <metric>   the limit of one metric, from "metric<TAB>limit" lines on stdin
quota_limit() { awk -v metric="$1" '$1 == metric { printf "%d\n", $2 }'; }

cloud=skipped
project=$(cfg_required gcp.project_id 2>/dev/null || true)
bucket=$(bucket_uri 2>/dev/null || true)
if ! has gcloud; then
  note "gcloud is not installed, so the cloud is not checked"
elif [ -z "$project" ] || [ -z "$bucket" ]; then
  note "gcp.project_id or gcp.bucket is not set, so the cloud is not checked"
else
  cloud=checked
  account=$(active_account)
  # Where nobody can log in through a browser, the key file named in .env logs gcloud in.
  if [ -z "$account" ] && [ -f "${GOOGLE_APPLICATION_CREDENTIALS:-}" ]; then
    gcloud auth activate-service-account --key-file "$GOOGLE_APPLICATION_CREDENTIALS" >/dev/null 2>&1 || true
    account=$(active_account)
  fi
  if [ -z "$account" ]; then
    bad "gcloud has no active account (run: gcloud auth login)"
  elif ! gcloud projects describe "$project" --format="value(projectId)" >/dev/null 2>&1; then
    bad "$account cannot see project $project: send Alex the Google account you log in with"
  else
    ok "gcloud is logged in as $account and sees project $project"

    if gcloud storage ls "$bucket" --project "$project" >/dev/null 2>&1; then
      ok "the bucket $bucket answers"
    else
      bad "the bucket $bucket does not answer"
    fi

    # The cluster needs the vCPUs of one master and of the workers. Three limits
    # can stop it: the project's, the region's, and the region's for the machine family.
    region=$(cfg gcp.region)
    zone=$(cfg gcp.zone)
    master_type=$(cfg cluster.master_machine_type)
    worker_type=$(cfg cluster.worker_machine_type)
    vcpus() {
      gcloud compute machine-types describe "$1" --project "$project" --zone "$zone" \
        --format="value(guestCpus)" 2>/dev/null || true
    }
    master_cpus=$(vcpus "$master_type")
    worker_cpus=$(vcpus "$worker_type")
    project_quotas=$(gcloud compute project-info describe --project "$project" \
      --flatten="quotas[]" --format="value(quotas.metric,quotas.limit)" 2>/dev/null || true)
    region_quotas=$(gcloud compute regions describe "$region" --project "$project" \
      --flatten="quotas[]" --format="value(quotas.metric,quotas.limit)" 2>/dev/null || true)
    family="$(printf '%s' "$worker_type" | cut -d- -f1 | tr '[:lower:]' '[:upper:]')_CPUS"
    smallest=""
    for limit in \
      $(printf '%s\n' "$project_quotas" | quota_limit CPUS_ALL_REGIONS) \
      $(printf '%s\n' "$region_quotas" | quota_limit CPUS) \
      $(printf '%s\n' "$region_quotas" | quota_limit "$family"); do
      if [ -z "$smallest" ] || [ "$limit" -lt "$smallest" ]; then smallest=$limit; fi
    done
    if [ -z "$master_cpus" ] || [ -z "$worker_cpus" ] || [ -z "$smallest" ]; then
      bad "the CPU quota of project $project could not be read"
    else
      needed=$((master_cpus + $(cfg cluster.num_workers) * worker_cpus))
      if [ "$needed" -le "$smallest" ]; then
        ok "the CPU quota covers the cluster: it needs $needed of $smallest vCPUs"
      else
        bad "the cluster needs $needed vCPUs and the quota is $smallest: lower cluster.num_workers"
      fi
      if [ "$smallest" != "$(cfg cluster.cpu_quota)" ]; then
        note "cluster.cpu_quota says $(cfg cluster.cpu_quota) and the project allows $smallest now: update config/project.yaml"
      fi
    fi

    if reason=$("$PY" -m infra.doctor_checks bucket 2>&1); then
      ok "Python wrote, read and deleted an object in $bucket"
    else
      bad "Python cannot use $bucket: $(printf '%s\n' "$reason" | tail -n 1)"
    fi
  fi
fi

if [ -n "${CDSE_S3_ACCESS_KEY:-}" ]; then
  if reason=$("$PY" -m infra.doctor_checks copernicus 2>&1); then
    ok "Copernicus: the catalogue answers and the S3 keys list the data bucket"
  else
    bad "Copernicus: $(printf '%s\n' "$reason" | tail -n 1)"
  fi
else
  note "no Copernicus keys in .env: fine unless you run ingestion (A)"
fi

if [ "$failed" -ne 0 ]; then
  echo "doctor: fix the FAIL lines above"
elif [ "$cloud" = checked ]; then
  echo "doctor: ready"
else
  echo "doctor: ready for local work"
fi
exit "$failed"
