"""Generate the published catalog tree from tools/stats.json and tools/upstream.json.

usage: make_catalog.py [--data-dir DIR] [--without-thumbnail]

Writes catalog/catalog.json, one collection per year, one subcatalog per S2
face, one partition item per S2 level-2 cell, the collection READMEs and the
styles. Writes DIR/<collection>/items.parquet, the STAC-GeoParquet copy of
the partition items (role collection-mirror). The AGENTS.md files and the
root README.md are written by hand and left alone.

Nothing here reads the publisher's bucket. Every number comes from
stats.json, which tools/update_stats.py writes from the build.
"""

import argparse
import hashlib
import json
import os
import re
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import (  # noqa: E402
    BUCKET_HTTPS, FILE_EXT, HUMAN_BASE, PROJ_EXT, md5_multihash, PUBLIC_BASE, RASTER_EXT, S3_BASE,
    SLUG, YEARS, collection_id, face_of,
)
from bands import bands_json  # noqa: E402
from ramp import CHANGE_RAMP, DENSITY_RAMP, VOLUME_RAMP  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CATALOG = os.path.join(ROOT, "catalog")

PORTOLAN_EXT = "https://schemas.portolan-sdi.org/portolan/v0.3.0/schema.json"
TABLE_EXT = "https://stac-extensions.github.io/table/v1.2.0/schema.json"
PARTITION_EXT = "https://schemas.portolan-sdi.org/incubating/partition/v1.0.0/schema.json"
CONTACTS_EXT = "https://stac-extensions.github.io/contacts/v1.0.0/schema.json"

SITE = "https://sites.research.google/gr/open-buildings/temporal/"
EE_PAGE = "https://developers.google.com/earth-engine/datasets/catalog/GOOGLE_Research_open-buildings-temporal_v1"
EE_STAC = ("https://storage.googleapis.com/earthengine-stac/catalog/GOOGLE/"
           "GOOGLE_Research_open-buildings-temporal_v1.json")
PAPER = "https://arxiv.org/abs/2310.11622"
COLAB = ("https://colab.research.google.com/github/google-research/google-research/blob/master/"
         "building_detection/open_buildings_temporal_download_region_geotiffs.ipynb")
CONSOLE = "https://console.cloud.google.com/storage/browser/open-buildings-temporal-data/v1"
CC_BY = "https://creativecommons.org/licenses/by/4.0/legalcode"
ODBL = "https://opendatacommons.org/licenses/odbl/1-0/"
REPO = f"https://github.com/portolan-mirrors/{SLUG}"
BROWSER = f"https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/{SLUG}"
CONTACT = "nissim@radiant.earth"

ATTRIBUTION = ("Google Open Buildings 2.5D Temporal Dataset, Google Research, CC BY 4.0. "
               "Leverages Copernicus Sentinel-2 data (2016-2023) processed by the European Space Agency.")

FACES = {
    0: "centred on 0° E at the equator: Africa, and eastern Brazil",
    1: "centred on 90° E at the equator: South Asia, South-East Asia and the Indian Ocean",
    3: "centred on 180° at the equator: the western Pacific",
    4: "centred on 90° W at the equator: Latin America and the Caribbean",
    5: "centred on the South Pole: southern South America and islands of the southern Indian Ocean",
}

# Each card frames a different region so the year cards do not look alike.
# (centre lon, centre lat, width in degrees, place).
THUMB_FRAMES = {
    2016: (5.5, 7.5, 14.0, "southern Nigeria, Benin and Togo"),
    2017: (35.0, -1.5, 12.0, "Lake Victoria, Kenya, Uganda and Rwanda"),
    2018: (89.5, 24.0, 9.0, "Bangladesh and West Bengal"),
    2019: (110.0, -7.0, 12.0, "Java"),
    2020: (31.0, 29.5, 8.0, "the Nile delta and Cairo"),
    2021: (-99.5, 19.8, 9.0, "central Mexico"),
    2022: (106.0, 15.0, 14.0, "Vietnam, Cambodia and Thailand"),
    2023: (-45.5, -22.5, 10.0, "São Paulo, Rio de Janeiro and Minas Gerais"),
}

def fmt(n):
    return f"{n:,}"


NUMBER_LIST = re.compile(r"\[\s*(-?[\d.eE+-]+(?:,\s*-?[\d.eE+-]+)*)\s*\]")


