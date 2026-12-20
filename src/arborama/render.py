# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""`arborama render`: run Blender (Cycles) on the scene's manifest with a render job.

A job is JSON: {"name", "camera": {"position": [x, y, z], "look_at": [x, y, z], "lens_mm"}, "when": local time,
"size": [w, h], "samples", "near_m", "far_m", "terrain_cell_m", "device": auto|cpu|gpu, "tree_limit"}. Positions are
in the scene's local frame (manifest `origin`); without a camera the add-on frames an oblique overview. The Blender
side lives in blender/arborama_blender (GPL-3.0-or-later, as Blender add-ons are), run as a separate process.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from .config import REPO, render_when, repo_folder

ADDON = REPO / "blender" / "arborama_blender"
PLATFORM_BLENDERS = {
    "darwin": ["/Applications/Blender.app/Contents/MacOS/Blender"],
    "linux": ["/usr/bin/blender", "/snap/bin/blender"],
    "win32": [r"C:\Program Files\Blender Foundation\Blender\blender.exe"],
}


def _executable(c: str) -> str | None:
    """c as a runnable program: a name on PATH or a path to an executable file (never a folder)."""
    w = shutil.which(c)
    if w and Path(w).is_file():
        return w
    if Path(c).is_file() and os.access(c, os.X_OK):
        return c
    return None


def find_blender(hint: str | None = None) -> str:
    """Blender: the hint (--blender), then ARBORAMA_BLENDER, then `blender` on PATH, then the usual install path."""
    for c in (hint, os.environ.get("ARBORAMA_BLENDER"), "blender", *PLATFORM_BLENDERS.get(sys.platform, [])):
        if c and (p := _executable(c)):
            return p
    raise FileNotFoundError("Blender not found: install Blender 4.2+ and pass --blender or set ARBORAMA_BLENDER")


def run(scene, job_path=None, blender=None, out=None, samples=None, size=None, device="auto", log=print):
    manifest = scene.path("out", "manifest.json")
    if not manifest.exists():
        raise FileNotFoundError("no manifest: run `arborama build` first")
    job = json.loads(Path(job_path).read_text()) if job_path else {}
    job.setdefault("when", render_when(scene))      # [render] when, else midsummer midday for the hemisphere
    if samples:
        job["samples"] = samples
    if size:
        job["size"] = [int(v) for v in size.lower().split("x")]
    if device and device != "auto":
        job["device"] = device
    name = job.get("name") or (Path(job_path).stem if job_path else "overview")
    out = Path(out) if out else scene.path("out", "renders", name, "render.png")
    out.parent.mkdir(parents=True, exist_ok=True)
    jf = out.parent / "job.json"
    jf.write_text(json.dumps(job, indent=1))
    cmd = [find_blender(blender), "-b", "--factory-startup", "-noaudio", "--python-exit-code", "1",
           "-P", str(repo_folder(ADDON) / "run.py"), "--", "--manifest", str(manifest), "--job", str(jf), "--out", str(out)]
    log(" ".join(cmd))
    t0 = time.time()
    p = subprocess.run(cmd, capture_output=True, text=True)
    (out.parent / "blender.log").write_text(p.stdout + "\n" + p.stderr)
    if p.returncode != 0:
        tail = "\n".join((p.stdout + p.stderr).strip().splitlines()[-25:])
        raise RuntimeError(f"Blender failed ({p.returncode}):\n{tail}")
    log(f"{out} ({time.time() - t0:.0f} s)")
    return out
