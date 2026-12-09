"""pipeline.data: scene search and selection, tiers, ingestion, verification (A).

Nothing here touches the network: the catalogue and Copernicus S3 are replaced
by small fakes, and the bucket by a local folder with the same layout.
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta

import pytest
from botocore.exceptions import ClientError

from pipeline.common import contracts, storage
from pipeline.data import datasets, ingest, search
from tests.fixtures import make_fixture

TILES = ("35TLK", "35TMJ", "35TMK", "35TNK")


def _candidates(per_tile: int = 20) -> list[dict]:
    """Made-up catalogue results: per_tile scenes for each of four tiles."""
    scenes = []
    for t, tile in enumerate(TILES):
        for d in range(per_tile):
            scene_id = f"S2_T{tile}_D{d:02d}"
            scenes.append(
                {
                    "scene_id": scene_id,
                    "tile": tile,
                    "datetime": f"2026-{4 + d // 5:02d}-{1 + 5 * (d % 5):02d}T09:20:00Z",
                    "cloud_cover": float((7 * d + 3 * t) % 20),
                    "b04": storage.raw_uri("gs://bucket", scene_id, "B04.jp2"),
                    "b08": storage.raw_uri("gs://bucket", scene_id, "B08.jp2"),
                    "scl": storage.raw_uri("gs://bucket", scene_id, "SCL.jp2"),
                    "boa_offset": -1000,
                    "bytes": 250_000_000,
                }
            )
    return scenes


def test_command_lines_parse():
    args = search.build_parser().parse_args(["--dry-run"])
    assert args.dry_run and args.out is None and not args.force

    args = ingest.build_parser().parse_args([])
    assert (args.tier, args.streams, args.verify, args.e4_run) == (64, None, False, None)
    args = ingest.build_parser().parse_args(["--tier", "4", "--streams", "8", "--e4-run", "2"])
    assert (args.tier, args.streams, args.e4_run) == (4, 8, 2)
    assert ingest.build_parser().parse_args(["--verify"]).verify
    with pytest.raises(SystemExit):
        ingest.build_parser().parse_args(["--tier", "5"])


def test_made_up_candidates_follow_the_contract():
    contracts.validate_manifest(_candidates())


# --- Selection and tiers (the acceptance tests of sprint 1) ---------------------------


def test_select_clearest_keeps_the_clearest_scenes_of_every_tile():
    candidates = _candidates()
    selected = search.select_clearest(candidates, per_tile=16)

    assert len(selected) == 64
    chosen = {scene["scene_id"] for scene in selected}
    for tile in TILES:
        kept = [s["cloud_cover"] for s in selected if s["tile"] == tile]
        dropped = [
            s["cloud_cover"]
            for s in candidates
            if s["tile"] == tile and s["scene_id"] not in chosen
        ]
        assert len(kept) == 16 and len(dropped) == 4
        assert max(kept) <= min(dropped)
    assert selected == sorted(selected, key=lambda s: (s["tile"], s["datetime"]))
    assert search.select_clearest(list(reversed(candidates)), per_tile=16) == selected


def test_build_tiers_is_nested_and_deterministic():
    scenes = search.select_clearest(_candidates(), per_tile=16)
    tiers = search.build_tiers(scenes)

    assert sorted(tiers) == [1, 4, 16, 64]
    for entries in tiers.values():
        contracts.validate_manifest(entries)
    contracts.validate_nested_tiers(tiers)
    assert {s["scene_id"] for s in tiers[64]} == {s["scene_id"] for s in scenes}
    assert search.build_tiers(list(reversed(scenes))) == tiers


def test_select_clearest_breaks_ties_by_the_earlier_date():
    early, late, cloudy = (
        dict(s, cloud_cover=c) for s, c in zip(_candidates(3)[:3], (1.0, 1.0, 5.0))
    )
    assert early["datetime"] < late["datetime"]
    assert search.select_clearest([cloudy, late, early], per_tile=1) == [early]


def test_small_tiers_cover_every_tile_and_the_season():
    scenes = search.select_clearest(_candidates(), per_tile=16)
    tiers = search.build_tiers(scenes, tile_order=["35TMK", "35TLK", "35TMJ", "35TNK"])

    # tier 1: the clearest scene of the first tile
    clearest = min((s for s in scenes if s["tile"] == "35TMK"), key=search._clearest_first)
    assert tiers[1] == [clearest]
    # tier 4: the clearest scene of every tile; tier 16: four of every tile
    for tile in TILES:
        in_tile = [s for s in scenes if s["tile"] == tile]
        assert [s for s in tiers[4] if s["tile"] == tile] == [
            min(in_tile, key=search._clearest_first)
        ]
        assert sum(s["tile"] == tile for s in tiers[16]) == 4
    # the four scenes of a tile in tier 16 span most of the season, not one month
    for tile in TILES:
        days = sorted(search._days(s) for s in tiers[16] if s["tile"] == tile)
        everything = sorted(search._days(s) for s in scenes if s["tile"] == tile)
        assert days[-1] - days[0] >= 0.75 * (everything[-1] - everything[0])


def test_spread_in_time_takes_the_farthest_scene_next():
    base = datetime(2026, 4, 1, 9)
    scenes = [
        {"scene_id": f"s{day}", "tile": "T", "cloud_cover": cloud,
         "datetime": (base + timedelta(days=day)).strftime("%Y-%m-%dT%H:%M:%SZ")}
        for day, cloud in ((0, 5.0), (10, 0.0), (90, 3.0), (170, 4.0), (175, 1.0))
    ]  # fmt: skip
    order = [s["scene_id"] for s in search.spread_in_time(scenes)]
    # clearest first (day 10); then the farthest (day 175); then the one farthest from both (day 90)
    assert order[:3] == ["s10", "s175", "s90"]
    assert sorted(order) == sorted(s["scene_id"] for s in scenes)


def test_build_tiers_needs_exactly_the_largest_tier():
    scenes = search.select_clearest(_candidates(), per_tile=15)
    with pytest.raises(ValueError, match="needs 64 scenes"):
        search.build_tiers(scenes)


# --- Catalogue items ----------------------------------------------------------------------


def _item(tile="35TMK", day=10, cloud=3.0, nodata=0.0, orbit=50, baseline="05.12", made="T120000"):
    """A catalogue item shaped like the Copernicus STAC answer, trimmed to what we read."""
    stamp = f"202606{day:02d}T091331"
    scene_id = f"S2A_MSIL2A_{stamp}_N{baseline.replace('.', '')}_R{orbit:03d}_T{tile}_202606{day:02d}{made}"
    safe = f"s3://eodata/Sentinel-2/MSI/L2A/2026/06/{day:02d}/{scene_id}.SAFE"

    def asset(path, size):
        return {"href": f"{safe}/{path}", "file:size": size, "file:checksum": "1620" + "ab" * 32}

    return {
        "id": scene_id,
        "geometry": {"type": "Polygon", "coordinates": [[[25.7, 45.1], [25.7, 44.2], [27.1, 44.2], [25.7, 45.1]]]},
        "links": [{"rel": "self", "href": f"https://stac.example/items/{scene_id}"}],
        "properties": {
            "datetime": f"2026-06-{day:02d}T09:13:31.024000Z",
            "grid:code": f"MGRS-{tile}",
            "eo:cloud_cover": cloud,
            "processing:version": baseline,
            "sat:relative_orbit": orbit,
            "platform": "sentinel-2a",
            "statistics": {"nodata": nodata},
        },
        "assets": {
            "B04_10m": asset("GRANULE/G/IMG_DATA/R10m/B04_10m.jp2", 120),
            "B08_10m": asset("GRANULE/G/IMG_DATA/R10m/B08_10m.jp2", 130),
            "SCL_20m": asset("GRANULE/G/IMG_DATA/R20m/SCL_20m.jp2", 5),
            "product_metadata": asset("MTD_MSIL2A.xml", 7),
            "thumbnail": {"href": "https://quicklook.example/1.jpg"},
        },
    }  # fmt: skip


def test_scene_entry_follows_the_contract_and_keeps_the_source():
    entry = search.scene_entry(_item(), "gs://bucket")
    contracts.validate_manifest([entry])
    assert entry["tile"] == "35TMK"
    assert entry["datetime"] == "2026-06-10T09:13:31Z"
    assert entry["b04"] == f"gs://bucket/raw/{entry['scene_id']}/B04.jp2"
    assert entry["bytes"] == 120 + 130 + 5  # the three rasters, not the metadata
    assert (entry["boa_offset"], entry["boa_offset_from"]) == (-1000, "processing baseline 05.12")
    assert entry["source"]["files"]["MTD_MSIL2A.xml"]["href"].endswith(".SAFE/MTD_MSIL2A.xml")
    assert entry["source"]["item"].endswith(entry["scene_id"])
    assert entry["source"]["relative_orbit"] == 50


def test_offset_follows_the_processing_baseline():
    assert search.offset_for_baseline("05.12") == -1000
    assert search.offset_for_baseline("04.00") == -1000
    assert search.offset_for_baseline("03.01") == 0


class _FakeSearch:
    def __init__(self, items):
        self._items = items

    def items_as_dicts(self):
        return iter(self._items)


class _FakeCatalogue:
    """Answers like the STAC API: by the tile in the filter."""

    def __init__(self, items):
        self.items, self.calls = items, []

    def search(self, **kwargs):
        self.calls.append(kwargs)
        tile = kwargs["filter"]["args"][0]["args"][1].removeprefix("MGRS-")
        return _FakeSearch(
            [i for i in self.items if i["properties"]["grid:code"] == f"MGRS-{tile}"]
        )


def _settings(tiles=("35TMK",), per_tile=2, tiers=(1, 2)):
    return {
        "gcp": {"bucket": "bucket"},
        "data": {
            "stac_url": "https://stac.example", "collection": "sentinel-2-l2a",
            "tiles": list(tiles), "date_start": "2026-04-01", "date_end": "2026-09-30",
            "max_cloud_cover": 20, "max_nodata": 5, "scenes_per_tile": per_tile, "tiers": list(tiers),
        },
    }  # fmt: skip


def test_search_drops_partial_scenes_and_older_duplicates(monkeypatch):
    items = [
        _item(day=10, cloud=3.0),
        _item(day=12, cloud=0.0, nodata=97.2, orbit=7),  # a sliver of the tile: 0% cloud, empty
        _item(day=14, cloud=1.0, made="T100000"),
        _item(day=14, cloud=1.0, made="T180000"),  # the same acquisition, processed again later
    ]
    catalogue = _FakeCatalogue(items)
    monkeypatch.setattr(search, "_open_catalogue", lambda url: catalogue)

    found = search.search_scenes(_settings(), "gs://bucket")

    assert [(e["datetime"][:10], e["scene_id"][-7:]) for e in found] == [
        ("2026-06-10", "T120000"),
        ("2026-06-14", "T180000"),
    ]
    (call,) = catalogue.calls
    assert call["datetime"] == "2026-04-01T00:00:00Z/2026-09-30T23:59:59Z"
    assert call["filter"]["args"][1] == {"op": "<=", "args": [{"property": "eo:cloud_cover"}, 20]}


def test_search_main_writes_once_and_guards_the_selection(monkeypatch, tmp_path, capsys):
    catalogue = _FakeCatalogue([_item(day=d, cloud=float(d)) for d in (3, 5, 9)])
    monkeypatch.setattr(search, "_open_catalogue", lambda url: catalogue)
    monkeypatch.setattr(search.config, "load_config", lambda: _settings())

    assert search.main(["--out", str(tmp_path)]) == 0
    tier_2 = storage.read_manifest(storage.manifest_uri(tmp_path, 2))
    assert [e["datetime"][:10] for e in tier_2] == ["2026-06-03", "2026-06-05"]
    assert tier_2[0]["b04"] == storage.raw_uri(
        tmp_path.resolve().as_posix(), tier_2[0]["scene_id"], "B04.jp2"
    )

    # the same selection again: nothing is written, so ingest.py's completions survive
    (tmp_path / "manifests" / "tier_01.json").write_text(
        json.dumps([dict(tier_2[0], boa_offset_from="MTD_MSIL2A.xml")]), encoding="utf-8"
    )
    assert search.main(["--out", str(tmp_path)]) == 0
    assert "nothing written" in capsys.readouterr().out
    assert (
        storage.read_json(storage.manifest_uri(tmp_path, 1))[0]["boa_offset_from"]
        == "MTD_MSIL2A.xml"
    )

    # a different selection is refused without --force
    catalogue.items.append(_item(day=1, cloud=0.5))
    assert search.main(["--out", str(tmp_path)]) == 1
    assert search.main(["--out", str(tmp_path), "--force"]) == 0
    assert storage.read_manifest(storage.manifest_uri(tmp_path, 1))[0]["datetime"].startswith(
        "2026-06-01"
    )


def test_search_main_refuses_a_short_tile(monkeypatch, tmp_path):
    monkeypatch.setattr(search, "_open_catalogue", lambda url: _FakeCatalogue([_item(day=3)]))
    monkeypatch.setattr(search.config, "load_config", lambda: _settings())
    assert search.main(["--out", str(tmp_path)]) == 1
    assert not (tmp_path / "manifests").exists()


# --- Ingestion ------------------------------------------------------------------------------

MTD = """<?xml version="1.0" encoding="UTF-8"?>
<n1:Level-2A_User_Product xmlns:n1="https://psd-15.sentinel2.eo.esa.int/PSD/User_Product_Level-2A.xsd">
 <n1:General_Info><Product_Image_Characteristics>
  <QUANTIFICATION_VALUES_LIST><BOA_QUANTIFICATION_VALUE unit="none">10000</BOA_QUANTIFICATION_VALUE></QUANTIFICATION_VALUES_LIST>
  <BOA_ADD_OFFSET_VALUES_LIST>{offsets}</BOA_ADD_OFFSET_VALUES_LIST>
  <Spectral_Information_List>
   <Spectral_Information bandId="3" physicalBand="B4"/><Spectral_Information bandId="7" physicalBand="B8"/>
  </Spectral_Information_List>
 </Product_Image_Characteristics></n1:General_Info>
