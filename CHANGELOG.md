# Changelog

## 0.1.2 (23 December 2026)

- Fix: LiDAR returns were assigned to crowns in single precision. In a national grid whose northings run to millions
  of metres (New Zealand, UTM zones), that moved returns by up to 0.25 m, and many went to the wrong cell or crown. In a
  Wellington scene of 8,142 trees, 9% of the vegetation returns changed crown and 19% of the tree heights changed by
  more than 0.5 m. In an Amsterdam scene (northings near 485,000 m) the figures were 0.2% and 0.1%.
  **Rebuild scenes made with 0.1.0 or 0.1.1:** run `arborama build <scene>`. The crowns and every tree are built again.
  Then run `arborama export`, `arborama uncertainty` and `arborama serve --build-only` again if you use their output.
- Fix: a tree's model and its error bars are made again when the scene's crowns are newer than them. Before, they were
  kept even after the crown had changed.
- Fix: the same error in the lookup of roof colours in the orthophoto.
- Fix: several builds drawing the same missing leaf texture at once could read or delete each other's half-written
  file.

## 0.1.1 (20 December 2026)

Fixes from a test by new users building scenes in New Zealand, the United States, the Netherlands and England.

- 3D Tiles heights: `arborama export` switches PROJ's network on through pyproj (setting `PROJ_NETWORK` inside the
  program came too late), so the geoid grid is applied without any setting; if the grid cannot be applied it stops
  and writes no tileset rather than one placed tens of metres off. Each provider has a height datum (linz NZVD2016,
  ahn NAP, uk_ea ODN, usgs NAVD88, denmark DVR90), written by `init`; with none, export warns.
- `arborama init` writes each provider's real defaults (dataset, vegetation classes, height datum), a `files` block
  for the photo where there is no open one (uk_ea, denmark), and a `[render] when` in midsummer for the hemisphere.
  A key set to `""` now counts as unset. `fetch` checks `scene.toml` before downloading anything.
- `arborama find --bbox` lists the LINZ surveys (from OpenTopography's catalogue: name, DOI, dates, height datum),
  LINZ elevation collections and aerial photos for a place, or the 3DEP projects for `usgs`. For linz, `init` and
  `fetch` look up the survey's `stac` path, DOI and datum, so the credit names the survey's licensor; both warn when
  they cannot. docs/providers.md explains finding datasets by hand.
- usgs: NAIP photos come from the Microsoft Planetary Computer (anonymous token, only the scene's window read);
  TNM Access returned none. LiDAR uses the newest 3DEP project unless `[lidar] project` names one; `init` sets the
  box's NAD83(2011) UTM zone and `vegetation_classes = "auto"`.
- Vegetation classes default to the provider's (none for AHN), with a clear error when the box has no vegetation
  returns; the crown colour step no longer fails on empty input.
- LAZ files whose coordinate system is only a name in their GeoTIFF text (many 3DEP tiles) are read; a file with
  no readable CRS that misses the box stops with its name and bounds and asks for `[lidar] crs`.
- uk_ea streams the LAZ out of the zip (not into memory), deletes the zip (`keep_zip` keeps it) and credits the
  product and survey year.
- Credits: the 3D Tiles `asset.extras` and the CityJSON file list the textures, and the tileset lists the PROJ grids
  that placed it (NZGeoid2016: LINZ, CC BY 4.0).
- CityJSON: `translate` at the data's lower corner, and the root `+arborama` property declared as an Extension
  (`schemas/arborama.ext.json`).
- Tree models: tangents for normal-mapped meshes (the 3D Tiles validator's tangent-space warnings).
- Uncertainty: allometry draws held at the 5 cm or 3 m stem limit are marked (`dbh_clamped`) and counted; the
  build's own evidence records a clamped stem diameter.
- The viewer and `arborama render` start at the scene's `[render] when`, else early afternoon in midsummer.
- Progress lines show as they happen when output goes to a file; build stops (no LiDAR, no vegetation, the geoid)
  are one-line errors (`ARBORAMA_DEBUG=1` shows the traceback).
- README: the quick start's worker count and memory per worker, and `ARBORAMA_LIBRARY` for the texture cache.

## 0.1.0 (20 December 2026)

- Providers: LINZ (New Zealand) and local files; experimental USGS 3DEP, AHN, Environment Agency, Denmark.
- Build: ground, canopy height model, crowns (CHM watershed), every tree grown by space colonisation inside its own
  returns (LOD0 and LOD1), terrain with the photo draped, LiDAR-roof buildings, `manifest.json`, `evidence.csv`.
- Options: Jucker et al. 2017 and USDA Urban Tree Database allometry, crown base and stem position rules, pulse
  thinning, building listed trees only.
- Blender add-on: Cycles scene from the manifest, sun and sky for any date and place, evidence on every object.
- Web viewer: streams the nearest trees in view, evidence panel, colour-blind-safe evidence view, Render in Cycles.
- `arborama uncertainty` (error bars from the guessed parts), `arborama export` (3D Tiles 1.1, CityJSON 2.0),
  `arborama repack` (quantised GLB files).
- Demo: Wellington Botanic Garden from open LINZ data.
- Licences: MIT for the core, viewer and tools; the Blender add-on is GPL-3.0-or-later; docs CC BY 4.0;
  texture catalogue CC0.
- Phoenix palm frond length defaults to 4 to 6 m, a guess, not fitted to any data.
- Content check (`tools/check_content.py`): generic checks, plus project-specific terms from an optional private
  list outside the repository.
- One-line command-line errors; Blender found from `--blender`, `ARBORAMA_BLENDER`, the PATH or the usual install
  path.
- Dataset DOIs (OpenTopography) in the credits; references with DOIs in docs/related-work.md.
