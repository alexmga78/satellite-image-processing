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
# Image 2.3 already ships all of them, so on it this script only checks and
# takes about a second. That matters, because our nodes have internal
# addresses only and no route to the internet: pip cannot download anything.
#
# If an image ever lacks one, the script installs it with pip into the
# cluster's own Python, not with conda: recent images come without conda
# channels. What the image already has keeps its version, because a newer numpy
# or pandas under Spark's feet can break it; pip then picks a rasterio that
# fits them. Without internet that install fails, the script exits non-zero and
# the cluster is not created, which is the right outcome for a missing package.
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

if "$PYTHON" -W ignore -c "import $modules" 2>/dev/null; then
  echo "install_deps: $ROLE node ready, the image has: ${packages[*]}"
  exit 0
fi

echo "install_deps: the image lacks one of: ${packages[*]}; installing with pip"
constraints=$(mktemp)
"$PYTHON" -m pip list --format=freeze --disable-pip-version-check |
  grep -i -E '^(numpy|pandas|pyarrow|matplotlib|google-cloud-storage)==' >"$constraints" || true

if ! "$PYTHON" -m pip install --quiet --no-input --disable-pip-version-check \
  --constraint "$constraints" "${packages[@]}"; then
  echo "install_deps: pip failed. The nodes have no internet access unless the cluster" >&2
  echo "install_deps: is created with public addresses or the network has a NAT." >&2
  exit 1
fi

"$PYTHON" -W ignore -c "import $modules"
echo "install_deps: $ROLE node ready, installed what was missing of: ${packages[*]}"
