#!/bin/sh
# make cluster-up: create the Spark cluster.
#
# Every value comes from config/project.yaml through cfg; nothing is typed here.
#
# Before creating
#   - It stops if any cluster exists in our region: one cluster at a time.
#   - It stops if the cluster would need more vCPUs than cluster.cpu_quota.
#   - It uploads infra/init/install_deps.sh to gs://<bucket>/code/.
# After creating
#   - It prints the JupyterLab link of the Component Gateway.
#   - It prints the reminder: run `make cluster-down` when you are done.
# Never
#   - Spot or preemptible workers, a larger machine type, or more workers than
#     the quota allows.
#
# --delete-max-idle and --delete-max-age are the cost guardrail of docs/PLAN.md,
# section 8: a forgotten cluster deletes itself. Older gcloud releases call
# them --max-idle and --max-age.
. "$(dirname "$0")/_common.sh"
load_env
need_gcloud

project=$(cfg_required gcp.project_id)
bucket=$(cfg_required gcp.bucket)
region=$(cfg gcp.region)
zone=$(cfg gcp.zone)
name=$(cfg cluster.name)
workers=$(cfg cluster.num_workers)
master_type=$(cfg cluster.master_machine_type)
worker_type=$(cfg cluster.worker_machine_type)
disk=$(cfg cluster.boot_disk_gb)
max_idle=$(cfg cluster.max_idle)
max_age=$(cfg cluster.max_age)
quota=$(cfg cluster.cpu_quota)
account="$(cfg cluster.vm_service_account)@$project.iam.gserviceaccount.com"
init="gs://$bucket/code/install_deps.sh"

table=$(cluster_table)
if [ -n "$table" ]; then
  printf '%s\n' "$table" >&2
  echo "a cluster already exists, and there is one at a time: use it, or run: make cluster-down" >&2
  exit 1
fi

vcpus() {
  gcloud compute machine-types describe "$1" --project "$project" --zone "$zone" \
    --format="value(guestCpus)"
}
master_cpus=$(vcpus "$master_type")
worker_cpus=$(vcpus "$worker_type")
wanted=$((master_cpus + workers * worker_cpus))
if [ "$wanted" -gt "$quota" ]; then
  echo "the cluster would need $wanted vCPUs and the quota is $quota (cluster.cpu_quota): lower cluster.num_workers" >&2
  exit 1
fi

gcloud storage cp infra/init/install_deps.sh "$init" --project "$project"

echo "creating cluster $name: 1 master and $workers workers ($wanted of $quota vCPUs). This takes a few minutes."
if ! gcloud dataproc clusters create "$name" \
  --project "$project" --region "$region" --zone "$zone" \
  --image-version "$(cfg cluster.image_version)" \
  --master-machine-type "$master_type" \
  --worker-machine-type "$worker_type" \
  --num-workers "$workers" \
  --master-boot-disk-size "${disk}GB" \
  --worker-boot-disk-size "${disk}GB" \
  --optional-components JUPYTER --enable-component-gateway \
  --service-account "$account" \
  --initialization-actions "$init" \
  --delete-max-idle "$max_idle" \
  --delete-max-age "$max_age"; then
  echo "the cluster was not created. If one is listed below it still costs money: run make cluster-down" >&2
  cluster_status >&2
  exit 1
fi

jupyter=$(gcloud dataproc clusters describe "$name" --project "$project" --region "$region" \
  --format="value(config.endpointConfig.httpPorts.JupyterLab)")
echo "JupyterLab: ${jupyter:-not reported; look under Web interfaces in the console}"
echo "The cluster deletes itself after $max_idle without a job, and at an age of $max_age at the latest."
echo "When you are done: make cluster-down"
