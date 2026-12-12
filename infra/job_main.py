"""The main file that `make submit` hands to Spark: it only calls the job.

infra/submit.sh uploads it next to pipeline.zip. The package arrives through
--py-files, so the import works on the driver and on the executors.
"""

from pipeline.common.cli import run_main
from pipeline.ndvi.job import main

if __name__ == "__main__":
    run_main(main)
