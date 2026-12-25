# Google Open Buildings 2.5D Temporal

[Open in data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/catalog.json) · [Source repository](https://github.com/portolan-mirrors/open-buildings-temporal) · [Report a problem](https://github.com/portolan-mirrors/open-buildings-temporal/issues) · [Hosting repository](https://source.coop/portolan-mirrors/open-buildings-temporal)

Annual rasters of building presence, building height and fractional building counts from 2016 to
2023, across Africa, South and South-East Asia, Latin America and the Caribbean, from Google
Research's [Open Buildings 2.5D Temporal Dataset](https://sites.research.google/gr/open-buildings/temporal/).
Google inferred them from Sentinel-2 imagery. The rasters are at 0.5 m pixels, with an effective
resolution of about 4 m. Google publishes them as 12.5 km GeoTIFFs in its public Cloud Storage bucket
`gs://open-buildings-temporal-data/v1/`.

This catalog links those GeoTIFFs where they are, and copies none of them. For each year it adds:

- a STAC-GeoParquet index with one row per GeoTIFF: footprint, UTM zone, transform, dates, URL, size
  and Google's MD5. It is partitioned by S2 cell, so a query reads only the region it needs;
- three overview COGs at about 1.2 km: buildings per km², the change against 2016, and built volume
  per m² of ground (see [Maps](#maps));
- STAC metadata and agent guides that say how to mask and use the three bands.

| Year | Collection | Docs |
|---|---|---|
| 2016 | [open-buildings-temporal-2016](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2016/collection.json) | [README](open-buildings-temporal-2016/README.md) · [AGENTS](open-buildings-temporal-2016/AGENTS.md) |
| 2017 | [open-buildings-temporal-2017](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2017/collection.json) | [README](open-buildings-temporal-2017/README.md) · [AGENTS](open-buildings-temporal-2017/AGENTS.md) |
| 2018 | [open-buildings-temporal-2018](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2018/collection.json) | [README](open-buildings-temporal-2018/README.md) · [AGENTS](open-buildings-temporal-2018/AGENTS.md) |
| 2019 | [open-buildings-temporal-2019](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2019/collection.json) | [README](open-buildings-temporal-2019/README.md) · [AGENTS](open-buildings-temporal-2019/AGENTS.md) |
| 2020 | [open-buildings-temporal-2020](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2020/collection.json) | [README](open-buildings-temporal-2020/README.md) · [AGENTS](open-buildings-temporal-2020/AGENTS.md) |
| 2021 | [open-buildings-temporal-2021](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2021/collection.json) | [README](open-buildings-temporal-2021/README.md) · [AGENTS](open-buildings-temporal-2021/AGENTS.md) |
| 2022 | [open-buildings-temporal-2022](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2022/collection.json) | [README](open-buildings-temporal-2022/README.md) · [AGENTS](open-buildings-temporal-2022/AGENTS.md) |
| 2023 | [open-buildings-temporal-2023](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2023/collection.json) | [README](open-buildings-temporal-2023/README.md) · [AGENTS](open-buildings-temporal-2023/AGENTS.md) |

Read the [agent guide](AGENTS.md) for queries and the quirks of the bands. Browse it in the
[data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/catalog.json).

<!-- generated: maps (tools/make_catalog.py) -->
## Maps

Each year has three overview COGs at about 1.2 km, built from each GeoTIFF's 13 px internal overview,
and a style for each.

**Buildings per km²** (`overview.tif`, the default style): the building_fractional_count band summed
per km², a proxy for buildings per km² (see [AGENTS.md](AGENTS.md#quirks-a-query-will-hit)).

| Sum per km² | Colour |
|---|---|
| 1 to 10 | `#fff5cc` |
| 10 to 50 | `#fed976` |
| 50 to 200 | `#fd8d3c` |
| 200 to 1,000 | `#e31a1c` |
| 1,000 to 3,000 | `#b10026` |
| 3,000 or more | `#67000d` |

**Change against 2016** (`change.tif`): that sum minus the 2016 sum (for 2016, 2023 minus 2016).

| Change per km² | Colour |
|---|---|
| below -200 | `#2166ac` |
| -200 to -50 | `#67a9cf` |
| -50 to -10 | `#d1e5f0` |
| -10 to 10 | transparent |
| 10 to 50 | `#fddbc7` |
| 50 to 200 | `#ef8a62` |
| 200 or more | `#b2182b` |

**Built volume per m² of ground** (`volume.tif`): the building_height band averaged over every
pixel, unmasked. Height was 0 off buildings in every tile this mirror sampled (Google does not say
so), so this estimates m³ of building per m² of ground.

| m³ per m² | Colour |
|---|---|
| 0.01 to 0.05 | `#edf8fb` |
| 0.05 to 0.2 | `#bfd3e6` |
| 0.2 to 0.5 | `#9ebcda` |
| 0.5 to 1 | `#8c96c6` |
| 1 to 3 | `#8856a7` |
| 3 or more | `#810f7c` |
<!-- /generated: maps -->

## Licence

Google shares the data under both [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode)
and the [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), at the user's choice. **This
catalog applies CC BY 4.0.** You can still take the same data from Google under the ODbL instead,
for example to combine it with OpenStreetMap. Attribute as: Google Open Buildings 2.5D Temporal
Dataset, Google Research, CC BY 4.0. Leverages Copernicus Sentinel-2 data (2016-2023) processed by
the European Space Agency. Google's dataset page also carries a liability disclaimer.

## Provenance

Built from Google's own v1 manifests and the bucket listing, by the scripts in the
[source repository](https://github.com/portolan-mirrors/open-buildings-temporal). A weekly job
checks the bucket for changed manifests and for a new release, and rebuilds only what changed.

The tile index joins Google's Earth Engine ingestion manifests for each year
(`v1/manifests/*_<year>_06_30.json`) to the bucket listing, for each file's size, MD5 and
generation. The build fails unless every manifest tile is in the bucket and every GeoTIFF is in
exactly one manifest. The overviews come from each GeoTIFF's own 13 px internal overview, read with
two small range requests per file; nothing is resampled from full resolution.

## Citation

W. Sirko, E. A. Brempong, J. T. C. Marcos, A. Annkah, A. Korme, M. A. Hassen, K. Sapkota, T. Shekel,
A. Diack, S. Nevo, J. Hickey, J. Quinn. [High-Resolution Building and Road Detection from
Sentinel-2](https://arxiv.org/abs/2310.11622), 2023.

## Contact

This mirror: nissim@radiant.earth, or the [issue tracker](https://github.com/portolan-mirrors/open-buildings-temporal/issues).
The data: Google's Open Buildings team, through the [dataset page](https://sites.research.google/gr/open-buildings/temporal/).
