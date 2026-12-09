# E4 · Ingestion

Owner: A (George). Plan: `docs/PLAN.md`, section 7.

E4 timed a copy of the 4-scene tier from Copernicus S3 into our bucket with 1, 2, 4 and 8 parallel streams, two runs each. The tier is 16 files and 1.00 GB. The runs were interleaved: 1, 2, 4, 8 streams, then the same again. Each run copied into a scratch prefix, so nothing was skipped, and the copies were deleted afterwards. Every file was checked as it was copied: its SHA3-256 against the catalogue and its CRC32C in Cloud Storage.

    python -m pipeline.data.ingest --tier 4 --streams <n> --e4-run <k>

**Where:** Google Cloud Shell (2 vCPUs, inside Google's network), 9 December 2026, from 19:33 to 19:36 UTC. A home connection was not usable: the one at hand moves about 2 MB/s, so the experiment would have measured it instead.

## Results

Throughput in MB/s, where 1 MB is 10⁶ bytes. Speedup is the mean of the two runs divided by the mean with one stream.

| Streams | Run 1 | Run 2 | Seconds (runs 1, 2) | Speedup |
| ---: | ---: | ---: | --- | ---: |
| 1 | 41.2 | 41.3 | 24.3, 24.2 | 1.00 |
| 2 | 75.9 | 74.7 | 13.2, 13.4 | 1.83 |
| 4 | 98.3 | 100.8 | 10.2, 9.9 | 2.41 |
| 8 | 100.7 | 101.1 | 9.9, 9.9 | 2.45 |

Throughput nearly doubles from one stream to two and then flattens at about 100 MB/s from four streams on. Eight streams add nothing. No run needed a retry, and Copernicus accepted all eight connections. Staging all 64 scenes earlier the same day, with 4 streams, moved 15.7 GB in 140 s, which is 112 MB/s.

## The plateau is the copying machine, not Copernicus

The plan expected the Copernicus limit of 4 connections at 20 MB/s each to cap ingestion. It did not bind that day: one stream alone moved 41 MB/s.

A control run checked where the plateau comes from. It read the same 16 files with the same S3 client and threw the bytes away, with no checksum and no upload. It reached 455 MB/s with 4 connections and 407 MB/s with 8, more than four times what the real copy achieved. During a checked 4-stream copy, the two vCPUs were about 60% busy. So the ceiling of about 100 MB/s comes from the staging machine: it checksums every byte and uploads it to Cloud Storage, and that work, not Copernicus, sets the ceiling. The control used a throwaway script, so it is not in the repository.

That machine's speed also varies. One further 4-stream run, made after the experiment on a freshly restarted Cloud Shell and not kept, measured 74 MB/s instead of about 100.

For the report: the copying machine limits ingestion, not the source. The benchmarks still read from our bucket. That keeps the cluster runs independent of Copernicus, of its quotas, and of days when the service is degraded; for about half an hour on the morning of 9 December its S3 endpoint answered only 403 and 500.

## Files

`streams-<n>-run-<k>.json`, one per run. They are summaries, not run records, so they stay out of `benchmarks/results/` itself and the harness never reads them.

| Field | Meaning |
| --- | --- |
| `experiment`, `tier`, `run`, `streams` | What was run |
| `started` | Start time, UTC |
| `sink` | `bucket` or `local folder` |
| `files`, `copied`, `skipped`, `retries` | File counts |
| `bytes` | Bytes copied in this run |
| `seconds` | Wall-clock time of the copies |
| `mb_per_s` | `bytes` / 10⁶ / `seconds` |
