# Portolan conformance

Conformance means passing [rashid](https://github.com/portolan-sdi/rashid), so it runs in CI:

```bash
python3 tests/test_conformance.py
```

The CI gate runs `rashid check catalog --no-data`, because the checkout has no data bytes. Before
a publish, run the full check with the data staged, `rashid check catalog`, as
`tests/test_conformance.py` asks. The gate fails on any error-severity finding whose rule is not listed below. It needs rashid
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
