#!/bin/sh
# make cluster-down: delete the cluster (B · sprint 1).
#
#   gcloud dataproc clusters delete "$(cfg cluster.name)" \
#     --project "$(cfg_required gcp.project_id)" --region "$(cfg gcp.region)" --quiet
#
# Succeed quietly when no cluster exists, so the command is safe to run twice.
# Afterwards print what cluster_status.sh prints, as proof that nothing is left.
. "$(dirname "$0")/_common.sh"
todo "B · sprint 1: infra/cluster_down.sh"
