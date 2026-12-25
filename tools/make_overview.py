"""Mosaic one year's tiles into a float overview, then an 8-bit RGBA overview COG.

usage: make_overview.py float TILES.parquet OV_DIR YEAR BUILD_DIR
       make_overview.py visual BUILD_DIR YEAR PUBLISH_DIR

OV_DIR holds tools/read_overviews.py's output: each tile's 13 x 13 px internal
overview (about 962 m pixels), as the publisher wrote it. Each tile is
reprojected, nearest neighbour, from its UTM zone into a Web Mercator grid at
zoom 7 (about 1.22 km at the equator) aligned to the 256 px web tiles. Where
tiles overlap, the later tile in path order wins. Nodata (-99) stays empty.

`float` writes BUILD_DIR/overview-float/<year>.tif (3 bands, float32, kept
on the build machine). Every year shares one grid, the extent of all tiles of
all years, so years can be compared pixel by pixel.

`visual` writes two 8-bit RGBA COGs to PUBLISH_DIR/<collection>/:
overview.tif, the fractional count summed per km^2 (the mean over the pixel
times 4,000,000 half-metre pixels per km^2) on a fixed sequential ramp, and
change.tif, that sum minus the same sum for the comparison year (2016, or
2023 for the 2016 collection) on a diverging ramp. Alpha is 0 where there is
no data, below the first break, or (change) where the change is small.
"""

import os
import sys

import numpy as np
import pyarrow.parquet as pq
import rasterio
from pyproj import Transformer
from rasterio.enums import ColorInterp
from rasterio.transform import Affine

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import BANDS, collection_id  # noqa: E402
from ramp import CHANGE_RAMP, DENSITY_RAMP, colorize, colorize_change  # noqa: E402

HALF = 20037508.342789244
ZOOM = 7
RES = 2 * HALF / (256 * 2 ** ZOOM)
LEVEL_PX = 13
TILE_M = 12500.0
PIXELS_PER_KM2 = 4_000_000  # 0.5 m pixels


def grid_for(bounds):
    """Pixel grid snapped to the zoom-7 web tiles that cover bounds (EPSG:3857)."""
    x0, y0, x1, y1 = bounds
    step = 256 * RES
    gx0 = -HALF + np.floor((x0 + HALF) / step) * step
    gx1 = -HALF + np.ceil((x1 + HALF) / step) * step
    gy1 = HALF - np.floor((HALF - y1) / step) * step
    gy0 = HALF - np.ceil((HALF - y0) / step) * step
    w = int(round((gx1 - gx0) / RES))
    h = int(round((gy1 - gy0) / RES))
    return Affine(RES, 0, gx0, 0, -RES, gy1), w, h


def common_grid(tiles):
    """The zoom-7 grid over the tile corners of every year, in EPSG:3857."""
    t = pq.read_table(tiles, columns=["epsg", "x0", "y0"]).to_pandas().drop_duplicates()
    boxes = []
    for epsg, g in t.groupby("epsg"):
        tr = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:3857", always_xy=True)
        xs = np.concatenate([g.x0, g.x0 + TILE_M, g.x0, g.x0 + TILE_M])
        ys = np.concatenate([g.y0, g.y0, g.y0 - TILE_M, g.y0 - TILE_M])
        cx, cy = tr.transform(xs, ys)
        boxes.append((cx.min(), cy.min(), cx.max(), cy.max()))
    b = np.array(boxes)
    return grid_for((b[:, 0].min(), b[:, 1].min(), b[:, 2].max(), b[:, 3].max()))


