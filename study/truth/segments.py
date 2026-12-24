#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The given segments of the Weiser and Munich tracks (sections 7.2 and 7.3). No Arborama output is read.

    PYTHONPATH=study:src python study/truth/segments.py weiser WEISER GROUND OUT [WORKERS]
    PYTHONPATH=study:src python study/truth/segments.py munich TABLES MATRICES.zip CLOUDS OUT [WORKERS]

weiser: OUT/<density>/<PLOT>_r<n>/<tree>.npz, one a scored tree and cloud of GROUND (weiser_classify.py's copies). A segment is every
return of that cloud that is also in the authors' own airborne cloud of the tree (same place, same GPS time), so a thinned cloud
gives a thinned segment. Class 2 returns in it are ground. The cloud's other class 2 returns, in the segment's box widened by 10 m, go
along as ground that is never drawn.

munich: OUT/flown/<tree>.npz and OUT/simulated/<tree>.npz, masks for the 230 drawn trees. The mask is the tree's ground-scan cloud seen
from above, in 0.25 m cells, widened by 0.5 m. Flown: after gate G1's offset. Simulated: the same cloud about the authors' stem, turned
from grid north to the project's own axes, in which the tree model stands in its scene (its foot at the scene's centre)."""
from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

CELL, WIDEN, REACH = 0.25, 0.5, 10.0


def save(path: Path, **arrays) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.stem}.{os.getpid()}.part.npz")
    np.savez_compressed(tmp, **arrays)
    tmp.replace(path)
    return hashlib.sha256(path.read_bytes()).hexdigest()


def rows_of(las) -> np.ndarray:
    """One comparable record a return: its place on a 1 mm grid and its GPS time."""
    a = np.empty(len(las.points), [("x", "i8"), ("y", "i8"), ("z", "i8"), ("t", "f8")])
    for k in "xyz":
        a[k] = np.rint(np.asarray(getattr(las, k), float) * 1000)
    a["t"] = np.asarray(las.gps_time)
    return a


def segment(cloud: np.ndarray, tree: np.ndarray) -> np.ndarray:
    """Which returns of the cloud are the tree's."""
    return np.isin(cloud, tree)


def weiser_cloud(job):
    import laspy
    f, trees, out = job
    a = laspy.read(f)
    A, X, c, res = rows_of(a), np.c_[a.x, a.y, a.z].astype(float), np.asarray(a.classification), []
    for name, p in trees:
        k = segment(A, rows_of(laspy.read(p)))
        lo, hi = (X[k][:, :2].min(0) - REACH, X[k][:, :2].max(0) + REACH) if k.any() else (np.zeros(2), np.zeros(2))
        near = (c == 2) & ~k & ((X[:, :2] >= lo) & (X[:, :2] <= hi)).all(1)       # its own ground returns are in it already
        to = out / f.parent.name / f.stem / f"{name}.npz"
        sha = save(to, xyz=X[k], gps=np.asarray(a.gps_time)[k], psid=np.asarray(a.point_source_id)[k], cls=c[k], ground_xyz=X[near])
        res.append({"density": f.parent.name, "cloud": f.stem, "id": name, "returns": int(k.sum()), "ground_returns": int((c[k] == 2).sum()),
                    "ground_near": int(near.sum()), "strips": len(np.unique(np.asarray(a.point_source_id)[k])), "sha256": sha})
    return res


def weiser(root, clouds, out, workers):
    have = {d.name: d for d in Path(root).glob("*/single_trees/*") if d.is_dir()}
    by = {}
    for t, d in sorted(have.items()):
        als, tls = sorted(d.glob("*_ALS-on.laz")), sorted(d.glob("*_TLS-on.laz"))
        if als and tls:
            if len(als) != 1:
                raise SystemExit(f"{t}: {len(als)} airborne clouds")
            by.setdefault(d.parents[1].name, []).append((t, als[0]))
    jobs = [(f, by[f.stem.split("_")[0]], out) for f in sorted(Path(clouds).glob("*/*.laz")) if f.stem.split("_")[0] in by]
    with ProcessPoolExecutor(workers) as ex:
        return [r for x in ex.map(weiser_cloud, jobs) for r in x]


