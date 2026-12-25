#!/usr/bin/env python3
"""tools/make_overview.py's mosaic rules, offline, on synthetic overviews.

- Overlaps go to the tile with the greater path, whatever order the
  manifests and rows come in, and nodata never replaces a valid sample.
- A cached array is used only when its fingerprint matches the tiles
  (paths, order and generations).
- A partial build that reaches beyond the recorded grid fails.

Run: python3 tests/test_make_overview.py
"""
import contextlib
import io
import os
import shutil
import sys
import tempfile
from pathlib import Path

import numpy as np
import pyarrow as pa
import pyarrow.parquet as pq
import rasterio

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import make_overview  # noqa: E402
from tiff_overview import overview_fingerprint  # noqa: E402

fails = []
X0, Y0 = 250000.0, 9875000.0  # EPSG:32737, near Nairobi
N = make_overview.LEVEL_PX


def check(name, cond):
    if not cond:
        fails.append(name)


def write_case(tmp, manifests):
    """manifests: {name: [(path, generation, x0, y0, value, nodata_corner)]}."""
    rows = {k: [] for k in ("path", "manifest", "year", "epsg", "x0", "y0", "res", "width", "generation")}
    ov = Path(tmp) / "ov"
    shutil.rmtree(ov, ignore_errors=True)
    ov.mkdir()
    for man, tiles in manifests.items():
        arrs = []
        for path, gen, x0, y0, value, corner in tiles:
            a = np.full((3, N, N), value, dtype=np.float32)
            if corner:
                a[:, : N // 2, : N // 2] = -99.0
            arrs.append(a)
            for k, v in (("path", path), ("manifest", man), ("year", 2019), ("epsg", 32737), ("x0", x0),
                         ("y0", y0), ("res", 0.5), ("width", 25000), ("generation", gen)):
                rows[k].append(v)
        fp = overview_fingerprint([t[0] for t in tiles], [t[1] for t in tiles], make_overview.LEVEL)
        np.save(ov / f"{man}.{fp}.npy", np.stack(arrs))
    tiles = Path(tmp) / "tiles.parquet"
    pq.write_table(pa.table(rows), tiles)
    return tiles, ov


def mosaic(tmp, tiles, ov):
    build = Path(tmp) / "build"
    with contextlib.redirect_stdout(io.StringIO()):
        make_overview.mosaic(str(tiles), str(ov), 2019, str(build))
    with rasterio.open(build / "overview-float" / "2019.tif") as src:
        return src.read(1), src.transform


def centre_value(img, transform, x, y):
    """The mosaic value at a UTM point."""
    from pyproj import Transformer
    mx, my = Transformer.from_crs("EPSG:32737", "EPSG:3857", always_xy=True).transform(x, y)
    col, row = ~transform * (mx, my)
    return img[int(row), int(col)]


with tempfile.TemporaryDirectory() as tmp:
    make_overview.GRID = os.path.join(tmp, "grid.json")
    # Tile "b" (greater path) has a nodata corner (its top-left quarter);
    # tile "a" is valid everywhere.
    near_corner = (X0 + 2000, Y0 - 2000)    # inside b's nodata corner
    far_corner = (X0 + 10000, Y0 - 10000)   # where b is valid
    for order in ("a first", "b first", "same manifest, b first"):
        if order == "a first":
            m = {"m1": [("v1/geotiffs/x/a.tif", 1, X0, Y0, 1.0, False)],
                 "m2": [("v1/geotiffs/x/b.tif", 1, X0, Y0, 5.0, True)]}
        elif order == "b first":
            m = {"m1": [("v1/geotiffs/x/b.tif", 1, X0, Y0, 5.0, True)],
                 "m2": [("v1/geotiffs/x/a.tif", 1, X0, Y0, 1.0, False)]}
        else:
            m = {"m1": [("v1/geotiffs/x/b.tif", 1, X0, Y0, 5.0, True),
                        ("v1/geotiffs/x/a.tif", 1, X0, Y0, 1.0, False)]}
        tiles, ov = write_case(tmp, m)
        img, tr = mosaic(tmp, tiles, ov)
        check(f"{order}: the greater path wins", centre_value(img, tr, *far_corner) == 5.0)
        check(f"{order}: nodata never replaces a valid sample",
              centre_value(img, tr, *near_corner) == 1.0)

    # A cache read from other tiles is refused: a new generation, or reordered rows.
    tiles, ov = write_case(tmp, {"m1": [("v1/geotiffs/x/a.tif", 1, X0, Y0, 1.0, False),
                                        ("v1/geotiffs/x/b.tif", 1, X0 + 12500, Y0, 2.0, False)]})
    (good,) = list(ov.glob("m1.*.npy"))
    for name, fp in (
        ("new generation", overview_fingerprint(["v1/geotiffs/x/a.tif", "v1/geotiffs/x/b.tif"], [1, 2], 4)),
        ("reordered", overview_fingerprint(["v1/geotiffs/x/b.tif", "v1/geotiffs/x/a.tif"], [1, 1], 4)),
        ("other level", overview_fingerprint(["v1/geotiffs/x/a.tif", "v1/geotiffs/x/b.tif"], [1, 1], 5)),
    ):
        stale = ov / f"m1.{fp}.npy"
        good.rename(stale)  # only an array of other inputs is on disk
        try:
            mosaic(tmp, tiles, ov)
            check(f"stale cache ({name}) refused", False)
        except SystemExit:
            pass
        stale.rename(good)
    mosaic(tmp, tiles, ov)

    # The grid is now recorded; a tile beyond it fails the build.
    check("the grid was recorded", os.path.exists(make_overview.GRID))
    tiles, ov = write_case(tmp, {"m1": [("v1/geotiffs/x/far.tif", 1, X0 + 400000, Y0, 1.0, False)]})
    try:
        mosaic(tmp, tiles, ov)
        check("a tile beyond the shared grid fails", False)
    except SystemExit:
        pass

# read_overviews.prune: exact names only, in the literal directory.
import read_overviews  # noqa: E402
with tempfile.TemporaryDirectory() as tmp:
    d = Path(tmp) / "ov[1]"
    d.mkdir()
    keep, other = "m1." + "a" * 64 + ".npy", "m1." + "b" * 64 + ".npy"
    names = [keep, other, "m1.npy", "m1.done", "m1.backup.npy", "m10." + "c" * 64 + ".npy",
             "m1.123.tmp.npy"]
    for n in names:
        (d / n).write_text("x")
    read_overviews.prune(str(d), "m1", str(d / keep))
    left = sorted(p.name for p in d.iterdir())
    check(f"prune keeps only what it must: {left}",
          left == sorted([keep, "m1.backup.npy", "m10." + "c" * 64 + ".npy", "m1.123.tmp.npy"]))

# main_async on a cache hit: the stale files go, the hit stays, nothing downloads.
import asyncio  # noqa: E402
import types  # noqa: E402
import pandas as pd  # noqa: E402
with tempfile.TemporaryDirectory() as tmp:
    out = Path(tmp) / "ov"
    out.mkdir()
    tiles = Path(tmp) / "tiles.parquet"
    pd.DataFrame({"path": ["v1/geotiffs/d/a.tif"], "manifest": ["m1"], "year": [2019],
                  "generation": [7]}).to_parquet(tiles)
    fp = read_overviews.overview_fingerprint(["v1/geotiffs/d/a.tif"], [7], 4)
    hit = Path(read_overviews.array_path(str(out), "m1", fp))
    hit.write_bytes(b"cached")
    for n in ("m1." + "b" * 64 + ".npy", "m1.npy", "m1.done"):
        (out / n).write_text("stale")

    class NoNetwork:
        def get(self, *a, **k):
            raise AssertionError("a cache hit downloaded a tile")

    args = types.SimpleNamespace(tiles=str(tiles), out=str(out), level=4, years="", manifests="",
                                 concurrency=1, reverse=False)
    asyncio.run(read_overviews.main_async(args, session=NoNetwork()))
    left = sorted(p.name for p in out.iterdir())
    check(f"cache hit prunes stale files: {left}", left == [hit.name] and hit.read_bytes() == b"cached")

# visual(): each COG reads the right band of the right year, on its ramp.
with tempfile.TemporaryDirectory() as tmp:
    from rasterio.transform import Affine
    from ramp import CHANGE_RAMP, DENSITY_RAMP, VOLUME_RAMP
    build, publish = Path(tmp) / "build", Path(tmp) / "publish"
    (build / "overview-float").mkdir(parents=True)
    tr = Affine(1222.99245256282, 0, 0, 0, -1222.99245256282, 0)

    def float_tif(year, count, height):
        bands = np.full((3, 1, 4), np.nan, dtype=np.float32)
        bands[0, 0, :] = count
        bands[1, 0, :] = height
        bands[2, 0, :] = 0.5  # presence: never drawn
        with rasterio.open(build / "overview-float" / f"{year}.tif", "w", driver="GTiff", width=4, height=1,
                           count=3, dtype="float32", crs="EPSG:3857", transform=tr, nodata=np.nan) as dst:
            dst.write(bands)

    per = 4_000_000  # 0.5 m pixels in a km², stated here independently of the module
    # 2019 pixels: [no data, low, mid, high]
    float_tif(2019, [np.nan, 0.1 / per, 60 / per, 4000 / per], [np.nan, 0.001, 0.3, 5.0])
    float_tif(2016, [np.nan, 0.1 / per, 0.0, 4000 / per], [np.nan, 0.0, 0.0, 0.0])
    with contextlib.redirect_stdout(io.StringIO()):
        make_overview.visual(str(build), 2019, str(publish))
    dens, _ = make_overview.read_density(str(build), 2019)
    check(f"density in buildings per km²: {dens[0, 1:]}",
          np.allclose(dens[0, 1:], [0.1, 60, 4000], rtol=1e-5))

    def rgba(name):
        with rasterio.open(publish / "open-buildings-temporal-2019" / name) as src:
            check(f"{name} on the float grid", src.transform == tr and src.crs.to_epsg() == 3857)
            return src.read()[:, 0, :].T  # (4 pixels, RGBA)

    def colour(ramp, value):
        rgb = None
        for lo, c in ramp:
            if value >= lo:
                rgb = c
        return tuple(rgb) + (255,) if rgb else (0, 0, 0, 0)

    vol, den, chg = rgba("volume.tif"), rgba("overview.tif"), rgba("change.tif")
    check("volume: nodata transparent", tuple(vol[0]) == (0, 0, 0, 0))
    check("volume: below 0.01 transparent", tuple(vol[1]) == (0, 0, 0, 0))
    check("volume: 0.3 on the purple ramp, unscaled", tuple(vol[2]) == colour(VOLUME_RAMP, 0.3))
    check("volume: 5 in the top class", tuple(vol[3]) == colour(VOLUME_RAMP, 5.0))
    check("density: scaled to per km2", tuple(den[2]) == colour(DENSITY_RAMP, 60))
    check("density: below 1 transparent", tuple(den[1]) == (0, 0, 0, 0))
    want = [c for lo, c in CHANGE_RAMP if lo <= 60][-1]
    check("change: this year minus 2016", tuple(chg[2]) == tuple(want) + (255,))
    check("change: no change transparent", tuple(chg[3]) == (0, 0, 0, 0))

if fails:
    print("\n".join(f"error  {f}" for f in fails))
    raise SystemExit(1)
print("OK: mosaic overlap rule, cache fingerprint, shared grid, and the three visual COGs")
