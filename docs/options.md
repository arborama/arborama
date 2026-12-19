# Scene options

*CC BY 4.0.*

`scene.toml` keys beyond the bounding box and sources.

## [lidar]

| key | default | what |
|---|---|---|
| `vegetation_classes` | `[3, 4, 5]` | the survey's vegetation classes; `[]` when it has none (Arborama then classifies) |
| `vertical_crs` | `EPSG:7839` for linz | the heights' datum, used to place 3D Tiles on the ellipsoid |
| `doi` | none | the dataset's DOI (`linz` only: the OpenTopography dataset DOI); added to the credit line; other providers ignore it |
| `keep_pulses` | `1.0` | below 1, thin the cloud by whole pulses (to test how sparse a survey can be) |

## [build]

| key | default | what |
|---|---|---|
| `workers` | 4 | parallel tree builds |
| `dem_cell_m`, `chm_cell_m` | 0.5 | ground and canopy height model cells |
| `min_tree_height_m`, `min_crown_area_m2` | 3, 4 | smallest crown kept |
| `drape_cell_m` | 0.15 | orthophoto resolution for the terrain drape |
| `allometry` | `global` | stem-diameter equation: `global`, `australasia_temperate_mixed`, `nearctic_temperate_mixed`, `palearctic_temperate_mixed` (Jucker et al. 2017), `usda_utd_urban` (the same model form fitted to the open USDA Urban Tree Database) |
| `crown_base_rule` | `p5` | crown base from the tree's returns above 1 m: `p5` (5th percentile) or `lowest` (the lowest return above 1 m; sensitive to stray returns) |
| `stem_rule` | `top` | stem position: `top` (the crown's highest point) or `centroid` (the mean horizontal position of the crown's returns, when it has 30 or more; the real stem may stand elsewhere under the crown) |
| `crown_merge_drop_m` | 0 | above 0, join neighbouring crowns whose shared boundary is within this many metres of the lower top (one crown read as several, as leaf-off LiDAR often gives) |
| `keys_file` | none | build only the listed trees |
| `tree_limit` | 0 | build only the N tallest trees (tests) |
| `debug_png` | false | a side and top debug image per tree |

Environment: `ARBORAMA_DATA` (where scene data go), `ARBORAMA_LIBRARY` (texture cache), `ARBORAMA_BLENDER`,
`ARBORAMA_PACK=0` (write unquantised GLB files), `PROJ_NETWORK=ON` (geoid grids for 3D Tiles).
