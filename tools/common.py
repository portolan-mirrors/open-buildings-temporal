"""Names and constants shared by the build, the catalog generator and the sync."""

BUCKET = "open-buildings-temporal-data"
BUCKET_HTTPS = f"https://storage.googleapis.com/{BUCKET}/"
BUCKET_GS = f"gs://{BUCKET}/"
VERSION_PREFIX = "v1/"
SLUG = "open-buildings-temporal"
PUBLIC_BASE = f"https://data.source.coop/portolan-mirrors/{SLUG}"
S3_BASE = f"s3://us-west-2.opendata.source.coop/portolan-mirrors/{SLUG}"
HUMAN_BASE = f"https://source.coop/portolan-mirrors/{SLUG}"
YEARS = tuple(range(2016, 2024))
BANDS = ("building_fractional_count", "building_height", "building_presence")
NODATA = -99.0

PROJ_EXT = "https://stac-extensions.github.io/projection/v2.0.0/schema.json"
FILE_EXT = "https://stac-extensions.github.io/file/v2.1.0/schema.json"
ALT_EXT = "https://stac-extensions.github.io/alternate-assets/v1.2.0/schema.json"
RASTER_EXT = "https://stac-extensions.github.io/raster/v2.0.0/schema.json"


def md5_multihash(b64: str) -> str:
    """Cloud Storage's base64 md5Hash as a multihash: varint code 0xd5 (`d501`), length 16 (`10`)."""
    import base64
    digest = base64.b64decode(b64)
    if len(digest) != 16:
        raise ValueError(f"not an MD5: {b64}")
    return "d50110" + digest.hex()


def collection_id(year: int) -> str:
    return f"{SLUG}-{year}"


def item_id(path: str) -> str:
    """`v1/geotiffs/00afc_2016_06_30/tile_X.tif` -> `00afc_2016_06_30-tile_X`.

    The tile name alone is a location id that repeats every year, and in 2023
    seven locations have two files under two directories, so the directory is
    part of the id.
    """
    d, f = path.split("/")[-2:]
    return f"{d}-{f[:-4]}"


def tile_extensions():
    return [PROJ_EXT, FILE_EXT, ALT_EXT, RASTER_EXT]


def face_of(token):
    """The S2 cube face (0 to 5) of an S2 cell token: the top three bits of its id."""
    return int(token.ljust(16, "0"), 16) >> 61


# The overview COGs of each collection, drawn by tools/make_overview.py visual.
OVERVIEWS = ("overview.tif", "change.tif", "volume.tif")
