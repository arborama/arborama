#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Run the whole-track scripts on the five development trees: once as the virtual track, and once as a made-up real track.

    PYTHONPATH=study:src python study/track_check.py FLIGHTS WYTHAM TREEML_QSM_ZIP LEAVES OUT [--workers 4]

FLIGHTS holds the simulated development clouds (<tree>/raw/lidar/scan.las), LEAVES their leaves (<tree>/port101.npz). The
made-up track joins the clouds into two 'plots' of three and two trees, 40 m apart, thins them five times by pulse and
gives truth errors, so matching, replicates, plots and joins are all used. Each tree's square is also its given segment. It tests the scripts; it estimates nothing."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
PLOTS = {"P1": ("927e", "416a", "1390b"), "P2": ("1179", "727")}
E, N, STEP = 616000.0, 5737000.0, 40.0


def stand(flights: Path, trees, seed: int, out: Path) -> None:
    """The trees' clouds side by side, each cut to its 40 m square, thinned by pulse to 12 returns a square metre."""
    import laspy
    from calib_study.thinning import keep_pulses
    parts, base = [], laspy.read(flights / trees[0] / "raw/lidar/scan.las")
    for i, t in enumerate(trees):
        a = laspy.read(flights / t / "raw/lidar/scan.las")
        x, y = np.asarray(a.x) - E, np.asarray(a.y) - N
        k = (np.abs(x) < STEP / 2) & (np.abs(y) < STEP / 2)
        p = laspy.ScaleAwarePointRecord.zeros(int(k.sum()), header=base.header)
        for d in ("intensity", "return_number", "number_of_returns", "classification", "point_source_id", "scan_angle"):
            p[d] = np.asarray(a[d])[k]
        p["x"], p["y"], p["z"] = x[k] + E + STEP * i, y[k] + N, np.asarray(a.z)[k]
        p["gps_time"] = np.asarray(a.gps_time)[k] + 1e5 * i                     # pulses of different trees stay apart
        parts.append(p)
    las = laspy.LasData(base.header)
    las.points = laspy.ScaleAwarePointRecord(np.concatenate([p.array for p in parts]), base.header.point_format,
                                             base.header.scales, base.header.offsets)
    keep, _ = keep_pulses(las.gps_time, 12, STEP * STEP * len(trees), np.random.default_rng(seed))
    las.points = las.points[keep].copy()
    out.parent.mkdir(parents=True, exist_ok=True)
    las.write(out)


def cut(cloud: Path, stems: list[str], to: Path) -> Path:
    """Each tree's 40 m square of a plot as its given segment."""
    import laspy
    a = laspy.read(cloud)
    to.mkdir(parents=True, exist_ok=True)
    x = np.asarray(a.x) - E
    for i, t in enumerate(stems):
        k = np.abs(x - STEP * i) < STEP / 2
        np.savez_compressed(to / f"{t}.npz", xyz=np.c_[a.x, a.y, a.z][k], gps=np.asarray(a.gps_time)[k], psid=np.asarray(a.point_source_id)[k],
                            cls=np.asarray(a.classification)[k])
    return to


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for a in ("flights", "wytham", "treeml", "leaves", "out"):
        ap.add_argument(a, type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--arm", default="M", choices=("G", "M"))
    a = ap.parse_args()
    import scenes
    trees = [t for v in PLOTS.values() for t in v]
    tables, runs, leaves = a.out / "tables", a.out / "runs", a.out / "leaves"
    leaves.mkdir(parents=True, exist_ok=True)

    def py(*x):
        subprocess.run([sys.executable, *map(str, x)], check=True)

    for t in trees:
        for q, to in ((leaves / f"{t}.npz", a.leaves / t / "port101.npz"),
                      (runs / "LINZ-mid/F1" / t / "raw/lidar/scan.las", a.flights / t / "raw/lidar/scan.las")):
            q.parent.mkdir(parents=True, exist_ok=True)
            if not q.exists():
                q.symlink_to(to.resolve())
    if not (tables / "virtual/virtual_truth_leaf_on.csv").is_file():
        py(HERE / "truth/virtual.py", a.wytham, a.treeml, tables / "virtual", leaves)
    py(HERE / "scenes.py", "virtual", tables, runs, "LINZ-mid", "F1", a.arm, "--some")

    R = {r["id"]: r for r in scenes.read(tables / "virtual/virtual_truth_leaf_on.csv")}
    C = json.loads((tables / "virtual/virtual_cells_leaf_on.json").read_text())
    plots = []
    for p, ts in PLOTS.items():
        T = {}
        for i, t in enumerate(ts):
            T[t] = {**scenes.virtual_truth(R[t], C[t], True), "group": p, "wood_volume_5cm_m3": None, "shadow_day_m2h": None}
            T[t]["trunk_xy"][0] += STEP * i
        stems = [{"id": t, "x": v["trunk_xy"][0], "y": v["trunk_xy"][1], "scored": True, "height_m": v["height_m"]} for t, v in T.items()]
        for rep in range(5):
            f = a.out / "clouds" / f"{p}_r{rep}.las"
            if not f.is_file():
                stand(a.flights, ts, 20261220 + rep, f)
            plots.append({"folder": f"stand/{p}_r{rep}", "clouds": [f], "replicate": rep, "stems": stems, "trees": T,
                          "given": cut(f, ts, a.out / "segments" / f"{p}_r{rep}"),
                          "bbox": [E - 20, N - 20, E + STEP * (len(ts) - 1) + 20, N + 20]})
    for end, kind in (("", {}), ("_given", {"segments": "given"})):
        S = [p if kind else {k: v for k, v in p.items() if k != "given"} for p in plots]
        scenes.write_cell(runs, {"name": f"stand_{a.arm}{end}", "role": "Weiser" + end.replace("_", " "), "arm": a.arm, **kind, "leaf_on": True, "real": True, "crs": "EPSG:32630",
                                 "vegetation_classes": [5], "trunk_height_m": 1.3, "dbh_height_m": 1.3,
                                 "no_truth": ["wood_volume_5cm_m3", "shadow_day_m2h"],
                                 "sigma": {"height_m": [0.2, "normal"], "dbh_cm": [0.1, "normal"]}}, S)
    for c in (f"LINZ-mid_F1_{a.arm}_Wytham_development", f"stand_{a.arm}", f"stand_{a.arm}_given"):
        py(HERE / "track.py", "build", runs / f"{c}.json", "--workers", a.workers)
        py(HERE / "track.py", "score", runs / f"{c}.json", a.out / "results")
    py(HERE / "scenes.py", "given-trunk", a.out / "results", f"stand_{a.arm}")
    py(HERE / "track.py", "tables", a.out / "results")


if __name__ == "__main__":
    main()
