# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Exploratory diagnostics for isolated development trees. No fitted parameters or truth inputs."""

import json
from pathlib import Path

import numpy as np


def landmarks(xyz, strip, seed):
    """Ground-relative z, metric XY and CHM seed in the same frame. Missing support gives None."""
    xyz = np.asarray(xyz, float)
    strip = np.asarray(strip)
    seed = np.asarray(seed, float)
    if (xyz.ndim != 2 or xyz.shape[1] != 3 or strip.shape != (len(xyz),) or seed.shape != (2,)
            or not all(np.isfinite(a).all() for a in (xyz, strip, seed))):
        raise ValueError("Invalid crown arrays")
    z = xyz[:, 2]
    good = z > 0.5
    if good.sum() < 20:
        raise ValueError("Too few usable returns for the p99 comparison")
    ztop = np.sort(z[good])
    peaks = [float(z[good & (strip == s)].max()) for s in np.unique(strip[good]) if s > 0]
    low = (z >= 1) & (z <= 3) & (strip > 0)
    xy = xyz[low, :2]
    strips = len(np.unique(strip[low]))
    centre = np.median(xy, axis=0) if len(xy) else None
    spread = float(np.quantile(np.linalg.norm(xy - centre, axis=1), .9)) if len(xy) else None
    supported = len(xy) >= 6 and strips >= 2 and spread <= 1
    return dict(
        height=dict(p99=float(np.percentile(ztop, 99)), peak=float(ztop[-1]), second=float(ztop[-2]),
                    strip_median=float(np.median(peaks)) if len(peaks) >= 3 else None),
        stem=dict(seed=seed.tolist(), centroid=xyz[:, :2].mean(axis=0).tolist(),
                  low=centre.tolist() if supported else None),
        low_count=len(xy), low_strips=strips, low_radius90=spread, strip_peaks=peaks,
    )


def inspect_scene(folder):
    """Recover source IDs with the same stable owner permutation as stage_crowns."""
    from arborama import lidar

    w = Path(folder) / "work"
    grid = json.loads((w / "grid.json").read_bytes())
    key = (Path(folder) / "key.txt").read_text().strip()
    e, = [e for e in json.loads((w / "crowns.json").read_bytes())["crowns"] if e["key"] == key]

    def read(name):
        return np.load(w / (name + ".npy"), allow_pickle=False)

    xyz = read("veg_xyz").astype(float)
    labels = read("crown_labels")
    x, y = (xyz[:, :2] + grid["origin"][:2]).T
    r, c, ok = lidar.cell_index(x, y, grid["box"], grid["chm_cell"], labels.shape)
    keep = ok.copy()
    keep[ok] = labels[r[ok], c[ok]] == e["id"]
    keep &= read("veg_attr")[:, 0] >= 1
    i, j = read("crown_starts")[e["id"]:e["id"] + 2]
    np.testing.assert_array_equal(xyz[keep], read("crown_xyz")[i:j])
    if keep.sum() != e["returns"]:
        raise ValueError("Membership mismatch")
    pts = xyz[keep]
    pts[:, 2] -= e["z"]
    return landmarks(pts, read("veg_psid")[keep], e["seed"])
