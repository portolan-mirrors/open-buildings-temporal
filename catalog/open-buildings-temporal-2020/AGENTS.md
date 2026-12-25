# Open Buildings Temporal 2020: agent guide

The catalog's [AGENTS.md](../AGENTS.md) covers the bands, the masking rules, the layout and the
licence. This page holds what is particular to 2020.

| | |
|---|---|
| Raster date | 30 June 2020 (`datetime` 2020-06-30T07:00:00Z) |
| Sentinel-2 window | 2020-01-02 to 2020-12-27 (`start_datetime`, `end_datetime`) |
| Index | `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/index/s2_cell=*/items.parquet` |
| Rows | `table:row_count` in [collection.json](collection.json) |

## 2020 specifics

- The thumbnail frame stops at the Egyptian border in Sinai: the coverage follows a country list, which Google says "is subject to change".
- S2 cell `67` has no tiles this year; UTM zones EPSG:32713, 32726 and 32731 none before 2022.

## The thumbnail city

The GeoTIFF under central Cairo in 2020, in S2 cell `15`:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/index/s2_cell=15/items.parquet')
WHERE ST_Contains(geometry, ST_Point(31.2357, 30.0444))
ORDER BY id;
```

<!-- claim: central Cairo is covered by 1 GeoTIFF in EPSG:32636. A row returned disproves it.
INSTALL spatial; LOAD spatial;
SELECT n FROM (
  SELECT count(*) AS n, count(*) FILTER (WHERE "proj:code" <> 'EPSG:32636') AS other
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/index/s2_cell=15/items.parquet')
  WHERE ST_Contains(geometry, ST_Point(31.2357, 30.0444)))
WHERE n <> 1 OR other > 0
-->

Read it with the window recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes): change the point,
the cell and the year.
