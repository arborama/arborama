# Demo: Wellington Botanic Garden

*CC BY 4.0. Built on 18 December 2026 on an Apple M4 Pro with 24 GB, with Blender 5.3.0.*

`examples/wellington-botanic-garden/scene.toml`: 670 x 945 m (63 ha) round the Wellington Botanic Garden, Te
Whanganui-a-Tara, plus a 25 m margin so crowns at the edge are whole.

## Sources

| | dataset | licence | size |
|---|---|---|---|
| LiDAR | Wellington City, New Zealand 2019-2020 point cloud, captured 19 Mar 2019 to 13 Mar 2020: Toitū Te Whenua Land Information New Zealand and Wellington City Council; distributed by OpenTopography (`NZ19_Wellington`, [doi:10.5069/G9K935QX](https://doi.org/10.5069/G9K935QX)); 26 points/m2, classes 2, 3, 4, 5, 6 | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 6 tiles, 216 MB |
| photo | Wellington 0.075m Urban Aerial Photos (2021), 12 Jan 2021: Toitū Te Whenua Land Information New Zealand and Wellington City Council; from the [LINZ nz-imagery bucket](https://nz-imagery.s3.ap-southeast-2.amazonaws.com/) | [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/) | 16 tiles, 349 MB |
| leaves | [ambientCG](https://ambientcg.com/) LeafSet001, 002, 004, 014, 019, 022, 024 | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) | |
| bark | [Poly Haven](https://polyhaven.com/) bark_brown_02, pine_bark | [CC0](https://creativecommons.org/publicdomain/zero/1.0/) | |

Cite the LiDAR as: Toitū Te Whenua Land Information New Zealand and Wellington City Council (2020). Wellington City,
New Zealand 2019-2020. Collected by Aerial Surveys, distributed by OpenTopography and LINZ.
https://doi.org/10.5069/G9K935QX. OpenTopography's [citation policy](https://opentopography.org/citations) asks
for the dataset DOI and an acknowledgement of OpenTopography.

The LiDAR and the photo are about a year apart, so trees planted, felled or grown in between are wrong.

## What was built

- 8,142 trees: crowns at least 3 m tall with at least 4 m2 of crown, whose tops lie inside the box. 537 read as
  conifers from their crown shape (guessed). Heights: median 10.3 m, tallest 60.1 m.
- 343 buildings from the LiDAR's building class (roofs measured, walls guessed).
- Terrain: 0.5 m ground model, 35 tiles of 160 m for the viewer, the photo draped at 0.15 m.

Evidence over all trees: position estimated (8,142); height, spread and envelope measured (8,142; envelope guessed
for 2 crowns with too few returns); crown base estimated (8,130) or guessed (12); trunk size estimated; branches,
leaves and foliage density guessed; leaf colour estimated (8,131) or guessed (11).

Checks (each compares a tree with the LiDAR returns it was grown into): height error median 0.24 m, 90% within
0.36 m; top-view overlap with the returns (IoU) median 0.66 against a pass mark of 0.7, lower for the many small
crowns of the native forest. 2,741 trees (34%) pass every check; every tree's own results are in its `stats.json`.

## Times and sizes

| stage | time | output |
|---|---|---|
| fetch | about 3 min (home broadband) | 565 MB |
| surfaces | 34 s | |
| ortho | 4 s | |
| crowns | 38 s | work folder 578 MB |
| trees | 53 min on 5 workers (a GPU render was running at the same time) | 8.5 GB: LOD0 6.8 GB, LOD1 1.0 GB |
| terrain, buildings, manifest | 20 s | 76 MB, 18 MB, manifest 7.5 MB |
| viewer folder (`serve --build-only`) | 9 s (hard links) | 7.9 GB, 16,328 files; 5.2 GB after `arborama repack` (quantised GLB files) |

The viewer loads the manifest, terrain and buildings, then the models of the nearest trees in view (at most 24 LOD0
within 45 m and 1,200 LOD1 within 500 m); other trees are drawn as instanced crown shapes sized and coloured from the
manifest.

## Render

`arborama render examples/wellington-botanic-garden examples/wellington-botanic-garden/jobs/hero.json`: an oblique
view from above the Lady Norwood Rose Garden looking south-west over the garden, 20 January 2027 at 10:30 NZDT (sun
46 degrees up, from the east-north-east), 1600 x 900, 64 samples with denoising, Cycles on the CPU. The scene held
43.9 million triangles (terrain at 0.5 m, 343 buildings, 315 trees at LOD0 within 160 m of the camera and 7,701 at
LOD1; 126 behind the camera left out). Building the scene took 74 s and the whole render 2 min 18 s; the image is
3.4 MB, written to `<data>/out/renders/hero/` with `evidence.json` and `evidence.csv` for every object. In the top
right corner the view reaches past the data: the flat surface there is the guessed horizon disc.
