#!/bin/sh
# make cluster-status: is a cluster running, and since when? (B · sprint 1)
#
#   gcloud dataproc clusters list \
#     --project "$(cfg_required gcp.project_id)" --region "$(cfg gcp.region)" \
#     --format="table(clusterName,status.state,status.stateStartTime,config.workerConfig.numInstances)"
#
# Print "no cluster is running" when the list is empty: that line is what a
# teammate checks before `make cluster-up`.
. "$(dirname "$0")/_common.sh"
todo "B · sprint 1: infra/cluster_status.sh"
