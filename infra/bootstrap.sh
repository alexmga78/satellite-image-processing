#!/bin/sh
# Day 0, once: the cloud side of docs/PLAN.md, section 4 (B · Alex).
#
# This is a checklist with the commands, not a script yet. Run the steps by
# hand the first time, tick them in the plan, and write the results into
# config/project.yaml. <id> is the project ID, <bucket> the bucket name.
#
# 1. Open the free trial in the browser and create the project. Never upgrade
#    the billing account.
#      gcloud auth login
#      gcloud config set project <id>
#
# 2. Enable the APIs.
#      gcloud services enable dataproc.googleapis.com compute.googleapis.com storage.googleapis.com
#
# 3. Read the regional CPU quota (the CPUS line) and write it to cluster.cpu_quota.
#    Keep 3 workers at 8; use 5 workers only at 12 or more.
#      gcloud compute regions describe europe-west1 --flatten=quotas \
#        --format="table(quotas.metric,quotas.limit,quotas.usage)"
#
# 4. Create the bucket in the cluster's region.
#      gcloud storage buckets create gs://<bucket> --location=europe-west1 --uniform-bucket-level-access
#
# 5. Create the service account the cluster VMs run as.
#      gcloud iam service-accounts create spark-vm --display-name="Spark cluster VMs"
#      gcloud projects add-iam-policy-binding <id> \
#        --member="serviceAccount:spark-vm@<id>.iam.gserviceaccount.com" --role="roles/dataproc.worker"
#
# 6. Add each teammate (their Google account) as Editor and Service Account User.
#      gcloud projects add-iam-policy-binding <id> --member="user:<email>" --role="roles/editor"
#      gcloud projects add-iam-policy-binding <id> --member="user:<email>" --role="roles/iam.serviceAccountUser"
#
# 7. Only if someone runs agents in the cloud: the agent-runner account
#    (docs/PLAN.md, section 9) with four roles and one key. Send the key file
#    privately; it never enters the repository.
#      gcloud iam service-accounts create agent-runner --display-name="Agent runner"
#      for role in roles/dataproc.editor roles/storage.objectAdmin roles/compute.viewer; do
#        gcloud projects add-iam-policy-binding <id> \
#          --member="serviceAccount:agent-runner@<id>.iam.gserviceaccount.com" --role="$role"
#      done
#      gcloud iam service-accounts add-iam-policy-binding spark-vm@<id>.iam.gserviceaccount.com \
#        --member="serviceAccount:agent-runner@<id>.iam.gserviceaccount.com" --role="roles/iam.serviceAccountUser"
#      gcloud iam service-accounts keys create secrets/agent-runner.json \
#        --iam-account="agent-runner@<id>.iam.gserviceaccount.com"
#
# 8. In the console, under Billing > Budgets & alerts: alerts at $25 and $50.
#
# 9. Fill gcp.project_id and gcp.bucket in config/project.yaml (or send them
#    for everyone's .env), then run: make doctor
. "$(dirname "$0")/_common.sh"
todo "B · day 0: infra/bootstrap.sh is a checklist; open it and run the steps by hand"
