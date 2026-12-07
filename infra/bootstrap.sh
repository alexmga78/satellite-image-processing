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
# 3. Read the CPU quota and write it to cluster.cpu_quota. The limit that binds
#    is the project-wide CPUS_ALL_REGIONS line; the regional CPUS and E2_CPUS
#    lines are higher. Keep 3 workers at 8; use 5 workers only at 12 or more.
#      gcloud compute project-info describe --flatten=quotas \
#        --format="table(quotas.metric,quotas.limit,quotas.usage)"
#      gcloud compute regions describe europe-west1 --flatten=quotas \
#        --format="table(quotas.metric,quotas.limit,quotas.usage)"
#
# 4. Create the bucket in the cluster's region. A bucket's location cannot be
#    changed afterwards.
#      gcloud storage buckets create gs://<bucket> --location=europe-west1 \
#        --uniform-bucket-level-access --public-access-prevention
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
#    privately; it never enters the repository. Our project sits in an
#    organization whose policy iam.disableServiceAccountKeyCreation forbids
#    service-account keys, so the last command fails until an organization
#    administrator lifts that policy for the project.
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
# 8. Alerts at $25 and $50: one budget of $50 with thresholds at 50% and 100%,
#    in the console under Billing > Budgets & alerts, or with the command below
#    (it needs the billingbudgets.googleapis.com API). Count the spend before
#    credits: by default a budget counts the cost after credits, and on a trial
#    the credit covers everything, so it would stay at $0 and never alert.
#      gcloud billing budgets create --billing-account=<billing account id> \
#        --display-name='Trial spend: alerts at $25 and $50' --budget-amount=50USD \
#        --start-date=2026-12-01 --credit-types-treatment=exclude-all-credits \
#        --threshold-rule=percent=0.5 --threshold-rule=percent=1.0
#
# 9. Fill gcp.project_id and gcp.bucket in config/project.yaml (or send them
#    for everyone's .env), then run: make doctor
. "$(dirname "$0")/_common.sh"
todo "B · day 0: infra/bootstrap.sh is a checklist; open it and run the steps by hand"
