# Changelog

## 0.2.0 (23 December 2026)

For the calibration study in `docs/calibration/PREREGISTRATION.md`. Includes the fixes of 0.1.2.

- The 4 mm twig radius floor now drops as needed to preserve the stem diameter at 1.4 m, including
  small trees that fork below breast height. The mesh retains the root chain even inside dense foliage.
  For existing normal builds use `arborama build <scene> --stage trees --force` to rebuild the models.
- The spread gate treats identical members as exactly zero width. In 32-member runs it reports
  quantities with fewer than 28 valid values separately. The CSV and gate respect the current tree
  selection, even on a cached run. Missing requested surface files are rebuilt.

- `arborama uncertainty --arm M`: each member also resamples the airborne returns around the tree (every pulse within
  10 m of the crown outline, with replacement, a pulse's returns together; returns without a GPS time one by one),
  rebuilds the local canopy height model, crown outline, seed and segmentation from them, and takes the crown whose
  seed is nearest the full-data seed (none within 5 m: the member fails). Height, crown base, crown radius, envelope
  and trunk position are then estimated from the member's own returns. Pulses that reached only the ground (or any
  other surface) are drawn too, so the number of vegetation pulses in a member is random; the ground model stays the
  full-data build's. `--unit strip` resamples whole flight strips instead. Arm G (`--arm G`, the default) varies the
  guessed parts only, as in 0.1.
- Given segments: `--segments given --given FOLDER` builds each tree from a supplied segment (`<key>.npz`: the tree's
  points with optional provider ground, or a polygon or raster mask over the scene's returns; docs/options.md). Arm M
  resamples only the segment's pulses and skips segmentation: no 1 m return floor, 2 m canopy floor or 5 m seed rule.
- Every member records the study's quantities (`scored`: height, crown base, crown radius, trunk position at
  `--trunk-height-m`, DBH at `--dbh-height-m` (default 1.3 m), wood volume of segments of 5 cm or more, one-day
  shadow area at the summer solstice), their evidence labels, the model envelope with a class per band-sector
  (measured, blended, profile), the envelope scoring operator's cells, and with `--surfaces` its leaf cards and wood
  cylinders. New module `arborama.quantities`.
- Output schema `arborama.tree-uncertainty/2` (`schemas/tree-uncertainty-2.schema.json`); arm M writes to
  `out/uncertainty/M/`. Each run writes `spread_gate.json` (`schemas/uncertainty-spread-gate-1.schema.json`): which
  quantities have a member spread above zero on every tree.
- Reproducible seeds: member k's draws come from `default_rng([--seed, crc32(key), k, stream])`, so a member is
  reproduced on its own and both arms draw the same guessed parts for the same member. Draws therefore differ from
  0.1's.
- `arborama uncertainty` builds with the scene's `crown_base_rule`, as `arborama build` does (0.1 used the default).
- A tree is skipped only when its file was written with the same run record, which now holds every option that
  changes the output (`--surfaces` included), the scene's crown settings, `crown_base_rule`, `allometry`, the texture
  library's version and fingerprints of the scene's work files. Before, adding `--surfaces` to a finished run wrote
  no surfaces.
- Evidence labels and rules now follow section 3 of the pre-registration (fixes under its section 9, rule 4): a
  height from fewer than 20 usable returns is guessed (was measured when the canopy height model gave it); the crown
  base is the 5th percentile of the returns above 1 m whenever a tree has 40 or more returns (0.1 used the
  growth-form default, labelled estimated, when fewer than 20 of them were above 1 m), and the default, guessed,
  only with fewer than 40; with no outline the crown radius is the returns' 95th-percentile radius from any number
  of returns (was 20 or more).
