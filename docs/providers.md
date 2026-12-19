# Data providers

*CC BY 4.0.*

Each provider downloads LiDAR tiles and an orthophoto for the scene's bounding box into `<data>/raw/` (cached; a
second fetch downloads nothing) and records every file with its URL, size, licence and credit line in
`<data>/sources.json`. The credit lines go into the manifest, the viewer's About panel and `arborama credits`.

## linz (New Zealand)

```toml
[lidar]
provider = "linz"
dataset = "NZ19_Wellington"                                # OpenTopography pc-bulk name
doi = "10.5069/G9K935QX"                                   # OpenTopography dataset DOI, put in the credit line
stac = "wellington/wellington-city_2019-2020/dem_1m/2193"  # LINZ elevation STAC: title, licensor, dates
[ortho]
provider = "linz"
collection = "wellington/wellington_2021_0.075m/rgb/2193" # nz-imagery STAC collection
```

LINZ's classified point clouds are mirrored by OpenTopography in a public bucket
(`https://opentopography.s3.sdsc.edu/pc-bulk/<dataset>/`); list the dataset names with
`curl "https://opentopography.s3.sdsc.edu/pc-bulk?list-type=2&delimiter=/&prefix=NZ"`. Newer surveys (Wellington
City 2025, for one) are on the LINZ Data Service only, which needs a free key; that route is not wired in yet.
OpenTopography gives each dataset a DOI (on the dataset's page at `https://portal.opentopography.org/`); set it as
`doi` under `[lidar]` so the credit line carries it. OpenTopography's
[citation policy](https://opentopography.org/citations) asks you to cite the dataset DOI and to acknowledge
OpenTopography in any publication.

Aerial photos are COGs in the public `nz-imagery` bucket; browse collections at
`https://nz-imagery.s3.ap-southeast-2.amazonaws.com/<region>/`. Tiles follow LINZ's Topo50 sheet grid, so the
tiles for a box are found from their names. Licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); each
collection names its licensor (often a council), and the credit line includes it. LINZ's
[attribution guidance](https://www.linz.govt.nz/data/licensing-and-using-data/attributing-linz-data) explains the
credit wording.

## files

Your own LAZ/LAS and GeoTIFF files, in any CRS (reprojected on reading; heights are used as they are, so check
the vertical datum). `licence` and `attribution` are required: every source is credited. Set
`vegetation_classes = []` when the cloud has no vegetation class.

## usgs (United States), experimental

USGS 3DEP point clouds and USDA NAIP through the National Map's
[TNM Access API](https://tnmaccess.nationalmap.gov/api/v1/docs), no key. Public domain; USGS
[asks](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) for the credit "Map services
and data available from U.S. Geological Survey, National Geospatial Program." NAIP:
[USDA Farm Production and Conservation](https://naip-usdaonline.hub.arcgis.com/), public domain. Many
projects classify only ground: set `vegetation_classes = []`. NAIP is 0.3-1 m, coarse for leaf colour.

## ahn (Netherlands), experimental

[AHN](https://www.ahn.nl/) (Het Waterschapshuis) as 1 km COPC tiles from `basisdata.nl/hwh-ahn/<AHN4|AHN5>_KM/01_LAZ/`;
AHN1-4 are [CC0](https://creativecommons.org/publicdomain/zero/1.0/), AHN5 and AHN6
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
AHN has no vegetation class, so Arborama's rule classifies vegetation (`lidar.classify_vegetation`: unclassified
points more than 0.5 m above the ground that are one of several returns of a pulse or sit in a rough 1 m cell).
The photo is [PDOK](https://www.pdok.nl/)'s Luchtfoto RGB (8 cm),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), credit "Beeldmateriaal.nl", fetched by WMS GetMap.

## uk_ea (England), experimental

Environment Agency National LIDAR Programme point clouds found by the Defra survey search and downloaded as 5 km
zips (about 100 million points each, so a small scene still downloads a large tile), from the
[Defra Data Services Platform](https://environment.data.gov.uk/).
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/); credit
"(c) Environment Agency copyright and/or database right. All rights reserved."
The Environment Agency's and Ordnance Survey's aerial photos are not openly licensed: give your own with `files`.

## denmark, untested

DHM point cloud from [Datafordeler](https://datafordeler.dk/) (Klimadatastyrelsen,
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)); needs `DATAFORDELER_API_KEY` (free account). Written from the
service documentation; the classes and the exact credit line are not yet checked.
