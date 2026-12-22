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
import sys
from pathlib import Path

import numpy as np
from scipy.spatial import cKDTree


def main() -> None:
    out = Path(sys.argv[1])
    m = json.loads((out / "flight.json").read_text())["settings"]
    V = np.vstack([[[float(x) for x in r.split()[1:]] for r in open(f) if r.startswith("v ")]
                   for f in (out / "data" / "wood.obj", out / "data" / "leaves.obj") if f.is_file()])
    a = np.vstack([np.loadtxt(f, ndmin=2) for f in sorted(out.glob("out/*/*/leg*_points.xyz"))])
    d = cKDTree(V).query(a[a[:, 8] > 1, :3])[0]
    limit = 2 / 3 * m["scanner"]["beam_divergence_rad"] * m["height_m"]
    ok = bool(0.5 * limit < d.max() < limit + 0.15)         # 0.15 m: the mesh is known by its corners
    print(json.dumps({"tree_returns": len(d), "furthest_from_the_tree_m": float(d.max()), "expected_limit_m": limit,
                      "as_asked": ok}))
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
