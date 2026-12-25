# Open Buildings Temporal 2019: agent guide

The catalog's [AGENTS.md](../AGENTS.md) covers the bands, the masking rules, the layout and the
licence. This page holds what is particular to 2019.

| | |
|---|---|
| Raster date | 30 June 2019 (`datetime` 2019-06-30T07:00:00Z) |
| Sentinel-2 window | 2019-01-01 to 2019-12-27 (`start_datetime`, `end_datetime`) |
| Index | `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2019/index/s2_cell=*/items.parquet` |
| Rows | `table:row_count` in [collection.json](collection.json) |

## 2019 specifics

- The only year before 2023 with S2 cell `67`: 76 GeoTIFFs on the first build, against 3 in 2023 and none in any other year. A comparison that includes cell `67` mixes coverage change with building change.
- UTM zones EPSG:32713, 32726 and 32731 have no tiles this year.

## The thumbnail city

The GeoTIFF under central Jakarta in 2019, in S2 cell `2f`:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2019/index/s2_cell=2f/items.parquet')
WHERE ST_Contains(geometry, ST_Point(106.8456, -6.2088))
ORDER BY id;
```

<!-- claim: central Jakarta is covered by 1 GeoTIFF in EPSG:32748. A row returned disproves it.
INSTALL spatial; LOAD spatial;
SELECT n FROM (
  SELECT count(*) AS n, count(*) FILTER (WHERE "proj:code" <> 'EPSG:32748') AS other
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2019/index/s2_cell=2f/items.parquet')
  WHERE ST_Contains(geometry, ST_Point(106.8456, -6.2088)))
WHERE n <> 1 OR other > 0
-->

Read it with the window recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes): change the point,
the cell and the year.
