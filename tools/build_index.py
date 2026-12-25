"""Build the STAC-GeoParquet tile index, one Hive partition per year and S2 cell.

usage: build_index.py TILES.parquet PUBLISH_DIR BUILD_DIR [--years 2016,...] [--cells 01,...]
                      [--workers 16]

PUBLISH_DIR/<collection>/index/s2_cell=<token>/items.parquet holds one STAC
item per publisher GeoTIFF. The item's `data` asset links the GeoTIFF where it
sits in the publisher's bucket. Its checksum is the md5 that Cloud Storage
reports for the object, as a multihash. BUILD_DIR/partitions/<collection>/<token>.json
holds the partition's row count, extent, time span and byte total, which
tools/make_catalog.py turns into the partition item. BUILD_DIR/summary.json
holds the expected row and partition counts per year.
"""

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from multiprocessing import Pool

import numpy as np
import pyarrow.parquet as pq
import shapely
import stac_geoparquet.arrow as sga
from pyproj import Transformer

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (  # noqa: E402
    BUCKET_GS, BUCKET_HTTPS, PUBLIC_BASE, collection_id, item_id, md5_multihash, tile_extensions,
)

from bands import bands_json  # noqa: E402

BANDS_JSON = bands_json()
EDGE_POINTS = 8  # points per footprint edge, so the reprojected square bends correctly


