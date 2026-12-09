"""pipeline.ndvi: per-window maths, the job, the aggregation (C).

The tests that take the `spark` fixture are skipped on machines without Java.
"""

from __future__ import annotations

import json
import math
from pathlib import Path

import numpy as np
import pytest

from pipeline.common import contracts, storage
from pipeline.ndvi import aggregate, job, preview, process
from tests.fixtures import make_fixture as fx


def test_job_interface_is_the_frozen_one():
    args = job.build_parser().parse_args(
        ["--manifest", "m.json", "--window", "2048", "--out", "gs://bucket", "--run-id", "r1"]
    )
    assert (args.manifest, args.window, args.out, args.run_id) == (
        "m.json",
        2048,
        "gs://bucket",
        "r1",
    )
    for missing in ("--manifest", "--window", "--out", "--run-id"):
        argv = ["--manifest", "m", "--window", "8", "--out", "o", "--run-id", "r"]
        index = argv.index(missing)
        with pytest.raises(SystemExit):
            job.build_parser().parse_args(argv[:index] + argv[index + 2 :])


def test_constants_match_the_plan():
    assert process.MASKED_SCL_CLASSES == (0, 1, 3, 8, 9, 10)
    assert process.QUANTIFICATION == 10000
    for timing in ("t_read_s", "t_compute_s", "t_write_s"):
        assert timing in process.STATS_FIELDS and timing in contracts.RUN_RECORD_FIELDS


# --- pure functions ------------------------------------------------------------


def test_to_reflectance_applies_the_offset_and_drops_no_data():
    dn = np.array([[1500, 5500], [0, 1000]], dtype=np.uint16)
    reflectance = process.to_reflectance(dn, boa_offset=-1000)
    assert reflectance.dtype == np.float32
    assert reflectance[0, 0] == pytest.approx(0.05)
    assert reflectance[0, 1] == pytest.approx(0.45)
    assert math.isnan(reflectance[1, 0])
    assert reflectance[1, 1] == pytest.approx(0.0)
    # older products have no offset
    assert process.to_reflectance(dn, boa_offset=0)[0, 0] == pytest.approx(0.15)


def test_cloud_mask_drops_the_six_classes():
    scl = np.arange(12, dtype=np.uint8).reshape(3, 4)
    mask = process.cloud_mask(scl)
    assert mask.dtype == bool
    assert sorted(scl[mask].tolist()) == [0, 1, 3, 8, 9, 10]
    assert sorted(scl[process.cloud_mask(scl, classes=(4,))].tolist()) == [4]


def test_ndvi_formula_and_zero_denominator():
    red = np.array([0.05, 0.25, 0.0, np.nan], dtype=np.float32)
    nir = np.array([0.45, 0.30, 0.0, 0.5], dtype=np.float32)
    with np.errstate(all="ignore"):
        result = process.ndvi(red, nir)
    assert result.dtype == np.float32
    assert result[0] == pytest.approx(0.8)
    assert result[1] == pytest.approx(1 / 11)
    assert math.isnan(result[2]) and math.isnan(result[3])


def test_ndvi_needs_both_reflectances_above_zero():
    # After the offset, dark pixels such as water can come out just below 0, and their
    # NDVI leaves [-1, 1] (up to 47 on a real window): the first pixel here would give 1.04.
    red = np.array([-0.0062, 0.02, 0.0, 0.0001], dtype=np.float32)
    nir = np.array([0.3, -0.001, 0.3, 0.0001], dtype=np.float32)
    result = process.ndvi(red, nir)
    assert np.isnan(result[:3]).all()
    assert result[3] == pytest.approx(0.0)

    rng = np.random.default_rng(0)
    values = process.ndvi(rng.uniform(-0.05, 1, 10_000), rng.uniform(-0.05, 1, 10_000))
    measured = values[~np.isnan(values)]
    assert measured.size and (np.abs(measured) < 1).all()


@pytest.mark.parametrize(("window", "tasks"), [(4096, 9), (2048, 36), (1024, 121), (512, 484)])
def test_window_grid_gives_the_task_counts_of_the_plan(window, tasks):
    grid = process.window_grid(10980, 10980, window)
    assert len(grid) == tasks
    assert len(set(grid)) == tasks
    assert sum(width * height for _, _, width, height in grid) == 10980 * 10980
    for col_off, row_off, width, height in grid:
        assert 0 < width <= window and 0 < height <= window
        assert col_off % window == 0 and row_off % window == 0
        assert col_off + width <= 10980 and row_off + height <= 10980


