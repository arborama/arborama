#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The Weiser track's airborne input, thinned by pulse as registered (section 7.2). No Arborama output is read or built.

    PYTHONPATH=study:src python study/truth/weiser_inputs.py WEISER OUT

The file names end in 140m, 200m or 300m. The clouds are squares of about that side, so the number is the plot's side and
not a flying height, and each plot has one file: there is nothing to choose. D is the number of returns of every class
divided by the area of the cloud's convex hull. Each pulse (GPS time) is kept with probability target / D. The replicates use
seeds 20261220 to 20261224, a fresh generator a plot, and the same draw for both densities, so the sparser cloud is part of
the denser one. Writes OUT/<density>/<PLOT>_r<replicate>.laz and OUT/thinning.csv."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

PRESETS = json.loads((Path(__file__).resolve().parents[1] / "helios" / "presets.json").read_text())["presets"]
TARGETS = {k: PRESETS[k]["target_returns_per_m2"] for k in ("LINZ-mid", "LINZ-low")}
SEEDS = range(20261220, 20261225)


def one(job):
    import laspy
    from calib_study.thinning import keep_pulses
    from scipy.spatial import ConvexHull
    f, out = job
    plot, side = f.name.split("_")[1], int(f.stem.rsplit("_", 1)[1].removesuffix("m"))
    a = laspy.read(f)
    area = float(ConvexHull(np.c_[a.x, a.y][:: max(1, len(a) // 2_000_000)]).volume)
    rows = []
    for name, target in TARGETS.items():
        for r, seed in enumerate(SEEDS):
            keep, facts = keep_pulses(a.gps_time, target, area, np.random.default_rng(seed))
            p = out / name / f"{plot}_r{r}.laz"
            p.parent.mkdir(parents=True, exist_ok=True)
            b = laspy.LasData(a.header)
            b.points = a.points[keep].copy()
            b.write(p)
            rows.append({"plot": plot, "density": name, "target": target, "replicate": r, "seed": seed, "side_in_name_m": side,
                         "area_m2": round(area, 1), "returns_before": len(keep), **facts, "density_after": round(
                             int(keep.sum()) / area, 3), "file": f"{name}/{p.name}", "sha256":
                         hashlib.sha256(p.read_bytes()).hexdigest(), "source_file": f.name})
    return rows


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    with ProcessPoolExecutor(3) as ex:
        rows = [r for x in ex.map(one, [(f, out) for f in sorted(root.glob("*/ALS/*.laz"))]) for r in x]
    with open(out / "thinning.csv", "w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    for name in TARGETS:
        d = [r["density_after"] for r in rows if r["density"] == name]
        print(name, len(d), "clouds,", min(d), "to", max(d), "returns a m2")
    print("thinning.csv", hashlib.sha256((out / "thinning.csv").read_bytes()).hexdigest())
    print("JOBDONE")


if __name__ == "__main__":
    main()
