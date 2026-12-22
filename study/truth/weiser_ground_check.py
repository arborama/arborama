#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""How far the filter's ground (weiser_classify.py) lies from the ground-scan ground at the scored Weiser stems.

    PYTHONPATH=study:src python study/truth/weiser_ground_check.py CLASSIFIED WEISER_GROUND STEMS.csv OUT.json

For the record only: the filter's settings stay as entered, whatever this shows. Airborne ground at a stem is the median height
of the class 2 points within 2 m, scan ground the 1st percentile of the plot scans within 2 m, as section 7.2 has it. Only raw
points are read, no Arborama output. Plots whose scans are not read yet are left out."""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

import laspy
import numpy as np
from scipy.spatial import cKDTree


def main():
    clouds, scans, stems, out = (Path(a) for a in sys.argv[1:5])
    at = {r["id"]: (float(r["x"]), float(r["y"])) for r in csv.DictReader(open(stems)) if r["scored"] == "1"}
    truth = {}
    for f in sorted(scans.glob("*.npz")):
        z = np.load(f)
        xyz, tree = z["xyz"], z["tree"]
        for k, i in enumerate(map(str, z["ids"])):
            if i in at:
                p = xyz[tree == k]
                p = p[np.hypot(*(p[:, :2] - at[i]).T) <= 2.0]
                if len(p):
                    truth.setdefault(f.stem, {})[i] = float(np.percentile(p[:, 2], 1))
    doc = {"plots": sorted(truth), "stems": sum(map(len, truth.values()))}
    for d in sorted(p for p in clouds.iterdir() if p.is_dir()):
        rows = []
        for plot, T in truth.items():
            for f in sorted(d.glob(f"{plot}_r*.laz")):
                a = laspy.read(f)
                g = np.asarray(a.classification) == 2
                xy, z = np.c_[a.x, a.y][g], np.asarray(a.z)[g]
                near = cKDTree(xy).query_ball_point([at[i] for i in T], 2.0)
                rows += [(plot, i, np.median(z[n]) - T[i] if n else np.nan, len(n)) for i, n in zip(T, near)]
        e = np.array([r[2] for r in rows])
        ok = e[np.isfinite(e)]
        doc[d.name] = {"stem_replicates": len(e), "no_ground_within_2_m": int(np.isnan(e).sum()),
                       "median_m": round(float(np.median(ok)), 3), "p05_m": round(float(np.percentile(ok, 5)), 3),
                       "p95_m": round(float(np.percentile(ok, 95)), 3), "beyond_0.5_m": int((np.abs(ok) > 0.5).sum()),
                       "median_by_plot_m": {p: round(float(np.nanmedian([r[2] for r in rows if r[0] == p])), 3) for p in truth}}
    out.write_text(json.dumps(doc, indent=1))
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    main()
