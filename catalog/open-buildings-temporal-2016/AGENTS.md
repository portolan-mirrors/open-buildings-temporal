# Open Buildings Temporal 2016: agent guide

The catalog's [AGENTS.md](../AGENTS.md) covers the bands, the masking rules, the layout and the
licence. This page holds what is particular to 2016.

| | |
|---|---|
| Raster date | 30 June 2016 (`datetime` 2016-06-30T07:00:00Z) |
| Sentinel-2 window | 2016-01-02 to 2016-12-27 (`start_datetime`, `end_datetime`) |
| Index | `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2016/index/s2_cell=*/items.parquet` |
| Rows | `table:row_count` in [collection.json](collection.json) |

## 2016 specifics

- The first year of the series. Google lists fewer Sentinel-2 timeframes for 2016 and 2017 as a cause of temporal instability, so treat changes measured from 2016 with more caution than later pairs. This mirror has not measured the size or direction of that effect.
- UTM zones EPSG:32713, 32726 and 32731 have no tiles before 2022, and S2 cell `67` has none this year.
- This collection's change style shows 2023 minus 2016, the same picture as the 2023 collection's change style: 2016 is the base year of every other year's comparison.

## The thumbnail city

The GeoTIFF under central Lagos in 2016, in S2 cell `11`:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2016/index/s2_cell=11/items.parquet')
WHERE ST_Contains(geometry, ST_Point(3.3792, 6.5244))
ORDER BY id;
```

<!-- claim: central Lagos is covered by 1 GeoTIFF in EPSG:32631. A row returned disproves it.
INSTALL spatial; LOAD spatial;
SELECT n FROM (
  SELECT count(*) AS n, count(*) FILTER (WHERE "proj:code" <> 'EPSG:32631') AS other
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2016/index/s2_cell=11/items.parquet')
  WHERE ST_Contains(geometry, ST_Point(3.3792, 6.5244)))
WHERE n <> 1 OR other > 0
-->

Read it with the window recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes): change the point,
the cell and the year.
