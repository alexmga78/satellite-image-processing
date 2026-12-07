#!/bin/bash
# Node setup: runs as root on every node while the cluster is created.
#
# cluster_up.sh uploads this file to gs://<bucket>/code/ and passes it as
# --initialization-actions.
#
# It leaves these importable by the cluster's Python on every node:
#   rasterio, numpy, google-cloud-storage      for the job
# and on the master also:
#   matplotlib, folium, pandas                 for the notebooks
#
# It installs with pip into the cluster's own Python, not with conda: recent
# images come without preconfigured conda channels. What the image already
# has keeps its version, because a newer numpy or pandas under Spark's feet
# can break it; pip then picks a rasterio that fits them.
#
# Keep it short: these seconds are paid on every node at every cluster start.
# If it exits non-zero the cluster is not created, which is the right outcome
# for a failed install.
#
# PYTHON and ROLE can be set from outside, which is how the tests run it.
set -euo pipefail

PYTHON="${PYTHON:-/opt/conda/default/bin/python}"
ROLE="${ROLE:-$(/usr/share/google/get_metadata_value attributes/dataproc-role)}"

packages=(rasterio numpy google-cloud-storage)
modules="rasterio, numpy, google.cloud.storage"
if [[ "$ROLE" == "Master" ]]; then
  packages+=(matplotlib folium pandas)
  modules+=", matplotlib, folium, pandas"
fi

constraints=$(mktemp)
"$PYTHON" -m pip list --format=freeze --disable-pip-version-check |
  grep -i -E '^(numpy|pandas|pyarrow|matplotlib|google-cloud-storage)==' >"$constraints" || true

"$PYTHON" -m pip install --quiet --no-input --disable-pip-version-check \
  --constraint "$constraints" "${packages[@]}"

"$PYTHON" -c "import $modules"
echo "install_deps: $ROLE node ready: ${packages[*]}"
