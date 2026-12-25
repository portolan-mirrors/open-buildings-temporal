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

if fails:
    print("\n".join(f"error  {f}" for f in fails))
    raise SystemExit(1)
print("OK: mosaic overlap rule, cache fingerprint and shared grid")
