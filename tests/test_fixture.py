"""The synthetic dataset: what it contains, and that its closed-form answer is right (B)."""

from __future__ import annotations

import numpy as np
import pytest
import rasterio

from pipeline.common import contracts, storage
from tests.fixtures import make_fixture as fx


def test_layout_and_manifests(fixture_root):
    one = storage.read_manifest(storage.manifest_uri(fixture_root, 1))
    four = storage.read_manifest(storage.manifest_uri(fixture_root, 4))
    contracts.validate_nested_tiers({1: one, 4: four})
    assert [entry["scene_id"] for entry in four] == [spec.scene_id for spec in fx.SCENES]
    assert {entry["tile"] for entry in four} == {"35TMK", "35TLK"}
    raw = fixture_root.resolve().as_posix() + "/raw/"
    for entry in four:
        for key in ("b04", "b08", "scl"):
            assert storage.exists(entry[key])
            assert entry[key].startswith(raw + entry["scene_id"] + "/")
        assert entry["boa_offset"] == -1000
        assert entry["bytes"] > 0


def test_rasters_hold_the_documented_layout(manifest):
    entry, spec = manifest[0], fx.SCENES[0]
    with rasterio.open(entry["b04"]) as red, rasterio.open(entry["b08"]) as nir:
        assert (red.width, red.height) == (nir.width, nir.height) == (fx.SIZE, fx.SIZE)
        assert red.dtypes[0] == "uint16"
        assert red.crs.to_epsg() == 32635
        assert red.res == (10.0, 10.0)
        bounds_10m = red.bounds
        red_dn, nir_dn = red.read(1), nir.read(1)
    with rasterio.open(entry["scl"]) as scl:
        assert (scl.width, scl.height) == (fx.HALF, fx.HALF)
        assert scl.res == (20.0, 20.0)
        assert scl.bounds == bounds_10m
        classes = scl.read(1)

    # vegetation on the left, soil on the right, as digital numbers with the offset applied
    assert (red_dn[0, 0], nir_dn[0, 0]) == (1500, 5500)
    assert (red_dn[100, 200], nir_dn[100, 200]) == (3500, 4000)
    assert (int(red_dn[0, 0]) + entry["boa_offset"]) / 10000 == pytest.approx(spec.veg_red)
    # the no-data strip at the bottom
    assert np.count_nonzero(red_dn == 0) == np.count_nonzero(nir_dn == 0) == 16 * 256
    assert not red_dn[240:, :].any()
    # classification: vegetation, soil, the cloud block, the no-data strip
    assert classes[60, 10] == 4 and classes[60, 100] == 5
    assert np.count_nonzero(classes == 9) == 16 * 32 and (classes[:16, 96:] == 9).all()
    assert np.count_nonzero(classes == 0) == 8 * 128 and (classes[120:, :] == 0).all()


def test_closed_form_statistics():
    stats = fx.expected_stats(fx.SCENES[0])
    assert stats["n_pixels"] == 65536
    assert stats["n_valid"] == 59392 == 65536 - 32 * 64 - 16 * 256
    # vegetation NDVI 0.8 on 30,720 pixels, soil NDVI 1/11 on 28,672 pixels
    assert stats["ndvi_sum"] == pytest.approx(30720 * 0.8 + 28672 / 11)
    assert stats["ndvi_mean"] == pytest.approx((30720 * 0.8 + 28672 / 11) / 59392)
    assert stats["ndvi_min"] == pytest.approx(1 / 11)
    assert stats["ndvi_max"] == pytest.approx(0.8)
    # the scenes differ, so a time series has something to show
    means = [fx.expected_stats(spec)["ndvi_mean"] for spec in fx.SCENES]
    assert len({round(mean, 6) for mean in means}) == len(fx.SCENES)


def test_the_generator_is_deterministic(tmp_path):
    first = fx.write_fixture(tmp_path / "a")
    second = fx.write_fixture(tmp_path / "b")
    a = storage.read_manifest(first[4])
    b = storage.read_manifest(second[4])
    for entry_a, entry_b in zip(a, b, strict=True):
        assert entry_a["bytes"] == entry_b["bytes"]
        assert entry_a["scene_id"] == entry_b["scene_id"]
        with rasterio.open(entry_a["b08"]) as x, rasterio.open(entry_b["b08"]) as y:
            assert (x.read(1) == y.read(1)).all()


def test_command_line(tmp_path, capsys):
    assert fx.main(["--out", str(tmp_path / "out")]) == 0
    printed = capsys.readouterr().out
    assert "tier 1" in printed and "tier 4" in printed
    assert (tmp_path / "out" / "manifests" / "tier_04.json").is_file()