def iso(epoch_s):
    return datetime.fromtimestamp(epoch_s, tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def footprints(rows):
    """Reprojected tile squares, in OGC:CRS84, as a list of shapely polygons."""
    out = [None] * len(rows["x0"])
    t = np.linspace(0.0, 1.0, EDGE_POINTS + 1)[:-1]
    for epsg in sorted(set(rows["epsg"])):
        idx = [i for i, e in enumerate(rows["epsg"]) if e == epsg]
        tr = Transformer.from_crs(f"EPSG:{epsg}", "OGC:CRS84", always_xy=True)
        x0 = np.array([rows["x0"][i] for i in idx])[:, None]
        y0 = np.array([rows["y0"][i] for i in idx])[:, None]
        w = np.array([rows["width"][i] * rows["res"][i] for i in idx])[:, None]
        h = np.array([rows["height"][i] * rows["res"][i] for i in idx])[:, None]
        # Ring: top edge west to east, right edge down, bottom east to west, left up.
        xs = np.hstack([x0 + w * t, x0 + w + 0 * t, x0 + w * (1 - t), x0 + 0 * t])
        ys = np.hstack([y0 + 0 * t, y0 - h * t, y0 - h + 0 * t, y0 - h * (1 - t)])
        lon, lat = tr.transform(xs, ys)
        for k, i in enumerate(idx):
            ring = np.column_stack([lon[k], lat[k]])
            out[i] = shapely.Polygon(ring[::-1])  # counter-clockwise exterior
    return out


def build_items(rows, year):
    coll = collection_id(year)
    polys = footprints(rows)
    items = []
    for i in range(len(rows["path"])):
        g = polys[i]
        x0, y0, res = rows["x0"][i], rows["y0"][i], rows["res"][i]
        items.append({
            "type": "Feature",
            "stac_version": "1.1.0",
            "stac_extensions": tile_extensions(),
            "id": item_id(rows["path"][i]),
            "collection": coll,
            "geometry": shapely.geometry.mapping(g),
            "bbox": list(g.bounds),
            "properties": {
                "datetime": rows["datetime"][i],
                "start_datetime": iso(rows["imagery_start"][i]),
                "end_datetime": iso(rows["imagery_end"][i]),
                "proj:code": f"EPSG:{rows['epsg'][i]}",
                "proj:shape": [rows["height"][i], rows["width"][i]],
                "proj:transform": [res, 0.0, x0, 0.0, -res, y0],
                "obt:location": rows["tile"][i],
                "obt:s2_cell": rows["s2_cell"][i],
                "obt:manifest": rows["manifest"][i],
            },
            "links": [{"rel": "collection", "href": f"{PUBLIC_BASE}/{coll}/collection.json",
                       "type": "application/json"}],
            "assets": {
                "data": {
                    "href": BUCKET_HTTPS + rows["path"][i],
                    "type": "image/tiff; application=geotiff",
                    "roles": ["data"],
                    "file:size": rows["size"][i],
                    "file:checksum": md5_multihash(rows["md5"][i]),
                    "alternate": {"gs": {"href": BUCKET_GS + rows["path"][i]}},
                    "bands": BANDS_JSON,
                }
            },
        })
    return items, polys


def build_partition(job):
    year, cell, rows, publish, build = job
    order = sorted(range(len(rows["path"])),
                   key=lambda i: (rows["epsg"][i], -rows["y0"][i], rows["x0"][i], rows["path"][i]))
    rows = {k: [v[i] for i in order] for k, v in rows.items()}
    coll = collection_id(year)
    # Plain exceptions, not SystemExit: a SystemExit in a Pool worker never
    # reaches the parent, which then waits forever.
    if len(set(rows["datetime"])) != 1:
        raise ValueError(f"{coll}/{cell}: more than one datetime")
    items, polys = build_items(rows, year)
    dest = os.path.join(publish, coll, "index", f"s2_cell={cell}", "items.parquet")
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    reader = sga.parse_stac_items_to_arrow(items)
    tmp = dest + ".tmp"
    sga.to_parquet(reader, tmp, compression="zstd")
    n = pq.read_metadata(tmp).num_rows
    if n != len(items):
        raise ValueError(f"{dest}: wrote {n} rows, expected {len(items)}")
    os.replace(tmp, dest)
    union = shapely.union_all(polys).simplify(0.01)
    stats = {
        "year": year,
        "s2_cell": cell,
        "row_count": n,
        "bbox": list(shapely.MultiPolygon(polys).bounds) if len(polys) > 1 else list(polys[0].bounds),
        "geometry": shapely.geometry.mapping(union),
        "epsg": sorted(set(rows["epsg"])),
        "manifests": sorted(set(rows["manifest"])),
        "bytes": int(sum(rows["size"])),
        "datetime": rows["datetime"][0],
        "start_datetime": iso(min(rows["imagery_start"])),
        "end_datetime": iso(max(rows["imagery_end"])),
        "tiles_updated_max": max(rows["updated"]),
    }
    sdir = os.path.join(build, "partitions", coll)
    os.makedirs(sdir, exist_ok=True)
    with open(os.path.join(sdir, f"{cell}.json"), "w") as f:
        json.dump(stats, f, indent=1, sort_keys=True)
    return coll, cell, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("tiles")
    ap.add_argument("publish")
    ap.add_argument("build")
    ap.add_argument("--years", default="")
    ap.add_argument("--cells", default="")
    ap.add_argument("--workers", type=int, default=16)
    a = ap.parse_args()
    t = pq.read_table(a.tiles)
    df = t.to_pandas()
    if a.years:
        df = df[df.year.isin([int(y) for y in a.years.split(",")])]
    # The expected counts are per whole year, so take them before --cells.
    expected = {str(int(y)): {"rows": int(len(g)), "partitions": int(g.s2_cell.nunique())}
                for y, g in df.groupby("year")}
    if a.cells:
        df = df[df.s2_cell.isin(a.cells.split(","))]
    jobs = []
    for (year, cell), g in df.groupby(["year", "s2_cell"], sort=True):
        jobs.append((int(year), cell, {c: g[c].tolist() for c in g.columns}, a.publish, a.build))
    total = 0
    with Pool(a.workers) as pool:
        for coll, cell, n in pool.imap_unordered(build_partition, jobs):
            total += n
            print(f"{coll} s2_cell={cell}: {n} items", flush=True)
    if total != len(df):
        raise SystemExit(f"wrote {total} rows, expected {len(df)}")
    # The expected counts per year, which tools/update_stats.py checks the
    # partitions against. Written last, so a half-finished build has none.
    summary_path = os.path.join(a.build, "summary.json")
    summary = json.load(open(summary_path)) if os.path.exists(summary_path) else {}
    summary.update(expected)
    with open(summary_path + ".tmp", "w") as f:
        json.dump(dict(sorted(summary.items())), f, indent=1)
    os.replace(summary_path + ".tmp", summary_path)
    print(f"{total} items in {len(jobs)} partitions")


if __name__ == "__main__":
    main()
