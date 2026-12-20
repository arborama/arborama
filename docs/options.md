# Scene options

*CC BY 4.0.*

`scene.toml` keys beyond the bounding box and sources.

## [lidar]

| key | default | what |
|---|---|---|
| `vegetation_classes` | the provider's: `[3, 4, 5]`; `[]` for ahn; `"auto"` for usgs | the survey's vegetation classes; `[]` when it has none (Arborama then classifies); `"auto"` uses 3-5 when the box has returns in them |
| `vertical_crs` | the provider's: `EPSG:7839` linz, `EPSG:5709` ahn, `EPSG:5701` uk_ea, `EPSG:5703` usgs, `EPSG:5799` denmark; none for files | the heights' datum, used to place 3D Tiles on the ellipsoid (export stops if the geoid grid cannot be applied, and warns when no datum is known) |
| `crs` | the files' own | the LAZ files' horizontal CRS, when the files do not carry a readable one |
| `stac` | found by `init` / `fetch` (linz) | the survey's LINZ elevation STAC path: its title, dates and licensor go into the credit |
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

## `arborama uncertainty`

Command-line options (not `scene.toml` keys). Outputs: `out/uncertainty/<key>.json` (arm G) or
`out/uncertainty/M/<key>.json` (arm M), schema `schemas/tree-uncertainty-2.schema.json`, with `summary.csv` and
`spread_gate.json` (`schemas/uncertainty-spread-gate-1.schema.json`) beside them. A tree whose file was written with the
same options is skipped.

| option | default | what |
|---|---|---|
| `--arm` | `G` | `G`: each member redraws the guessed parts only (branching and leaf layout, leaf texture, the stem diameter's allometry residual, foliage density where guessed), as in 0.1. `M`: each member also resamples the airborne returns (every pulse within 10 m of the crown outline, with replacement, a pulse's returns together), rebuilds the local canopy height model, crown outline, seed and segmentation, and takes the crown whose seed is nearest the full-data seed (a member with none within 5 m fails) |
| `--members` | 32 | members per tree |
| `--seed` | 0 | seed of every random draw. Member k's generators are numpy `default_rng([seed, crc32(key), k, stream])`, stream 0 for the guessed parts, 1 for the resampling, 2 for the surface samples; so a member is reproduced on its own and both arms draw the same guessed parts for the same member. The growth model's seed is the key plus `~k` (`~s<seed>~k` when the seed is not 0) |
| `--dbh-height-m` | 1.3 | height at which the model stem's diameter is reported (`scored.dbh_cm`). The build still sets the stem to the DBH at 1.4 m |
| `--trunk-height-m` | 1.3 | height of the model stem centre reported as the trunk position (`scored.trunk_xy_m`); 0 for the stem base |
| `--unit` | `pulse` | arm M: `pulse` (GPS time; returns without one are drawn one by one) or `strip` (whole flight strips by point source ID, for trees whose own returns come from 3 or more strips; others fail with the reason) |
| `--segments` | `own` | arm M: `own` (rebuild the segmentation) or `given` (draw only the pulses of the tree's own returns, keep only those returns and skip segmentation) |
| `--surfaces` | off | also write each member's leaf cards and wood cylinders, in the scene frame, to `surfaces/<key>/mNN.npz` |
| `--limit`, `--keys`, `--workers` | | as for `build` |

Arm M reads `work/veg_gps.npy` and `work/veg_psid.npy`, written by the surfaces stage from Arborama 0.2. For a scene
built earlier, run `arborama build <scene> --stage surfaces,crowns --force` first.

## [render]

| key | default | what |
|---|---|---|
| `when` | early afternoon in midsummer for the hemisphere | local date and time the viewer and `arborama render` start at |

Environment: `ARBORAMA_DATA` (where scene data go), `ARBORAMA_LIBRARY` (texture cache), `ARBORAMA_BLENDER`,
`ARBORAMA_PACK=0` (write unquantised GLB files), `PROJ_NETWORK=OFF` (keep PROJ from fetching geoid grids; export then
stops when a grid is needed), `ARBORAMA_DEBUG=1` (show the traceback behind a one-line error).
