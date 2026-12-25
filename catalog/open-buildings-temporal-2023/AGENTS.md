# Open Buildings Temporal 2023: agent guide

The catalog's [AGENTS.md](../AGENTS.md) covers the bands, the masking rules, the layout and the
licence. This page holds what is particular to 2023.

| | |
|---|---|
| Raster date | 30 June 2023 (`datetime` 2023-06-30T07:00:00Z) |
| Sentinel-2 window | 2023-01-01 to 2023-12-27 (`start_datetime`, `end_datetime`) |
| Index | `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2023/index/s2_cell=*/items.parquet` |
| Rows | `table:row_count` in [collection.json](collection.json) |

## 2023 specifics

- Seven locations have two GeoTIFFs each, under the directories `202ac_2023_06_30` and `21d54_2023_06_30` of manifest `21_EPSG_32738_2023_06_30`. Both copies are in the index. Their files differ, and Google documents neither.
- S2 cell `67` has 3 GeoTIFFs (first build). Cell `b5` has 175, more than any earlier year.
- The centre of São Paulo falls in two overlapping GeoTIFFs.

## The thumbnail city

The GeoTIFFs under central São Paulo in 2023, in S2 cell `95`:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2023/index/s2_cell=95/items.parquet')
WHERE ST_Contains(geometry, ST_Point(-46.6333, -23.5505))
ORDER BY id;
```

<!-- claim: central São Paulo is covered by 2 GeoTIFFs in EPSG:32723. A row returned disproves it.
SELECT n FROM (
  SELECT count(*) AS n, count(*) FILTER (WHERE "proj:code" <> 'EPSG:32723') AS other
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2023/index/s2_cell=95/items.parquet')
  WHERE ST_Contains(geometry, ST_Point(-46.6333, -23.5505)))
WHERE n <> 2 OR other > 0
-->

Read it with the window recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes): change the point,
the cell and the year.
