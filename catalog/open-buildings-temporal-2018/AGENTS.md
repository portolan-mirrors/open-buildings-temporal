# Open Buildings Temporal 2018: agent guide

The catalog's [AGENTS.md](../AGENTS.md) covers the bands, the masking rules, the layout and the
licence. This page holds what is particular to 2018.

| | |
|---|---|
| Raster date | 30 June 2018 (`datetime` 2018-06-30T07:00:00Z) |
| Sentinel-2 window | 2018-01-01 to 2018-12-27 (`start_datetime`, `end_datetime`) |
| Index | `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2018/index/s2_cell=*/items.parquet` |
| Rows | `table:row_count` in [collection.json](collection.json) |

## 2018 specifics

- S2 cell `67` has no tiles this year; UTM zones EPSG:32713, 32726 and 32731 none before 2022.
- Bangladesh and West Bengal, in the thumbnail, are among the densest areas of the whole series: rural settlement there is dense enough to colour most 1.2 km pixels.

## The thumbnail city

The GeoTIFF under central Dhaka in 2018, in S2 cell `37`:

```sql
INSTALL spatial; LOAD spatial;
SELECT id, "proj:code", assets.data.href AS href, assets.data."file:size" AS bytes
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2018/index/s2_cell=37/items.parquet')
WHERE ST_Contains(geometry, ST_Point(90.4125, 23.8103))
ORDER BY id;
```

<!-- claim: central Dhaka is covered by 1 GeoTIFF in EPSG:32646. A row returned disproves it.
INSTALL spatial; LOAD spatial;
SELECT n FROM (
  SELECT count(*) AS n, count(*) FILTER (WHERE "proj:code" <> 'EPSG:32646') AS other
  FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2018/index/s2_cell=37/items.parquet')
  WHERE ST_Contains(geometry, ST_Point(90.4125, 23.8103)))
WHERE n <> 1 OR other > 0
-->

Read it with the window recipe in the catalog's [AGENTS.md](../AGENTS.md#recipes): change the point,
the cell and the year.
