# Google Open Buildings 2.5D Temporal: agent guide

Every claim here is quoted from Google's documentation, with a link, or measured from the data, with
the query that measures it. Numbers marked "first build" were measured on 2026-12-25 from the v1
release. Each collection's `table:row_count` and each partition item's `table:row_count` are always
current.

## What this is

Google Research's [Open Buildings 2.5D Temporal Dataset](https://sites.research.google/gr/open-buildings/temporal/):
for each year from 2016 to 2023, three raster bands over Africa, South and South-East Asia, Latin
America and the Caribbean, inferred by a model from Sentinel-2 imagery. The rasters are at 0.5 m
pixels. Google calls the effective resolution "around 4 meters". The bands:

| Band (GeoTIFF band) | Meaning | Unit | Nodata |
|---|---|---|---|
| `building_fractional_count` (1) | "Source data for deriving building counts for a given AOI": sum it over an area | buildings per pixel | -99 |
| `building_height` (2) | Height above the terrain, 0 to 100 m, "capped at 100 meters" | m | -99 |
| `building_presence` (3) | Model confidence that the pixel is a building, 0 to 1, uncalibrated | none | -99 |

The values are physical quantities stored as float32. No scale factor or offset applies: the GeoTIFFs
and manifests declare none, and the band objects say `raster:scale` 1 and `raster:offset` 0.

## Layout

- One collection per year: `open-buildings-temporal-<year>`. The raster for a year describes
  30 June of that year. Google ran the model on "stacks of 32 Sentinel-2 images centered around the
  30th of June" ([dataset page](https://sites.research.google/gr/open-buildings/temporal/)).
- Each year's tile index is STAC-GeoParquet in Hive partitions, one per S2 level-2 cell:
  `<collection>/index/s2_cell=<token>/items.parquet`. One row is one GeoTIFF, as a STAC item. The S2
  cells are the ones that name Google's manifests (`<token>_EPSG_<code>_<year>_06_30.json`).
- In the STAC tree, each collection has one subcatalog per S2 face. Each partition is one STAC item
  whose `data` asset is the partition file. `<collection>/items.parquet` holds those partition items.
- The GeoTIFFs stay in Google's bucket. `assets.data.href` is
  `https://storage.googleapis.com/open-buildings-temporal-data/v1/geotiffs/<dir>/<tile>.tif` and
  `assets.data.alternate.gs.href` is the `gs://` URI. Reads are anonymous and the bucket is not
  requester-pays.
- Every GeoTIFF is a 25,000 by 25,000 px (12.5 km) square in a WGS 84 UTM zone (`proj:code`). The
  index geometry is that square reprojected to longitude and latitude.

Read the index over S3, the fastest path: `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/`.
The same files are at `https://data.source.coop/portolan-mirrors/open-buildings-temporal/`. Always put
the partition key in the path or the `WHERE` clause. The whole index for all years is about 2 GB.

