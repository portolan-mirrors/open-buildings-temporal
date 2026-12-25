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
    SLUG, YEARS, collection_id,
)
from bands import bands_json  # noqa: E402
from ramp import CHANGE_RAMP, DENSITY_RAMP  # noqa: E402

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
    5: "centred on the South Pole: the southern tips of South America and Africa",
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

def face_of(token):
    return int(token.ljust(16, "0"), 16) >> 61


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


def style_doc(year, which):
    coll = collection_id(year)
    if which == "density":
        name = f"Open Buildings Temporal {year}: buildings per km²"
        desc = ("The building_fractional_count band summed per km², from the overview COG, on a "
                "sequential ramp from 1 to more than 3,000. Transparent where there is no data or the "
                "sum is below 1. Needs maplibre-cog-protocol for cog:// sources.")
        src = f"cog://{PUBLIC_BASE}/{coll}/overview.tif"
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
        "metadata": {"portolan:description": desc},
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
        f"{len(parts)} partitions, one per S2 level-2 cell, and two overview COGs at about 1.2 km. "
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
    links = [
        {"rel": "root", "href": "../../catalog.json", "type": "application/json"},
        {"rel": "parent", "href": "../collection.json", "type": "application/json"},
        {"rel": "describedby", "href": "./README.md", "type": "text/markdown", "title": "Face README"},
        {"rel": "agents", "href": "./AGENTS.md", "type": "text/markdown", "title": "Face agent guide"},
    ]
    for iid, it in items:
        links.append({"rel": "item", "href": f"./{iid}/{iid}.json", "type": "application/geo+json",
                      "title": it["properties"]["title"]})
    return {
        "type": "Catalog",
        "stac_version": "1.1.0",
        "stac_extensions": [PORTOLAN_EXT],
        "id": f"{coll}-face-{face}",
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


def collection_readme(year, coll_doc, parts):
    other = 2023 if year == 2016 else 2016
    rows = coll_doc["table:row_count"]
    nbytes = sum(p["bytes"] for p in parts.values())
    faces = {}
    for c, p in parts.items():
        faces.setdefault(face_of(c), []).append((c, p))
    face_rows = "\n".join(
        f"| {f} | {FACES[f].split(': ')[1]} | {len(v)} | {fmt(sum(p['row_count'] for _, p in v))} |"
        for f, v in sorted(faces.items()))
    t0 = coll_doc["extent"]["temporal"]["interval"][0]
    return f"""# Google Open Buildings 2.5D Temporal, {year}

{coll_doc['description']}

| | |
|---|---|
| GeoTIFFs | {fmt(rows)}, {nbytes / 1e12:.2f} TB, linked in place |
| Raster date | {year}-06-30 |
| Sentinel-2 imagery window | {t0[0][:10]} to {t0[1][:10]} |
| Index partitions | {len(parts)} (`index/s2_cell=<token>/items.parquet`) |
| UTM zones | {len(coll_doc['summaries']['proj:code'])} |
| Licence | [CC BY 4.0]({CC_BY}), applied by this catalog; Google also offers [ODbL 1.0]({ODBL}) |

## Partitions by S2 face

The regions are approximate: an S2 face is a cube face, not a continent, so check a cell's
geometry before you rely on the label.

| Face | Region | Cells | GeoTIFFs |
|---|---|---|---|
{face_rows}

## Licence

Google shares the data under both [CC BY 4.0]({CC_BY}) and the [ODbL 1.0]({ODBL}), and each user picks
one. This catalog applies CC BY 4.0. If you need the ODbL instead, for example to combine the data with
OpenStreetMap, you can take the same files under it from Google. Attribute as: {ATTRIBUTION}

Google's dataset page adds a liability disclaimer: the licensors are not liable for any damages from
use of the material. Read it on the [dataset page]({SITE}).

## Maps

The default style draws `overview.tif`: the building_fractional_count band summed per km², a proxy for
buildings per km² (see [AGENTS.md](AGENTS.md) for why it is a proxy).

| Sum per km² | Colour |
|---|---|
{ramp_words()}

The second style draws `change.tif`, {f'this year minus {other}' if year != 2016 else f'{other} minus this year'}, per km²:

| Change per km² | Colour |
|---|---|
{change_words()}

## Provenance

Source: Google's public bucket `gs://open-buildings-temporal-data/v1/` ([Cloud console]({CONSOLE})),
anonymous and not requester-pays. The tile index is built from Google's {len(coll_doc['summaries']['proj:code'])}-zone
set of Earth Engine ingestion manifests for {year} (`v1/manifests/*_{year}_06_30.json`), joined to the
bucket listing for each file's size and MD5. Every tile in a manifest is in the bucket and every
GeoTIFF in the bucket is in exactly one manifest; the build fails otherwise. Overviews come from each
GeoTIFF's own 13 px internal overview, read with two small range requests per file. Nothing is
resampled from full resolution. The scripts are in the [source repository]({REPO}).

The GeoTIFFs are tiled (512 px blocks), DEFLATE-compressed, with 14 internal overviews, but
`rio cogeo validate` rejects them because the overviews are stored smallest first. GDAL and rasterio
read them over HTTP with range requests all the same. See [AGENTS.md](AGENTS.md).

## Citation

W. Sirko, E. A. Brempong, J. T. C. Marcos, A. Annkah, A. Korme, M. A. Hassen, K. Sapkota, T. Shekel,
A. Diack, S. Nevo, J. Hickey, J. Quinn. [High-Resolution Building and Road Detection from
Sentinel-2]({PAPER}), 2023.

## Contact

This mirror: {CONTACT}, [issues]({REPO}/issues). The data: Google's Open Buildings team, through the
[dataset page]({SITE}).
"""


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
        for key, rel in (("style-density", "styles/density.json"), ("style-change", "styles/change.json")):
            path = os.path.join(cdir, rel)
            write_json(path, style_doc(year, key.split("-")[1]))
            doc["assets"][key].update(file_fields(path))
        if thumb:
            doc["assets"]["thumbnail"].update(file_fields(os.path.join(cdir, "thumbnail.png")))
        write_json(os.path.join(cdir, "collection.json"), doc)
        write_text(os.path.join(cdir, "README.md"), collection_readme(year, doc, parts))
        years_rows[year] = doc["table:row_count"]
        newest = max(newest, updated)
        print(f"{coll}: {len(parts)} partitions, {fmt(doc['table:row_count'])} rows", flush=True)
    write_json(os.path.join(CATALOG, "catalog.json"), root_catalog(years_rows, newest))


if __name__ == "__main__":
    main()
