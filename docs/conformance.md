# Portolan conformance

Conformance means passing [rashid](https://github.com/portolan-sdi/rashid), so it runs in CI:

```bash
python3 tests/test_conformance.py
```

The gate runs `rashid check catalog --no-data`: the data files are staged outside `catalog/` (in
`data_dir`), so rashid's byte checks cannot find them in the tree, and CI has no bytes at all. The
bytes are checked instead by `tests/test_items_parquet.py` (each partition and partition-item
table: columns, GeoParquet metadata, row counts) and `tests/test_links.py` (each data href is a
staged file the uploader accepts), against the staged files, before anything is uploaded. A full
local build runs them without `CI_LIGHT`, so every referenced file must be staged. The automated
sync stages every year's partition-item table, the due years' index partitions and the redrawn
years' COGs. It runs the gates with `CI_LIGHT` and `OBT_DATA_DIR`: they check every referenced
file that is staged and exempt the absent ones, the untouched years' partitions and COGs. After a publish, run rashid
with its byte checks on the published catalog; it reads every asset, the whole tile index included:

```bash
rashid check https://data.source.coop/portolan-mirrors/open-buildings-temporal/catalog.json
```

The gate fails on any error-severity finding whose rule is not listed below. It needs rashid
`>=0.5.2,<0.6.0` (reviewed with its bundled Portolan v0.3.0 rules). It fails when rashid is
absent. `tests/test_stac_valid.py` checks STAC schemas and declared extensions with
`stac-node-validator` 2.0.0.

## Accepted deviations

None.

## Known findings

rashid 0.5.2 reports no findings on the local tree.

The GeoTIFFs in Google's bucket are not strict COGs (see `cogeo-validation.md`). The Data Storage
rules do not apply to upstream servers (PORTO-CORE-073), and the assets declare
`image/tiff; application=geotiff` without the cloud-optimized profile.
