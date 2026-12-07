#!/bin/sh
# make cluster-down: delete the cluster.
#
# Safe to run twice: when no cluster of our name exists, nothing is deleted.
# It ends with what `make cluster-status` prints, as proof that nothing is left.
# After a deletion it also prints the line for docs/COSTS.md.
. "$(dirname "$0")/_common.sh"
load_env
need_gcloud

project=$(cfg_required gcp.project_id)
region=$(cfg gcp.region)
name=$(cfg cluster.name)

if cluster_exists "$name"; then
  # The oldest state of the cluster is its creation: the session started then.
  started=$(gcloud dataproc clusters describe "$name" --project "$project" --region "$region" \
    --format="value(status.stateStartTime,statusHistory[].stateStartTime)" |
    tr ';\t' '\n\n' | grep . | sort | head -n 1)
  echo "deleting cluster $name"
  gcloud dataproc clusters delete "$name" --project "$project" --region "$region" --quiet
  if hours=$("$PY" -c 'import sys
from datetime import datetime, timezone
start = datetime.fromisoformat(sys.argv[1].replace("Z", "+00:00"))
print(f"{(datetime.now(timezone.utc) - start).total_seconds() / 3600:.1f}")' "$started" 2>/dev/null); then
    echo "the session lasted $hours hours. Add it to docs/COSTS.md:"
    echo "| $(date -u +%Y-%m-%d) | $(git config user.name || echo '<who>') | <what for> | $hours | yes |"
  fi
fi
cluster_status
