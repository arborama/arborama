# Data providers

*CC BY 4.0.*

Each provider downloads LiDAR tiles and an orthophoto for the scene's bounding box into `<data>/raw/` (cached; a
second fetch downloads nothing) and records every file with its URL, size, licence and credit line in
`<data>/sources.json`. The credit lines go into the manifest, the viewer's About panel, `arborama credits` and both
exports.

`arborama init` writes each provider's own defaults into `scene.toml` (its dataset, vegetation classes and height
datum, a 'files' photo block where there is no open photo). A key set to `""` counts as unset, so the provider's
default applies. `arborama fetch` checks the file before it downloads anything.

## Finding datasets for a place

`arborama find --bbox lon0,lat0,lon1,lat1` lists what covers a box, newest first:

- `linz`: the LiDAR surveys from OpenTopography's catalogue (the `[lidar] dataset` name, title, dates, DOI and
  height datum), the LINZ elevation collections (`[lidar] stac`) and the aerial photo collections
  (`[ortho] collection`).
- `usgs` (`--provider usgs`): the 3DEP projects (`[lidar] project`).

By hand, the same lists come from:

- OpenTopography's catalogue API, no key needed:
  `https://portal.opentopography.org/API/otCatalog?productFormat=PointCloud&minx=<lon0>&miny=<lat0>&maxx=<lon1>&maxy=<lat1>&detail=false&outputFormat=json&include_federated=false`
  (`alternateName` is the pc-bulk name; `url` is the DOI).
- The LINZ STAC catalogues: `https://nz-imagery.s3.ap-southeast-2.amazonaws.com/catalog.json` and
  `https://nz-elevation.s3.ap-southeast-2.amazonaws.com/catalog.json` list every collection with its title. To list
  one region's folders, ask the bucket with a query:
  `https://nz-imagery.s3.ap-southeast-2.amazonaws.com/?list-type=2&delimiter=/&prefix=canterbury/` (the bare
  `.../canterbury/` address answers NoSuchKey).
