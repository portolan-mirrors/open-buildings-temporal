# 2021, S2 face 0: agent notes

Read the collection's [AGENTS.md](../AGENTS.md) and the catalog's [AGENTS.md](../../AGENTS.md) first.
This face holds the cells `01`, `03`, `05`, `07`, `09`, `0d`, `0f`, `11`, `13`, `15`, `17`, `19`, `1b`, `1d`, `1f`. Filter on the Hive key to read only
their partitions. Declare the key a string: DuckDB would read `s2_cell=01` as the number 1.

```sql
SELECT s2_cell, count(*) AS geotiffs
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2021/index/*/items.parquet', hive_partitioning = true,
                  hive_types = {'s2_cell': 'VARCHAR'})
WHERE s2_cell IN ('01', '03', '05', '07', '09', '0d', '0f', '11', '13', '15', '17', '19', '1b', '1d', '1f')
GROUP BY s2_cell
ORDER BY s2_cell;
```
