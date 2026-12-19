# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Foliage occupancy and openness for leaf cards.

Occupancy: a voxel grid of the foliage points, used to ask whether a cell is
filled.

ambient: an occlusion value per card (0 = buried, 1 = open sky) from marching
rays through an occupancy grid of the foliage towards the upper sky.
"""
from __future__ import annotations

import numpy as np


class Occupancy:
    def __init__(self, pts: np.ndarray, cell: float = 0.5, min_pts: int = 3):
        self.cell = cell
        self.lo = pts.min(axis=0) - cell
        k = np.floor((pts - self.lo) / cell).astype(int)
        self.shape = k.max(axis=0) + 2
        cnt = np.zeros(self.shape, np.int32)
        np.add.at(cnt, (k[:, 0], k[:, 1], k[:, 2]), 1)
        self.occ = cnt >= min_pts

    def lookup(self, p: np.ndarray) -> np.ndarray:
        k = np.floor((p - self.lo) / self.cell).astype(int)
        ok = np.all((k >= 0) & (k < self.shape), axis=-1)
        out = np.zeros(len(p), bool)
        kk = k[ok]
        out[ok] = self.occ[kk[:, 0], kk[:, 1], kk[:, 2]]
        return out


def ambient(occ: Occupancy, pos: np.ndarray, steps: int = 14, k: float = 0.35) -> np.ndarray:
    """0..1 openness per position: mean over 7 upper-sky directions of exp(-k x occupied cells)."""
    dirs = [np.array([0, 0, 1.0])]
    for a in np.radians(np.arange(0, 360, 60)):
        dirs.append(np.array([np.cos(a) * np.cos(np.radians(35)), np.sin(a) * np.cos(np.radians(35)), np.sin(np.radians(35))]))
    acc = np.zeros(len(pos))
    for d in dirs:
        hits = np.zeros(len(pos))
        for s in range(1, steps + 1):
            hits += occ.lookup(pos + d * occ.cell * s)
        acc += np.exp(-k * hits)
    return acc / len(dirs)
