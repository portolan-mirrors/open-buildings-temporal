# Open Buildings Temporal 2021: agent guide

The catalog's [AGENTS.md](../AGENTS.md) covers the bands, the masking rules, the layout and the
licence. This page holds what is particular to 2021.

| | |
|---|---|
| Raster date | 30 June 2021 (`datetime` 2021-06-30T07:00:00Z) |
| Sentinel-2 window | 2021-01-01 to 2021-12-27 (`start_datetime`, `end_datetime`) |
| Index | `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2021/index/s2_cell=*/items.parquet` |
| Rows | `table:row_count` in [collection.json](collection.json) |

## 2021 specifics

- Tiles overlap. The centre of Mexico City falls in four GeoTIFFs this year, so a point query can return more than one row. Order by `id` to make the choice repeatable. This mirror has not compared pixel values inside overlaps.
- S2 cell `67` has no tiles this year; UTM zones EPSG:32713, 32726 and 32731 none before 2022.

## The thumbnail city

The GeoTIFFs under central Mexico City in 2021, in S2 cell `85`:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2021/index/s2_cell=85/items.parquet')
WHERE ST_Contains(geometry, ST_Point(-99.1332, 19.4326))
ORDER BY id;
```

<!-- claim: central Mexico City is covered by 4 GeoTIFFs in EPSG:32614. A row returned disproves it.
INSTALL spatial; LOAD spatial;
SELECT n FROM (
  SELECT count(*) AS n, count(*) FILTER (WHERE "proj:code" <> 'EPSG:32614') AS other
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2021/index/s2_cell=85/items.parquet')
  WHERE ST_Contains(geometry, ST_Point(-99.1332, 19.4326)))
WHERE n <> 4 OR other > 0
-->

Read it with the window recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes): change the point,
the cell and the year.
