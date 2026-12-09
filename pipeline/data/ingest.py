"""Copy the scenes of a manifest from Copernicus into our storage, once (A · sprint 1).

    python -m pipeline.data.ingest --tier 64              stage every file the manifest names
    python -m pipeline.data.ingest --tier 4 --streams 2   fewer parallel copies
    python -m pipeline.data.ingest --tier 4 --streams 8 --e4-run 1
                                                         one run of experiment E4 (below)
    python -m pipeline.data.ingest --verify               what `make data-verify` runs

Plan: docs/PLAN.md, section 6 (card A), section 7 (E4) and section 14 (Copernicus access facts).

Rules
  - Per scene, copy B04, B08, SCL and MTD_MSIL2A.xml to raw/<scene_id>/
    (storage.raw_uri). Where each file is at Copernicus, how big it is and its
    checksum come from the manifest's "source" key, written by search.py.
  - At most data.max_parallel_streams copies at once: Copernicus gives one
    account 4 connections. Only experiment E4 may ask for more.
  - Stream from the Copernicus S3 endpoint straight into our storage, never
    through a full local copy. A bucket object appears only when its upload
    completes; a local file is written under a temporary name, then renamed.
  - Check every copy: its length against the catalogue, its content against the
    catalogue's checksum while it streams, and in the bucket the CRC32C that
    Cloud Storage computed against the bytes that were sent.
  - Skip a file that is already there with the right size, so a rerun resumes.
    A failed file is retried up to ATTEMPTS times while the others carry on;
    then the command fails and names what is missing.
  - Read BOA_ADD_OFFSET from each staged MTD_MSIL2A.xml, then complete
    "boa_offset", "boa_offset_from" and "bytes" in all the manifests.

Experiment E4 (plan section 7) times the 4-scene tier with 1, 2, 4 and 8
streams, twice each, interleaved:

    for run in 1 2; do for n in 1 2 4 8; do
      python -m pipeline.data.ingest --tier 4 --streams "$n" --e4-run "$run"
    done; done

Each run copies into a scratch prefix, <root>/e4-scratch/, so that nothing is
skipped; saves its summary as benchmarks/results/e4/streams-<n>-run-<k>.json;
and deletes the scratch copy. A run whose summary exists is skipped, so the
loop can be rerun after a failure. Run it where the network is faster than the
Copernicus limit (Cloud Shell rather than a home connection), or it measures
the network instead.

Keys: CDSE_S3_ACCESS_KEY and CDSE_S3_SECRET_KEY from .env; config.load_config()
puts them in os.environ. Endpoint: data.s3_endpoint in config/project.yaml.

tests/test_data.py holds the acceptance tests.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import os
import re
import shutil
import sys
import threading
import time
import xml.etree.ElementTree as ET
from collections.abc import Iterator, Sequence
from concurrent.futures import ThreadPoolExecutor, as_completed
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path

from pipeline.common import config, contracts, storage
from pipeline.common.cli import run_main
from pipeline.common.contracts import TIERS
from pipeline.data.search import PROVISIONAL, RASTERS

ATTEMPTS = 5  # tries per file
READ_CHUNK = 8 * 1024 * 1024  # bytes per read from Copernicus
UPLOAD_CHUNK = 16 * 1024 * 1024  # bytes per upload request; a multiple of 256 KiB
FROM_METADATA = "MTD_MSIL2A.xml"  # boa_offset_from once the offset is read from the product
QUANTIFICATION = 10000  # the divisor the NDVI job uses; every product is checked against it
E4_RESULTS = config.ROOT / "benchmarks" / "results" / "e4"
E4_SCRATCH = "e4-scratch"
CONTENT_TYPES = {".jp2": "image/jp2", ".xml": "application/xml"}

# Multihash codes of the catalogue's file:checksum: code -> (hashlib name, digest bytes).
MULTIHASH = {
    0x11: ("sha1", 20),
    0x12: ("sha256", 32),
    0x13: ("sha512", 64),
    0x14: ("sha3_512", 64),
    0x16: ("sha3_256", 32),
    0xD5: ("md5", 16),
}


class IngestError(RuntimeError):
    """A copy failed for good, or the input cannot be ingested."""


class SourceMismatch(IngestError):
    """Copernicus serves something other than what the catalogue describes; retrying cannot help."""


# --- Clients -------------------------------------------------------------------


def s3_client(cfg: dict, streams: int):
    """A client for the Copernicus S3 endpoint with the keys of .env.

    Retries are left to copy_file(), so that every retry is counted.
    """
    import boto3
    from botocore.config import Config

    key = os.environ.get("CDSE_S3_ACCESS_KEY")
    secret = os.environ.get("CDSE_S3_SECRET_KEY")
    if not key or not secret:
        raise IngestError(
            "CDSE_S3_ACCESS_KEY and CDSE_S3_SECRET_KEY are not set: fill them in .env"
        )
    return boto3.client(
        "s3",
        endpoint_url=config.get(cfg, "data.s3_endpoint"),
        region_name="default",
        aws_access_key_id=key,
        aws_secret_access_key=secret,
        config=Config(
            s3={"addressing_style": "path"},
            max_pool_connections=max(streams, 1),
            retries={"max_attempts": 1, "mode": "standard"},
            connect_timeout=30,
            read_timeout=120,
        ),
    )


_local = threading.local()


def _gcs_client():
    """One Cloud Storage client per thread."""
    if not hasattr(_local, "gcs"):
        from google.cloud import storage as gcs

        _local.gcs = gcs.Client(project=os.environ.get("GCP_PROJECT_ID") or None)
    return _local.gcs


def _gcs_blob(uri: str):
    bucket, _, key = uri[len("gs://") :].partition("/")
    return _gcs_client().bucket(bucket).blob(key)


# --- Storage helpers -------------------------------------------------------------


def stored_size(uri: str) -> int | None:
    """The size of a file in our storage, or None when it is not there."""
    if storage.is_remote(uri):
        bucket, _, key = uri[len("gs://") :].partition("/")
        blob = _gcs_client().bucket(bucket).get_blob(key)
        return None if blob is None else int(blob.size)
    path = Path(uri)
    return path.stat().st_size if path.is_file() else None


def _stored_sizes(uris: Sequence[str]) -> dict[str, int | None]:
    """stored_size() of many files; in the bucket, 16 lookups at a time."""
    unique = list(dict.fromkeys(uris))
    if not any(storage.is_remote(uri) for uri in unique):
        return {uri: stored_size(uri) for uri in unique}
    with ThreadPoolExecutor(max_workers=16) as pool:
        return dict(zip(unique, pool.map(stored_size, unique)))


@contextmanager
def _writer(dest: str) -> Iterator:
    """A file opened for writing that only appears at dest if the block succeeds."""
    if storage.is_remote(dest):
        blob = _gcs_blob(dest)
        content_type = CONTENT_TYPES.get(Path(dest).suffix, "application/octet-stream")
        # On an exception, BlobWriter cancels the upload instead of finishing it.
        with blob.open("wb", chunk_size=UPLOAD_CHUNK, content_type=content_type) as out:
            yield out
        return
    path = Path(dest)
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    try:
        with open(part, "wb") as out:
            yield out
        os.replace(part, path)
    except BaseException:
        part.unlink(missing_ok=True)
        raise


def _delete_tree(root: str) -> None:
    """Delete an E4 scratch copy. Refuses any other path."""
    if f"/{E4_SCRATCH}/" not in root + "/":
        raise IngestError(f"refusing to delete {root}: not an E4 scratch copy")
    if storage.is_remote(root):
        bucket, _, prefix = root[len("gs://") :].partition("/")
        for blob in _gcs_client().list_blobs(bucket, prefix=prefix.rstrip("/") + "/"):
            blob.delete()
    else:
        shutil.rmtree(root, ignore_errors=True)


# --- Checks ---------------------------------------------------------------------


def parse_multihash(text: str | None) -> tuple[str, str] | None:
    """A catalogue checksum as (hashlib name, hex digest): "1620<64 hex>" is SHA3-256.

    Returns None for a missing, unknown or self-contradicting checksum (one
    whose length does not fit its algorithm); the copy is then checked by size alone.
    """
    if not text:
        return None
    try:
        raw = bytes.fromhex(text)
    except ValueError:
        return None
    code = shift = index = 0
    while index < len(raw):
        byte = raw[index]
        code |= (byte & 0x7F) << shift
        shift += 7
        index += 1
        if not byte & 0x80:
            break
    if index >= len(raw) or code not in MULTIHASH:
        return None
    name, length = MULTIHASH[code]
    digest = raw[index + 1 :]
    if raw[index] != length or len(digest) != length:
        return None
    return name, digest.hex()


def _band_name(name: str | None) -> str:
    """ "B04" and "B4" both become "B4", the spelling of MTD_MSIL2A.xml."""
    return re.sub(r"^B0*(\d)", r"B\1", name or "")


def parse_boa_offset(text: str | bytes) -> int:
    """The BOA_ADD_OFFSET of bands B04 and B08 in an MTD_MSIL2A.xml.

    Products made before processing baseline 04.00 have no offset list: 0.
    Fails if the two bands differ (the manifest holds one offset per scene) or
    if the quantification value is not the QUANTIFICATION the job divides by.
    """
    if isinstance(text, str):
        text = text.lstrip("\ufeff")  # a byte-order mark would stop the parser
    document = ET.fromstring(text)
    band_ids: dict[str, str] = {}
    offsets: dict[str, float] = {}
    quantification = None
    for element in document.iter():
        tag = element.tag.rsplit("}", 1)[-1]
        if tag == "Spectral_Information":
            band_ids[_band_name(element.get("physicalBand"))] = element.get("bandId")
        elif tag == "BOA_ADD_OFFSET":
            offsets[element.get("band_id")] = float(element.text)
        elif tag == "BOA_QUANTIFICATION_VALUE":
            quantification = float(element.text)
    if quantification != QUANTIFICATION:
        raise ValueError(f"BOA_QUANTIFICATION_VALUE is {quantification}, expected {QUANTIFICATION}")
    if not offsets:
        return 0
    # ESA numbers the bands 0 to 12 in a fixed order, so B04 is 3 and B08 is 7.
    found = {}
    for band, default_id in (("B4", "3"), ("B8", "7")):
        band_id = band_ids.get(band, default_id)
        if band_id not in offsets:
            raise ValueError(f"no BOA_ADD_OFFSET for {band} (band_id {band_id})")
        found[band] = offsets[band_id]
    if found["B4"] != found["B8"]:
        raise ValueError(f"B04 and B08 have different offsets: {found}")
    return int(found["B4"])


# --- Copying ---------------------------------------------------------------------


def _s3_location(href: str) -> tuple[str, str]:
    """ "s3://eodata/Sentinel-2/..." -> ("eodata", "Sentinel-2/..."), with single slashes.

    Copernicus refuses paths with doubled slashes since 17 September 2025.
    """
    bucket, _, key = href.removeprefix("s3://").partition("/")
    return bucket, re.sub("/{2,}", "/", key)


def _retryable(exc: Exception) -> bool:
    if isinstance(exc, SourceMismatch):
        return False
    response = getattr(exc, "response", None)  # botocore's ClientError
    if isinstance(response, dict):
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode") or 0
        if status >= 500 or status == 429:
            return True
        # Copernicus's gateway also answers a passing overload with an empty 403, which
        # botocore reports as code "403". A real refusal names its S3 code (AccessDenied,
        # InvalidAccessKeyId, SignatureDoesNotMatch) and is not retried.
        return status == 403 and response.get("Error", {}).get("Code") in ("403", "Forbidden")
    return True


def _stream(s3, href: str, dest: str, size: int, expected: tuple[str, str] | None) -> int:
    """Copy one object from Copernicus to dest while checking it; return the bytes written."""
    bucket, key = _s3_location(href)
    response = s3.get_object(Bucket=bucket, Key=key)
    if int(response["ContentLength"]) != size:
        raise SourceMismatch(
            f"Copernicus serves {response['ContentLength']} bytes, the catalogue says {size}"
        )
    digest = hashlib.new(expected[0]) if expected else None
    remote = storage.is_remote(dest)
    if remote:
        import google_crc32c

        crc = google_crc32c.Checksum()
    written = 0
    with _writer(dest) as out:
        for chunk in response["Body"].iter_chunks(READ_CHUNK):
            out.write(chunk)
            written += len(chunk)
            if digest:
                digest.update(chunk)
            if remote:
                crc.update(chunk)
        # Raising here, inside the writer, leaves nothing behind at dest.
        if written != size:
            raise IngestError(f"the stream ended after {written} of {size} bytes")
        if digest and digest.hexdigest() != expected[1]:
            raise SourceMismatch(f"the {expected[0]} checksum does not match the catalogue")
    if remote:
        blob = _gcs_blob(dest)
        blob.reload()
        if blob.crc32c != base64.b64encode(crc.digest()).decode():
            blob.delete()
            raise IngestError("Cloud Storage holds other bytes than were sent (CRC32C)")
    return written


def copy_file(
    s3, href: str, dest: str, size: int, checksum: str | None = None
) -> tuple[bool, int, int]:
    """Copy one file unless it is already there with the right size.

    Returns (copied, bytes copied, retries). Raises the last error once
    ATTEMPTS tries have failed, or at once for an error that a retry cannot fix.
    """
    if stored_size(dest) == size:
        return False, 0, 0
    expected = parse_multihash(checksum)
    for attempt in range(1, ATTEMPTS + 1):
        try:
            return True, _stream(s3, href, dest, size, expected), attempt - 1
        except Exception as exc:
            if attempt == ATTEMPTS or not _retryable(exc):
                raise
            time.sleep(min(2**attempt, 30))
    raise AssertionError("unreachable")


def _reason(exc: Exception) -> str:
    response = getattr(exc, "response", None)
    if isinstance(response, dict) and "Error" in response:
        status = response.get("ResponseMetadata", {}).get("HTTPStatusCode")
        return f"Copernicus answered {status} {response['Error'].get('Code', '')}".strip()
    text = " ".join(str(exc).split())
    return f"{type(exc).__name__}: {text[:200]}" if text else type(exc).__name__


def ingest(manifest: list[dict], root: str, streams: int = 4, *, s3=None) -> dict:
    """Copy every file the manifest needs into <root>/raw/ and return a summary.

    The summary is what experiment E4 records:
    {"files": n, "copied": n, "skipped": n, "bytes": n, "seconds": t, "streams": streams},
    plus "retries" and "mb_per_s". "bytes" counts the bytes copied in this call,
    so a skipped file adds nothing, and "seconds" is the wall-clock time of the copies.
    Raises IngestError, with the summary in its .summary, when a file could not be copied.
    """
    if streams < 1:
        raise ValueError("streams must be at least 1")
    jobs = []
    for entry in manifest:
        files = entry.get("source", {}).get("files")
        if not files:
            raise IngestError(
                f"{entry['scene_id']}: the manifest has no Copernicus paths; "
                "write it with python -m pipeline.data.search"
            )
        for name in storage.RAW_FILES:
            source = files[name]
            dest = storage.raw_uri(root, entry["scene_id"], name)
            jobs.append((f"{entry['scene_id']}/{name}", source, dest))
    if s3 is None:
        s3 = s3_client(config.load_config(), streams)

    copied = skipped = retries = nbytes = 0
    failures = []
    start = time.perf_counter()
    with ThreadPoolExecutor(max_workers=streams) as pool:
        futures = {
            pool.submit(copy_file, s3, src["href"], dest, src["bytes"], src.get("checksum")): label
            for label, src, dest in jobs
        }
        for done, future in enumerate(as_completed(futures), start=1):
            label = futures[future]
            try:
                was_copied, size, tries = future.result()
            except Exception as exc:  # noqa: BLE001 - reported below, the others carry on
                failures.append(f"{label}: {_reason(exc)}")
                print(
                    f"ingest: [{done}/{len(jobs)}] FAILED {label}: {_reason(exc)}", file=sys.stderr
                )
                continue
            copied += was_copied
            skipped += not was_copied
            retries += tries
            nbytes += size
            action = f"copied {size / 1e6:.1f} MB" if was_copied else "skipped, already there"
            print(f"ingest: [{done}/{len(jobs)}] {action}: {label}", file=sys.stderr, flush=True)
    seconds = time.perf_counter() - start

    summary = {
        "files": len(jobs),
        "copied": copied,
        "skipped": skipped,
        "bytes": nbytes,
        "seconds": round(seconds, 3),
        "streams": streams,
        "retries": retries,
        "mb_per_s": round(nbytes / 1e6 / seconds, 2) if nbytes and seconds else 0.0,
    }
    if failures:
        error = IngestError(
            f"{len(failures)} of {len(jobs)} file(s) could not be copied; "
            "rerun the same command to resume:\n  " + "\n  ".join(sorted(failures))
        )
        error.summary = summary
        raise error
    return summary


def complete_manifests(manifests: dict[int, list[dict]], root: str, scene_ids: set[str]) -> None:
    """Fill boa_offset (from the staged MTD_MSIL2A.xml) and bytes (staged sizes) for these scenes."""
    facts = {}
    for scene_id in sorted(scene_ids):
        offset = parse_boa_offset(storage.read_text(storage.raw_uri(root, scene_id, FROM_METADATA)))
        sizes = [stored_size(storage.raw_uri(root, scene_id, name)) for name in RASTERS]
        if None in sizes:
            raise IngestError(f"{scene_id}: a raster is missing under {root}")
        facts[scene_id] = (offset, sum(sizes))
    for entries in manifests.values():
        for entry in entries:
            if entry["scene_id"] in facts:
                offset, nbytes = facts[entry["scene_id"]]
                if offset != entry["boa_offset"]:
                    print(
                        f"ingest: {entry['scene_id']}: boa_offset {entry['boa_offset']} -> {offset} "
                        "from the product metadata",
                        file=sys.stderr,
                    )
                entry.update(boa_offset=offset, bytes=nbytes, boa_offset_from=FROM_METADATA)


# --- Verification ------------------------------------------------------------------


def verify(root: str, tiers: Sequence[int] = TIERS) -> list[str]:
    """Return every problem found under <root>; an empty list means the data is ready.

    For each tier: the manifest exists and passes the contract
    (storage.read_manifest), every b04, b08 and scl path exists, and the tiers
    are nested (contracts.validate_nested_tiers). Scenes that came from the
    catalogue (they carry a "source" key) are held to more: the metadata file
    is staged too, every staged size equals the Copernicus size, and boa_offset
    was read from the metadata. A scene is reported once, under its smallest tier.
    It works on a local root too, which is how the test runs it on the fixture.
    """
    problems: list[str] = []
    loaded: dict[int, list[dict]] = {}
    for tier in sorted(tiers):
        uri = storage.manifest_uri(root, tier)
        if not storage.exists(uri):
            problems.append(f"tier {tier}: the manifest {uri} is missing")
            continue
        try:
            loaded[tier] = storage.read_manifest(uri)
        except (contracts.ContractError, ValueError) as exc:
            problems.append(f"tier {tier}: {uri} is not a valid manifest: {exc}")

    checks: list[tuple[str, str, str, int | None]] = []  # (where, what, path, expected size)
    seen: set[str] = set()
    for tier, entries in loaded.items():
        for entry in entries:
            if entry["scene_id"] in seen:
                continue
            seen.add(entry["scene_id"])
            where = f"tier {tier}: scene {entry['scene_id']}"
            files = entry.get("source", {}).get("files")
            for key, name in (("b04", "B04.jp2"), ("b08", "B08.jp2"), ("scl", "SCL.jp2")):
                size = files[name]["bytes"] if files else None
                checks.append((where, key, entry[key], size))
            if files:
                metadata = entry["b04"].rsplit("/", 1)[0] + "/" + FROM_METADATA
                checks.append((where, FROM_METADATA, metadata, files[FROM_METADATA]["bytes"]))
                if entry.get("boa_offset_from") != FROM_METADATA:
                    problems.append(
                        f"{where}: boa_offset is still the {PROVISIONAL} guess; run the ingestion"
                    )

    sizes = _stored_sizes([path for _, _, path, _ in checks])
    for where, what, path, expected in checks:
        found = sizes[path]
        if found is None:
            problems.append(f"{where}: {what} is missing: {path}")
        elif expected is not None and found != expected:
            problems.append(f"{where}: {what} has {found} bytes, Copernicus has {expected}: {path}")

    if len(loaded) > 1:
        try:
            contracts.validate_nested_tiers(loaded)
        except contracts.ContractError as exc:
            problems.append(str(exc))
    return problems


# --- Command line -------------------------------------------------------------------


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m pipeline.data.ingest",
        description="Stage the scenes of a tier in our storage, or verify what is there.",
    )
    parser.add_argument(
        "--tier", type=int, choices=TIERS, default=TIERS[-1], help="manifest to stage (default: 64)"
    )
    parser.add_argument(
        "--streams",
        type=int,
        default=None,
        help="parallel copies; default: data.max_parallel_streams",
    )
    parser.add_argument(
        "--root", default=None, help="storage root; default: the bucket of the settings"
    )
    parser.add_argument(
        "--verify", action="store_true", help="check all tiers instead of copying anything"
    )
    parser.add_argument(
        "--e4-run",
        type=int,
        default=None,
        metavar="K",
        help="experiment E4: copy into a scratch prefix and save the summary as run K",
    )
    return parser


def _load_manifests(root: str, tiers: Sequence[int]) -> dict[int, list[dict]]:
    manifests = {}
    for tier in tiers:
        uri = storage.manifest_uri(root, tier)
        if not storage.exists(uri):
            raise IngestError(f"no manifest at {uri}: run python -m pipeline.data.search first")
        manifests[tier] = storage.read_manifest(uri)
    return manifests


def run_e4(entries: list[dict], root: str, streams: int, tier: int, run: int) -> int:
    """One E4 run: copy a tier into a scratch prefix, save the summary, delete the copy."""
    out = E4_RESULTS / f"streams-{streams}-run-{run}.json"
    if out.exists():
        print(f"e4: {out.relative_to(config.ROOT)} exists; skipped")
        return 0
    scratch = storage.join(root, E4_SCRATCH, f"streams-{streams}-run-{run}")
    _delete_tree(scratch)  # what an interrupted run may have left
    started = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        summary = ingest(entries, scratch, streams)
    finally:
        _delete_tree(scratch)
    summary = {
        "experiment": "e4",
        "tier": tier,
        "run": run,
        "started": started,
        "sink": "bucket" if storage.is_remote(root) else "local folder",
        **summary,
    }
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    print(
        f"e4: {summary['mb_per_s']} MB/s with {streams} stream(s) -> {out.relative_to(config.ROOT)}"
    )
    return 0


def main(argv: list[str] | None = None) -> int:
    """Stage one tier and print the summary, or with --verify print the problems.

    Return 0 when everything is fine and 1 when verify() found problems or a copy failed.
    """
    args = build_parser().parse_args(argv)
    cfg = config.load_config()
    root = args.root or storage.bucket_root(cfg)
    if not storage.is_remote(root):
        root = Path(root).resolve().as_posix()
    tiers = tuple(config.get(cfg, "data.tiers"))

    if args.verify:
        problems = verify(root, tiers)
        for problem in problems:
            print(problem)
        if problems:
            print(f"data-verify: FAILED, {len(problems)} problem(s) under {root}")
            return 1
        print(f"data-verify: OK, tiers {', '.join(map(str, tiers))} are complete under {root}")
        return 0

    limit = int(config.get(cfg, "data.max_parallel_streams"))
    streams = args.streams or limit
    if streams > limit and args.e4_run is None:
        print(
            f"ingest: Copernicus allows {limit} connections; more streams are for E4 only (--e4-run)",
            file=sys.stderr,
        )
        return 1
    try:
        manifests = _load_manifests(root, tiers)
        entries = manifests[args.tier]
        if args.e4_run is not None:
            return run_e4(entries, root, streams, args.tier, args.e4_run)
        summary = ingest(entries, root, streams)
        complete_manifests(manifests, root, {entry["scene_id"] for entry in entries})
        storage.write_manifests(root, manifests)
    except IngestError as exc:
        print(f"ingest: {exc}", file=sys.stderr)
        return 1
    print(json.dumps(summary))
    print(f"ingest: tier {args.tier} is staged under {root}; next: make data-verify")
    return 0


if __name__ == "__main__":
    run_main(main)
