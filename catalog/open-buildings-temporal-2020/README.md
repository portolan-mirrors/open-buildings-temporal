# Google Open Buildings 2.5D Temporal, 2020

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/collection.json) · [Source repository](https://github.com/portolan-mirrors/open-buildings-temporal) · [Report a problem](https://github.com/portolan-mirrors/open-buildings-temporal/issues) · [Hosting repository](https://source.coop/portolan-mirrors/open-buildings-temporal)

Annual rasters of building presence, building height and fractional building counts for 2020, from [Google Open Buildings 2.5D Temporal](https://sites.research.google/gr/open-buildings/temporal/): 621,088 GeoTIFFs of 12.5 by 12.5 km at 0.5 m pixels (about 4 m effective resolution), 20.2 TB, in 75 UTM zones across Africa, South and South-East Asia, Latin America and the Caribbean. Google inferred them from Sentinel-2 imagery centred on 30 June 2020. The GeoTIFFs stay in Google's public Cloud Storage bucket. This collection adds a STAC-GeoParquet tile index in 45 partitions, one per S2 level-2 cell, and three overview COGs at about 1.2 km. Query the whole year at `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/index/s2_cell=*/items.parquet`. Read [AGENTS.md](AGENTS.md) before you read pixels: the bands need masking.

| | |
|---|---|
| GeoTIFFs | 621,088, 20.16 TB in Google's bucket, linked in place |
| Raster date | 2020-06-30 |
| Sentinel-2 imagery window | 2020-01-02 to 2020-12-27 |
| Index partitions | 45; the largest is cell `93` with 44,060 GeoTIFFs |
| UTM zones | 75 |
| Licence | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode), applied by this catalog; Google also offers [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |

## 2020 against 2019

- 621,088 GeoTIFFs against 622,160 in 2019 (-1,072).
- Cells with GeoTIFFs in 2019 and none this year: `67`.
- Largest net increases in GeoTIFFs per cell: `81` (+16), `8f` (+15), `17` (+8).
- Largest net decreases: `33` (-810), `07` (-126), `67` (-76).

## Quickstart

The five largest partitions of 2020, from the partition items:

```sql
SELECT "obt:s2_cell", "table:row_count" AS geotiffs, round("obt:upstream_bytes" / 1e12, 3) AS terabytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/items.parquet')
ORDER BY geotiffs DESC
LIMIT 5;
```

To read pixels, find the GeoTIFFs under a point in the cell's partition, here central Cairo in cell
`15`. Tiles overlap, so more than one may match: take the first by `id` for a repeatable read,
then read a window with the recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes):

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/index/s2_cell=15/items.parquet')
WHERE ST_Contains(geometry, ST_Point(31.2357, 30.0444))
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
| [0](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/face-0/catalog.json) | Africa, and eastern Brazil | 15 | 271,518 | [README](face-0/README.md) |
| [1](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/face-1/catalog.json) | South Asia, South-East Asia and the Indian Ocean | 13 | 140,572 | [README](face-1/README.md) |
| [3](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/face-3/catalog.json) | the western Pacific | 1 | 4,886 | [README](face-3/README.md) |
| [4](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/face-4/catalog.json) | Latin America and the Caribbean | 13 | 191,965 | [README](face-4/README.md) |
| [5](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/face-5/catalog.json) | southern South America and islands of the southern Indian Ocean | 3 | 12,147 | [README](face-5/README.md) |

## Maps

Three styles over a light grey basemap, legends in the [catalog README](../README.md#maps):
buildings per km² (`styles/density.json`, the default), the change against 2016
(`styles/change.json`, this year minus 2016), and
built volume per m² of ground (`styles/volume.json`).

## Known limitations

- UTM zones that other years have and 2020 lacks: EPSG:32713, EPSG:32726, EPSG:32731.
- Its change map is 2020 minus 2016, so year-to-year jitter in either year shows up in it.
- The catalog-wide quirks (masking, uncalibrated presence, counts, height accuracy, not strict COGs)
  are in the catalog's [AGENTS.md](../AGENTS.md#quirks-a-query-will-hit).

Provenance, citation and contact are in the [catalog README](../README.md).
