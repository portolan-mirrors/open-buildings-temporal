# Google Open Buildings 2.5D Temporal, 2017

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/collection.json) · [Source repository](https://github.com/portolan-mirrors/open-buildings-temporal) · [Report a problem](https://github.com/portolan-mirrors/open-buildings-temporal/issues) · [Hosting repository](https://source.coop/portolan-mirrors/open-buildings-temporal)

Annual rasters of building presence, building height and fractional building counts for 2017, from [Google Open Buildings 2.5D Temporal](https://sites.research.google/gr/open-buildings/temporal/): 613,873 GeoTIFFs of 12.5 by 12.5 km at 0.5 m pixels (about 4 m effective resolution), 19.3 TB, in 75 UTM zones across Africa, South and South-East Asia, Latin America and the Caribbean. Google inferred them from Sentinel-2 imagery centred on 30 June 2017. The GeoTIFFs stay in Google's public Cloud Storage bucket. This collection adds a STAC-GeoParquet tile index in 45 partitions, one per S2 level-2 cell, and three overview COGs at about 1.2 km. Query the whole year at `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/index/s2_cell=*/items.parquet`. Read [AGENTS.md](AGENTS.md) before you read pixels: the bands need masking.

| | |
|---|---|
| GeoTIFFs | 613,873, 19.31 TB in Google's bucket, linked in place |
| Raster date | 2017-06-30 |
| Sentinel-2 imagery window | 2017-01-01 to 2017-12-27 |
| Index partitions | 45; the largest is cell `93` with 44,056 GeoTIFFs |
| UTM zones | 75 |
| Licence | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode), applied by this catalog; Google also offers [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |

## 2017 against 2016

- 613,873 GeoTIFFs against 613,728 in 2016 (+145).
- Largest net increases in GeoTIFFs per cell: `25` (+123), `3b` (+108), `09` (+29).
- Largest net decreases: `23` (-62), `03` (-56), `2d` (-9).

## Quickstart

The five largest partitions of 2017, from the partition items:

```sql
SELECT "obt:s2_cell", "table:row_count" AS geotiffs, round("obt:upstream_bytes" / 1e12, 3) AS terabytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/items.parquet')
ORDER BY geotiffs DESC
LIMIT 5;
```

To read pixels, find the GeoTIFFs under a point in the cell's partition, here central Nairobi in cell
`19`. Tiles overlap, so more than one may match: take the first by `id` for a repeatable read,
then read a window with the recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes):

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/index/s2_cell=19/items.parquet')
WHERE ST_Contains(geometry, ST_Point(36.8219, -1.2833))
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
| [0](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/face-0/catalog.json) | Africa, and eastern Brazil | 15 | 265,508 | [README](face-0/README.md) |
| [1](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/face-1/catalog.json) | South Asia, South-East Asia and the Indian Ocean | 13 | 139,914 | [README](face-1/README.md) |
| [3](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/face-3/catalog.json) | the western Pacific | 1 | 4,878 | [README](face-3/README.md) |
| [4](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/face-4/catalog.json) | Latin America and the Caribbean | 13 | 191,464 | [README](face-4/README.md) |
| [5](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/face-5/catalog.json) | southern South America and islands of the southern Indian Ocean | 3 | 12,109 | [README](face-5/README.md) |

## Maps

Three styles over a light grey basemap, legends in the [catalog README](../README.md#maps):
buildings per km² (`styles/density.json`, the default), the change against 2016
(`styles/change.json`, this year minus 2016), and
built volume per m² of ground (`styles/volume.json`).

## Known limitations

- Google lists fewer Sentinel-2 timeframes for 2016 and 2017 as a cause of temporal instability, so 2017 is less stable than later years.
- UTM zones that other years have and 2017 lacks: EPSG:32713, EPSG:32726, EPSG:32731.
- Its change map is 2017 minus 2016, so year-to-year jitter in either year shows up in it.
- The catalog-wide quirks (masking, uncalibrated presence, counts, height accuracy, not strict COGs)
  are in the catalog's [AGENTS.md](../AGENTS.md#quirks-a-query-will-hit).

Provenance, citation and contact are in the [catalog README](../README.md).
