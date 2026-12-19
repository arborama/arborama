# Where the code came from

*CC BY 4.0.*

Arborama was started on 18 December 2026 as a new repository. Code was ported file by file from the author's
earlier, private tree-modelling and Blender scene code written for ALTO; each file was read before porting, and
anything tied to a particular place, a private data source or a private machine was removed or rewritten. No
history was carried over.

| here | change on porting |
|---|---|
| `src/arborama/trees/procedural.py` | growth model kept; the spec step rewritten for open inputs (LiDAR crowns, an optional inventory with Arborama's own field names); defaults now published (Jucker et al. 2017; USDA Urban Tree Database) or stated as guesses; textures shared between trees; LOD1 added |
| `trees/skeleton.py`, `radii.py`, `mesh.py`, `foliage.py`, `crown.py`, `metrics.py`, `gltf.py` | kept, with references to the earlier code base removed; `crown.py` keeps only the occupancy grid and openness rays; `gltf.py` gained the GLB writer, shared texture files and vertex colours |
| `trees/palm.py` | only the palm template kept (fronds fitted to a tree's height, crown base and spread); scan-fitting functions not ported |
| `trees/textures.py`, `leafclean.py`, `leaflib.py` | only general helpers kept (colour checks, bleeding, normal maps, procedural bark); photo-cutting functions and their thresholds were not ported, because they had been tuned on photos that cannot be published |
| `trees/allometry.py` | rewritten: published coefficients only; `fit()` for a user's own inventory |
| `trees/barklib.py` | procedural bark by genus or growth form (colours are general descriptions, labelled guessed) |
| `trees/drawn_atlas.py` | conifer textures kept; a broadleaf texture added |
| `lidar.py` | ground grid, sampler, top-owner raster and canopy colour ported; reading, reprojection, CHM and the vegetation classifier new |
| `crowns.py`, `build.py`, `outputs.py`, `library.py`, `providers/`, `viewer.py`, `render.py`, `cli.py` | new |
| `blender/arborama_blender/glb_io.py`, `sun.py` | ported; the sun now takes any place and time zone and the scene's grid convergence |
| `blender/arborama_blender/scene.py` | new scene builder, with the sky calibration, materials, evidence tags and device choice ported from the earlier scene code |
| `viewer/` | new (three.js r186); the leaf-card bowing follows the earlier viewer |

Kept out on purpose: any records, scans, photos, textures, models, renders or fitted values from closed
inventories; private paths and host names. `tools/check_content.py` checks this on every commit and in CI: generic checks in the public file, and
project-specific terms from a private list (`ARBORAMA_DENYLIST` or `~/.config/arborama/deny.txt`; in CI the
secret `ARBORAMA_DENYLIST_TEXT`). Without the list only the generic checks run.
