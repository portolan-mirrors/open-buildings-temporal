"""Refresh tools/stats.json from the build outputs.

usage: update_stats.py BUILD_DIR DATA_DIR [--years 2016,2017] [--overview-years 2018]
                       [--updated ISO]

For each partition of the given years (all by default) it reads
BUILD_DIR/partitions/<collection>/<cell>.json from tools/build_index.py,
simplifies the footprint for the partition item (the bbox is taken from the
simplified footprint, which contains the tiles), checks the row count in
DATA_DIR/<collection>/index/s2_cell=<cell>/items.parquet's footer, and
hashes that file. For each overview
COG in DATA_DIR/<collection>/ it records the size, hash, grid and bounds.
Entries for other years are kept as they are, so a sync that rebuilt one
year leaves the others alone. --overview-years refreshes only the overview
entries of more years (their change COG depends on a rebuilt base year).
Each refreshed entry gets `updated` (default now), which becomes the STAC
`updated` of the objects made from it.
"""

import argparse
import glob
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

import pyarrow.parquet as pq
import rasterio
import shapely
from rasterio.warp import transform_bounds
from shapely.geometry import mapping, shape

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import YEARS, collection_id  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
STATS = os.path.join(HERE, "stats.json")
OVERVIEWS = ("overview.tif", "change.tif", "volume.tif")


def sha256_multihash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return "1220" + h.hexdigest()


def simplify(geom):
    """A small footprint that still covers every tile: buffer, simplify, buffer back out."""
    g = shape(geom)
    s = g.buffer(0.02).simplify(0.05).buffer(0.05, quad_segs=1, join_style="mitre")
    s = shapely.set_precision(s, 0.001)
    if not s.covers(g):
        s = shapely.set_precision(s.buffer(0.01, quad_segs=1, join_style="mitre"), 0.001)
    if not s.covers(g):
        raise SystemExit("simplified footprint does not cover the tiles")
    # GeoJSON's right-hand rule: counter-clockwise exteriors, clockwise holes.
    return mapping(shapely.orient_polygons(s, exterior_cw=False))


def write_stats(stats):
    """One entry per line, so a sync's git diff shows which partitions changed."""
    lines = ["{"]
    for i, section in enumerate(sorted(stats)):
        lines.append(f"{json.dumps(section)}: {{")
        entries = sorted(stats[section].items())
        for k, (key, value) in enumerate(entries):
            comma = "," if k < len(entries) - 1 else ""
            lines.append(f"  {json.dumps(key)}: {json.dumps(value, sort_keys=True, separators=(',', ':'))}{comma}")
        lines.append("}" + ("," if i < len(stats) - 1 else ""))
    lines.append("}")
    with open(STATS + ".tmp", "w") as f:
        f.write("\n".join(lines) + "\n")
    os.replace(STATS + ".tmp", STATS)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("build")
    ap.add_argument("data")
    ap.add_argument("--years", default="")
    ap.add_argument("--overview-years", default="")
    ap.add_argument("--updated", default=datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"))
    a = ap.parse_args()
    if a.years:
        years = [int(y) for y in a.years.split(",")]
    else:  # all years, unless only overviews were asked for
        years = [] if a.overview_years else list(YEARS)
    ov_years = sorted(set(int(y) for y in a.overview_years.split(",") if y) | set(years))
    stats = json.load(open(STATS)) if os.path.exists(STATS) else {"partitions": {}, "overviews": {}}
    summary = json.load(open(os.path.join(a.build, "summary.json"))) if years else {}
    for year in years:
        coll = collection_id(year)
        for key in [k for k in stats["partitions"] if k.startswith(f"{year}/")]:
            del stats["partitions"][key]
        files = sorted(glob.glob(os.path.join(a.build, "partitions", coll, "*.json")))
        if not files:
            raise SystemExit(f"no partitions for {coll} in {a.build}")
        for f in files:
            p = json.load(open(f))
            pq_path = os.path.join(a.data, coll, "index", f"s2_cell={p['s2_cell']}", "items.parquet")
            p["geometry"] = simplify(p["geometry"])
            # The bbox must contain the published (simplified, slightly larger) footprint.
            p["bbox"] = [round(v, 6) for v in shape(p["geometry"]).bounds]
            rows = pq.read_metadata(pq_path).num_rows
            if rows != p["row_count"]:
                raise SystemExit(f"{pq_path}: {rows} rows, but the build recorded {p['row_count']}; "
                                 "BUILD_DIR and DATA_DIR are from different builds")
            p["file:size"] = os.path.getsize(pq_path)
            p["file:checksum"] = sha256_multihash(pq_path)
            p["updated"] = a.updated
            stats["partitions"][f"{year}/{p['s2_cell']}"] = p
        want = summary[str(year)]
        got_rows = sum(v["row_count"] for k, v in stats["partitions"].items() if k.startswith(f"{year}/"))
        if (got_rows, len(files)) != (want["rows"], want["partitions"]):
            raise SystemExit(f"{coll}: {got_rows} rows in {len(files)} partitions, but the build "
                             f"expected {want['rows']} in {want['partitions']}")
        print(f"{coll}: {len(files)} partitions", flush=True)
    for year in ov_years:
        coll = collection_id(year)
        ov = {"updated": a.updated}
        for name in OVERVIEWS:
            path = os.path.join(a.data, coll, name)
            with rasterio.open(path) as src:
                ov[name] = {
                    "file:size": os.path.getsize(path),
                    "file:checksum": sha256_multihash(path),
                    "proj:shape": [src.height, src.width],
                    "proj:transform": list(src.transform)[:6],
                    "bbox": [round(v, 6) for v in transform_bounds(src.crs, "EPSG:4326", *src.bounds)],
                }
        stats["overviews"][str(year)] = ov
        print(f"{coll}: overviews", flush=True)
    stats["partitions"] = dict(sorted(stats["partitions"].items()))
    stats["overviews"] = dict(sorted(stats["overviews"].items()))
    write_stats(stats)


if __name__ == "__main__":
    main()