def test_window_grid_covers_a_raster_that_is_not_a_multiple():
    grid = process.window_grid(256, 200, 100)
    covered = np.zeros((200, 256), dtype=np.uint8)
    for col_off, row_off, width, height in grid:
        covered[row_off : row_off + height, col_off : col_off + width] += 1
    assert len(grid) == 6
    assert (covered == 1).all()


@pytest.mark.parametrize("window", [0, -2, 99])
def test_window_grid_refuses_a_window_that_is_not_positive_and_even(window):
    # An odd window would put the 20 m classification layer half a pixel off.
    with pytest.raises(ValueError, match="positive even"):
        process.window_grid(256, 256, window)


# --- one window, on the fixture --------------------------------------------------


@pytest.mark.parametrize("window", [128, 100, 256])
def test_process_window_adds_up_to_the_closed_form(manifest, tmp_path, window):
    entry, expected = manifest[0], fx.expected_stats(fx.SCENES[0])
    grid = process.window_grid(fx.SIZE, fx.SIZE, window)
    rows = [process.process_window(entry, cell, tmp_path.as_posix()) for cell in grid]

    for row, cell in zip(rows, grid, strict=True):
        assert set(process.STATS_FIELDS) <= set(row)
        assert (row["col_off"], row["row_off"], row["width"], row["height"]) == cell
        assert (row["scene_id"], row["tile"], row["datetime"]) == (
            entry["scene_id"], entry["tile"], entry["datetime"],
        )  # fmt: skip
        assert row["n_pixels"] == row["width"] * row["height"]
        assert min(row["t_read_s"], row["t_compute_s"], row["t_write_s"]) >= 0
    assert sum(row["n_pixels"] for row in rows) == expected["n_pixels"]
    assert sum(row["n_valid"] for row in rows) == expected["n_valid"]
    assert sum(row["ndvi_sum"] for row in rows) == pytest.approx(expected["ndvi_sum"], rel=1e-5)
    with_data = [row for row in rows if row["n_valid"]]
    assert min(row["ndvi_min"] for row in with_data) == pytest.approx(
        expected["ndvi_min"], rel=1e-5
    )
    assert max(row["ndvi_max"] for row in with_data) == pytest.approx(
        expected["ndvi_max"], rel=1e-5
    )
    # one NDVI tile per window
    assert len(list(tmp_path.glob("*.tif"))) == len(grid)


def test_ndvi_tile_is_a_georeferenced_float_raster(manifest, tmp_path):
    import rasterio

    entry = manifest[0]
    process.process_window(
        entry, (128, 0, 128, 128), tmp_path.as_posix()
    )  # top right: soil and cloud
    (tile,) = tmp_path.glob("*.tif")
    with rasterio.open(tile) as written, rasterio.open(entry["b04"]) as source:
        assert (written.width, written.height) == (128, 128)
        assert written.dtypes[0] == "float32"
        assert written.crs == source.crs
        assert written.res == source.res
        assert written.bounds.left == source.bounds.left + 128 * 10
        assert written.bounds.top == source.bounds.top
        values = written.read(1)
    assert np.isnan(values[:32, 64:]).all()  # the cloud block is masked
    assert values[100, 10] == pytest.approx(1 / 11, rel=1e-5)  # bare soil


def test_process_window_without_a_valid_pixel_has_no_min_or_max(manifest, tmp_path):
    # rows 240 to 255 of the fixture are no data
    row = process.process_window(manifest[0], (0, 240, 16, 16), tmp_path.as_posix())
    assert (row["n_pixels"], row["n_valid"], row["ndvi_sum"]) == (256, 0, 0.0)
    assert row["ndvi_min"] is None and row["ndvi_max"] is None


def test_process_window_uploads_the_tile_when_the_output_is_a_bucket(manifest, monkeypatch):
    from rasterio.io import MemoryFile

    uploads = {}

    class FakeBlob:  # stands in for the bucket client and keeps what it was given
        def __init__(self, uri):
            self.uri = uri

        def upload_from_string(self, data, content_type):
            uploads[self.uri] = (data, content_type)

    monkeypatch.setattr(storage, "_blob", FakeBlob)
    entry = manifest[0]
    process.process_window(entry, (0, 0, 128, 128), "gs://bucket/outputs/r1/ndvi")

    uri = f"gs://bucket/outputs/r1/ndvi/{entry['scene_id']}_0_0.tif"
    assert list(uploads) == [uri]
    data, content_type = uploads[uri]
    assert content_type == "image/tiff"
    with MemoryFile(data) as memory, memory.open() as tile:
        assert (tile.width, tile.height, tile.dtypes[0]) == (128, 128, "float32")
        assert tile.read(1)[10, 10] == pytest.approx(0.8)  # vegetation


# --- the aggregation and the whole job, in Spark local mode ----------------------


