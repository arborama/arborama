# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Tim Welch
"""Command-line entry inside Blender:

    blender -b --factory-startup -noaudio --python-exit-code 1 -P blender/arborama_blender/run.py -- \
        --manifest <scene>/out/manifest.json --job job.json --out render.png [--save-blend scene.blend]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from arborama_blender import scene  # noqa: E402


def main():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    p = argparse.ArgumentParser()
    p.add_argument("--manifest", required=True)
    p.add_argument("--job")
    p.add_argument("--out", required=True)
    p.add_argument("--save-blend")
    a = p.parse_args(argv)
    job = json.loads(Path(a.job).read_text()) if a.job else {}
    st = scene.render(a.manifest, job, a.out, a.save_blend)
    print("ARBORAMA_RENDER " + json.dumps(st))


main()
