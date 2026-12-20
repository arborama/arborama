# Evidence labels and files

*CC BY 4.0.*

Three labels, the same everywhere:

| label | meaning |
|---|---|
| measured | read directly from a source dataset: the LiDAR returns, the photo |
| estimated | computed from measured data by a stated method: allometry, a fit, a ratio |
| guessed | a default, a template or a growth model's choice; not measured |

JSON Schemas: `schemas/tree-evidence-1.schema.json`, `schemas/scene-manifest-1.schema.json` and, for the
ensembles, `schemas/tree-uncertainty-2.schema.json`.

## Per tree: `out/trees/<key>/evidence.json` (schema `arborama.tree-evidence/1`)

- `summary`: one label per part (`position`, `height`, `spread`, `crown_base`, `dbh`, `envelope`, `branching`,
  `leaves`, `leaf_colour`, `foliage_density`, `geometry`) and `how_we_know`, a sentence for people.
- `parts`: the same parts with `status`, `basis` (in words) and the values used.
- `checks` and `check_reference`: automatic checks (height error, top-view overlap with the returns, crown radius per
  sector, crown base). They compare the model with the returns it was grown into.

The same summary is in each GLB's `asset.extras.evidence`, in the scene manifest's tree list, in the viewer's tree
panel, and on every object of a Blender build (`evidence`, `basis`, `evidence_parts` custom properties).

## Per scene: `out/manifest.json` (schema `arborama.scene-manifest/1`)

`origin` and `crs` (the local frame), `grid_convergence_deg`, `terrain` and `buildings` with their evidence, `trees`
(position, height, crown radius, growth form, model path, evidence summary, checks), `sources` (credit lines and
licences), `textures` used, and `evidence_labels`. `out/evidence.csv` lists every tree's labels in one table.

## Per tree ensemble: `out/uncertainty/<key>.json` (schema `arborama.tree-uncertainty/2`)

Written by `arborama uncertainty` (`docs/options.md`). Every member of the ensemble records, besides leaf area, wood
volume, shade and sky-through:

- `scored`: the quantities of the calibration study (`docs/calibration/PREREGISTRATION.md`, section 3), on the
  member's model: height, crown base, overall crown radius, trunk position (stem centre at `--trunk-height-m`), DBH
  (model stem diameter at `--dbh-height-m`), wood volume of segments of 5 cm or more, and the one-day shadow area at
  the local summer solstice (m² h).
- `labels`: the evidence label each of those received in that member, as section 3 of the pre-registration sets
  them: height measured, or guessed with fewer than 20 usable returns (more than 0.5 m above the stem's ground);
  crown base estimated (5th percentile of the returns above 1 m), or guessed (the growth-form default) with fewer
  than 40 returns; crown radius measured (outline, else the returns' 95th-percentile radius), guessed only with
  neither. In arm M a label can differ between members.
- `envelope`: the model envelope's bands and sectors, with a class per band-sector: **measured** (the sector's own
  95th-percentile radius, from 3 or more returns, in a band of 20 or more returns), **blended** (a band of fewer than
  20 returns, blended towards the growth-form profile with weight count / 20, or a sector filled by circular
  interpolation between measured sectors), or **profile** (fewer than 3 of the band's sectors have their own radius,
  so the band takes the growth-form profile). Classes are set before the smoothing between neighbouring sectors and
  bands.
- `envelope_cells`: the envelope scoring operator, about the full-data stem: per 1 m height band and 22.5° sector,
  the 95th percentile horizontal distance of the model's surface samples (400 per m², leaf cards at their opaque
  area and wood cylinders, and wood alone), their count, and the class most of them carry.

In arm G height, crown base, crown radius, envelope and position are the tree's own (measured or estimated from its
returns) and fixed, a guessed trunk lean included; the spread comes from the guessed parts. In arm M they are estimated afresh in every member from
resampled returns, so their spread includes how much the same estimators move with the returns they are given.
`spread_gate.json` lists which quantities have a member spread above zero on every tree of the run.

## Per render: `evidence.json` and `evidence.csv` beside the image

Every object in the Blender scene with its label and basis; the build stops if any object has no label.
