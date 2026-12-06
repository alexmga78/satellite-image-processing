#!/bin/bash
# Node setup: runs as root on every node while the cluster is created (B · sprint 1).
#
# cluster_up.sh uploads this file to gs://<bucket>/code/ and passes it as
# --initialization-actions.
#
# It has to leave these importable by the cluster's Python on every node:
#   rasterio, numpy, google-cloud-storage      for the job
# and on the master also:
#   matplotlib, folium, pandas                 for the notebooks
#
# Install with pip into the cluster's own Python, not with conda: recent images
# come without preconfigured conda channels. Keep it short: these seconds are
# paid on every node at every cluster start. If it exits non-zero, the cluster
# is not created, which is the right outcome for a failed install.
set -euo pipefail

echo "not implemented yet: B · sprint 1: infra/init/install_deps.sh" >&2
exit 1