def mask(xy) -> tuple[np.ndarray, np.ndarray]:
    """(cells, the world position of their south-west corner): cells with a point, widened by every cell whose centre lies within
    0.5 m of such a cell's centre. Row 0 is the south."""
    from scipy.ndimage import binary_dilation
    n = round(WIDEN / CELL)
    k = np.floor(np.asarray(xy, float) / CELL).astype(np.int64)
    lo = k.min(0) - n
    m = np.zeros((k.max(0) + n + 1 - lo)[::-1], bool)
    m[k[:, 1] - lo[1], k[:, 0] - lo[0]] = True
    g = np.arange(-n, n + 1)
    return binary_dilation(m, (g[:, None] ** 2 + g[None] ** 2) * CELL ** 2 <= WIDEN ** 2), lo * CELL


def turn(m, at) -> float:
    """The angle in radians from grid east to a project's own x axis at a place in EPSG:25832 (m: its published matrix)."""
    from treeml_clouds import to_grid
    p = to_grid(np.array([[0.0, 0, 0], [100, 0, 0]]), m)
    if np.hypot(*(p[0, :2] - at)) > 2000:
        raise ValueError("the project's origin is not near the tree")
    return math.atan2(*(p[1] - p[0])[1::-1])


def munich_tree(job):
    from virtual import SCENE
    r, m, cloud, off, out = job
    s = np.array([float(r["x"]), float(r["y"])])
    z = np.load(cloud)
    P = z["xyz"][:, :2].astype(float) + z["origin"][:2]
    a = turn(m, s)
    d = P - s
    centre = np.array(SCENE["TreeML"][:2])
    own = np.c_[d[:, 0] * math.cos(a) + d[:, 1] * math.sin(a), d[:, 1] * math.cos(a) - d[:, 0] * math.sin(a)] + centre
    row = {"id": r["id"], "group": r["draw"], "turn_deg": round(math.degrees(a), 4)}
    for side, xy in (("flown", P + off), ("simulated", own)):
        k, at = mask(xy)
        row[f"{side}_cells"] = int(k.sum())
        row[f"{side}_sha256"] = save(out / side / f"{r['id']}.npz", mask=k, mask_origin=at, mask_cell=CELL)
    return row


def munich(tables, zipped, clouds, out, workers):
    from treeml_clouds import matrices
    g1 = json.loads((Path(tables) / "munich/g1.json").read_text())
    if not (g1["complete"] and g1["passes"]):
        raise SystemExit("gate G1 did not pass: section 7.3 then compares on Arborama's own crowns")
    M = matrices(zipped)
    with open(Path(tables) / "munich/munich_truth.csv", encoding="utf-8", newline="") as f:
        R = [r for r in csv.DictReader(f) if r["draw"]]
    jobs = [(r, M[r["project"]], Path(clouds) / f"{r['id']}.npz", np.array(g1["buildings"]["offset_m"]), out) for r in R]
    with ProcessPoolExecutor(workers) as ex:
        return list(ex.map(munich_tree, jobs, chunksize=8))


def main():
    kind, *args = sys.argv[1:]
    n = {"weiser": 3, "munich": 4}[kind]
    out, workers = Path(args[n - 1]), int(args[n]) if len(args) > n else 3
    rows = {"weiser": weiser, "munich": munich}[kind](*args[: n - 1], out, workers)
    with open(out / "segments.csv", "w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print("segments.csv", hashlib.sha256((out / "segments.csv").read_bytes()).hexdigest(), len(rows), "rows")
    print("JOBDONE")


if __name__ == "__main__":
    main()