def write_json(path, obj):
    """Indented JSON with each list of numbers (a coordinate, a bbox) on one line."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    text = json.dumps(obj, indent=2, ensure_ascii=False)
    text = NUMBER_LIST.sub(lambda m: "[" + re.sub(r",\s+", ", ", m.group(1)) + "]", text)
    with open(path, "w") as f:
        f.write(text + "\n")


def write_text(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(text.rstrip() + "\n")


def file_fields(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 22), b""):
            h.update(block)
    return {"file:size": os.path.getsize(path), "file:checksum": "1220" + h.hexdigest()}


def union_bbox(boxes):
    return [min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes)]


def lonlat(v, pos, neg):
    return f"{abs(v):.1f}° {pos if v >= 0 else neg}"


def bbox_words(b):
    return (f"{lonlat(b[0], 'E', 'W')} to {lonlat(b[2], 'E', 'W')}, "
            f"{lonlat(b[1], 'N', 'S')} to {lonlat(b[3], 'N', 'S')}")


def human(path):
    """source.coop page for a published file (renders Markdown)."""
    return f"{HUMAN_BASE}/{path}"


def nav_links(level_up):
    """vcs, issues and about links, with the data browser page for this object."""
    return [
        {"rel": "vcs", "href": REPO, "type": "text/html", "title": "Source repository"},
        {"rel": "issues", "href": f"{REPO}/issues", "type": "text/html", "title": "Report a problem"},
        {"rel": "about", "href": HUMAN_BASE, "type": "text/html",
         "title": "Hosting page on Source Cooperative"},
    ]


def nav_line(json_path):
    """The four navigation links for a README title: browser, repository, issues, hosting page."""
    return (f"[Open in data browser]({BROWSER}/{json_path}) · [Source repository]({REPO}) · "
            f"[Report a problem]({REPO}/issues) · [Hosting repository]({HUMAN_BASE})")


PROVIDERS = [
    {"name": "Google Research, Open Buildings", "roles": ["producer", "processor", "licensor"],
     "url": SITE,
     "description": ("Built the model, ran it on Sentinel-2 imagery and publishes the GeoTIFFs and "
                     "manifests in the open-buildings-temporal-data Cloud Storage bucket.")},
    {"name": "Portolan Mirrors", "roles": ["host"], "url": HUMAN_BASE, "email": CONTACT,
     "description": ("Maintains this catalog: the tile index, the overviews, the STAC metadata and "
                     "the documentation. It hosts none of the GeoTIFFs.")},
]

CONTACTS = [{
    "name": "Portolan Mirrors", "organization": "Portolan Mirrors",
    "emails": [{"value": CONTACT}],
    "links": [{"rel": "about", "href": HUMAN_BASE, "type": "text/html"}],
    "roles": ["host", "maintainer"],
}]

LICENSE_LINKS = [
    {"rel": "license", "href": CC_BY, "type": "text/html",
     "title": "Creative Commons Attribution 4.0 International (the licence this catalog applies)"},
    {"rel": "license", "href": ODBL, "type": "text/html",
     "title": "Open Data Commons Open Database License 1.0 (the publisher's alternative licence)"},
]

INDEX_COLUMNS = [
    ("type", "string", "STAC object type, `Feature` in every row."),
    ("stac_version", "string", "`1.1.0`."),
    ("stac_extensions", "list<string>", "Projection v2.0.0, file v2.1.0, alternate-assets v1.2.0 and raster v2.0.0."),
    ("id", "string", "`<directory>-<tile>`, from the GeoTIFF's path, for example "
     "`00afc_2016_06_30-tile_np5q4AqDuuI`. Unique within the year."),
    ("collection", "string", "The year's collection id."),
    ("geometry", "geometry", "The GeoTIFF's 12.5 km square, reprojected from its UTM zone to OGC:CRS84 "
     "longitude and latitude with eight points per edge."),
    ("bbox", "struct<xmin, ymin, xmax, ymax>", "Bounds of `geometry`."),
    ("links", "list", "One link, rel `collection`, to the absolute URL of the year's collection.json."),
    ("assets", "struct", "`assets.data`: the GeoTIFF. `href` is its public HTTPS URL in Google's bucket, "
     "`alternate.gs.href` its `gs://` URI, `file:size` its size in bytes, `file:checksum` the MD5 that "
     "Cloud Storage reports for it as a multihash (`d50110` then 32 hex digits), and `bands` the three bands."),
    ("datetime", "timestamp", "The date the raster describes, 30 June of the year at 07:00 UTC, which is "
     "the manifest's `startTime`."),
    ("start_datetime", "timestamp", "Oldest possible date of the Sentinel-2 imagery used for the tile "
     "(the manifest's `imagery_start_time_epoch_s`)."),
    ("end_datetime", "timestamp", "Newest possible date of that imagery (`imagery_end_time_epoch_s`)."),
    ("proj:code", "string", "The GeoTIFF's CRS, a WGS 84 UTM zone such as `EPSG:32631`."),
    ("proj:shape", "list<int>", "`[25000, 25000]`: rows and columns."),
    ("proj:transform", "list<double>", "Affine transform in the tile's CRS: 0.5 m pixels, then the "
     "upper-left corner. Copied from the manifest."),
    ("obt:location", "string", "The file name without `.tif`, for example `tile_np5q4AqDuuI`. The same "
     "name marks the same 12.5 km square in every year, so it is the key to join years."),
    ("obt:s2_cell", "string", "Token of the S2 level-2 cell of the manifest that lists the tile. Also the "
     "Hive partition key `s2_cell`."),
    ("obt:manifest", "string", "Name of the publisher's manifest that lists the tile, "
     "`<s2_cell>_EPSG_<code>_<year>_06_30`."),
]


# Every column of <collection>/items.parquet (the partition items); tests/test_items_parquet.py
# checks this list against the file.
ITEMS_COLUMNS = [
    ("type", "string", "Always `Feature`."),
    ("stac_version", "string", "STAC version of the item, `1.1.0`."),
    ("stac_extensions", "list<string>", "Schema URLs of the extensions the item uses."),
    ("id", "string", "Item id, `s2-<token>`."),
    ("title", "string", "Human title of the partition."),
    ("description", "string", "What the partition holds."),
    ("collection", "string", "The collection id, `open-buildings-temporal-<year>`."),
    ("geometry", "geometry", "A simplified outline that covers every GeoTIFF of the partition (OGC:CRS84)."),
    ("bbox", "struct", "Bounds of the outline."),
    ("datetime", "timestamp", "The raster date, 30 June of the year."),
    ("start_datetime", "timestamp", "Oldest Sentinel-2 imagery date among the partition's GeoTIFFs."),
    ("end_datetime", "timestamp", "Newest Sentinel-2 imagery date among the partition's GeoTIFFs."),
    ("updated", "timestamp", "When this mirror last rebuilt the partition."),
    ("table:row_count", "int64", "GeoTIFFs in the partition: rows in its index file."),
    ("table:primary_geometry", "string", "The geometry column of the index file, `geometry`."),
    ("obt:s2_cell", "string", "Token of the S2 level-2 cell, the partition key."),
    ("obt:proj_codes", "list<string>", "UTM zones (`EPSG:326xx`, `EPSG:327xx`) of the partition's GeoTIFFs."),
    ("obt:upstream_bytes", "int64", "Total size in bytes of the partition's GeoTIFFs in Google's bucket."),
    ("assets", "struct", "`data`: the partition's index file (absolute URL), its size and checksum; "
                         "`manifest-<epsg>`: Google's manifests for the cell."),
    ("links", "list", "One link, rel `collection`, to the collection's absolute URL."),
]


def style_doc(year, which):
    coll = collection_id(year)
    if which == "density":
        name = f"Open Buildings Temporal {year}: buildings per km²"
        desc = ("The building_fractional_count band summed per km², from the overview COG, on a "
                "sequential ramp from 1 to more than 3,000. Transparent where there is no data or the "
                "sum is below 1. Needs maplibre-cog-protocol for cog:// sources.")
        src = f"cog://{PUBLIC_BASE}/{coll}/overview.tif"
    elif which == "volume":
        name = f"Open Buildings Temporal {year}: built volume per m² of ground"
        desc = ("The building_height band averaged over every pixel, buildings and ground alike, from "
                "the volume COG: an estimate of built volume in m³ per m² of ground, on a sequential purple ramp from "
                "0.01 to more than 3. Transparent where there is no data or the value is below 0.01. "
                "Needs maplibre-cog-protocol for cog:// sources.")
        src = f"cog://{PUBLIC_BASE}/{coll}/volume.tif"
    else:
        other = 2023 if year == 2016 else 2016
        span = f"{year} minus {other}" if year != 2016 else f"{other} minus {year}"
        name = f"Open Buildings Temporal {year}: change in buildings per km² ({span})"
        desc = (f"The change in the summed building_fractional_count per km², {span}, from the change "
                "COG, on a diverging ramp: blue for fewer, red for more. Transparent where the change is "
                "between -10 and +10 or there is no data. Needs maplibre-cog-protocol for cog:// sources.")
        src = f"cog://{PUBLIC_BASE}/{coll}/change.tif"
    return {
        "version": 8,
        "name": name,
        "metadata": {"description": desc, "portolan:description": desc},
        "sources": {
            "basemap": {
                "type": "raster", "tileSize": 256,
                "attribution": "Esri, HERE, Garmin, (c) OpenStreetMap contributors",
                "tiles": ["https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/"
                          "World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}"],
            },
            "buildings": {"type": "raster", "tileSize": 256, "url": src, "attribution": ATTRIBUTION},
        },
        "layers": [
            {"id": "basemap", "type": "raster", "source": "basemap"},
            {"id": "buildings", "type": "raster", "source": "buildings",
             "paint": {"raster-resampling": "nearest"}},
        ],
    }


def ramp_words():
    parts = []
    for k, (lo, rgb) in enumerate(DENSITY_RAMP):
        hi = DENSITY_RAMP[k + 1][0] if k + 1 < len(DENSITY_RAMP) else None
        rng = f"{fmt(lo)} to {fmt(hi)}" if hi else f"{fmt(lo)} or more"
        parts.append(f"| {rng} | `#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}` |")
    return "\n".join(parts)


def volume_words():
    parts = []
    for k, (lo, rgb) in enumerate(VOLUME_RAMP):
        hi = VOLUME_RAMP[k + 1][0] if k + 1 < len(VOLUME_RAMP) else None
        rng = f"{lo} to {hi}" if hi else f"{lo} or more"
        parts.append(f"| {rng} | `#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}` |")
    return "\n".join(parts)


def change_words():
    parts = []
    for k, (lo, rgb) in enumerate(CHANGE_RAMP):
        hi = CHANGE_RAMP[k + 1][0] if k + 1 < len(CHANGE_RAMP) else None
        if lo == float("-inf"):
            rng = f"below {hi}"
        elif hi is None:
            rng = f"{lo} or more"
        else:
            rng = f"{lo} to {hi}"
        colour = "transparent" if rgb is None else f"`#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}`"
        parts.append(f"| {rng} | {colour} |")
    return "\n".join(parts)


def partition_item(year, cell, p, upstream):
    coll = collection_id(year)
    face = face_of(cell)
    iid = f"s2-{cell}"
    manifests = {}
    for name in p["manifests"]:
        m = upstream["manifests"][name]
        epsg = name.split("_")[2]
        manifests[f"manifest-{epsg}"] = {
            "href": f"{BUCKET_HTTPS}v1/manifests/{name}.json",
            "type": "application/json",
            "roles": ["metadata"],
            "title": f"Publisher's manifest {name}.json",
            "description": (f"Google's Earth Engine ingestion manifest for the tiles of this cell in "
                            f"EPSG:{epsg}: each GeoTIFF's URI and affine transform, and the band list."),
            "file:size": m["size"],
            "file:checksum": md5_multihash(m["md5Hash"]),
        }
    zones = ", ".join(f"EPSG:{e}" for e in p["epsg"])
    item = {
        "type": "Feature",
        "stac_version": "1.1.0",
        "stac_extensions": [FILE_EXT, TABLE_EXT],
        "id": iid,
        "collection": coll,
        "geometry": p["geometry"],
        "bbox": [round(v, 6) for v in p["bbox"]],
        "properties": {
            "title": f"{year} tiles in S2 cell {cell}",
            "description": (
                f"The index partition for S2 level-2 cell `{cell}` in {year}: {fmt(p['row_count'])} "
                f"GeoTIFFs ({p['bytes'] / 1e12:.2f} TB in Google's bucket) in {zones}. Each row is one "
                f"STAC item that links one GeoTIFF where it sits. The geometry is a simplified outline "
                f"that covers every tile."),
            "datetime": p["datetime"],
            "start_datetime": p["start_datetime"],
            "end_datetime": p["end_datetime"],
            "updated": p["updated"],
            "table:row_count": p["row_count"],
            "table:primary_geometry": "geometry",
            "obt:s2_cell": cell,
            "obt:proj_codes": [f"EPSG:{e}" for e in p["epsg"]],
            "obt:upstream_bytes": p["bytes"],
        },
        "links": [
            {"rel": "root", "href": "../../../catalog.json", "type": "application/json"},
            {"rel": "parent", "href": "../catalog.json", "type": "application/json"},
            {"rel": "collection", "href": "../../collection.json", "type": "application/json"},
        ],
        "assets": {
            "data": {
                "href": f"../../index/s2_cell={cell}/items.parquet",
                "type": "application/vnd.apache.parquet",
                "roles": ["data"],
                "title": f"Tile index partition, {year}, S2 cell {cell} (STAC-GeoParquet)",
                "description": "One row per GeoTIFF: its footprint, CRS, transform, dates, and URL.",
                "file:size": p["file:size"],
                "file:checksum": p["file:checksum"],
            },
            **manifests,
        },
    }
    return f"face-{face}", iid, item


def collection_doc(year, parts, ov, updated, thumb, other_parts):
    coll = collection_id(year)
    rows = sum(p["row_count"] for p in parts.values())
    nbytes = sum(p["bytes"] for p in parts.values())
    zones = sorted({e for p in parts.values() for e in p["epsg"]})
    bbox = union_bbox([p["bbox"] for p in parts.values()])
    start = min(p["start_datetime"] for p in parts.values())
    end = max(p["end_datetime"] for p in parts.values())
    faces = sorted({face_of(c) for c in parts})
    other = 2023 if year == 2016 else 2016
    # The change COG uses the imagery of both years.
    both = list(parts.values()) + list(other_parts.values())
    change_start = min(p["start_datetime"] for p in both)
    change_end = max(p["end_datetime"] for p in both)
    frame = THUMB_FRAMES[year]
    desc = (
        f"Annual rasters of building presence, building height and fractional building counts for {year}, "
        f"from [Google Open Buildings 2.5D Temporal]({SITE}): {fmt(rows)} GeoTIFFs of 12.5 by 12.5 km "
        f"at 0.5 m pixels (about 4 m effective resolution), {nbytes / 1e12:.1f} TB, in {len(zones)} UTM "
        f"zones across Africa, South and South-East Asia, Latin America and the Caribbean. Google "
        f"inferred them from Sentinel-2 imagery centred on 30 June {year}. The GeoTIFFs stay in Google's "
        f"public Cloud Storage bucket. This collection adds a STAC-GeoParquet tile index in "
        f"{len(parts)} partitions, one per S2 level-2 cell, and three overview COGs at about 1.2 km. "
        f"Query the whole year at `{S3_BASE}/{coll}/index/s2_cell=*/items.parquet`. Read "
        f"[AGENTS.md](AGENTS.md) before you read pixels: the bands need masking.")
    links = [
        {"rel": "root", "href": "../catalog.json", "type": "application/json",
         "title": "Google Open Buildings 2.5D Temporal"},
        {"rel": "parent", "href": "../catalog.json", "type": "application/json",
         "title": "Google Open Buildings 2.5D Temporal"},
        {"rel": "self", "href": f"{PUBLIC_BASE}/{coll}/collection.json", "type": "application/json"},
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown", "title": "Collection README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown", "title": "Collection agent guide"},
        *LICENSE_LINKS,
        {"rel": "via", "href": SITE, "type": "text/html",
         "title": "Open Buildings 2.5D Temporal Dataset, Google Research"},
        {"rel": "via", "href": CONSOLE, "type": "text/html",
         "title": "The v1 folder of the open-buildings-temporal-data bucket (Cloud console)"},
        {"rel": "canonical", "href": EE_STAC, "type": "application/json",
         "title": "Google's own STAC record of the dataset (the Earth Engine catalog entry)"},
        {"rel": "related", "href": EE_PAGE, "type": "text/html",
         "title": "The same data as an Earth Engine image collection (needs a Google account)"},
        {"rel": "related", "href": COLAB, "type": "text/html",
         "title": "Google's notebook that lists the GeoTIFFs for a region"},
        {"rel": "cite-as", "href": PAPER, "type": "text/html",
         "title": "Sirko et al. 2023, High-Resolution Building and Road Detection from Sentinel-2"},
        {"rel": "alternate", "href": f"{BROWSER}/{coll}/collection.json", "type": "text/html",
         "title": f"Open Buildings Temporal {year} in the Portolan data browser"},
        *nav_links(1),
    ]
    for f in faces:
        links.append({"rel": "child", "href": f"./face-{f}/catalog.json", "type": "application/json",
                      "title": f"{year}, S2 face {f}"})
    assets = {
        "items": {
            "href": "./items.parquet", "type": "application/vnd.apache.parquet",
            "roles": ["collection-mirror"],
            "title": "Partition items (STAC-GeoParquet)",
            "description": ("The partition items of this collection, one row per S2 cell, with the "
                            "partition's row count and outline. The tile rows are in `index/`."),
            "table:columns": [{"name": n, "type": t, "description": d} for n, t, d in ITEMS_COLUMNS],
            **ov["items"],
        },
        "overview": {
            "href": "./overview.tif", "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "roles": ["overview", "visual"],
            "title": f"Buildings per km², {year}: overview COG at about 1.2 km, built by this mirror",
            "description": (
                "Each GeoTIFF's 13 by 13 px internal overview (about 962 m pixels, the mean of the 0.5 m "
                "pixels as Google wrote it) reprojected nearest-neighbour into a Web Mercator grid at "
                "zoom 7 (1,223 m at the equator). The building_fractional_count mean times 4,000,000 "
                "pixels per km² gives the sum per km², drawn as 8-bit RGBA on the ramp in the README. "
                "Alpha is 0 where there is no data or the sum is below 1. A picture: read the GeoTIFFs "
                "for numbers. Built by `tools/make_overview.py`."),
            "start_datetime": start, "end_datetime": end,
            "proj:code": "EPSG:3857",
            "proj:shape": ov["overview.tif"]["proj:shape"],
            "proj:transform": ov["overview.tif"]["proj:transform"],
            "data_type": "uint8",
            "bands": [{"name": n, "description": d} for n, d in (
                ("red", "Red of the ramp colour"), ("green", "Green of the ramp colour"),
                ("blue", "Blue of the ramp colour"), ("alpha", "255 where a colour is drawn, else 0"))],
            "file:size": ov["overview.tif"]["file:size"],
            "file:checksum": ov["overview.tif"]["file:checksum"],
        },
        "change": {
            "href": "./change.tif", "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "roles": ["visual"],
            "title": (f"Change in buildings per km², {year} against {other}: COG at about 1.2 km, "
                      "built by this mirror"),
            "description": (
                f"The same per-km² sum as the overview, {'this year minus ' + str(other) if year != 2016 else str(other) + ' minus this year'}, on "
                "the same grid, as 8-bit RGBA on a diverging ramp (see the README). Alpha is 0 where "
                "the change is between -10 and +10 or either year has no data. Year-to-year jitter in "
                "the model makes small changes noise. Built by `tools/make_overview.py`."),
            "start_datetime": change_start,
            "end_datetime": change_end,
            "proj:code": "EPSG:3857",
            "proj:shape": ov["change.tif"]["proj:shape"],
            "proj:transform": ov["change.tif"]["proj:transform"],
            "data_type": "uint8",
            "file:size": ov["change.tif"]["file:size"],
            "file:checksum": ov["change.tif"]["file:checksum"],
        },
        "style-density": {
            "href": "./styles/density.json", "type": "application/vnd.mapbox.style+json",
            "roles": ["style", "default"],
            "title": "Buildings per km²",
            "description": "The overview COG over a light grey basemap.",
        },
        "style-change": {
            "href": "./styles/change.json", "type": "application/vnd.mapbox.style+json",
            "roles": ["style"],
            "title": f"Change in buildings per km² against {other}",
            "description": "The change COG over a light grey basemap: blue for fewer, red for more.",
        },
        "volume": {
            "href": "./volume.tif", "type": "image/tiff; application=geotiff; profile=cloud-optimized",
            "roles": ["visual"],
            "title": f"Built volume per m² of ground, {year}: COG at about 1.2 km, built by this mirror",
            "description": (
                "The unmasked building_height mean over each GeoTIFF's 13 by 13 px internal overview, "
                "on the overview's grid. Google's overview averages every 0.5 m pixel. Height was 0 "
                "off buildings in every tile this mirror sampled (Google does not say so), so the value "
                "estimates built volume in m³ per m² of ground, the mean height over all ground. Drawn as 8-bit RGBA on the "
                "purple ramp in the README; alpha is 0 below 0.01 or where there is no data. A picture: "
                "read the GeoTIFFs for numbers. Built by `tools/make_overview.py`."),
            "start_datetime": start, "end_datetime": end,
            "proj:code": "EPSG:3857",
            "proj:shape": ov["volume.tif"]["proj:shape"],
            "proj:transform": ov["volume.tif"]["proj:transform"],
            "data_type": "uint8",
            "file:size": ov["volume.tif"]["file:size"],
            "file:checksum": ov["volume.tif"]["file:checksum"],
        },
        "style-volume": {
            "href": "./styles/volume.json", "type": "application/vnd.mapbox.style+json",
            "roles": ["style"],
            "title": "Built volume per m² of ground",
            "description": "The volume COG over a light grey basemap: darker purple for more volume.",
        },
    }
    if thumb:
        assets["thumbnail"] = {
            "href": "./thumbnail.png", "type": "image/png", "roles": ["thumbnail"],
            "title": f"Buildings per km², {year}, over {frame[3]}",
            "description": ("The default style's overview over Esri World Light Gray, framed on "
                            f"{frame[3]}. Rendered by `tools/render_thumbnail.py`."),
        }
    doc = {
        "type": "Collection",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN_EXT, TABLE_EXT, PARTITION_EXT, FILE_EXT, CONTACTS_EXT, PROJ_EXT,
                            RASTER_EXT],
        "id": coll,
        "title": f"Google Open Buildings 2.5D Temporal, {year}",
        "description": desc,
        "keywords": ["buildings", "building height", "built-up area", "urbanization", "Global South",
                     "Sentinel-2", "deep learning", "Open Buildings", "Google", str(year)],
        "license": "CC-BY-4.0",
        "providers": PROVIDERS,
        "contacts": CONTACTS,
        "attribution": ATTRIBUTION,
        "updated": updated,
        "extent": {
            "spatial": {"bbox": [[round(v, 6) for v in bbox]]},
            "temporal": {"interval": [[start, end]]},
        },
        "summaries": {
            "datetime": [f"{year}-06-30T07:00:00Z"],
            "proj:code": [f"EPSG:{e}" for e in zones],
            "bands": bands_json(),
            "gsd": [0.5],
        },
        "partition:scheme": "hive",
        "partition:strategy": "attribute",
        "partition:keys": [{"name": "s2_cell", "type": "string",
                            "description": ("Token of the S2 level-2 cell, for example `31`. The value is "
                                            "in the path and in the `obt:s2_cell` column.")}],
        "partition:file_count": len(parts),
        "partition:glob": f"{S3_BASE}/{coll}/index/s2_cell=*/items.parquet",
        "table:row_count": rows,
        "table:primary_geometry": "geometry",
        "table:columns": [{"name": n, "type": t, "description": d} for n, t, d in INDEX_COLUMNS],
        "assets": assets,
        "links": links,
    }
    return doc


def face_catalog(year, face, items):
    coll = collection_id(year)
    bbox = union_bbox([it["bbox"] for _, it in items])
    rows = sum(it["properties"]["table:row_count"] for _, it in items)
    path = f"{coll}/face-{face}/catalog.json"
    links = [
        {"rel": "root", "href": "../../catalog.json", "type": "application/json"},
        {"rel": "parent", "href": "../collection.json", "type": "application/json"},
        {"rel": "self", "href": f"{PUBLIC_BASE}/{path}", "type": "application/json"},
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown", "title": "Face README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown", "title": "Face agent guide"},
        {"rel": "alternate", "href": f"{BROWSER}/{path}", "type": "text/html",
         "title": f"{year}, S2 face {face} in the Portolan data browser"},
        *nav_links(2),
    ]
    for iid, it in items:
        links.append({"rel": "item", "href": f"./{iid}/{iid}.json", "type": "application/geo+json",
                      "title": it["properties"]["title"]})
    return {
        "type": "Catalog",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN_EXT],
        "id": f"{coll}-face-{face}",
        "updated": max(it["properties"]["updated"] for _, it in items),
        "title": f"{year}, S2 face {face}",
        "description": (f"The {year} partitions in S2 face {face}, the cube face {FACES[face]}: "
                        f"{len(items)} S2 level-2 cells, {fmt(rows)} GeoTIFFs, spanning {bbox_words(bbox)}. "
                        "Each item is one cell's partition of the tile index. The grouping follows the "
                        "S2 cells that name Google's manifests."),
        "links": links,
    }


def face_docs(year, face, items):
    """README.md and AGENTS.md for one face: the cells in it and a query that reads only them."""
    coll = collection_id(year)
    cells = [it["properties"]["obt:s2_cell"] for _, it in items]
    rows = "\n".join(
        f"| `{it['properties']['obt:s2_cell']}` | {fmt(it['properties']['table:row_count'])} | "
        f"{bbox_words(it['bbox'])} | {', '.join(it['properties']['obt:proj_codes'])} |"
        for _, it in items)
    readme = f"""# {year}, S2 face {face}