<!-- claim: the index partitions of all years total between 1.5 and 2.5 GB. A row returned disproves it.
SELECT total FROM (
  SELECT sum(assets.data."file:size") AS total
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-*/items.parquet'))
WHERE total NOT BETWEEN 1.5e9 AND 2.5e9
-->
With `hive_partitioning = true`, also pass `hive_types = {'s2_cell': 'VARCHAR'}`: otherwise DuckDB
reads `s2_cell=01` as the number 1. Every row also carries the cell as the string `obt:s2_cell`.

## Recipes

Every GeoTIFF under a point, for every year (central Nairobi, cell `19`):

```sql
INSTALL spatial; LOAD spatial;
SELECT collection, id, "proj:code", assets.data.href AS href
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-*/index/s2_cell=19/items.parquet')
WHERE ST_Contains(geometry, ST_Point(36.8219, -1.2833))
ORDER BY collection;
```

To find the cell for a place, filter the partition items. They are small, and their geometry
covers every tile in the partition:

```sql
INSTALL spatial; LOAD spatial;
SELECT "obt:s2_cell", "table:row_count"
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2023/items.parquet')
WHERE ST_Intersects(geometry, ST_Point(3.3792, 6.5244));
```

GeoTIFFs and bytes per year, from the partition items:

```sql
SELECT collection, sum("table:row_count") AS geotiffs,
       round(sum("obt:upstream_bytes") / 1e12, 2) AS terabytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-*/items.parquet')
GROUP BY collection
ORDER BY collection;
```

Building height and count in one city in 2016 and 2023: find the GeoTIFF with DuckDB, then read a
1 km window with rasterio. Mask with the presence band before you use height, as Google says:
"pixels with low confidence in building presence raster should be masked". The 0.34 threshold is the
technical report's best threshold for Africa (its Table 11).

```python
import duckdb, rasterio
from pyproj import Transformer
from rasterio.windows import from_bounds

lon, lat = 36.8219, -1.2833  # central Nairobi
con = duckdb.connect()
con.execute("INSTALL spatial; LOAD spatial; INSTALL httpfs; LOAD httpfs; SET s3_region = 'us-west-2'")
S3 = "s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal"
for year in (2016, 2023):
    href, crs = con.execute(f"""
        SELECT assets.data.href, "proj:code"
        FROM read_parquet('{S3}/open-buildings-temporal-{year}/index/s2_cell=19/items.parquet')
        WHERE ST_Contains(geometry, ST_Point({lon}, {lat}))
        ORDER BY id LIMIT 1""").fetchone()  # tiles overlap: pick one, repeatably
    x, y = Transformer.from_crs("OGC:CRS84", crs, always_xy=True).transform(lon, lat)
    with rasterio.Env(GDAL_DISABLE_READDIR_ON_OPEN="EMPTY_DIR"):
        with rasterio.open(href) as src:
            win = from_bounds(x - 500, y - 500, x + 500, y + 500, src.transform)
            count, height, presence = src.read(window=win, boundless=True, fill_value=-99)
    valid = (count != -99) & (height != -99) & (presence != -99)  # -99 is nodata
    if not valid.any():
        print(year, "no data in the window")
        continue
    built = valid & (presence >= 0.34)
    mean_h = f"{height[built].mean():.2f} m" if built.any() else "n/a"
    print(year, f"built share {built.sum() / valid.sum():.3f}", f"mean height {mean_h}",
          f"buildings {count[valid].sum():.0f}")
```

`tests/test_recipes.py` in the source repository runs this block. Its output on the first build:

```text
2016 built share 0.366 mean height 17.94 m buildings 1828
2023 built share 0.393 mean height 20.20 m buildings 2237
```

A location across years: `obt:location` (the file name) marks the same 12.5 km square every year.

```sql
SELECT "obt:location", count(*) AS years, min(collection) AS first, max(collection) AS last
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-*/index/s2_cell=19/items.parquet')
GROUP BY "obt:location"
ORDER BY years, "obt:location"
LIMIT 5;
```

On the first build, 605,871 of the 653,444 locations have a GeoTIFF in all eight years.

<!-- claim: 605,871 of the 653,444 locations have a GeoTIFF in all eight years. A row returned disproves it.
SELECT * FROM (
  SELECT count(*) AS locations, count(*) FILTER (WHERE years = 8) AS all_years FROM (
    SELECT "obt:location", count(DISTINCT collection) AS years
    FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-*/index/*/items.parquet')
    GROUP BY "obt:location"))
WHERE locations <> 653444 OR all_years <> 605871
-->

## Quirks a query will hit

- **The GeoTIFFs are not strict COGs.** They are tiled (512 px), DEFLATE-compressed with the
  floating-point predictor, and carry 14 internal overviews, but the overviews are stored smallest
  first, so `rio cogeo validate` fails with "Overviews should be sorted"
  ([docs/cogeo-validation.md](https://github.com/portolan-mirrors/open-buildings-temporal/blob/main/docs/cogeo-validation.md)).
  GDAL reads windows and overview levels over HTTP anyway. Ask for an overview with
  `rasterio.open(href, overview_level=k)`. GDAL keeps the file's order, so k = 0 is the 2 px level,
  k = 3 the 13 px level (about 962 m pixels) and k = 13 the 12,500 px level (1 m).
- **Google's bucket sends no CORS headers** (checked on the first build: the bucket has no CORS
  configuration). Use GDAL, rasterio, `gcloud` or
  `gsutil`. A browser map should use this catalog's overview COGs, which Source Cooperative serves
  with CORS.
- **Nodata is -99 in all three bands.** Tiles at the edge of the coverage are mostly nodata.
- **Height is a relative measure.** "The building height raster is only a relative measure
  (height above ground) and not an absolute measure of the location's height." In the tiles we
  sampled, height is 0 wherever presence is below 0.1.
- **Presence is uncalibrated.** "Confidence values can only be used for relative ranking (e.g.,
  thresholding) of pixels." The report's best thresholds are 0.34 to 0.37 for building
  segmentation and 0.40 to 0.45 for built-up area, depending on the region
  ([technical report](https://arxiv.org/abs/2310.11622), Table 11).
- **Counts are sums.** The report derives a count by summing the model output over an area and
  dividing by a scaling factor. Google does not say whether the published band includes that factor.
  This mirror infers that it does, because the plain sum is a building count of a plausible size:
  summed over this catalog's 1.2 km overviews, it gives about 1.84 billion buildings for 2016 and 2.40
  billion for 2023 (first build, area-weighted, from the `tools/make_overview.py` float grids, which
  are not published, so no query here reproduces it). Treat small-area counts as estimates.
  The report gives a count R² of 0.84 to 0.94 by region on 192 m tiles (Table 10).
- **Height accuracy.** "The mean absolute error of building height prediction is 1.5 meters and was
  only evaluated in North America, Europe and Japan." Errors grow with height (report, Table 9).
- **Years are not perfectly comparable.** Google lists spatial jitter between years and fewer
  Sentinel-2 frames for 2016 and 2017. Small year-to-year changes are noise.
- **Coverage changes by year.** UTM zones EPSG:32713, 32726 and 32731 appear only in 2022 and 2023.
  S2 cell `67` has tiles only in 2019 and 2023. "Sensitive areas, including conflict zones, were
  omitted", and Google says the list "is subject to change".
- **Seven 2023 locations have two GeoTIFFs**, under two directories of manifest
  `21_EPSG_32738_2023_06_30`. Both are in the index, with different ids.

<!-- claim: exactly seven 2023 locations have more than one GeoTIFF, each exactly two, all from manifest 21_EPSG_32738_2023_06_30. A row returned disproves it.
SELECT * FROM (
  SELECT count(*) AS groups, max(n) AS most,
         count(*) FILTER (WHERE m1 <> '21_EPSG_32738_2023_06_30' OR m2 <> '21_EPSG_32738_2023_06_30') AS elsewhere
  FROM (
    SELECT "obt:location", count(*) AS n, min("obt:manifest") AS m1, max("obt:manifest") AS m2
    FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2023/index/*/items.parquet')
    GROUP BY "obt:location" HAVING count(*) > 1))
WHERE groups <> 7 OR most <> 2 OR elsewhere <> 0
-->

<!-- claim: every GeoTIFF of every year is 25,000 px square at 0.5 m. A row returned disproves it.
SELECT id FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-*/index/*/items.parquet')
WHERE "proj:shape" <> [25000, 25000] OR "proj:transform"[1] <> 0.5 OR "proj:transform"[5] <> -0.5
LIMIT 1
-->

## CRS

The GeoTIFFs are in 78 WGS 84 UTM zones (`proj:code`). The index geometry and bbox are in OGC:CRS84.
To read a window, transform your point or box into the tile's `proj:code`, as the recipe does. A
mosaic across zones needs a warp: build a GDAL VRT per zone, or warp each window.

<!-- claim: the GeoTIFFs are in 78 UTM zones, all WGS 84 (EPSG:326xx or 327xx). A row returned disproves it.
SELECT * FROM (
  SELECT count(DISTINCT z) AS zones, count(DISTINCT z) FILTER (WHERE NOT regexp_matches(z, '^EPSG:32[67][0-9][0-9]$')) AS other
  FROM (SELECT unnest("obt:proj_codes") AS z
        FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-*/items.parquet')))
WHERE zones <> 78 OR other <> 0
-->

## Licence

Google: "The data is shared under the Creative Commons Attribution (CC BY-4.0) license and the Open
Data Commons Open Database License (ODbL) v1.0 license", and users can "select the license they
prefer". This catalog applies [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode).
The [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) remains open to anyone who takes the
data under it instead. Google also asks users to note a liability disclaimer, on the dataset page.
Attribute as: Google Open Buildings 2.5D Temporal Dataset, Google Research, CC BY 4.0. Leverages
Copernicus Sentinel-2 data (2016-2023) processed by the European Space Agency.

## Cite

W. Sirko et al., [High-Resolution Building and Road Detection from Sentinel-2](https://arxiv.org/abs/2310.11622), 2023.
