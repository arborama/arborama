# Licence of this folder

`blender/arborama_blender/` is licensed under the **GNU General Public License v3.0 or later** (`LICENSE` beside
this file), because Blender add-ons that use Blender's Python API are covered by Blender's GPL. The core
(`src/`) and viewer (`viewer/`) are MIT and run as separate processes: the core writes files, this add-on
reads them. The root `NOTICE` gives the licence of each part.

Copyright 2026 Tim Welch.

## Adapted from blender-anything (MIT)

Source: https://github.com/TiElixir/blender-anything, commit 25be821bd4b1125cb3b6f132be668c91ae588b73, read on
17 December 2026. Licence: MIT, "Copyright (c) 2026 BLENDER-ANYTHING contributors" (full text in
`LICENSES/MIT-blender-anything.txt` in this folder, so it travels with the add-on).

| here | from blender-anything | change |
|---|---|---|
| `scene.use_device` | `scripts/blender/kit.py` `use_gpu` | same backend order (OptiX, CUDA, HIP, Metal, oneAPI); the CPU fallback is explicit and `gpu` fails loudly |
| `scene.tag`, `scene.write_evidence` | `kit.py` `evidence`, `write_evidence` | labels per part as well as per object; JSON and CSV instead of a Markdown table; the build stops on any untagged object |

No code was copied verbatim; the ideas above were rewritten.