{nav_line(f"{coll}/face-{face}/catalog.json")}

The {year} index partitions in S2 face {face}, the cube face {FACES[face]}. Each item is the partition
of one S2 level-2 cell. The collection's [README](../README.md) covers the data and its licence.

| Cell | GeoTIFFs | Extent | CRS of the GeoTIFFs |
|---|---|---|---|
{rows}
"""
    in_list = ", ".join(f"'{c}'" for c in cells)
    agents = f"""# {year}, S2 face {face}: agent notes

Read the collection's [AGENTS.md](../AGENTS.md) and the catalog's [AGENTS.md](../../AGENTS.md) first.
This face holds the cells {", ".join(f"`{c}`" for c in cells)}. Filter on the Hive key to read only
their partitions. Declare the key a string: DuckDB would read `s2_cell=01` as the number 1.

```sql
SELECT s2_cell, count(*) AS geotiffs
FROM read_parquet('{S3_BASE}/{coll}/index/*/items.parquet', hive_partitioning = true,
                  hive_types = {{'s2_cell': 'VARCHAR'}})
WHERE s2_cell IN ({in_list})
GROUP BY s2_cell
ORDER BY s2_cell;
```
"""
    return readme, agents


def root_catalog(years_rows, updated):
    total = sum(years_rows.values())
    links = [
        {"rel": "root", "href": "./catalog.json", "type": "application/json",
         "title": "Google Open Buildings 2.5D Temporal"},
        {"rel": "self", "href": f"{PUBLIC_BASE}/catalog.json", "type": "application/json",
         "title": "Google Open Buildings 2.5D Temporal"},
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown", "title": "Catalog README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown", "title": "Catalog agent guide"},
        {"rel": "via", "href": SITE, "type": "text/html",
         "title": "Open Buildings 2.5D Temporal Dataset, Google Research"},
        *LICENSE_LINKS,
        {"rel": "cite-as", "href": PAPER, "type": "text/html",
         "title": "Sirko et al. 2023, High-Resolution Building and Road Detection from Sentinel-2"},
        {"rel": "alternate", "href": f"{BROWSER}/catalog.json", "type": "text/html",
         "title": "Google Open Buildings 2.5D Temporal in the Portolan data browser"},
        {"rel": "icon", "href": "./_assets/icon.png", "type": "image/png",
         "title": "Open Buildings Temporal catalog icon"},
        *nav_links(0),
    ]
    for y in sorted(years_rows):
        links.append({"rel": "child", "href": f"./{collection_id(y)}/collection.json",
                      "type": "application/json", "title": f"Google Open Buildings 2.5D Temporal, {y}"})
    return {
        "type": "Catalog",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN_EXT, CONTACTS_EXT],
        "id": SLUG,
        "title": "Google Open Buildings 2.5D Temporal",
        "description": (
            f"A Portolan catalog of the [Open Buildings 2.5D Temporal Dataset]({SITE}) from Google "
            f"Research: annual rasters of building presence, height and fractional counts from 2016 to "
            f"2023, across Africa, South and South-East Asia, Latin America and the Caribbean, at 0.5 m "
            f"pixels and about 4 m effective resolution. {fmt(total)} GeoTIFFs stay in Google's public "
            "Cloud Storage bucket; this catalog adds one collection per year with a STAC-GeoParquet tile "
            "index and overview maps. Google offers the data under CC BY 4.0 or ODbL 1.0, at the user's "
            "choice. This catalog applies CC BY 4.0. Read [AGENTS.md](AGENTS.md) before you query."),
        "keywords": ["buildings", "building height", "built-up area", "urbanization", "Global South",
                     "Sentinel-2", "Open Buildings", "Google"],
        "contacts": CONTACTS,
        "updated": updated,
        "links": links,
    }


CITIES = {  # the thumbnail city of each year's agent guide: name, S2 cell, lon, lat
    2016: ("Lagos", "11", 3.3792, 6.5244),
    2017: ("Nairobi", "19", 36.8219, -1.2833),
    2018: ("Dhaka", "37", 90.4125, 23.8103),
    2019: ("Jakarta", "2f", 106.8456, -6.2088),
    2020: ("Cairo", "15", 31.2357, 30.0444),
    2021: ("Mexico City", "85", -99.1332, 19.4326),
    2022: ("Ho Chi Minh City", "31", 106.6297, 10.8231),
    2023: ("São Paulo", "95", -46.6333, -23.5505),
}


def year_comparison(year, parts, all_parts):
    """Generated prose on how this year differs from the year before (or after, for 2016)."""
    ref = year - 1 if year > YEARS[0] else year + 1
    prev = {k.split("/")[1]: v for k, v in all_parts.items() if k.startswith(f"{ref}/")}
    rows, prows = sum(p["row_count"] for p in parts.values()), sum(p["row_count"] for p in prev.values())
    zones = {e for p in parts.values() for e in p["epsg"]}
    pzones = {e for p in prev.values() for e in p["epsg"]}
    delta = sorted(((parts.get(c, {}).get("row_count", 0) - prev.get(c, {}).get("row_count", 0), c)
                    for c in set(parts) | set(prev)), reverse=True)
    grew = [f"`{c}` ({d:+,})" for d, c in delta if d > 0][:3]
    shrank = [f"`{c}` ({d:+,})" for d, c in reversed(delta) if d < 0][:3]
    # Net changes per cell: a cell can gain some locations and lose others.
    lines = [f"- {fmt(rows)} GeoTIFFs against {fmt(prows)} in {ref} ({rows - prows:+,})."]
    if set(parts) - set(prev):
        lines.append("- Cells with GeoTIFFs this year and none in " + str(ref) + ": "
                     + ", ".join(f"`{c}`" for c in sorted(set(parts) - set(prev))) + ".")
    if set(prev) - set(parts):
        lines.append(f"- Cells with GeoTIFFs in {ref} and none this year: "
                     + ", ".join(f"`{c}`" for c in sorted(set(prev) - set(parts))) + ".")
    if zones - pzones:
        lines.append(f"- UTM zones new against {ref}: " + ", ".join(f"EPSG:{e}" for e in sorted(zones - pzones)) + ".")
    if pzones - zones:
        lines.append(f"- UTM zones of {ref} absent this year: " + ", ".join(f"EPSG:{e}" for e in sorted(pzones - zones)) + ".")
    if grew:
        lines.append("- Largest net increases in GeoTIFFs per cell: " + ", ".join(grew) + ".")
    if shrank:
        lines.append("- Largest net decreases: " + ", ".join(shrank) + ".")
    return ref, "\n".join(lines)


def collection_readme(year, coll_doc, parts, all_parts):
    coll = collection_id(year)
    other = 2023 if year == 2016 else 2016
    rows = coll_doc["table:row_count"]
    nbytes = sum(p["bytes"] for p in parts.values())
    faces = {}
    for c, p in parts.items():
        faces.setdefault(face_of(c), []).append((c, p))
    face_rows = "\n".join(
        f"| [{f}]({BROWSER}/{coll}/face-{f}/catalog.json) | {FACES[f].split(': ')[1]} | {len(v)} | "
        f"{fmt(sum(p['row_count'] for _, p in v))} | [README](face-{f}/README.md) |"
        for f, v in sorted(faces.items()))
    t0 = coll_doc["extent"]["temporal"]["interval"][0]
    ref, comparison = year_comparison(year, parts, all_parts)
    city, cell, lon, lat = CITIES[year]
    biggest = max(parts.items(), key=lambda kv: kv[1]["row_count"])
    limits = []
    if year in (2016, 2017):
        limits.append(f"Google lists fewer Sentinel-2 timeframes for 2016 and 2017 as a cause of "
                      f"temporal instability, so {year} is less stable than later years.")
    missing = sorted({e for k, v in all_parts.items() for e in v["epsg"]}
                     - {e for p in parts.values() for e in p["epsg"]})
    if missing:
        limits.append(f"UTM zones that other years have and {year} lacks: "
                      + ", ".join(f"EPSG:{e}" for e in missing) + ".")
    if year == 2016:
        limits.append("Its change map is 2023 minus 2016, the same picture as 2023's.")
    else:
        limits.append(f"Its change map is {year} minus 2016, so year-to-year jitter in either year shows up in it.")
    limit_lines = "\n".join(f"- {t}" for t in limits)
    return f"""# Google Open Buildings 2.5D Temporal, {year}

