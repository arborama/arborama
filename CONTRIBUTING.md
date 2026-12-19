# Contributing

*CC BY 4.0.*

Issues and pull requests are welcome: new data providers, leaf and bark textures, crown segmentation methods,
checks against independent data, exports, and fixes.

**Ground rules**

- **Open data only.** Code, tests, fixtures and examples use openly licensed data, credited. Never add records,
  scans, photos, textures, models or fitted values from closed or licensed inventories, or anything derived from them.
  `tools/check_content.py` runs on every commit (`tools/install_hooks.sh`) and in CI; it also refuses data files
  (point clouds, rasters, models, images) in git. Project-specific terms live in a private list
  (`ARBORAMA_DENYLIST` or `~/.config/arborama/deny.txt`); without it only the generic checks run. Scene data live in a scene's data folder.
- **Every part labelled.** New model parts carry measured / estimated / guessed with a basis in words, through
  `evidence.json`, the GLB extras and the manifest. A part with no evidence is a bug.
- **Credit every source.** A new provider records its licence and credit line in `sources.json`; a new texture
  records its source, author and licence in `library/library.json`. Only CC0, public domain or CC BY sources.
- **Plain wording.** Docs and messages say what the code does, in plain language. Write "machine learning" where
  that is meant.
- **Tests.** `pytest` runs offline on a synthetic scene; add to it. Tests that need Blender skip when it is absent.

**Licences of contributions**: code in `src/`, `viewer/` (except the
third-party `viewer/vendor/`), `tools/`, `tests/`, `examples/` and `schemas/`, and the repository metadata files, under MIT; code in
`blender/arborama_blender/` under GPL-3.0-or-later; docs under CC BY 4.0; texture catalogue entries under CC0.
