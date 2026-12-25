# Google Open Buildings 2.5D Temporal

Annual rasters of building presence, building height and fractional building counts from 2016 to
2023, across Africa, South and South-East Asia, Latin America and the Caribbean, from Google
Research's [Open Buildings 2.5D Temporal Dataset](https://sites.research.google/gr/open-buildings/temporal/).
Google inferred them from Sentinel-2 imagery. The rasters are at 0.5 m pixels, with an effective
resolution of about 4 m. Google publishes them as 12.5 km GeoTIFFs in its public Cloud Storage bucket
`gs://open-buildings-temporal-data/v1/`.

This catalog links those GeoTIFFs where they are, and copies none of them. For each year it adds:

- a STAC-GeoParquet index with one row per GeoTIFF: footprint, UTM zone, transform, dates, URL, size
  and Google's MD5. It is partitioned by S2 cell, so a query reads only the region it needs;
- an overview COG of buildings per km² at about 1.2 km, and a COG of the change against 2016;
- STAC metadata and agent guides that say how to mask and use the three bands.

| Year | Collection |
|---|---|
| 2016 | [open-buildings-temporal-2016](open-buildings-temporal-2016/README.md) |
| 2017 | [open-buildings-temporal-2017](open-buildings-temporal-2017/README.md) |
| 2018 | [open-buildings-temporal-2018](open-buildings-temporal-2018/README.md) |
| 2019 | [open-buildings-temporal-2019](open-buildings-temporal-2019/README.md) |
| 2020 | [open-buildings-temporal-2020](open-buildings-temporal-2020/README.md) |
| 2021 | [open-buildings-temporal-2021](open-buildings-temporal-2021/README.md) |
| 2022 | [open-buildings-temporal-2022](open-buildings-temporal-2022/README.md) |
| 2023 | [open-buildings-temporal-2023](open-buildings-temporal-2023/README.md) |

Read the [agent guide](AGENTS.md) for queries and the quirks of the bands. Browse it in the
[data browser](https://browser.portolan-sdi.org/#/external/data.source.coop/portolan-mirrors/open-buildings-temporal/catalog.json).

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

## Contact

This mirror: nissim@radiant.earth, or the [issue tracker](https://github.com/portolan-mirrors/open-buildings-temporal/issues).
The data: Google's Open Buildings team, through the [dataset page](https://sites.research.google/gr/open-buildings/temporal/).
