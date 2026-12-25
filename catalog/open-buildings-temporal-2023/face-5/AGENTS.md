# 2023, S2 face 5: agent notes

Read the collection's [AGENTS.md](../AGENTS.md) and the catalog's [AGENTS.md](../../AGENTS.md) first.
This face holds the cells `b5`, `bd`, `bf`. Filter on the Hive key to read only
their partitions. Declare the key a string: DuckDB would read `s2_cell=01` as the number 1.

```sql
SELECT s2_cell, count(*) AS geotiffs
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2023/index/*/items.parquet', hive_partitioning = true,
                  hive_types = {'s2_cell': 'VARCHAR'})
WHERE s2_cell IN ('b5', 'bd', 'bf')
GROUP BY s2_cell
ORDER BY s2_cell;
```
