# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Renders the synthetic scene in Blender (Cycles, CPU, tiny). Runs only when Blender is found
(ARBORAMA_BLENDER, `blender` on PATH, or the macOS app)."""
import json
import os
import shutil
from pathlib import Path

import pytest


def _blender():
    for c in (os.environ.get("ARBORAMA_BLENDER"), shutil.which("blender"), "/Applications/Blender.app/Contents/MacOS/Blender"):
        if c and Path(c).exists():
            return c
    return None


@pytest.mark.skipif(_blender() is None, reason="Blender not installed")
def test_cycles_still(synthetic_scene, tmp_path):
    from arborama import render
    job = tmp_path / "job.json"
    job.write_text(json.dumps({"name": "test", "size": [160, 90], "samples": 4, "device": "cpu",
                               "terrain_cell_m": 2.0}))
    png = render.run(synthetic_scene, job, blender=_blender(), out=tmp_path / "r.png", log=lambda *a: None)
    assert png.exists() and png.stat().st_size > 1000
    ev = json.loads((tmp_path / "evidence.json").read_text())
    assert ev["counts"].get("UNTAGGED", 0) == 0
    assert ev["stats"]["trees"]["lod0"] + ev["stats"]["trees"]["lod1"] == 3


@pytest.mark.skipif(_blender() is None, reason="Blender not installed")
def test_render_this_view_api(synthetic_scene, monkeypatch):
    """The viewer's 'Render this view in Cycles' path: a job queued by the local server renders and keeps its
    evidence table."""
    import time
    from arborama import viewer
    monkeypatch.setenv("ARBORAMA_BLENDER", _blender())
    jobs = viewer._Jobs(synthetic_scene)
    jid = jobs.submit({"camera": {"position": [60, -20, 40], "look_at": [60, 60, 25], "lens_mm": 30},
                       "when": "2027-01-20T10:30", "size": [160, 90], "samples": 4, "ignored": "not allowed"})
    assert "ignored" not in jobs.jobs[jid]["job"]
    t0 = time.time()
    while jobs.jobs[jid]["state"] not in ("done", "failed") and time.time() - t0 < 300:
        time.sleep(1)
    assert jobs.jobs[jid]["state"] == "done", jobs.jobs[jid].get("error")
    assert (Path(jobs.jobs[jid]["png"]).parent / "evidence.csv").exists()