def _stats_row(tile: str, datetime: str, n_valid: int, ndvi_sum: float) -> dict:
    return {
        "scene_id": f"{tile}-{datetime}", "tile": tile, "datetime": datetime,
        "col_off": 0, "row_off": 0, "width": 100, "height": 100,
        "n_pixels": 10000, "n_valid": n_valid, "ndvi_sum": ndvi_sum,
        "ndvi_min": 0.0, "ndvi_max": 1.0, "t_read_s": 0.1, "t_compute_s": 0.1, "t_write_s": 0.1,
    }  # fmt: skip


def test_time_series_weights_by_valid_pixels(spark):
    stats = spark.createDataFrame(
        [
            _stats_row("35TMK", "2026-05-10T09:20:31Z", 9000, 7200.0),
            _stats_row("35TMK", "2026-05-10T09:20:31Z", 1000, 200.0),
            _stats_row("35TMK", "2026-07-19T09:20:31Z", 5000, 2500.0),
            _stats_row("35TLK", "2026-05-10T09:20:35Z", 10000, 6000.0),
        ]
    )
    series = aggregate.time_series(stats)
    assert set(aggregate.TIME_SERIES_FIELDS) <= set(series.columns)
    rows = [row.asDict() for row in series.collect()]
    assert [(row["tile"], row["date"]) for row in rows] == [
        ("35TLK", "2026-05-10"), ("35TMK", "2026-05-10"), ("35TMK", "2026-07-19"),
    ]  # fmt: skip
    may = rows[1]
    assert (may["n_pixels"], may["n_valid"]) == (20000, 10000)
    assert may["ndvi_mean"] == pytest.approx(0.74)  # 7400 / 10000, not the mean of 0.8 and 0.2
    assert may["valid_fraction"] == pytest.approx(0.5)


@pytest.mark.parametrize("ansi", ["false", "true"])
def test_time_series_counts_scenes_and_has_no_mean_for_a_cloudy_date(spark, ansi):
    # a scene under clouds from edge to edge: none of its windows has a valid pixel
    cloudy = _stats_row("35TMK", "2026-06-04T09:20:31Z", 0, 0.0)
    cloudy.update(ndvi_min=None, ndvi_max=None)  # as process_window leaves them
    stats = spark.createDataFrame(
        [
            cloudy,
            {**cloudy, "row_off": 100},  # a second window of the same scene
            _stats_row("35TLK", "2026-06-04T09:20:35Z", 6000, 3000.0),
            _stats_row("35TLK", "2026-06-04T09:20:47Z", 2000, 1800.0),  # another scene, same date
        ]
    )
    # In ANSI mode, the default from Spark 4 on, 0 / 0 is an error instead of a null.
    spark.conf.set("spark.sql.ansi.enabled", ansi)
    try:
        rows = {row["tile"]: row.asDict() for row in aggregate.time_series(stats).collect()}
    finally:
        spark.conf.unset("spark.sql.ansi.enabled")
    assert rows["35TMK"]["n_scenes"] == 1  # scenes are counted, not windows
    assert rows["35TMK"]["ndvi_mean"] is None
    assert rows["35TMK"]["valid_fraction"] == 0.0
    assert rows["35TLK"]["n_scenes"] == 2
    assert rows["35TLK"]["ndvi_mean"] == pytest.approx(0.6)  # 4800 / 8000


def test_job_on_the_fixture_matches_the_closed_form(spark, fixture_root, manifest, tmp_path):
    out = tmp_path.as_posix()
    manifest_path = storage.manifest_uri(fixture_root, 4)
    record = job.run(manifest=manifest_path, window=128, out=out, run_id="t1")

    contracts.validate_run_record(record)
    assert storage.read_run_record(storage.result_uri(out, "t1")) == record
    assert record["status"] == "ok"
    assert (record["run_id"], record["manifest"], record["window"]) == ("t1", manifest_path, 128)
    assert (record["n_scenes"], record["n_tasks"]) == (4, 16)
    assert record["input_bytes"] == sum(entry["bytes"] for entry in manifest)
    # a local run has no cluster facts
    assert (record["workers"], record["machine_type"], record["region"]) == (0, "local", "local")
    assert record["t_total_s"] > 0

    stats = [row.asDict() for row in spark.read.parquet(storage.stats_prefix(out, "t1")).collect()]
    assert len(stats) == 16
    for spec in fx.SCENES:
        rows = [row for row in stats if row["scene_id"] == spec.scene_id]
        expected = fx.expected_stats(spec)
        assert len(rows) == 4
        assert sum(row["n_valid"] for row in rows) == expected["n_valid"]
        assert sum(row["ndvi_sum"] for row in rows) == pytest.approx(expected["ndvi_sum"], rel=1e-5)
    assert record["t_read_s"] == pytest.approx(sum(row["t_read_s"] for row in stats))
    assert len(list((tmp_path / "outputs" / "t1" / "ndvi").glob("*.tif"))) == 16


