"""Render each collection's framed 3:2 thumbnail from its overview COG.

usage: render_thumbnail.py DATA_DIR [--years 2016,...]

The frame is 1024 x 683 px in Web Mercator, centred on the year's region in
make_catalog.THUMB_FRAMES, over the Esri World Light Gray canvas. The
overview's RGBA is warped nearest-neighbour into the frame and composited by
its alpha. A render fails when under 10 % of the frame is coloured, or when
the basemap is blank, and the previous thumbnail stays.
"""

import argparse
import io
import math
import os
import sys
import urllib.request

import numpy as np
import rasterio
from PIL import Image
from rasterio.transform import Affine, from_bounds
from rasterio.warp import Resampling, reproject

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import YEARS, collection_id  # noqa: E402
from make_catalog import CATALOG, THUMB_FRAMES  # noqa: E402

W, H = 1024, 683
R = 6378137.0
MIN_COVER = 0.10
TILES = ("https://services.arcgisonline.com/ArcGIS/rest/services/Canvas/"
         "World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}")
HALF = math.pi * R


def basemap(bounds):
    """The basemap for bounds at the zoom whose resolution is nearest the frame's, warped to the frame."""
    x0, y0, x1, y1 = bounds
    z = max(0, min(15, round(math.log2(2 * HALF / ((x1 - x0) / W) / 256))))
    n = 2 ** z
    size = 2 * HALF / n
    tx0, tx1 = int((x0 + HALF) // size), int((x1 + HALF) // size)
    ty0, ty1 = int((HALF - y1) // size), int((HALF - y0) // size)
    mosaic = Image.new("RGB", ((tx1 - tx0 + 1) * 256, (ty1 - ty0 + 1) * 256))
    for tx in range(tx0, tx1 + 1):
        for ty in range(ty0, ty1 + 1):
            req = urllib.request.Request(TILES.format(z=z, x=tx % n, y=ty),
                                         headers={"User-Agent": "portolan-mirror-thumbnail"})
            with urllib.request.urlopen(req, timeout=60) as r:
                tile = Image.open(io.BytesIO(r.read())).convert("RGB")
            mosaic.paste(tile, ((tx - tx0) * 256, (ty - ty0) * 256))
    src = np.moveaxis(np.asarray(mosaic), -1, 0)
    src_t = Affine(size / 256, 0, -HALF + tx0 * size, 0, -size / 256, HALF - ty0 * size)
    out = np.zeros((3, H, W), dtype=np.uint8)
    for i in range(3):
        reproject(src[i], out[i], src_transform=src_t, src_crs="EPSG:3857",
                  dst_transform=from_bounds(*bounds, W, H), dst_crs="EPSG:3857",
                  resampling=Resampling.bilinear)
    return out


def frame_bounds(lon, lat, width_deg):
    cx = R * math.radians(lon)
    cy = R * math.log(math.tan(math.pi / 4 + math.radians(lat) / 2))
    hw = R * math.radians(width_deg) / 2
    hh = hw * H / W
    return cx - hw, cy - hh, cx + hw, cy + hh


def warp_into(src, bands, dst_transform, resampling):
    out = np.zeros((len(bands), H, W), dtype=np.uint8)
    for i, b in enumerate(bands):
        reproject(rasterio.band(src, b), out[i], dst_transform=dst_transform, dst_crs="EPSG:3857",
                  resampling=resampling)
    return out


def render(data_dir, year):
    lon, lat, width, _ = THUMB_FRAMES[year]
    b = frame_bounds(lon, lat, width)
    t = from_bounds(*b, W, H)
    base = basemap(b)
    if base.std() < 2:
        raise RuntimeError("basemap came back blank")
    with rasterio.open(os.path.join(data_dir, collection_id(year), "overview.tif")) as ov:
        rgba = warp_into(ov, (1, 2, 3, 4), t, Resampling.nearest)
    a = rgba[3:4].astype(np.float32) / 255.0
    img = (base * (1 - a) + rgba[:3] * a).round().astype(np.uint8)
    cover = float((rgba[3] > 0).mean())
    if cover < MIN_COVER:
        raise RuntimeError(f"only {cover:.0%} of the frame is coloured")
    dest = os.path.join(CATALOG, collection_id(year), "thumbnail.png")
    os.makedirs(os.path.dirname(dest), exist_ok=True)  # a first build renders before make_catalog
    Image.fromarray(np.moveaxis(img, 0, -1)).save(dest + ".tmp.png", optimize=True)
    os.replace(dest + ".tmp.png", dest)
    print(f"{year}: {cover:.0%} of the frame coloured -> {dest}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("data_dir")
    ap.add_argument("--years", default="")
    a = ap.parse_args()
    years = [int(y) for y in a.years.split(",")] if a.years else list(YEARS)
    failed = []
    for y in years:
        try:
            render(a.data_dir, y)
        except Exception as e:  # keep the previous image
            print(f"{y}: thumbnail not rendered ({e}); the previous one stays", file=sys.stderr)
            failed.append(y)
    if failed and os.environ.get("THUMBNAIL_STRICT") == "1":
        raise SystemExit(f"thumbnails failed for {failed}")


if __name__ == "__main__":
    main()
