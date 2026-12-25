# Open Buildings Temporal 2022: agent guide

The catalog's [AGENTS.md](../AGENTS.md) covers the bands, the masking rules, the layout and the
licence. This page holds what is particular to 2022.

| | |
|---|---|
| Raster date | 30 June 2022 (`datetime` 2022-06-30T07:00:00Z) |
| Sentinel-2 window | 2022-01-01 to 2022-12-27 (`start_datetime`, `end_datetime`) |
| Index | `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2022/index/s2_cell=*/items.parquet` |
| Rows | `table:row_count` in [collection.json](collection.json) |

## 2022 specifics

- Coverage grows: UTM zones EPSG:32713 (380 GeoTIFFs, cell `99`), EPSG:32726 (219, cell `01`) and EPSG:32731 (42, cell `1b`) appear for the first time (first build counts). Comparisons with earlier years should drop them.
- S2 cell `67` has no tiles this year.

## The thumbnail city

The GeoTIFF under central Ho Chi Minh City in 2022, in S2 cell `31`:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2022/index/s2_cell=31/items.parquet')
WHERE ST_Contains(geometry, ST_Point(106.6297, 10.8231))
ORDER BY id;
```

<!-- claim: central Ho Chi Minh City is covered by 1 GeoTIFF in EPSG:32648. A row returned disproves it.
INSTALL spatial; LOAD spatial;
SELECT n FROM (
  SELECT count(*) AS n, count(*) FILTER (WHERE "proj:code" <> 'EPSG:32648') AS other
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2022/index/s2_cell=31/items.parquet')
  WHERE ST_Contains(geometry, ST_Point(106.6297, 10.8231)))
WHERE n <> 1 OR other > 0
-->

Read it with the window recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes): change the point,
the cell and the year.