def mosaic(tiles, ov_dir, year, build):
    year = int(year)
    transform, W, H = common_grid(tiles)
    t = pq.read_table(tiles, columns=["path", "manifest", "year", "epsg", "x0", "y0", "res", "width"],
                      filters=[("year", "=", year)]).to_pandas()
    assert (t.width * t.res == TILE_M).all()
    print(f"{year}: grid {W} x {H} at {RES:.1f} m", flush=True)
    out = np.full((3, H, W), np.nan, dtype=np.float32)
    px = TILE_M / LEVEL_PX
    for man, g in t.groupby("manifest", sort=True):
        arr = np.load(os.path.join(ov_dir, man + ".npy"))
        if arr.shape != (len(g), 3, LEVEL_PX, LEVEL_PX):
            raise SystemExit(f"{man}: overview shape {arr.shape} for {len(g)} tiles")
        epsg = int(g.epsg.iloc[0])
        fwd = Transformer.from_crs(f"EPSG:{epsg}", "EPSG:3857", always_xy=True)
        inv = Transformer.from_crs("EPSG:3857", f"EPSG:{epsg}", always_xy=True)
        x0 = g.x0.to_numpy()
        y0 = g.y0.to_numpy()
        n = len(g)
        cx, cy = fwd.transform(np.concatenate([x0, x0 + TILE_M, x0, x0 + TILE_M]),
                               np.concatenate([y0, y0, y0 - TILE_M, y0 - TILE_M]))
        cx = cx.reshape(4, n)
        cy = cy.reshape(4, n)
        c0 = np.floor((cx.min(0) - transform.c) / RES).astype(int)
        c1 = np.ceil((cx.max(0) - transform.c) / RES).astype(int)
        r0 = np.floor((transform.f - cy.max(0)) / RES).astype(int)
        r1 = np.ceil((transform.f - cy.min(0)) / RES).astype(int)
        ti, rr, cc = [], [], []
        for k in range(n):
            r, col = np.mgrid[r0[k]:r1[k], c0[k]:c1[k]]
            ti.append(np.full(r.size, k))
            rr.append(r.ravel())
            cc.append(col.ravel())
        ti = np.concatenate(ti)
        rr = np.concatenate(rr)
        cc = np.concatenate(cc)
        ux, uy = inv.transform(transform.c + (cc + 0.5) * RES, transform.f - (rr + 0.5) * RES)
        sc = np.floor((ux - x0[ti]) / px).astype(int)
        sr = np.floor((y0[ti] - uy) / px).astype(int)
        ok = (sc >= 0) & (sc < LEVEL_PX) & (sr >= 0) & (sr < LEVEL_PX) & \
             (rr >= 0) & (rr < H) & (cc >= 0) & (cc < W)
        ti, rr, cc, sr, sc = ti[ok], rr[ok], cc[ok], sr[ok], sc[ok]
        vals = arr[ti, :, sr, sc]  # (m, 3)
        good = (vals != -99.0).all(axis=1)
        out[:, rr[good], cc[good]] = vals[good].T
    os.makedirs(os.path.join(build, "overview-float"), exist_ok=True)
    fpath = os.path.join(build, "overview-float", f"{year}.tif")
    prof = dict(driver="GTiff", width=W, height=H, count=3, dtype="float32", crs="EPSG:3857",
                transform=transform, nodata=np.nan, tiled=True, blockxsize=512, blockysize=512,
                compress="deflate", predictor=3, BIGTIFF="IF_SAFER")
    with rasterio.open(fpath + ".tmp", "w", **prof) as dst:
        dst.write(out)
        for i, name in enumerate(BANDS, 1):
            dst.set_band_description(i, name)
    os.replace(fpath + ".tmp", fpath)
    print(f"{year}: {int(np.isfinite(out[0]).sum())} px with data -> {fpath}", flush=True)


def comparison_year(year):
    return 2023 if year == 2016 else 2016


def read_density(build, year):
    with rasterio.open(os.path.join(build, "overview-float", f"{year}.tif")) as src:
        return src.read(1) * PIXELS_PER_KM2, src.transform, src.width, src.height


def write_rgba(dest, rgba, transform):
    _, h, w = rgba.shape
    tmp = dest + ".tmp.tif"
    with rasterio.open(tmp, "w", driver="COG", width=w, height=h, count=4, dtype="uint8",
                       crs="EPSG:3857", transform=transform, compress="deflate",
                       overview_resampling="nearest", blocksize=256, BIGTIFF="IF_SAFER") as dst:
        dst.write(rgba)
        dst.colorinterp = [ColorInterp.red, ColorInterp.green, ColorInterp.blue, ColorInterp.alpha]
    os.replace(tmp, dest)


def visual(build, year, publish):
    year = int(year)
    density, transform, _, _ = read_density(build, year)
    other, transform2, _, _ = read_density(build, comparison_year(year))
    if transform != transform2:
        raise SystemExit("the two years are on different grids; rerun `float` for both")
    coll = collection_id(year)
    os.makedirs(os.path.join(publish, coll), exist_ok=True)
    write_rgba(os.path.join(publish, coll, "overview.tif"), colorize(density, DENSITY_RAMP), transform)
    change = density - other if year != 2016 else other - density
    write_rgba(os.path.join(publish, coll, "change.tif"), colorize_change(change, CHANGE_RAMP), transform)
    v = density[np.isfinite(density)]
    print(f"{year}: density p50/p90/p99/max {np.percentile(v, 50):.1f}/{np.percentile(v, 90):.1f}/"
          f"{np.percentile(v, 99):.1f}/{v.max():.1f}", flush=True)


if __name__ == "__main__":
    mode, *rest = sys.argv[1:]
    {"float": mosaic, "visual": visual}[mode](*rest)
