# COG validation of the publisher's GeoTIFFs

Run by `tools/validate_cogs.py` on 2026-12-25, with rio-cogeo, on one GeoTIFF per year.

| Year | GeoTIFF | Result |
|---|---|---|
| 2016 | `v1/geotiffs/00824_2016_06_30/tile_4Z3ldvsJYTI.tif` | not a valid COG: Overviews should be sorted |
| 2017 | `v1/geotiffs/00824_2017_06_30/tile_3R_Zv1Dd-Gc.tif` | not a valid COG: Overviews should be sorted |
| 2018 | `v1/geotiffs/00824_2018_06_30/tile_3R_Zv1Dd-Gc.tif` | not a valid COG: Overviews should be sorted |
| 2019 | `v1/geotiffs/00824_2019_06_30/tile_3R_Zv1Dd-Gc.tif` | not a valid COG: Overviews should be sorted |
| 2020 | `v1/geotiffs/00824_2020_06_30/tile_3R_Zv1Dd-Gc.tif` | not a valid COG: Overviews should be sorted |
| 2021 | `v1/geotiffs/00824_2021_06_30/tile_3R_Zv1Dd-Gc.tif` | not a valid COG: Overviews should be sorted |
| 2022 | `v1/geotiffs/00824_2022_06_30/tile_3R_Zv1Dd-Gc.tif` | not a valid COG: Overviews should be sorted |
| 2023 | `v1/geotiffs/00824_2023_06_30/tile_3R_Zv1Dd-Gc.tif` | not a valid COG: Overviews should be sorted |

Every failure is the same one: the 14 internal overviews are stored smallest first,
and the COG layout puts the largest first. The files are tiled (512 x 512),
DEFLATE-compressed with the floating-point predictor, and their IFDs sit at the start
of the file, so GDAL and rasterio read windows and overview levels over HTTP with
range requests. A strict COG copy of all 160.6 TB is out of scope for this mirror.
