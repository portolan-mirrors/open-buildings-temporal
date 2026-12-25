# Google Open Buildings 2.5D Temporal, 2018

Annual rasters of building presence, building height and fractional building counts for 2018, from [Google Open Buildings 2.5D Temporal](https://sites.research.google/gr/open-buildings/temporal/): 621,243 GeoTIFFs of 12.5 by 12.5 km at 0.5 m pixels (about 4 m effective resolution), 19.7 TB, in 75 UTM zones across Africa, South and South-East Asia, Latin America and the Caribbean. Google inferred them from Sentinel-2 imagery centred on 30 June 2018. The GeoTIFFs stay in Google's public Cloud Storage bucket. This collection adds a STAC-GeoParquet tile index in 45 partitions, one per S2 level-2 cell, and two overview COGs at about 1.2 km. Query the whole year at `s3://us-west-2.opendata.source.coop/portolan-mirrors/open-buildings-temporal/open-buildings-temporal-2018/index/s2_cell=*/items.parquet`. Read [AGENTS.md](AGENTS.md) before you read pixels: the bands need masking.

| | |
|---|---|
| GeoTIFFs | 621,243, 19.68 TB, linked in place |
| Raster date | 2018-06-30 |
| Sentinel-2 imagery window | 2018-01-01 to 2018-12-27 |
| Index partitions | 45 (`index/s2_cell=<token>/items.parquet`) |
| UTM zones | 75 |
| Licence | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode), applied by this catalog; Google also offers [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/) |

## Partitions by S2 face

The regions are approximate: an S2 face is a cube face, not a continent, so check a cell's
geometry before you rely on the label.

| Face | Region | Cells | GeoTIFFs |
|---|---|---|---|
| 0 | Africa, and eastern Brazil | 15 | 272,020 |
| 1 | South Asia, South-East Asia and the Indian Ocean | 13 | 140,606 |
| 3 | the western Pacific | 1 | 4,885 |
| 4 | Latin America and the Caribbean | 13 | 191,609 |
| 5 | the southern tips of South America and Africa | 3 | 12,123 |

## Licence

Google shares the data under both [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/legalcode) and the [ODbL 1.0](https://opendatacommons.org/licenses/odbl/1-0/), and each user picks
one. This catalog applies CC BY 4.0. If you need the ODbL instead, for example to combine the data with
OpenStreetMap, you can take the same files under it from Google. Attribute as: Google Open Buildings 2.5D Temporal Dataset, Google Research, CC BY 4.0. Leverages Copernicus Sentinel-2 data (2016-2023) processed by the European Space Agency.

Google's dataset page adds a liability disclaimer: the licensors are not liable for any damages from
use of the material. Read it on the [dataset page](https://sites.research.google/gr/open-buildings/temporal/).

## Maps

The default style draws `overview.tif`: the building_fractional_count band summed per km², a proxy for
buildings per km² (see [AGENTS.md](AGENTS.md) for why it is a proxy).

| Sum per km² | Colour |
|---|---|
| 1 to 10 | `#fff5cc` |
| 10 to 50 | `#fed976` |
| 50 to 200 | `#fd8d3c` |
| 200 to 1,000 | `#e31a1c` |
| 1,000 to 3,000 | `#b10026` |
| 3,000 or more | `#67000d` |

The second style draws `change.tif`, this year minus 2016, per km²:

| Change per km² | Colour |
|---|---|
| below -200 | `#2166ac` |
| -200 to -50 | `#67a9cf` |
| -50 to -10 | `#d1e5f0` |
| -10 to 10 | transparent |
| 10 to 50 | `#fddbc7` |
| 50 to 200 | `#ef8a62` |
| 200 or more | `#b2182b` |

## Provenance

Source: Google's public bucket `gs://open-buildings-temporal-data/v1/` ([Cloud console](https://console.cloud.google.com/storage/browser/open-buildings-temporal-data/v1)),
anonymous and not requester-pays. The tile index is built from Google's 75-zone
set of Earth Engine ingestion manifests for 2018 (`v1/manifests/*_2018_06_30.json`), joined to the
bucket listing for each file's size and MD5. Every tile in a manifest is in the bucket and every
GeoTIFF in the bucket is in exactly one manifest; the build fails otherwise. Overviews come from each
GeoTIFF's own 13 px internal overview, read with two small range requests per file. Nothing is
resampled from full resolution. The scripts are in the [source repository](https://github.com/portolan-mirrors/open-buildings-temporal).

The GeoTIFFs are tiled (512 px blocks), DEFLATE-compressed, with 14 internal overviews, but
`rio cogeo validate` rejects them because the overviews are stored smallest first. GDAL and rasterio
read them over HTTP with range requests all the same. See [AGENTS.md](AGENTS.md).

## Citation

W. Sirko, E. A. Brempong, J. T. C. Marcos, A. Annkah, A. Korme, M. A. Hassen, K. Sapkota, T. Shekel,
A. Diack, S. Nevo, J. Hickey, J. Quinn. [High-Resolution Building and Road Detection from
Sentinel-2](https://arxiv.org/abs/2310.11622), 2023.

## Contact

This mirror: nissim@radiant.earth, [issues](https://github.com/portolan-mirrors/open-buildings-temporal/issues). The data: Google's Open Buildings team, through the
[dataset page](https://sites.research.google/gr/open-buildings/temporal/).