{nav_line(f"{coll}/collection.json")}

{coll_doc['description']}

| | |
|---|---|
| GeoTIFFs | {fmt(rows)}, {nbytes / 1e12:.2f} TB in Google's bucket, linked in place |
| Raster date | {year}-06-30 |
| Sentinel-2 imagery window | {t0[0][:10]} to {t0[1][:10]} |
| Index partitions | {len(parts)}; the largest is cell `{biggest[0]}` with {fmt(biggest[1]['row_count'])} GeoTIFFs |
| UTM zones | {len(coll_doc['summaries']['proj:code'])} |
| Licence | [CC BY 4.0]({CC_BY}), applied by this catalog; Google also offers [ODbL 1.0]({ODBL}) |

## {year} against {ref}

{comparison}

## Quickstart

The five largest partitions of {year}, from the partition items:

```sql
SELECT "obt:s2_cell", "table:row_count" AS geotiffs, round("obt:upstream_bytes" / 1e12, 3) AS terabytes
FROM read_parquet('{S3_BASE}/{coll}/items.parquet')
ORDER BY geotiffs DESC
LIMIT 5;
```

To read pixels, find the GeoTIFFs under a point in the cell's partition, here central {city} in cell
`{cell}`. Tiles overlap, so more than one may match: take the first by `id` for a repeatable read,
then read a window with the recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes):

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href
FROM read_parquet('{S3_BASE}/{coll}/index/s2_cell={cell}/items.parquet')
WHERE ST_Contains(geometry, ST_Point({lon}, {lat}))
ORDER BY id;
```

## Schema

One index row per GeoTIFF, as a STAC item: `id` (`<directory>-<file>`), `geometry` (the tile's
square in OGC:CRS84), `datetime`, the imagery window, `proj:code`, `proj:shape` and
`proj:transform`, `obt:location` (the same square in every year), `obt:s2_cell`, `obt:manifest`, and
`assets.data` with the GeoTIFF's URL, size, MD5 and band list. `table:columns` in
[collection.json](collection.json) describes every column, and the catalog's
[AGENTS.md](../AGENTS.md#what-this-is) the three bands, their units and nodata.

## Partitions by S2 face

The regions are approximate: an S2 face is a cube face, not a continent.

| Face | Region | Cells | GeoTIFFs | Docs |
|---|---|---|---|---|
{face_rows}

## Maps

Three styles over a light grey basemap, legends in the [catalog README](../README.md#maps):
buildings per km² (`styles/density.json`, the default), the change against {other}
(`styles/change.json`, {f'this year minus {other}' if year != 2016 else f'{other} minus this year'}), and
built volume per m² of ground (`styles/volume.json`).

## Known limitations

{limit_lines}
- The catalog-wide quirks (masking, uncalibrated presence, counts, height accuracy, not strict COGs)
  are in the catalog's [AGENTS.md](../AGENTS.md#quirks-a-query-will-hit).

Provenance, citation and contact are in the [catalog README](../README.md).
"""


def maps_section():
    """The legends of the three styles, for the root README's generated Maps section."""
    return f"""<!-- generated: maps (tools/make_catalog.py) -->
## Maps

Each year has three overview COGs at about 1.2 km, built from each GeoTIFF's 13 px internal overview,
and a style for each.

**Buildings per km²** (`overview.tif`, the default style): the building_fractional_count band summed
per km², a proxy for buildings per km² (see [AGENTS.md](AGENTS.md#quirks-a-query-will-hit)).

| Sum per km² | Colour |
|---|---|
{ramp_words()}

**Change against 2016** (`change.tif`): that sum minus the 2016 sum (for 2016, 2023 minus 2016).

| Change per km² | Colour |
|---|---|
{change_words()}

**Built volume per m² of ground** (`volume.tif`): the building_height band averaged over every
pixel, unmasked. Height was 0 off buildings in every tile this mirror sampled (Google does not say
so), so this estimates m³ of building per m² of ground.

| m³ per m² | Colour |
|---|---|
{volume_words()}
<!-- /generated: maps -->"""


def write_root_readme_maps():
    path = os.path.join(CATALOG, "README.md")
    text = open(path).read()
    start, end = "<!-- generated: maps", "<!-- /generated: maps -->"
    if start not in text:
        raise SystemExit("catalog/README.md has no generated maps section to fill")
    a = text.index(start)
    b = text.index(end) + len(end)
    write_text(path, text[:a] + maps_section() + text[b:])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=os.path.join(ROOT, "..", f"{SLUG}-work", "publish"))
    ap.add_argument("--without-thumbnail", action="store_true")
    ap.add_argument("--upstream", default=os.path.join(HERE, "upstream.json"),
                    help="the probe to take manifest checksums from (the sync passes its candidate)")
    a = ap.parse_args()
    stats = json.load(open(os.path.join(HERE, "stats.json")))
    upstream = json.load(open(a.upstream))
    import stac_geoparquet.arrow as sga

    years_rows = {}
    newest = ""
    for year in YEARS:
        coll = collection_id(year)
        parts = {k.split("/")[1]: v for k, v in stats["partitions"].items() if k.startswith(f"{year}/")}
        if not parts:
            raise SystemExit(f"stats.json has no partitions for {year}")
        cdir = os.path.join(CATALOG, coll)
        # Generated subtrees are rebuilt from scratch so a removed cell disappears.
        for name in os.listdir(cdir) if os.path.isdir(cdir) else []:
            if name.startswith("face-"):
                shutil.rmtree(os.path.join(cdir, name))
        by_face = {}
        for cell, p in sorted(parts.items()):
            face, iid, item = partition_item(year, cell, p, upstream)
            by_face.setdefault(face, []).append((iid, item))
            write_json(os.path.join(cdir, face, iid, f"{iid}.json"), item)
        for face, items in sorted(by_face.items()):
            f = int(face.split("-")[1])
            write_json(os.path.join(cdir, face, "catalog.json"), face_catalog(year, f, items))
            readme, agents = face_docs(year, f, items)
            write_text(os.path.join(cdir, face, "README.md"), readme)
            write_text(os.path.join(cdir, face, "AGENTS.md"), agents)
        # Collection-level STAC-GeoParquet of the partition items. Hrefs are made absolute
        # so the table works away from the tree.
        rows = []
        for _, items in sorted(by_face.items()):
            for iid, it in items:
                it = json.loads(json.dumps(it))
                it["assets"]["data"]["href"] = f"{PUBLIC_BASE}/{coll}/index/s2_cell={it['properties']['obt:s2_cell']}/items.parquet"
                it["links"] = [{"rel": "collection", "href": f"{PUBLIC_BASE}/{coll}/collection.json",
                                "type": "application/json"}]
                rows.append(it)
        ipath = os.path.join(a.data_dir, coll, "items.parquet")
        os.makedirs(os.path.dirname(ipath), exist_ok=True)
        sga.to_parquet(sga.parse_stac_items_to_arrow(rows), ipath + ".tmp", compression="zstd")
        os.replace(ipath + ".tmp", ipath)
        ov = dict(stats["overviews"][str(year)])
        ov["items"] = file_fields(ipath)
        # A collection changed when any partition or its overviews last did.
        updated = max([p["updated"] for p in parts.values()] + [ov["updated"]])
        thumb = not a.without_thumbnail and os.path.exists(os.path.join(cdir, "thumbnail.png"))
        other = 2023 if year == 2016 else 2016
        other_parts = {k.split("/")[1]: v for k, v in stats["partitions"].items()
                       if k.startswith(f"{other}/")}
        doc = collection_doc(year, parts, ov, updated, thumb, other_parts)
        for key, rel in (("style-density", "styles/density.json"), ("style-change", "styles/change.json"),
                         ("style-volume", "styles/volume.json")):
            path = os.path.join(cdir, rel)
            write_json(path, style_doc(year, key.split("-")[1]))
            doc["assets"][key].update(file_fields(path))
        if thumb:
            doc["assets"]["thumbnail"].update(file_fields(os.path.join(cdir, "thumbnail.png")))
        write_json(os.path.join(cdir, "collection.json"), doc)
        write_text(os.path.join(cdir, "README.md"), collection_readme(year, doc, parts, stats["partitions"]))
        years_rows[year] = doc["table:row_count"]
        newest = max(newest, updated)
        print(f"{coll}: {len(parts)} partitions, {fmt(doc['table:row_count'])} rows", flush=True)
    write_json(os.path.join(CATALOG, "catalog.json"), root_catalog(years_rows, newest))
    write_root_readme_maps()


if __name__ == "__main__":
    main()
