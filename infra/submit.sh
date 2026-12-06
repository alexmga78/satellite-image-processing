#!/bin/sh
# make submit: run the NDVI job once on the cluster (B · sprint 1).
#
#   infra/submit.sh --manifest <uri> --window <px> --executors <n> --cores <n> [--run-id <id>]
#
# The Makefile always passes all five options; an empty --run-id means "make one
# up", for example manual-<UTC timestamp>.
#
# What it has to do
#   1. Stop when gcp.project_id, gcp.bucket or --manifest is missing.
#   2. Zip the pipeline/ package and upload it, with a main file that only calls
#      pipeline.ndvi.job.main(), to gs://<bucket>/code/.
#   3. Submit and wait (check the flags with `gcloud dataproc jobs submit pyspark --help`):
#
#        gcloud dataproc jobs submit pyspark "gs://<bucket>/code/<main>.py" \
#          --project <project_id> --region <region> --cluster <name> \
#          --py-files "gs://<bucket>/code/pipeline.zip" \
#          --properties "<the list below>" \
#          -- --manifest <uri> --window <px> --out "gs://<bucket>" --run-id <id>
#
#   4. Print the path of the run record: gs://<bucket>/results/<run_id>.json
#
# Properties: the job never sets these itself.
#   spark.executor.instances=<executors>
#   spark.executor.cores=<cores>
#   spark.dynamicAllocation.enabled=false     a fixed executor count is the point of E1
#   spark.executor.memory=<sized so that the executors and the application
#                          master fit on the workers; 6 executors of 1 core
#                          need less memory each than 3 of 2 cores>
#   and the cluster facts for the run record, under the names in
#   pipeline/common/contracts.py (SUBMIT_PROPERTIES):
#   spark.satpipe.git_commit=<git rev-parse --short HEAD>
#   spark.satpipe.workers=<cluster.num_workers>
#   spark.satpipe.machine_type=<cluster.worker_machine_type>
#   spark.satpipe.region=<gcp.region>
#   spark.satpipe.image_version=<cluster.image_version>
. "$(dirname "$0")/_common.sh"
todo "B · sprint 1: infra/submit.sh"
