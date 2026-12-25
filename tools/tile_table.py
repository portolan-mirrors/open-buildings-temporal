"""Join the publisher's v1 manifests with the bucket listing into one tile table.

usage: tile_table.py MANIFEST_DIR MANIFEST_LISTING.jsonl GEOTIFF_LISTING.jsonl OUT.parquet

Each manifest is an Earth Engine ingestion manifest for one image of the
`GOOGLE/Research/open-buildings-temporal/v1` collection: one S2 cell, one UTM
zone, one year. Its tilesets[0].sources list every GeoTIFF of that image with
its affine transform. The listing adds size, md5, crc32c and generation.
Every tile in a manifest must be in the listing and every listed tile must be
in exactly one manifest; otherwise this script fails.
"""

import json
import os
import re
import sys

import pyarrow as pa
import pyarrow.parquet as pq

NAME = re.compile(r"^(?P<cell>[0-9a-f]+)_EPSG_(?P<epsg>\d+)_(?P<year>\d{4})_06_30\.json$")
BUCKET = "open-buildings-temporal-data"


def load_listing(path):
    out = {}
    with open(path) as f:
        for line in f:
            o = json.loads(line)
            if o["name"].endswith("/"):
                continue
            out[o["name"]] = o
    return out


def main(mdir, mlist, glist, dest):
    manifests = load_listing(mlist)
    listing = load_listing(glist)
    cols = {k: [] for k in (
        "tile", "path", "manifest", "s2_cell", "epsg", "year", "datetime",
        "imagery_start", "imagery_end", "inference_time", "x0", "y0", "res", "width", "height",
        "size", "md5", "crc32c", "generation", "updated", "manifest_md5", "manifest_generation")}
    seen = set()
    for key in sorted(manifests):
        base = key.rsplit("/", 1)[1]
        m = NAME.match(base)
        if not m:
            raise SystemExit(f"unexpected manifest name {key}")
        with open(os.path.join(mdir, base)) as f:
            man = json.load(f)
        if man["tilesets"][0]["crs"] != f"EPSG:{m['epsg']}":
            raise SystemExit(f"{base}: crs {man['tilesets'][0]['crs']} disagrees with the name")
        if man["properties"]["s2cell_token"] != m["cell"]:
            raise SystemExit(f"{base}: s2cell_token disagrees with the name")
        bands = [b["id"] for b in man["bands"]]
        if bands != ["building_fractional_count", "building_height", "building_presence"]:
            raise SystemExit(f"{base}: unexpected bands {bands}")
        prefix = man["uriPrefix"]
        assert prefix.startswith(f"gs://{BUCKET}/"), prefix
        props = man["properties"]
        for src in man["tilesets"][0]["sources"]:
            (uri,) = src["uris"]
            path = (prefix + uri)[len(f"gs://{BUCKET}/"):]
            if path in seen:
                raise SystemExit(f"{path} is in two manifests")
            seen.add(path)
            obj = listing.get(path)
            if obj is None:
                raise SystemExit(f"{base} lists {path}, which is not in the bucket")
            at = src["affineTransform"]
            if at["scaleX"] != -at["scaleY"] or at.get("shearX", 0) or at.get("shearY", 0):
                raise SystemExit(f"{path}: unexpected transform {at}")
            cols["tile"].append(path.rsplit("/", 1)[1][:-4])
            cols["path"].append(path)
            cols["manifest"].append(base[:-5])
            cols["s2_cell"].append(m["cell"])
            cols["epsg"].append(int(m["epsg"]))
            cols["year"].append(int(m["year"]))
            cols["datetime"].append(man["startTime"])
            cols["imagery_start"].append(props["imagery_start_time_epoch_s"])
            cols["imagery_end"].append(props["imagery_end_time_epoch_s"])
            cols["inference_time"].append(props["inference_time_epoch_s"])
            cols["x0"].append(at["translateX"])
            cols["y0"].append(at["translateY"])
            cols["res"].append(at["scaleX"])
            cols["width"].append(src["dimensions"]["width"])
            cols["height"].append(src["dimensions"]["height"])
            cols["size"].append(int(obj["size"]))
            cols["md5"].append(obj["md5Hash"])
            cols["crc32c"].append(obj["crc32c"])
            cols["generation"].append(int(obj["generation"]))
            cols["updated"].append(obj["updated"])
            cols["manifest_md5"].append(manifests[key]["md5Hash"])
            cols["manifest_generation"].append(int(manifests[key]["generation"]))
    stray = sorted(set(p for p in listing if p.endswith(".tif")) - seen)
    if stray:
        raise SystemExit(f"{len(stray)} listed tiles are in no manifest, e.g. {stray[:3]}")
    pq.write_table(pa.table(cols), dest, compression="zstd")
    print(f"{len(seen)} tiles from {len(manifests)} manifests -> {dest}")


if __name__ == "__main__":
    main(*sys.argv[1:])
