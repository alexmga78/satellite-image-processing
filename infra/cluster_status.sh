#!/bin/sh
# make cluster-status: is a cluster running, and since when?
#
# Prints one row per cluster in our region, whatever its name or state, or the
# line "no cluster is running". That line is what a teammate checks before
# `make cluster-up`: there is one cluster at a time.
. "$(dirname "$0")/_common.sh"
load_env
need_gcloud
cluster_status
