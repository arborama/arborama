# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""At national grid coordinates (northings of millions of metres) every return goes to the crown it lies in, and a scene
built before the fix rebuilds."""
from __future__ import annotations

import json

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
