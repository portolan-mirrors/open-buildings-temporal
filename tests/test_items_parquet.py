#!/usr/bin/env python3
"""Every collection that has items carries a STAC-GeoParquet items.parquet.

A collection with items (item links anywhere below it) must have an asset
with the role `collection-mirror` at `./items.parquet`. Each partition item's
`data` asset is a partition of the tile index and must be STAC-GeoParquet as
well. A collection with no items carries its data at collection level
(PORTO-CORE-017, rashid PTL-COL-001) and is exempt.

Every partition item must declare an integer `table:row_count`. Each file
must exist, hold rows, carry GeoParquet metadata and the STAC item columns
(type, stac_version, id, collection, datetime, links, assets, bbox,
geometry), and a partition's row count must equal its item's
`table:row_count`. Files are looked up in data_dir, or OBT_DATA_DIR (the
sync's rebuilt files). Under CI_LIGHT a file that is not staged is skipped;
one that is staged is still checked.

Run: python3 tests/test_items_parquet.py
"""
import json
from collections import Counter
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from publish import load_config  # noqa: E402

config = load_config()
BASE = ROOT / config["publish_dir"]
DATA = (ROOT / (os.environ.get("OBT_DATA_DIR") or config["data_dir"])).resolve()
CI_LIGHT = os.environ.get("CI_LIGHT") == "1"
REQUIRED = {"type", "stac_version", "id", "collection", "datetime", "links", "assets", "bbox",
            "geometry"}

errors = []


def items_below(doc_path):
    """Item documents reachable from a catalog or collection through child and item links."""
    doc = json.loads(doc_path.read_text())
    out = []
    for link in doc.get("links", []):
        target = (doc_path.parent / link["href"]).resolve()
        if link["rel"] == "item":
            out.append(target)
        elif link["rel"] == "child" and target.exists():
            out.extend(items_below(target))
    return out


files_checked = 0


def check_parquet(path, where, rows=None):
    global files_checked
    if CI_LIGHT and not path.exists():
        return
    if not path.exists():
        errors.append(f"{where}: {path} is missing")
        return
    import pyarrow.parquet as pq
    md = pq.read_metadata(path)
    names = set(md.schema.to_arrow_schema().names)
    if not REQUIRED <= names:
        errors.append(f"{where}: {path.name} lacks {sorted(REQUIRED - names)}")
    if b"geo" not in (md.metadata or {}):
        errors.append(f"{where}: {path.name} has no GeoParquet metadata")
    if md.num_rows == 0:
        errors.append(f"{where}: {path.name} has no rows")
    files_checked += 1
    if rows is not None and md.num_rows != rows:
        errors.append(f"{where}: {path.name} has {md.num_rows} rows, the item says {rows}")


def data_path(doc_path, href):
    """Where a relative href of a published document is staged in data_dir."""
    rel = (doc_path.parent / href).resolve().relative_to(BASE.resolve())
    return DATA / rel


collections = checked = 0
for path in sorted(BASE.rglob("collection.json")):
    coll = json.loads(path.read_text())
    items = items_below(path)
    where = path.relative_to(ROOT)
    collections += 1
    if not items:
        continue  # single-file collection: exempt
    mirrors = [a for a in coll.get("assets", {}).values() if "collection-mirror" in a.get("roles", [])]
    if not any(a["href"] in ("./items.parquet", "items.parquet") for a in mirrors):
        errors.append(f"{where}: has {len(items)} items but no collection-mirror asset at ./items.parquet")
    else:
        ipath = data_path(path, "./items.parquet")
        check_parquet(ipath, where, rows=len(items))
        declared = [c["name"] for a in mirrors for c in a.get("table:columns", [])]
        if not declared:
            errors.append(f"{where}: the items asset declares no table:columns")
        elif ipath.exists():
            import pyarrow.parquet as pq
            names = pq.read_schema(ipath).names
            want, have = Counter(names), Counter(declared)
            if want != have:
                errors.append(f"{where}: items table:columns missing {sorted((want - have).elements())}, "
                              f"extra or repeated {sorted((have - want).elements())}")
    for ip in items:
        item = json.loads(ip.read_text())
        data = item.get("assets", {}).get("data", {})
        if data.get("type") != "application/vnd.apache.parquet":
            errors.append(f"{ip.relative_to(ROOT)}: the data asset is not a parquet partition")
            continue
        rows = item["properties"].get("table:row_count")
        if not isinstance(rows, int) or isinstance(rows, bool) or rows < 1:
            errors.append(f"{ip.relative_to(ROOT)}: table:row_count is {rows!r}, not a positive integer")
            rows = None
        check_parquet(data_path(ip, data["href"]), ip.relative_to(ROOT), rows=rows)
        checked += 1

if errors:
    print("\n".join(f"error  {e}" for e in errors))
    raise SystemExit(1)
print(f"OK: {collections} collection(s), {checked} partition(s) carry STAC-GeoParquet "
      f"({files_checked} file(s) checked{', CI_LIGHT' if CI_LIGHT else ''})")
