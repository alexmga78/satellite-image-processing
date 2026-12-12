"""The checks of `make doctor` that need Python (used by infra/doctor.sh).

    python -m infra.doctor_checks bucket        write, read and delete one small object in the bucket
    python -m infra.doctor_checks copernicus    the catalogue answers, and the S3 keys list the data bucket

Each prints nothing and exits with 0 when it passes; otherwise it prints one
line that says what is wrong, and exits with 1. Keys are never printed.
"""

from __future__ import annotations

import os
import sys
import urllib.request
import warnings

from pipeline.common import config, storage

DOCTOR_RUN_ID = "_doctor"


def check_bucket(cfg: dict) -> None:
    """The gs:// branch of pipeline.common.storage, with this machine's login."""
    uri = storage.result_uri(storage.bucket_root(cfg), DOCTOR_RUN_ID)
    payload = {"written_by": "make doctor"}
    storage.write_json(uri, payload)
    try:
        if storage.read_json(uri) != payload:
            raise RuntimeError(f"{uri} did not come back as it was written")
    finally:
        storage._blob(uri).delete()


def check_copernicus(cfg: dict) -> None:
    """The open catalogue, then one listing of the data bucket with the S3 keys of .env."""
    import boto3
    from botocore.config import Config

    collection = (
        f"{config.get(cfg, 'data.stac_url')}/collections/{config.get(cfg, 'data.collection')}"
    )
    with urllib.request.urlopen(collection, timeout=30) as response:
        if response.status != 200:
            raise RuntimeError(f"the catalogue answered {response.status} for {collection}")
    client = boto3.client(
        "s3",
        endpoint_url=config.get(cfg, "data.s3_endpoint"),
        aws_access_key_id=os.environ.get("CDSE_S3_ACCESS_KEY"),
        aws_secret_access_key=os.environ.get("CDSE_S3_SECRET_KEY"),
        region_name="default",
        config=Config(
            s3={"addressing_style": "path"},
            retries={"max_attempts": 2},
            connect_timeout=20,
            read_timeout=30,
        ),
    )
    listing = client.list_objects_v2(
        Bucket=config.get(cfg, "data.s3_bucket"), Prefix="Sentinel-2/", Delimiter="/", MaxKeys=1
    )
    if not listing.get("CommonPrefixes") and not listing.get("Contents"):
        raise RuntimeError("the S3 keys work, but the data bucket lists nothing under Sentinel-2/")


CHECKS = {"bucket": check_bucket, "copernicus": check_copernicus}


def reason(exc: Exception) -> str:
    """One line for the terminal, with a hint for the two usual causes."""
    text = " ".join(str(exc).split()) or type(exc).__name__
    if type(exc).__name__ == "DefaultCredentialsError":
        return "Python has no Google login on this machine (run: gcloud auth application-default login)"
    if "InvalidAccessKeyId" in text or "SignatureDoesNotMatch" in text:
        return "Copernicus refused the S3 keys of .env: create new ones in the S3 keys manager"
    return f"{type(exc).__name__}: {text[:200]}"


def main(argv: list[str] | None = None) -> int:
    names = sys.argv[1:] if argv is None else argv
    if len(names) != 1 or names[0] not in CHECKS:
        print(f"usage: python -m infra.doctor_checks {{{'|'.join(CHECKS)}}}", file=sys.stderr)
        return 2
    warnings.filterwarnings("ignore")  # google-auth warns about a missing quota project
    try:
        CHECKS[names[0]](config.load_config())
    except Exception as exc:  # noqa: BLE001 - doctor reports every failure as one line
        print(reason(exc))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