- TNM Access for 3DEP: `https://tnmaccess.nationalmap.gov/api/v1/products?datasets=Lidar%20Point%20Cloud%20(LPC)&bbox=<lon0>,<lat0>,<lon1>,<lat1>`.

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
(`https://opentopography.s3.sdsc.edu/pc-bulk/<dataset>/`); `arborama find` gives the names for a place, and
`curl "https://opentopography.s3.sdsc.edu/pc-bulk?list-type=2&delimiter=/&prefix=NZ"` lists them all. Newer surveys (Wellington
City 2025, for one) are on the LINZ Data Service only, which needs a free key; that route is not wired in yet.
OpenTopography gives each dataset a DOI (on the dataset's page at `https://portal.opentopography.org/`); set it as
`doi` under `[lidar]` so the credit line carries it (`init` looks it up). OpenTopography's
[citation policy](https://opentopography.org/citations) asks you to cite the dataset DOI and to acknowledge
OpenTopography in any publication.

`stac` names the survey's LINZ elevation collection (its 1 m DEM, which names the same survey): the point cloud
has no STAC record on the open buckets, so the survey's title, capture dates and **licensor** (often a council or
the company that flew it) come from there. Without it the LiDAR credit names only LINZ: `init` and `fetch` find it
from the dataset and the box when they can, and warn when they cannot. Heights are NZVD2016 (EPSG:7839) for recent
surveys; `init` writes the survey's own datum from OpenTopography (some older ones are NZVD2009, EPSG:4440).

Aerial photos are COGs in the public `nz-imagery` bucket (see "Finding datasets" above). Tiles follow LINZ's Topo50 sheet grid, so the
tiles for a box are found from their names. Licence [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/); each
collection names its licensor (often a council), and the credit line includes it. LINZ's
[attribution guidance](https://www.linz.govt.nz/data/licensing-and-using-data/attributing-linz-data) explains the
credit wording.

## files

Your own LAZ/LAS and GeoTIFF files, in any CRS (reprojected on reading; heights are used as they are, so check
the vertical datum). `licence` and `attribution` are required: every source is credited. Set
`vegetation_classes = []` when the cloud has no vegetation class.

## usgs (United States), experimental

```toml
crs = "EPSG:6347"                 # init: the box's NAD83(2011) UTM zone (3DEP tiles are usually in it)
[lidar]
provider = "usgs"
# project = "NY_New_York_CMGP_SANDY_LiDAR_15"  # optional: one 3DEP project (default: the newest covering the box)
vegetation_classes = "auto"       # the survey's classes 3-5 if it has them, else Arborama classifies
vertical_crs = "EPSG:5703"        # NAVD88
[ortho]
provider = "usgs"
# year = 2022                     # optional: one NAIP year (default: the newest that covers the box)
```

USGS 3DEP point clouds through the National Map's [TNM Access API](https://tnmaccess.nationalmap.gov/api/v1/docs),
no key. When several projects (surveys) cover the box the newest is used, never a mix. Public domain; USGS
[asks](https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits) for the credit "Map services
and data available from U.S. Geological Survey, National Geospatial Program." Many 3DEP tiles carry a coordinate
system only as a name (for example `NAD_1983_2011_UTM_Zone_18N`); Arborama reads the name, and if it cannot, stops
and asks for `[lidar] crs`.

NAIP photos ([USDA Farm Production and Conservation](https://naip-usdaonline.hub.arcgis.com/), public domain) come
from the [Microsoft Planetary Computer](https://planetarycomputer.microsoft.com/dataset/naip)'s STAC API, which
hands out an anonymous read token: no account or key. Only the scene's window of each image is read. NAIP is
0.3-1 m, coarse for leaf colour.

## ahn (Netherlands), experimental

```toml
[lidar]
provider = "ahn"
dataset = "AHN5"                  # or AHN4
vegetation_classes = []           # AHN has no vegetation class
vertical_crs = "EPSG:5709"        # NAP
[ortho]
provider = "ahn"
```

`examples/vondelpark/scene.toml` is a full example (AHN5 is flown leaf-off, so it also joins split crowns with
`[build] crown_merge_drop_m = 1.5`).

[AHN](https://www.ahn.nl/) (Het Waterschapshuis) as 1 km COPC tiles from `basisdata.nl/hwh-ahn/<AHN4|AHN5>_KM/01_LAZ/`;
AHN1-4 are [CC0](https://creativecommons.org/publicdomain/zero/1.0/), AHN5 and AHN6
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).
AHN has no vegetation class, so Arborama's rule classifies vegetation (`lidar.classify_vegetation`: unclassified
points more than 0.5 m above the ground that are one of several returns of a pulse or sit in a rough 1 m cell).
The photo is [PDOK](https://www.pdok.nl/)'s Luchtfoto RGB (8 cm),
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), credit "Beeldmateriaal.nl", fetched by WMS GetMap.

## uk_ea (England), experimental

```toml
[lidar]
provider = "uk_ea"
dataset = "national_lidar_programme_point_cloud"
# year = 2023                     # optional: one survey year (default: the newest of each tile)
vertical_crs = "EPSG:5701"        # ODN
# keep_zip = true                 # keep the downloaded zip (default: deleted once the LAZ is out)
[ortho]
provider = "files"                # no open photo: give your own (see files)
```

Environment Agency National LIDAR Programme point clouds found by the Defra survey search and downloaded as 5 km
zips (about 100 million points and 450 MB each, so a small scene still downloads a whole tile; at the speeds seen so
far that can take a quarter of an hour), from the [Defra Data Services Platform](https://environment.data.gov.uk/).
The LAZ is streamed out of the zip and the zip deleted.
[Open Government Licence v3.0](https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/); credit
"Environment Agency National LIDAR Programme point cloud (<year>): (c) Environment Agency copyright and/or database
right <year>. All rights reserved."
The Environment Agency's and Ordnance Survey's aerial photos are not openly licensed: give your own with `files`.
An open fallback is Copernicus Sentinel-2 (10 m, free and open; credit "Contains modified Copernicus Sentinel data
<year>"), far coarser than an aerial photo.

## denmark, untested

Heights DVR90 (`vertical_crs = "EPSG:5799"`); the photo goes in a `files` block (init writes it). DHM point cloud from [Datafordeler](https://datafordeler.dk/) (Klimadatastyrelsen,
[CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)); needs `DATAFORDELER_API_KEY` (free account). Written from the
service documentation; the classes and the exact credit line are not yet checked.
