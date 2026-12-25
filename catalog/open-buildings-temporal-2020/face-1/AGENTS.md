# 2020, S2 face 1: agent notes

Read the collection's [AGENTS.md](../AGENTS.md) and the catalog's [AGENTS.md](../../AGENTS.md) first.
This face holds the cells `21`, `23`, `25`, `2d`, `2f`, `31`, `33`, `35`, `37`, `39`, `3b`, `3d`, `3f`. Filter on the Hive key to read only
their partitions. Declare the key a string: DuckDB would read `s2_cell=01` as the number 1.

```sql
SELECT s2_cell, count(*) AS geotiffs
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/index/*/items.parquet', hive_partitioning = true,
                  hive_types = {'s2_cell': 'VARCHAR'})
WHERE s2_cell IN ('21', '23', '25', '2d', '2f', '31', '33', '35', '37', '39', '3b', '3d', '3f')
GROUP BY s2_cell
ORDER BY s2_cell;
```
