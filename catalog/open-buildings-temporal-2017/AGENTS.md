# Open Buildings Temporal 2017: agent guide

The catalog's [AGENTS.md](../AGENTS.md) covers the bands, the masking rules, the layout and the
licence. This page holds what is particular to 2017.

| | |
|---|---|
| Raster date | 30 June 2017 (`datetime` 2017-06-30T07:00:00Z) |
| Sentinel-2 window | 2017-01-01 to 2017-12-27 (`start_datetime`, `end_datetime`) |
| Index | `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/index/s2_cell=*/items.parquet` |
| Rows | `table:row_count` in [collection.json](collection.json) |

## 2017 specifics

- Like 2016, a year Google flags for fewer Sentinel-2 timeframes, which makes it less stable.
- The thumbnail frame around Lake Victoria shows square blocks of uneven density. They match the 12.5 km tile grid and are the "tiling artifacts" Google lists among the known limitations, not real settlement patterns.
- S2 cell `67` has no tiles this year.

## The thumbnail city

The GeoTIFF under central Nairobi in 2017, in S2 cell `19`:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/index/s2_cell=19/items.parquet')
WHERE ST_Contains(geometry, ST_Point(36.8219, -1.2833))
ORDER BY id;
```

<!-- claim: central Nairobi is covered by 1 GeoTIFF in EPSG:32737. A row returned disproves it.
INSTALL spatial; LOAD spatial;
SELECT n FROM (
  SELECT count(*) AS n, count(*) FILTER (WHERE "proj:code" <> 'EPSG:32737') AS other
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/index/s2_cell=19/items.parquet')
  WHERE ST_Contains(geometry, ST_Point(36.8219, -1.2833)))
WHERE n <> 1 OR other > 0
-->

Read it with the window recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes): change the point,
the cell and the year.