- A guessed trunk lean is drawn from the tree's own key, so the members of `arborama uncertainty` share it and arm G
  holds trunk position fixed (0.1 redrew it with each member's growth seed). A normal build draws as before.
- Log-scale quantities (DBH, wood volume, shadow area): summary bands leave out members of 0 or less and count them
  (`failed_members`), as section 6 of the pre-registration counts them failed.
- The scored height, crown base and crown radius are the section 3 estimators' own values (`Spec.estimates`), and
  each part's evidence `value` is that estimate (fix under section 9, rule 4). The geometry still needs a tree at
  least 2 m tall, a crown radius of at least 0.6 m and a crown base between 0.3 m and 0.8 of the height
  (`procedural.GEOMETRY_LIMITS`); where one of these applies, the model is built at the limit and the part's
  evidence records `built_value` and `built_limit`, and an uncertainty member records `geometry_limits`. Before,
  the limited value was scored: a 99th percentile height of 1.74 m scored 2.0 m, a 0.34 m radius 0.6 m, and a crown
  base at the 5th percentile of a dense top layer was cut to 0.8 of the height.
- DBH from allometry now follows from the estimated height and crown diameter, not the limited ones, and has no
  limit: each member's draw is the estimate times exp(N(0, 0.45)) with no truncation (section 5), and the stem is
  built at the drawn diameter (`uncertainty.draw_dbh`). Before, draws were held to 5 cm to 3 m (about 15% of draws
  at an 8 cm estimate). `dbh_clamped`, `dbh_drawn_cm` and `dbh_clamped_members` are gone. A stem diameter from an
  inventory record outside 5 cm to 3 m is still taken as a recording error and built at the limit, with the record
  as the evidence value.
- The run record's `arborama` field is the version plus a hash of the package source (`0.2.0.dev0+src.<16 hex>`),
  so outputs from older code under the same version run again, and `inputs` fingerprints `work/veg_attr.npy` (the
  heights above ground arm M reads) too.
- 32 members by default (was 8). Summary bands use the Weibull plotting-position quantile (type 6), including the
  existing 5th and 95th percentiles; scored quantities get central 50%, 80% and 90% bands, trunk position a disc from
  leave-one-out distances.
- The surfaces stage keeps each vegetation return's GPS time and point source ID (`work/veg_gps.npy`,
  `work/veg_psid.npy`) and every other return in the box with its class (`work/other_*.npy`), and `crowns.json`
  each crown's seed. Arm M on a scene built with 0.1 asks for
  `arborama build <scene> --stage surfaces,crowns --force`.
- Fix: palms are built at their estimated stem diameter (or, in `arborama uncertainty`, the member's drawn one). Before,
  a palm with no recorded diameter always took its template's stem (84 cm for *Phoenix*, 60 cm for an unnamed palm)
  and was labelled guessed. The allometry is a fit to branched trees and usually makes a palm stem too thin: the
  evidence says so and gives the template's stem as `template_value`. Record `dbh_cm` in the inventory where you can.
  A clump's stems share the diameter, and the evidence records the one each is built at.
- Fix: the 8 cm minimum thickness of cabbage-tree branches no longer thickens a thinner stem at 1.4 m, and the
  reported model diameter is the one at 1.4 m (before, the flared base: a 40 cm stem was reported as 47 cm).
- Fix: `arborama uncertainty` members for palms and cabbage trees failed with a missing-key error. Their fronds and
  strap leaves now count as leaves and their stems as wood; the crown is a template, so its envelope class is profile.
- The crown radius is the radius of the circle with the outline's area, no longer rounded to 1 cm (`crowns.json`; the
  scene manifest still gives centimetres). The crowns stage's key changes, so scenes rebuild their crowns.
- With `--surfaces` each member records the name and sha256 of its surfaces file (`surfaces_file`).
- The one-day shadow area counts each leaf card as a disc of its own opaque area. Before, a card smaller than a raster
  cell was stamped as five cells (0.31 m2), which raised the shadow of small crowns.
- The run record's source hash reads the package's `.py` files only, so a stray file such as `.DS_Store` no longer
  makes finished trees run again.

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
