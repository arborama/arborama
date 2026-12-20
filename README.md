# Arborama

Arborama builds a 3D scene of a real place from open airborne LiDAR and an orthophoto: the ground, the
buildings, and a model of every tree, grown inside that tree's own LiDAR returns. One build feeds both a
Blender (Cycles) scene for renders and a web viewer that streams the scene from static files.

Every part of every model is labelled **measured**, **estimated** or **guessed**, and the label travels with it:
into each tree's `evidence.json`, the GLB files, the scene manifest, the viewer's tree panel and the evidence
table written beside every render.

**This is not a scientific inventory.** Trees are found in the LiDAR by a rules-based method (a watershed of the
canopy height model), so some crowns are split or merged wrongly. Branches and leaves are drawn by a growth
model inside each crown: they are plausible, not observed. Species are not known. Use the scenes for
visualisation, planning conversations and teaching, not for counts, sizes or values of individual trees.

## What it does

| step | what | evidence |
|---|---|---|
| fetch | downloads the LiDAR tiles and orthophoto for a bounding box and records each source's licence and credit | |
| ground | mean height of the ground returns per 0.5 m cell; gaps filled by smoothing | measured (filled gaps estimated) |
| crowns | canopy height model; tree tops by a height-dependent window ([Popescu and Wynne 2004](docs/related-work.md#methods-used)); marker-controlled watershed | crown outline and height measured; stem position estimated (the crown's highest point) |
| each tree | the crown's own vegetation returns set an envelope (radius per height band and compass sector); branches grow into it by space colonisation ([Runions, Lane and Prusinkiewicz 2007](docs/related-work.md#methods-used)), held to the crown's height, crown base and spread; pipe-model branch radii scaled to a stem diameter from published allometry ([Jucker et al. 2017](docs/related-work.md#methods-used)); leaf cards tuned to a foliage density; leaf colour tinted from the crown's own colour in the orthophoto | see below |
| buildings | the LiDAR's building class gridded as roofs, with vertical walls | roofs measured, walls guessed |
| outputs | GLB models (LOD0 and LOD1) of every tree, terrain tiles with the photo draped, a building mesh, `manifest.json` (schema `arborama.scene-manifest/1`), `evidence.csv` | |

What each label means for a tree:

- **measured**: read straight from a source dataset. A tree's height (99th percentile of its returns above the
  ground), its crown spread and outline, and its envelope.
- **estimated**: computed from measured data by a stated method. The stem position, the crown base, the trunk
  size (allometry), the leaf colour (photo ratio, clamped). Stem diameters from allometry are rough: published
  equations are fitted to other trees, not to the one in the scene. The `usda_utd_urban` preset is the same model
  form fitted to the open USDA Urban Tree Database; set it with `[build] allometry` (see `docs/options.md`).
- **guessed**: a default, a template or the growth model's own choice. The branches, the twigs, the leaf
  texture (a CC0 photo of some other plant's leaves), the bark, the growth form (from crown shape alone).

Each tree's `evidence.json` gives the basis of every part in words, and a one-line summary ("Shape drawn by a growth
model inside this crown's own ... LiDAR returns. Trunk position and size are estimated; branches are not
measured.") that the viewer shows. The automatic checks in each tree's `stats.json` compare the model with the same
returns it was grown into: they show the build kept to its inputs, not that the tree looks real.

## Install

Python 3.11 or later. Arborama is installed from a clone (an editable install), because the web viewer, the texture
catalogue and the Blender add-on live beside the Python package.

```bash
git clone https://github.com/arborama/arborama.git && cd arborama
python3 -m venv .venv && source .venv/bin/activate && pip install -e ".[test]"
```

Renders need [Blender](https://www.blender.org/) 4.2 or later (tested with 5.3). The add-on in
`blender/arborama_blender/` runs as a script; to use it inside Blender's interface, zip that folder and install it
as an add-on (File > Import > Arborama scene).

## Quick start

About 6 ha of the Wellington Botanic Garden (712 trees), from open data: a 120 MB download and a build of about
eight minutes on a laptop with the scene's 4 workers (about 12 minutes on 2). Each worker builds one tree at a time
and needs about 1.2 GB of memory, so 4 workers want about 5 GB free; on a smaller machine pass `--workers 2`.
Leave about 1 GB of disk free: about 800 MB goes into the scene folder and about 40 MB of textures into
`~/.cache/arborama/library` (set `ARBORAMA_LIBRARY` to keep the textures elsewhere, for example on a bigger drive;
`ARBORAMA_DATA` does the same for scene data).

```bash
arborama library                         # CC0 leaf and bark textures, once
arborama fetch examples/quickstart
arborama build examples/quickstart       # --workers 2 on a machine with less than 5 GB free
arborama serve examples/quickstart       # then open http://127.0.0.1:8765
```

## Use

```bash
arborama find  --bbox 174.7640,-41.2875,174.7720,-41.2790     # the LiDAR surveys and photos covering a box
arborama init  myscene --bbox 174.7640,-41.2875,174.7720,-41.2790 --provider linz \
    --lidar NZ19_Wellington --ortho wellington/wellington_2021_0.075m/rgb/2193      # writes myscene/scene.toml
arborama fetch myscene                       # LiDAR + orthophoto, cached; licences into sources.json
arborama build myscene                       # resumable stages; --stage, --limit N, --workers N
arborama render myscene [job.json]           # Cycles still; default an oblique overview
arborama serve myscene                       # web viewer on http://127.0.0.1:8765
arborama credits myscene                     # credit text for every source the scene used
arborama export myscene                      # 3D Tiles (out/tileset.json) and CityJSON (out/scene.city.json)
arborama uncertainty myscene [--arm M]      # error bars: rebuild trees varying their guessed parts (M: and returns)
arborama repack myscene                      # quantise an older scene's GLB files (new builds are packed already)
```

`--lidar` and `--ortho` name the provider's datasets (for `linz`, an OpenTopography point cloud name and a LINZ
nz-imagery collection; `arborama find` lists them, see `docs/providers.md`). For `linz`, `init` also looks up the
survey's DOI, height datum and LINZ elevation `stac` path, which puts the survey's licensor into the credit (pass
`--stac` to give it yourself). `init` writes each provider's own defaults (dataset, vegetation classes, height
datum) and a render time in midsummer for the hemisphere; a key left as `""` means the default. Check `[lidar]` and
`[ortho]` in `scene.toml` before `fetch`.

Large inputs and outputs go to the scene's `data_dir` (or `$ARBORAMA_DATA/<name>`), never into git. Photo leaf and
bark textures (CC0) are downloaded and built once with `arborama library`; without them Arborama draws its own
leaf textures and procedural bark.

**Other tools.** `arborama export` writes a 3D Tiles 1.1 tileset over the scene's own GLB files (Cesium, ArcGIS,
deck.gl, Unreal through Cesium), placed on the globe through the survey's vertical datum (PROJ fetches the geoid
grid from cdn.proj.org; if it cannot, the export stops rather than place the tiles tens of metres off), and a
CityJSON 2.0 file with every tree as a vegetation object: CityGML attributes, the
evidence labels, and the convex hull of its own LiDAR returns as geometry. GLB files are quantised
(`KHR_mesh_quantization`: positions to within 0.1 mm, about a third smaller, read by three.js, CesiumJS and Blender).

**Error bars.** `arborama uncertainty` rebuilds each tree as an ensemble of 32 members (`--members`). In arm G (the
default, as in 0.1) each member draws the tree's guessed parts afresh: branching, leaf layout, leaf texture, foliage
density where guessed, and the stem diameter within the allometry's spread for single trees. In arm M (`--arm M`)
each member also resamples the airborne pulses within 10 m of the crown with replacement and rebuilds the crown
from them, so its height, crown base, crown radius, envelope and trunk position vary too. Each member reports leaf
area, wood volume, shade on the ground at two sun heights, sky seen through the crown, and the quantities of the
calibration study: height, crown base, crown radius, trunk position, stem diameter at 1.3 m, wood volume of
branches of 5 cm or more, a day's shadow at midsummer, and the crown envelope per height band and compass sector with
each cell's evidence class. Each tree gets central 50%, 80% and 90% bands. Whether the bands hold at their stated
rates is what `docs/calibration/PREREGISTRATION.md` tests; until then the spread shows what the varied parts can
change, not the error against the real tree.

A render job is JSON: `{"camera": {"position": [x, y, z], "look_at": [x, y, z], "lens_mm": 28}, "when":
"2027-01-20T16:30", "size": [1920, 1080], "samples": 128}`, positions in the scene's local frame (see the
manifest's `origin`). The sun and sky follow the date and time at the scene; without `when`, renders and the viewer
start at the scene's `[render] when`, else early afternoon in midsummer. In the viewer started by `arborama
serve`, **Render this view in Cycles** sends the current camera and time to Blender and shows the result.

## Data providers

| provider | LiDAR | orthophoto | licence | status |
|---|---|---|---|---|
| `linz` (New Zealand) | LINZ classified point clouds via OpenTopography | LINZ aerial photos (nz-imagery, STAC) | CC BY 4.0; credit names each survey's licensor | used for the demo |
| `files` | your own LAZ/LAS | your own GeoTIFF | as you state it (required) | tested |
| `usgs` (United States) | USGS 3DEP via the National Map | USDA NAIP via the Microsoft Planetary Computer | public domain | experimental |
| `ahn` (Netherlands) | AHN 1 km COPC tiles | PDOK Luchtfoto 8 cm | AHN1-4 CC0, AHN5-6 CC BY 4.0; photo CC BY 4.0 | experimental; Vondelpark demo |
| `uk_ea` (England) | Environment Agency National LIDAR Programme | none open: use `files` (init writes the block) | Open Government Licence v3.0 | experimental |
| `denmark` | DHM point cloud (needs a free Datafordeler key) | use `files` | CC BY 4.0 | untested |

AHN and many 3DEP projects have no vegetation class. For `ahn` the default is `vegetation_classes = []` and for
`usgs` it is `"auto"` (the survey's own classes when it has them); Arborama then classifies vegetation with a simple
rule (`arborama.lidar.classify_vegetation`), and says so in the evidence. See `docs/providers.md`.

## Demo: Wellington Botanic Garden

`examples/wellington-botanic-garden/scene.toml` builds 63 ha (670 x 945 m) of the Wellington Botanic Garden, Te
Whanganui-a-Tara, from open data only:

- LiDAR: Wellington City, New Zealand 2019-2020, Toitū Te Whenua Land Information New Zealand and Wellington City
  Council, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), distributed by OpenTopography,
  [doi:10.5069/G9K935QX](https://doi.org/10.5069/G9K935QX);
- orthophoto: Wellington 0.075m Urban Aerial Photos (2021), Toitū Te Whenua Land Information New Zealand and
  Wellington City Council, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/), from the
  [LINZ nz-imagery bucket](https://nz-imagery.s3.ap-southeast-2.amazonaws.com/);
- leaf textures: [ambientCG](https://ambientcg.com/) leaf sets (CC0); bark: [Poly Haven](https://polyhaven.com/) (CC0).

```bash
export ARBORAMA_DATA=/path/to/a/big/drive
arborama fetch examples/wellington-botanic-garden
arborama build examples/wellington-botanic-garden
arborama render examples/wellington-botanic-garden
arborama serve examples/wellington-botanic-garden
```

See `docs/demo-wellington.md` for the sizes and times of a full build. The LiDAR (2019-20) and the photo (January
2021) are a year apart; trees planted, felled or grown since then are wrong in the scene.

## Demo: Vondelpark, Amsterdam

`examples/vondelpark/scene.toml` builds the Vondelpark and the blocks round it from [AHN5](https://www.ahn.nl/) point clouds (Het
Waterschapshuis, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)) and the
[PDOK](https://www.pdok.nl/) aerial photo (Beeldmateriaal.nl, [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)): 3,424 trees and 265 buildings
from about 1.2 GB of downloads. AHN has no vegetation class, so Arborama classifies vegetation itself, keeping clear of
the building class, and both AHN5 and the photo are leaf-off, so crowns are joined by saddle height
(`crown_merge_drop_m`). The trees are drawn in leaf; the leaves are guessed in every tree's evidence.

## Cite

Arborama is archived on Zenodo: [10.5281/zenodo.25432652](https://doi.org/10.5281/zenodo.25432652)
(every version; 0.1.0 is [10.5281/zenodo.25432653](https://doi.org/10.5281/zenodo.25432653)).
`CITATION.cff` has the details, and GitHub's "Cite this repository" uses it.
Please also credit the data sources each scene lists (`arborama credits`).

## Licences

- Core (`src/`), viewer (`viewer/`, except `viewer/vendor/`), `tools/`, `tests/`, `examples/` and `schemas/`:
  MIT (`LICENSE`).
- `CITATION.cff`, `CHANGELOG.md`, `.zenodo.json`, `pyproject.toml` and `.github/`: MIT.
- Blender add-on (`blender/arborama_blender/`): GPL-3.0-or-later, as Blender's Python API requires.
- Documentation (this file, `CONTRIBUTING.md`, `docs/`): CC BY 4.0.
- Texture catalogue (`library/`) and the leaf textures Arborama draws: CC0 1.0.
- Third-party: three.js in `viewer/vendor/` (MIT); two ideas adapted from blender-anything (MIT). See `NOTICE`.

Copyright 2026 Tim Welch. Developed for [ALTO](https://alto.org.nz), the Aotearoa Long-term Tree Observatory; Arborama
is a separate, general tool.

## Methods it builds on

Full references, with DOIs, are in [docs/related-work.md](docs/related-work.md).

- Space colonisation: [Runions, Lane and Prusinkiewicz (2007)](docs/related-work.md#methods-used).
- Pipe model: [Shinozaki et al. (1964)](docs/related-work.md#methods-used).
- Tree tops: [Popescu and Wynne (2004)](docs/related-work.md#methods-used).
- Stem diameter from height and crown diameter: [Jucker et al. (2017)](docs/related-work.md#methods-used).
- Crown base defaults: USDA Forest Service Urban Tree Database
  ([McPherson, van Doorn and Peper 2016](docs/related-work.md#methods-used)).
- Sun position: [NOAA's solar calculator (Meeus)](docs/related-work.md#methods-used).
- Recording what each part of a reconstruction rests on: the
  [London Charter](docs/related-work.md#methods-used) for the computer-based visualisation of heritage.
- Close work on trees from airborne LiDAR or photos: [Hu et al. (2017), Tree-D Fusion (Lee et al. 2024) and
  others](docs/related-work.md#nearest-work-on-trees).
