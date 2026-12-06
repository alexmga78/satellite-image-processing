#!/bin/sh
# make cluster-up: create the Spark cluster (B · sprint 1).
#
# Every value comes from config/project.yaml through cfg; nothing is typed here.
# The command to build (check the flags with `gcloud dataproc clusters create --help`):
#
#   gcloud dataproc clusters create "$(cfg cluster.name)" \
#     --project "$(cfg_required gcp.project_id)" \
#     --region "$(cfg gcp.region)" --zone "$(cfg gcp.zone)" \
#     --image-version "$(cfg cluster.image_version)" \
#     --master-machine-type "$(cfg cluster.master_machine_type)" \
#     --worker-machine-type "$(cfg cluster.worker_machine_type)" \
#     --num-workers "$(cfg cluster.num_workers)" \
#     --master-boot-disk-size "$(cfg cluster.boot_disk_gb)GB" \
#     --worker-boot-disk-size "$(cfg cluster.boot_disk_gb)GB" \
#     --optional-components JUPYTER --enable-component-gateway \
#     --service-account "$(cfg cluster.vm_service_account)@<project_id>.iam.gserviceaccount.com" \
#     --initialization-actions "gs://<bucket>/code/install_deps.sh" \
#     --delete-max-idle "$(cfg cluster.max_idle)" \
#     --delete-max-age "$(cfg cluster.max_age)"
#
# Before creating
#   - Stop if a cluster already exists: one cluster at a time (cluster_status.sh).
#   - Upload infra/init/install_deps.sh to gs://<bucket>/code/.
# After creating
#   - Print the JupyterLab link of the Component Gateway.
#   - Print the reminder: run `make cluster-down` when you are done.
# Never
#   - Spot or preemptible workers, a larger machine type, or more workers than
#     the quota in cluster.cpu_quota allows.
#
# The two --delete flags are the cost guardrail of docs/PLAN.md, section 8;
# older gcloud releases call them --max-idle and --max-age. When the quota is
# too small the error names the quota that ran out: paste one into the README.
. "$(dirname "$0")/_common.sh"
todo "B · sprint 1: infra/cluster_up.sh"
