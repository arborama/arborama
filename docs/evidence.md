# Evidence labels and files

*CC BY 4.0.*

Three labels, the same everywhere:

| label | meaning |
|---|---|
| measured | read directly from a source dataset: the LiDAR returns, the photo |
| estimated | computed from measured data by a stated method: allometry, a fit, a ratio |
| guessed | a default, a template or a growth model's choice; not measured |

JSON Schemas: `schemas/tree-evidence-1.schema.json` and `schemas/scene-manifest-1.schema.json`.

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

## Per render: `evidence.json` and `evidence.csv` beside the image

Every object in the Blender scene with its label and basis; the build stops if any object has no label.
