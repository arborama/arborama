# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Leaf atlas layout and checks shared by every leaf texture: 4 x 2 tiles of 256 px, sorted dark to light so
the three shade levels use the darker tiles first."""
from __future__ import annotations

import json
import os

import numpy as np

from . import leafclean as lc

TILE = 256
GRID = (4, 2)


def split_tiles(atlas: np.ndarray, grid=GRID, tile=TILE):
    nx, ny = grid
    return [atlas[y * tile:(y + 1) * tile, x * tile:(x + 1) * tile] for y in range(ny) for x in range(nx)]


def atlas_check(a: np.ndarray) -> dict:
    con = lc.contamination(a)
    op = a[..., 3] > 127
    h, _, _ = lc.hsv(a[..., :3][op].astype(np.float32) / 255)
    return {"cyan_grey_black": con["bad"], "median_hue_deg": round(float(np.median(h)), 1),
            "opaque": round(float(op.mean()), 3),
            "pass": con["bad"] <= 0.05 and 55 <= float(np.median(h)) <= 130}


def save_atlas(a: np.ndarray, path_noext: str) -> dict:
    from PIL import Image
    im = Image.fromarray(a, "RGBA")
    im.save(path_noext + ".png", optimize=True)
    im.save(path_noext + ".webp", quality=92, method=6, exact=True)
    return {"png_bytes": os.path.getsize(path_noext + ".png"), "webp_bytes": os.path.getsize(path_noext + ".webp")}


def write_json(path: str, doc) -> None:
    tmp = path + ".partial"
    with open(tmp, "w") as f:
        json.dump(doc, f, indent=1)
    os.replace(tmp, path)