def test_stats_schema_follows_the_statistics_fields():
    names = [column.split()[0] for column in job.STATS_SCHEMA.split(", ")]
    assert names == list(process.STATS_FIELDS)


def test_job_writes_the_time_series_next_to_the_statistics(spark, fixture_root, tmp_path):
    out = tmp_path.as_posix()
    job.run(manifest=storage.manifest_uri(fixture_root, 4), window=128, out=out, run_id="t2")

    expected = {(spec.tile, spec.datetime[:10]): fx.expected_stats(spec) for spec in fx.SCENES}
    rows = spark.read.parquet(job.series_prefix(out, "t2")).collect()
    assert sorted((row["tile"], row["date"]) for row in rows) == sorted(expected)
    for row in rows:
        closed_form = expected[(row["tile"], row["date"])]
        assert row["n_scenes"] == 1
        assert row["ndvi_mean"] == pytest.approx(closed_form["ndvi_mean"], rel=1e-5)


def test_a_failed_job_still_writes_its_record(spark, fixture_root, tmp_path):
    out = tmp_path.as_posix()
    with pytest.raises(ValueError, match="positive even"):  # 127 is odd
        job.run(manifest=storage.manifest_uri(fixture_root, 4), window=127, out=out, run_id="t3")

    record = storage.read_run_record(storage.result_uri(out, "t3"))
    assert record["status"] == "failed"
    assert (record["n_scenes"], record["n_tasks"]) == (4, 0)  # the manifest was read, no task ran


def test_job_runs_one_spark_task_per_window(spark, fixture_root, tmp_path):
    # The benchmarks vary the window to vary the task count, so a window must be a task.
    tracker = spark.sparkContext.statusTracker()
    before = set(tracker.getJobIdsForGroup())
    manifest_path = storage.manifest_uri(fixture_root, 4)
    record = job.run(manifest=manifest_path, window=128, out=tmp_path.as_posix(), run_id="t4")

    stages = [
        tracker.getStageInfo(stage)
        for job_id in set(tracker.getJobIdsForGroup()) - before
        for stage in tracker.getJobInfo(job_id).stageIds
    ]
    assert record["n_tasks"] in [stage.numCompletedTasks for stage in stages if stage]


def test_scene_preview_puts_the_tiles_back_together(manifest, tmp_path):
    entry, out = manifest[0], tmp_path.as_posix()
    for window in process.window_grid(fx.SIZE, fx.SIZE, 128):
        process.process_window(entry, window, out)
    expected = fx.expected_stats(fx.SCENES[0])

    full, step = preview.scene_preview(entry, out, 128, max_size=fx.SIZE)
    assert (step, full.shape) == (1, (fx.SIZE, fx.SIZE))
    assert int((~np.isnan(full)).sum()) == expected["n_valid"]
    assert float(np.nanmean(full)) == pytest.approx(expected["ndvi_mean"], rel=1e-5)

    small, step = preview.scene_preview(entry, out, 128, max_size=64)
    assert (step, small.shape) == (4, (64, 64))
    assert small[30, 10] == pytest.approx(0.8)  # vegetation on the left
    assert small[30, 50] == pytest.approx(1 / 11)  # soil on the right
    assert np.isnan(small[2, 60]) and np.isnan(small[62, 10])  # the cloud, the strip without data


def test_footprint_comes_from_the_manifest_or_else_from_the_raster(manifest):
    entry = manifest[0]  # the fixture keeps no catalogue footprint
    ring = preview.footprint(entry)["coordinates"][0]
    lons, lats = [point[0] for point in ring], [point[1] for point in ring]
    assert 25 < min(lons) < max(lons) < 28 and 43 < min(lats) < max(lats) < 46  # southern Romania

    kept = {"type": "Polygon", "coordinates": [[[26, 44], [27, 44], [27, 45], [26, 44]]]}
    assert preview.footprint({**entry, "source": {"footprint": kept}}) == kept


def test_the_demo_notebook_keeps_no_trace_of_the_computer_it_ran_on():
    # Its outputs are kept, in a public repository. On a laptop, Spark's start-up warnings
    # name the computer and its address, and Python's warnings show the home folder.
    path = Path(__file__).resolve().parents[1] / "notebooks" / "02_pipeline_demo.ipynb"
    cells = json.loads(path.read_text(encoding="utf-8"))["cells"]
    outputs = json.dumps([cell.get("outputs", []) for cell in cells])
    for trace in ("Your hostname", "/Users/", "/home/"):
        assert trace not in outputs
