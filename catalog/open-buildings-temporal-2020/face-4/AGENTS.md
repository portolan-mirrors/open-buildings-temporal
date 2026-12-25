# 2020, S2 face 4: agent notes

Read the collection's [AGENTS.md](../AGENTS.md) and the catalog's [AGENTS.md](../../AGENTS.md) first.
This face holds the cells `81`, `83`, `85`, `87`, `89`, `8d`, `8f`, `91`, `93`, `95`, `97`, `99`, `9b`. Filter on the Hive key to read only
their partitions. Declare the key a string: DuckDB would read `s2_cell=01` as the number 1.

```sql
SELECT s2_cell, count(*) AS geotiffs
FROM read_parquet('s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/index/*/items.parquet', hive_partitioning = true,
                  hive_types = {'s2_cell': 'VARCHAR'})
WHERE s2_cell IN ('81', '83', '85', '87', '89', '8d', '8f', '91', '93', '95', '97', '99', '9b')
GROUP BY s2_cell
ORDER BY s2_cell;
```
