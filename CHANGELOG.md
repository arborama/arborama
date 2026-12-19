# Changelog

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