</n1:Level-2A_User_Product>
"""


def _mtd(offset=-1000, b8=None):
    values = {band: offset for band in range(13)}
    if b8 is not None:
        values[7] = b8
    return MTD.format(
        offsets="".join(
            f'<BOA_ADD_OFFSET band_id="{b}">{v}</BOA_ADD_OFFSET>' for b, v in values.items()
        )
    )


def test_parse_boa_offset():
    assert ingest.parse_boa_offset(_mtd()) == -1000
    assert ingest.parse_boa_offset("﻿" + _mtd()) == -1000
    assert ingest.parse_boa_offset(_mtd().encode()) == -1000
    assert ingest.parse_boa_offset(MTD.format(offsets="")) == 0  # before baseline 04.00
    with pytest.raises(ValueError, match="different offsets"):
        ingest.parse_boa_offset(_mtd(b8=-999))
    with pytest.raises(ValueError, match="QUANTIFICATION"):
        ingest.parse_boa_offset(_mtd().replace(">10000<", ">1000<"))


def test_parse_multihash():
    digest = hashlib.sha3_256(b"x").hexdigest()
    assert ingest.parse_multihash("1620" + digest) == ("sha3_256", digest)
    assert ingest.parse_multihash("d50110" + hashlib.md5(b"x").hexdigest()) == (
        "md5",
        hashlib.md5(b"x").hexdigest(),
    )
    assert (
        ingest.parse_multihash("d50120" + digest) is None
    )  # "md5" of 32 bytes: contradicts itself
    assert ingest.parse_multihash(None) is None
    assert ingest.parse_multihash("zz") is None


class _Body:
    def __init__(self, data, cut=None):
        self._data = data if cut is None else data[:cut]

    def iter_chunks(self, size):
        for start in range(0, len(self._data), size):
            yield self._data[start : start + size]


class _FakeS3:
    """Copernicus S3: objects by key; can fail a key's first reads on purpose."""

    def __init__(self, objects):
        self.objects = objects
        self.failures: dict[str, list[str]] = {}
        self.reads: list[str] = []

    def get_object(self, Bucket, Key):
        assert Bucket == "eodata" and "//" not in Key
        self.reads.append(Key)
        data = self.objects[Key]
        plan = self.failures.get(Key)
        if plan:
            kind = plan.pop(0)
            # status and S3 error code; an empty body makes botocore report the status as code
            answers = {
                "503": (503, "503"),
                "403-empty": (403, "403"),
                "403-denied": (403, "AccessDenied"),
            }
            if kind in answers:
                status, code = answers[kind]
                error = {"Error": {"Code": code}, "ResponseMetadata": {"HTTPStatusCode": status}}
                raise ClientError(error, "GetObject")
            if kind == "cut":
                return {"ContentLength": len(data), "Body": _Body(data, cut=len(data) // 2)}
        return {"ContentLength": len(data), "Body": _Body(data)}


def _staged_world(tmp_path, n_scenes=2):
    """Manifests under tmp_path/root that point at a fake Copernicus holding real bytes."""
    root = (tmp_path / "root").as_posix()
    objects, entries = {}, []
    for day in range(1, n_scenes + 1):
        entry = search.scene_entry(_item(day=day), root)
        for name, info in entry["source"]["files"].items():
            data = _mtd().encode() if name == "MTD_MSIL2A.xml" else f"{name}-{day}".encode() * 50
            key = info["href"].removeprefix("s3://eodata/")
            objects[key] = data
            info["bytes"] = len(data)
            info["checksum"] = (
                None if name == "MTD_MSIL2A.xml" else "1620" + hashlib.sha3_256(data).hexdigest()
            )
        entry["bytes"] = sum(entry["source"]["files"][n]["bytes"] for n in search.RASTERS)
        entries.append(entry)
    tiers = {1: entries[:1], len(entries): entries}
    storage.write_manifests(root, tiers)
    return root, _FakeS3(objects), tiers


@pytest.fixture
def no_sleep(monkeypatch):
    monkeypatch.setattr(ingest.time, "sleep", lambda seconds: None)


def test_ingest_copies_checks_and_then_skips(tmp_path, no_sleep):
    root, s3, tiers = _staged_world(tmp_path)
    entries = tiers[2]

    first = ingest.ingest(entries, root, streams=2, s3=s3)
    assert (first["files"], first["copied"], first["skipped"], first["streams"]) == (8, 8, 0, 2)
    assert first["bytes"] == sum(f["bytes"] for e in entries for f in e["source"]["files"].values())
    for entry in entries:
        for name, info in entry["source"]["files"].items():
            staged = tmp_path / "root" / "raw" / entry["scene_id"] / name
            assert staged.read_bytes() == s3.objects[info["href"].removeprefix("s3://eodata/")]
    assert not list((tmp_path / "root").rglob("*.part"))

    again = ingest.ingest(entries, root, streams=2, s3=s3)
    assert (again["copied"], again["skipped"], again["bytes"]) == (0, 8, 0)
    assert len(s3.reads) == 8  # the rerun read nothing from Copernicus


def test_ingest_retries_transient_errors_and_reports_lasting_ones(tmp_path, no_sleep):
    root, s3, tiers = _staged_world(tmp_path, n_scenes=1)
    (entry,) = tiers[1]
    key_of = {
        n: f["href"].removeprefix("s3://eodata/") for n, f in entry["source"]["files"].items()
    }
    s3.failures[key_of["B04.jp2"]] = ["503", "cut"]  # a busy server, then a dropped stream
    s3.failures[key_of["SCL.jp2"]] = ["403-empty"]  # the gateway's passing refusal: retried
    s3.failures[key_of["B08.jp2"]] = ["403-denied"]  # a real refusal: retrying cannot help

    with pytest.raises(
        ingest.IngestError, match="B08.jp2: Copernicus answered 403 AccessDenied"
    ) as caught:
        ingest.ingest([entry], root, streams=4, s3=s3)
    summary = caught.value.summary
    assert (summary["copied"], summary["retries"]) == (3, 3)
    assert s3.reads.count(key_of["B08.jp2"]) == 1
    assert not (tmp_path / "root" / "raw" / entry["scene_id"] / "B08.jp2").exists()

    # the rerun copies only what is missing
    rerun = ingest.ingest([entry], root, streams=4, s3=s3)
    assert (rerun["copied"], rerun["skipped"]) == (1, 3)


def test_ingest_refuses_bytes_that_do_not_match_the_catalogue(tmp_path, no_sleep):
    root, s3, tiers = _staged_world(tmp_path, n_scenes=1)
    (entry,) = tiers[1]
    key = entry["source"]["files"]["SCL.jp2"]["href"].removeprefix("s3://eodata/")
    s3.objects[key] = s3.objects[key][::-1]  # same length, other content

    with pytest.raises(ingest.IngestError, match="checksum does not match"):
        ingest.ingest([entry], root, streams=1, s3=s3)
    assert s3.reads.count(key) == 1  # not retried
    assert not (tmp_path / "root" / "raw" / entry["scene_id"] / "SCL.jp2").exists()


def test_main_stages_a_tier_and_completes_the_manifests(tmp_path, monkeypatch, no_sleep, capsys):
    root, s3, _ = _staged_world(tmp_path, n_scenes=4)
    settings = _settings(tiers=(1, 4))
    settings["data"]["max_parallel_streams"] = 4
    monkeypatch.setattr(ingest, "s3_client", lambda cfg, streams: s3)
    monkeypatch.setattr(ingest.config, "load_config", lambda: settings)

    # before any copy, verify names the missing files and the offset still to read
    problems = ingest.verify(root, tiers=(1, 4))
    assert any("b04 is missing" in p for p in problems)
    assert any("processing baseline guess" in p for p in problems)

    assert ingest.main(["--root", root, "--streams", "8"]) == 1  # more than 4 is for E4 only
    assert s3.reads == []

    assert ingest.main(["--root", root, "--tier", "1"]) == 0
    tiers = {t: storage.read_manifest(storage.manifest_uri(root, t)) for t in (1, 4)}
    first = tiers[1][0]["scene_id"]
    assert (tiers[1][0]["boa_offset"], tiers[1][0]["boa_offset_from"]) == (-1000, "MTD_MSIL2A.xml")
    in_four = {e["scene_id"]: e["boa_offset_from"] for e in tiers[4]}
    assert (
        in_four.pop(first) == "MTD_MSIL2A.xml"
    )  # the same scene, completed in the larger tier too
    assert all(source.startswith("processing baseline") for source in in_four.values())
    assert ingest.main(["--root", root, "--verify"]) == 1  # three scenes are not staged yet

    assert ingest.main(["--root", root, "--tier", "4"]) == 0
    assert ingest.main(["--root", root, "--verify"]) == 0
    assert "data-verify: OK" in capsys.readouterr().out
    assert len(s3.reads) == 16  # tier 4 skipped the scene that tier 1 had staged


# --- Verification ----------------------------------------------------------------------------


def test_verify_accepts_the_fixture_and_names_a_missing_file(tmp_path):
    make_fixture.write_fixture(tmp_path)
    assert ingest.verify(tmp_path.as_posix(), tiers=(1, 4)) == []

    entry = storage.read_manifest(storage.manifest_uri(tmp_path, 4))[2]
    (tmp_path / "raw" / entry["scene_id"] / "B08.tif").unlink()
    problems = ingest.verify(tmp_path.as_posix(), tiers=(1, 4))
    assert problems and any(entry["scene_id"] in problem for problem in problems)

    (tmp_path / "manifests" / "tier_01.json").unlink()
    assert any(
        "tier_01.json" in problem for problem in ingest.verify(tmp_path.as_posix(), tiers=(1, 4))
    )


def test_verify_holds_catalogue_scenes_to_their_sizes(tmp_path, no_sleep):
    root, s3, tiers = _staged_world(tmp_path)
    ingest.ingest(tiers[2], root, streams=2, s3=s3)
    ingest.complete_manifests(tiers, root, {e["scene_id"] for e in tiers[2]})
    storage.write_manifests(root, tiers)
    assert ingest.verify(root, tiers=(1, 2)) == []

    victim = tiers[2][1]
    (tmp_path / "root" / "raw" / victim["scene_id"] / "B08.jp2").write_bytes(b"short")
    (tmp_path / "root" / "raw" / victim["scene_id"] / "MTD_MSIL2A.xml").unlink()
    problems = ingest.verify(root, tiers=(1, 2))
    assert len(problems) == 2
    assert any("b08 has 5 bytes" in p for p in problems)
    assert any("MTD_MSIL2A.xml is missing" in p for p in problems)
    assert all(p.startswith(f"tier 2: scene {victim['scene_id']}") for p in problems)


def test_e4_run_copies_into_scratch_saves_the_summary_and_cleans_up(
    tmp_path, monkeypatch, no_sleep
):
    root, s3, tiers = _staged_world(tmp_path)
    monkeypatch.setattr(ingest, "s3_client", lambda cfg, streams: s3)
    monkeypatch.setattr(ingest, "E4_RESULTS", tmp_path / "e4")
    monkeypatch.setattr(ingest.config, "ROOT", tmp_path)

    assert ingest.run_e4(tiers[2], root, streams=2, tier=2, run=1) == 0
    summary = json.loads((tmp_path / "e4" / "streams-2-run-1.json").read_text(encoding="utf-8"))
    assert (summary["experiment"], summary["streams"], summary["copied"], summary["skipped"]) == (
        "e4",
        2,
        8,
        0,
    )
    assert summary["sink"] == "local folder"
    assert not (tmp_path / "root" / "e4-scratch" / "streams-2-run-1").exists()
    assert not (tmp_path / "root" / "raw").exists()  # the real staging area is untouched

    reads = len(s3.reads)
    assert ingest.run_e4(tiers[2], root, streams=2, tier=2, run=1) == 0  # summary exists: skipped
    assert len(s3.reads) == reads


def test_delete_tree_only_deletes_scratch(tmp_path):
    with pytest.raises(ingest.IngestError, match="refusing"):
        ingest._delete_tree((tmp_path / "raw").as_posix())


def test_source_paths_use_single_slashes():
    assert ingest._s3_location("s3://eodata/Sentinel-2//MSI/L2A/x.jp2") == (
        "eodata",
        "Sentinel-2/MSI/L2A/x.jp2",
    )


# --- DATASETS.md ---------------------------------------------------------------------------------


def test_datasets_page_lists_every_scene_once(tmp_path):
    scenes = [
        search.scene_entry(_item(tile=t, day=d), "gs://bucket") for t in TILES for d in (2, 9)
    ]
    tiers = {1: scenes[:1], 8: scenes}
    page = datasets.render(
        tiers, _settings(tiles=("35TMK", "35TLK", "35TMJ", "35TNK"))["data"], generated="2026-12-09"
    )

    rows = [line for line in page.splitlines() if line.startswith("| S2A_")]
    assert len(rows) == 8
    assert rows[0].split("|")[6].strip() == "1"  # smallest tier of the first scene
    assert "https://stac.example/items/" in rows[0]
    assert '"MGRS-35TMK"' in page  # the exact query, for the first tile of the settings
    assert "35TMK (Bucharest), 35TLK (west), 35TMJ (south), 35TNK (east)" in page
