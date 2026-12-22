# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""At national grid coordinates (northings of millions of metres) every return goes to the crown it lies in, and a scene
built before the fix rebuilds."""
from __future__ import annotations

import json
import os

import numpy as np


def test_every_return_belongs_to_the_crown_whose_cell_it_lies_in(synthetic_scene):
    from arborama import lidar
    w = synthetic_scene.path("work", "x").parent
    grid = json.loads((w / "grid.json").read_text())
    lab, xyz, starts = (np.load(w / f"{n}.npy") for n in ("crown_labels", "crown_xyz", "crown_starts"))
    x, y = (xyz[:, i].astype(np.float64) + grid["origin"][i] for i in (0, 1))
    r, c, ok = lidar.cell_index(x, y, grid["box"], grid["chm_cell"], lab.shape)
    owner = np.repeat(np.arange(len(starts) - 1), np.diff(starts))
    assert ok.all() and len(xyz) > 5000 and (lab[r, c] == owner).all()


def test_stage_keys_carry_the_fix(synthetic_scene):
    st = synthetic_scene.path("status", "x").parent
    assert json.loads((st / "crowns.json").read_text())["params"]["world_xy"] == 2
    assert json.loads((st / "buildings.json").read_text())["params"]["colour_xy"] == 2


def test_a_tree_older_than_the_crowns_is_built_again(synthetic_scene):
    """An existing model was kept even when the crowns stage had run again, so an upgrade corrected the crowns and left
    the trees grown from the wrong returns."""
    from arborama import build
    w = synthetic_scene.path("work", "x").parent
    keys = [c["key"] for c in json.loads((w / "crowns.json").read_text())["crowns"]]
    stats = [synthetic_scene.path("out", "trees", k, "stats.json") for k in keys]
    build.stage_trees(synthetic_scene, log=lambda *a: None)
    before = [p.stat().st_mtime_ns for p in stats]
    old = (w / "crowns.json").stat().st_mtime_ns - 10 ** 9
    os.utime(stats[0], ns=(old, old))
    build.stage_trees(synthetic_scene, log=lambda *a: None)
    after = [p.stat().st_mtime_ns for p in stats]
    assert after[0] > before[0] and after[1:] == before[1:] and len(keys) > 1


def test_error_bars_older_than_the_crowns_are_made_again(synthetic_scene):
    from arborama import uncertainty
    lines = []

    def run():
        uncertainty.ensemble(synthetic_scene, members=2, workers=1, limit=1, log=lines.append)
        return next(x for x in reversed(lines) if "members" in x)

    run()
    assert " 0 trees" in run()
    crowns = synthetic_scene.path("work", "crowns.json").stat().st_mtime_ns
    for f in synthetic_scene.path("out", "uncertainty", "x").parent.glob("t*.json"):
        os.utime(f, ns=(crowns - 1, crowns - 1))
    assert " 1 trees" in run()
