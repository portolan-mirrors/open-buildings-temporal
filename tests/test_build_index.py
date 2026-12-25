#!/usr/bin/env python3
"""tools/tile_table.py and tools/build_index.py on a two-manifest fixture.

Checks the joins and guards: rows per partition, ids, the md5 multihash,
footprints that cover the tile centre, the collection link, the summary
counts (also after a --cells rebuild), and that the table fails for a listed
GeoTIFF in no manifest, a GeoTIFF in two manifests, and a manifest tile
missing from the bucket.

Run: python3 tests/test_build_index.py
"""
import base64
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import duckdb
from pyproj import Transformer

ROOT = Path(__file__).resolve().parent.parent
TOOLS = ROOT / "tools"
PREFIX = "gs://open-buildings-temporal-data/v1/geotiffs/"


def manifest(cell, epsg, tiles):
    return {
        "name": f"projects/x/assets/{cell}_EPSG_{epsg}_2019_06_30",
        "properties": {"inference_time_epoch_s": 1561878000.0, "imagery_start_time_epoch_s": 1546329600.0,
                       "imagery_end_time_epoch_s": 1577433600.0, "s2cell_token": cell},
        "uriPrefix": PREFIX + cell[0],
        "tilesets": [{"id": "a0", "crs": f"EPSG:{epsg}", "dataType": "FLOAT", "sources": [
            {"uris": [uri], "affineTransform": {"scaleX": 0.5, "translateX": x, "scaleY": -0.5, "translateY": y},
             "dimensions": {"width": 25000, "height": 25000}} for uri, x, y in tiles]}],
        "bands": [{"id": b, "tilesetId": "a0", "missingData": {"values": [-99.0]}}
                  for b in ("building_fractional_count", "building_height", "building_presence")],
        "startTime": "2019-06-30T07:00:00Z", "endTime": "2019-06-30T07:00:00Z",
    }


def obj(name, size=1000):
    md5 = base64.b64encode(hashlib.md5(name.encode()).digest()).decode()
    return {"name": name, "size": str(size), "md5Hash": md5, "crc32c": "AAAAAA==",
            "generation": "1", "updated": "2024-10-31T09:00:00.000Z"}


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    (tmp / "m").mkdir()
    specs = {
        "11_EPSG_32631_2019_06_30": manifest("11", 32631, [
            ("1abc_2019_06_30/tile_A.tif", 500000.0, 700000.0),
            ("1abc_2019_06_30/tile_B.tif", 512500.0, 700000.0)]),
        "37_EPSG_32646_2019_06_30": manifest("37", 32646, [
            ("7def_2019_06_30/tile_C.tif", 230000.0, 2640000.0)]),
    }
    with open(tmp / "manifests.jsonl", "w") as f:
        for name, m in specs.items():
            (tmp / "m" / f"{name}.json").write_text(json.dumps(m))
            f.write(json.dumps(obj(f"v1/manifests/{name}.json")) + "\n")
    paths = ["v1/geotiffs/11abc_2019_06_30/tile_A.tif", "v1/geotiffs/11abc_2019_06_30/tile_B.tif",
             "v1/geotiffs/37def_2019_06_30/tile_C.tif"]
    (tmp / "g.jsonl").write_text("".join(json.dumps(obj(p)) + "\n" for p in paths))
    run = lambda *a: subprocess.run([sys.executable, *map(str, a)], capture_output=True, text=True)
    p = run(TOOLS / "tile_table.py", tmp / "m", tmp / "manifests.jsonl", tmp / "g.jsonl", tmp / "t.parquet")
    assert p.returncode == 0, p.stderr
    p = run(TOOLS / "build_index.py", tmp / "t.parquet", tmp / "pub", tmp / "build", "--workers", "2")
    assert p.returncode == 0, p.stderr
    con = duckdb.connect()
    con.execute("INSTALL spatial; LOAD spatial")
    rows = con.execute(f"""SELECT s2_cell, id, "proj:code", assets.data."file:checksum", assets.data.href,
        ST_X(ST_Centroid(geometry)), ST_Y(ST_Centroid(geometry)), links[1].rel, links[1].href
        FROM read_parquet('{tmp}/pub/*/index/*/items.parquet', hive_partitioning = true, hive_types = {{'s2_cell': 'VARCHAR'}}) ORDER BY id""").fetchall()
    assert [r[1] for r in rows] == ["11abc_2019_06_30-tile_A", "11abc_2019_06_30-tile_B",
                                    "37def_2019_06_30-tile_C"], rows
    assert [r[0] for r in rows] == ["11", "11", "37"]
    want = "d50110" + hashlib.md5(paths[0].encode()).hexdigest()
    assert rows[0][3] == want, rows[0][3]
    assert rows[0][4] == "https://storage.googleapis.com/open-buildings-temporal-data/" + paths[0]
    lon, lat = Transformer.from_crs("EPSG:32631", "OGC:CRS84", always_xy=True).transform(506250, 693750)
    assert abs(rows[0][5] - lon) < 0.01 and abs(rows[0][6] - lat) < 0.01, (rows[0], lon, lat)
    assert rows[0][7] == "collection" and rows[0][8] == (
        "https://data.source.coop/portolan-mirrors/open-buildings-temporal/"
        "open-buildings-temporal-2019/collection.json"), rows[0][7:]
    summary = json.loads((tmp / "build" / "summary.json").read_text())
    assert summary == {"2019": {"rows": 3, "partitions": 2}}, summary
    # Rebuilding one cell keeps the whole year's expected counts.
    p = run(TOOLS / "build_index.py", tmp / "t.parquet", tmp / "pub", tmp / "build", "--workers", "2",
            "--cells", "11")
    assert p.returncode == 0, p.stderr
    summary = json.loads((tmp / "build" / "summary.json").read_text())
    assert summary == {"2019": {"rows": 3, "partitions": 2}}, summary

    def table_fails(listing, manifests_dir, needle):
        p = run(TOOLS / "tile_table.py", manifests_dir, tmp / "manifests.jsonl", listing, tmp / "bad.parquet")
        assert p.returncode != 0 and needle in (p.stdout + p.stderr), (needle, p.stdout + p.stderr)

    # A GeoTIFF in the bucket that no manifest lists.
    (tmp / "g_stray.jsonl").write_text((tmp / "g.jsonl").read_text()
                                       + json.dumps(obj("v1/geotiffs/37def_2019_06_30/tile_stray.tif")) + "\n")
    table_fails(tmp / "g_stray.jsonl", tmp / "m", "in no manifest")
    # A manifest tile that is not in the bucket.
    (tmp / "g_missing.jsonl").write_text("".join(json.dumps(obj(p)) + "\n" for p in paths[:2]))
    table_fails(tmp / "g_missing.jsonl", tmp / "m", "which is not in the bucket")
    # A GeoTIFF that two manifests list.
    (tmp / "m2").mkdir()
    dup = dict(specs)
    dup["37_EPSG_32646_2019_06_30"] = manifest("37", 32646, [
        ("7def_2019_06_30/tile_C.tif", 230000.0, 2640000.0)])
    dup["37_EPSG_32646_2019_06_30"]["uriPrefix"] = PREFIX + "1"
    dup["37_EPSG_32646_2019_06_30"]["tilesets"][0]["sources"][0]["uris"] = ["1abc_2019_06_30/tile_A.tif"]
    for name, mm in dup.items():
        (tmp / "m2" / f"{name}.json").write_text(json.dumps(mm))
    table_fails(tmp / "g.jsonl", tmp / "m2", "is in two manifests")
print("OK: tile table and index on a fixture")
