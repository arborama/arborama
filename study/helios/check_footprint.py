#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Did HELIOS++ use the beam divergence asked for? One traced simulation is enough.

    python study/helios/check_footprint.py OUT

HELIOS++ 2.2.2 logs a default of 3 mrad for a survey leg that names no divergence, whatever the scanner file says. It puts
every return on its pulse's axis, so a return from the outermost sub-ray lies up to (n - 1) / n x divergence x range from
the surface it hit, n the beam sample quality (3). The furthest return from the reference mesh shows what was used."""
from __future__ import annotations

import json
import math
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree


def surface_points(path: Path, step: float = 0.05):
    """The mesh's corners, and points every 0.05 m or closer over its larger triangles."""
    v = np.array([[float(x) for x in r.split()[1:]] for r in open(path) if r.startswith("v ")])
    f = np.array([[int(x) for x in r.split()[1:]] for r in open(path) if r.startswith("f ")]) - 1
    T = v[f]
    n = np.ceil(np.max([np.linalg.norm(T[:, i] - T[:, i - 1], axis=1) for i in range(3)], axis=0) / step).astype(int)
    out = [v]
    for k in np.unique(n[n > 1]):
        i, j = np.array([(a, b) for a in range(k + 1) for b in range(k + 1 - a)]).T / k
        w = np.stack([1 - i - j, i, j], 1)
        out.append(np.einsum("pc,tcx->tpx", w, T[n == k]).reshape(-1, 3))
    return np.vstack(out)


def main() -> None:
    out = Path(sys.argv[1])
    m = json.loads((out / "flight.json").read_text())["settings"]
    V = np.vstack([surface_points(f) for f in (out / "data" / "wood.obj", out / "data" / "leaves.obj") if f.is_file()])
    a = np.vstack([np.loadtxt(f, ndmin=2) for f in sorted(out.glob("out/*/*/leg*_points.xyz"))])
    d = cKDTree(V).query(a[a[:, 8] > 1, :3])[0]
    slant = m["height_m"] / math.cos(math.radians(m["scan_angle_deg"]))
    limit = 2 / 3 * m["scanner"]["beam_divergence_rad"] * slant
    ok = bool(0.5 * limit < d.max() < limit + 0.05)         # 0.05 m: the points' spacing and the echo's bin
    print(json.dumps({"tree_returns": len(d), "furthest_from_the_tree_m": float(d.max()), "expected_limit_m": limit,
                      "as_asked": ok}))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
