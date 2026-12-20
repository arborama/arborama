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
`out/uncertainty/M/<key>.json` (arm M), in a `given/` folder below these with `--segments given`, schema
`schemas/tree-uncertainty-2.schema.json`, with `summary.csv` and `spread_gate.json`
(`schemas/uncertainty-spread-gate-1.schema.json`) beside them. A tree is skipped when its file was written with the
same run record: every option that changes its output (arm, members, seed, the two heights, unit, segments,
surfaces), the scene's crown settings, `crown_base_rule` and `allometry`, the texture library's version, and
fingerprints of the scene's work files (and of the given segments). Rebuilding the scene or adding `--surfaces` runs
the tree again. A missing member surface also causes a rebuild when surfaces are requested.

The summary and spread gate cover only the trees selected in this invocation, including reused results.
The per-tree JSON and CSV report valid member counts and eligibility for each quantity. For a 32-member run
the minimum is 28, after excluding failed builds and, for log quantities, nonpositive values. A tree with
too few values is listed in `insufficient_members` for that quantity and prevents a pass. Its bands are
diagnostic only. Other ensemble sizes need two valid values to compute spread. A positive spread on a
test scene alone says nothing about coverage. The registered gate uses five development trees under
LINZ-mid, F1, in both arms.

| option | default | what |
|---|---|---|
| `--arm` | `G` | `G`: each member redraws the guessed parts only (branching and leaf layout, leaf texture, the stem diameter's allometry residual, foliage density where guessed), as in 0.1; height, crown base, crown radius, envelope and trunk position (including a guessed trunk lean, drawn from the tree's own key) are held. `M`: each member also resamples the airborne returns (every pulse within 10 m of the crown outline, ground-only pulses included, with replacement, a pulse's returns together), rebuilds the local canopy height model, crown outline, seed and segmentation from the drawn vegetation returns, and takes the crown whose seed is nearest the full-data seed (a member with none within 5 m fails). The ground model stays the full-data build's |
| `--members` | 32 | members per tree |
| `--seed` | 0 | seed of every random draw. Member k's generators are numpy `default_rng([seed, crc32(key), k, stream])`, stream 0 for the guessed parts, 1 for the resampling, 2 for the surface samples; so a member is reproduced on its own and both arms draw the same guessed parts for the same member. The growth model's seed is the key plus `~k` (`~s<seed>~k` when the seed is not 0) |
| `--dbh-height-m` | 1.3 | height at which the model stem's diameter is reported (`scored.dbh_cm`). The build still sets the stem to the DBH at 1.4 m |
| `--trunk-height-m` | 1.3 | height of the model stem centre reported as the trunk position (`scored.trunk_xy_m`); 0 for the stem base |
| `--unit` | `pulse` | arm M: `pulse` (GPS time; returns without one are drawn one by one) or `strip` (whole flight strips by point source ID, for trees whose own returns come from 3 or more strips; others fail with the reason) |
| `--segments` | `own` | `own`: the scene's crowns (arm M rebuilds the segmentation). `given`: the trees are the segments in `--given` (below); arm M draws only the pulses of each segment and skips segmentation, arm G builds every member from the whole segment |
| `--given` | none | with `--segments given`: a folder of given segments, one `<key>.npz` a tree |
| `--surfaces` | off | also write each member's leaf cards and wood cylinders, in the scene frame, to `surfaces/<key>/mNN.npz` |
| `--limit`, `--keys`, `--workers` | | as for `build` |

Arm M and given segments read `work/veg_gps.npy`, `work/veg_psid.npy` and `work/other_*.npy` (every return in the
box that is not a vegetation return, with its class, GPS time and strip), written by the surfaces stage from Arborama
0.2. For a scene built earlier, run `arborama build <scene> --stage surfaces,crowns --force` first.

### Given segments

For tracks that supply each tree's segment (`docs/calibration/PREREGISTRATION.md`, sections 5, 7.2 and 7.3). One
NumPy `.npz` file a tree, named `<key>.npz`; the key names the tree in the outputs. The scene must cover the
segments (its grid, ground model and, for a mask, its returns are used). Two forms:

| form | arrays | the segment |
|---|---|---|
| points | `xyz` (n, 3), world coordinates in the scene's CRS, metres; optional `gps` (n,) GPS time (NaN or 0 where missing), `psid` (n,) point source ID, `cls` (n,) class; optional `ground_xyz` (m, 3) | every return in `xyz`. Returns of class 2 are the provider's ground: they are drawn with their pulses but are not the tree's. The ground is built from the class 2 returns and `ground_xyz` (never drawn) by the build's ground rule at the scene's DEM cell; with no ground returns, the scene's ground model is used |
| mask | `ring` (k, 2) world polygon; or `mask` (ny, nx) booleans, row 0 south, with `mask_origin` (x0, y0), the world position of its south-west corner, and `mask_cell` (metres) | every return of the scene inside the mask, of every class. Class 2 returns are ground; the ground model is the scene's, built from the provider's class 2 returns |

A member draws the segment's pulses (or strips) with replacement, a pulse's returns together, and its tree is every
drawn return that is not ground: no segmentation, no 1 m floor on returns, no 2 m canopy floor, no minimum crown
area and no 5 m seed rule. Its canopy height model is built from those returns on the scene's CHM grid; the crown is
every cell holding a return above the ground (with the model's pit filling), its area gives the crown radius, and its
highest cell is the seed and stem position (or the returns' centroid with `stem_rule = "centroid"`). A member fails
only when its draw holds no return of the tree. In arm G every member is built from the whole segment. The output
records the file's name and sha256 (`given_segment`), never its path.

## [render]

| key | default | what |
|---|---|---|
| `when` | early afternoon in midsummer for the hemisphere | local date and time the viewer and `arborama render` start at |

Environment: `ARBORAMA_DATA` (where scene data go), `ARBORAMA_LIBRARY` (texture cache), `ARBORAMA_BLENDER`,
`ARBORAMA_PACK=0` (write unquantised GLB files), `PROJ_NETWORK=OFF` (keep PROJ from fetching geoid grids; export then
stops when a grid is needed), `ARBORAMA_DEBUG=1` (show the traceback behind a one-line error).
