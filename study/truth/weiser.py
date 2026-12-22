#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The Weiser track's truth table (section 7.2), from the published files only. No Arborama output is read.

    PYTHONPATH=study:src python study/truth/weiser.py WEISER GROUND OUT

Every tree with a stem position is listed (all enter the matching). Trees with both a TLS and an ALS cloud are the scored
set, with their truths and counted envelope cells. GROUND is weiser_ground.py's folder; a plot it does not hold yet uses
the authors' stem height as its ground and is marked provisional."""
from __future__ import annotations

import csv
import hashlib
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np


def num(s):
    s = (s or "").strip()
    return float(s) if s else None


def trees(root: Path, plot: str) -> list[dict]:
    out = []
    for d in sorted((Path(root) / plot / "single_trees").iterdir()):
        if not d.is_dir():
            continue
        g = next(d.glob("*_general.txt")).read_text(encoding="utf-8").splitlines()[1].split("\t")
        with open(next(d.glob("*_metrics.txt")), encoding="utf-8") as f:
            M = list(csv.DictReader(f, delimiter="\t"))
        clouds = {k: sorted(p.name for p in d.glob(f"*_{k}-on.laz")) for k in ("ALS", "TLS", "ULS")}
        out.append({"id": d.name, "plot": plot, "species": g[0], "xyz": [float(v) for v in g[3:6]], "folder": str(d),
                    "metrics": M, "als": clouds["ALS"], "tls": clouds["TLS"], "uls": clouds["ULS"]})
    return out


def metric(t, source, column, leaf="leaf-on"):
    """The one value of a source's column; the mean where a tree has several (reported in the table)."""
    v = [num(next(v for k, v in m.items() if k.startswith(column))) for m in t["metrics"] if m["Source"] == source and (
        source == "FI" or m["Canopy condition"] == leaf)]
    v = [x for x in v if x is not None]
    return (float(np.mean(v)), len(v)) if v else (None, 0)


def cloud(t, names):
    import laspy
    P = []
    for n in names:
        a = laspy.read(Path(t["folder"]) / n)
        P.append(np.c_[a.x, a.y, a.z])
    return np.concatenate(P)


def scan_ground(f: Path, at: dict) -> dict:
    """{tree: 1st percentile height of all the plot scans' points within 2 m of its stem} (section 7.2). The file keeps each
    point under its nearest stem, so a stem's own points and those of the stems within 4 m hold every point asked for."""
    z = np.load(f)
    ids, xyz, tree = [str(i) for i in z["ids"]], z["xyz"], z["tree"]
    order = np.argsort(tree, kind="stable")
    end = np.searchsorted(tree[order], np.arange(len(ids) + 1))
    S, out = np.array([at[i][:2] for i in ids]), {}
    for i, s in zip(ids, S):
        near = np.flatnonzero(np.hypot(*(S - s).T) <= 4.0)
        p = xyz[np.concatenate([order[end[k]:end[k + 1]] for k in near])]
        p = p[np.hypot(*(p[:, :2] - s).T) <= 2.0]
        out[i] = float(np.percentile(p[:, 2], 1)) if len(p) else None
    return out


def one(job):
    from calib_study import operators as op
    t, ground = job
    xy, z0 = np.array(t["xyz"][:2]), t["xyz"][2]
    gz = z0 if ground is None else ground
    o = np.array([*np.floor(xy), 0.0])                              # keep coordinates small
    raw = cloud(t, t["tls"]) - o
    P = op.thin(raw)
    s = xy - o[:2]
    dbh, ndbh = metric(t, "TLS", "Diameter at breast height")
    stem, slices = op.stem_from_cloud(P, s, gz, dbh_m=None if dbh is None else dbh / 100)
    cells = op.truth_cells(P, s, gz)
    row = {"id": t["id"], "plot": t["plot"], "species": t["species"], "x": t["xyz"][0], "y": t["xyz"][1],
           "stem_z_authors": z0, "ground_z": gz, "ground_rule": "authors' stem height" if ground is None else
           "1st percentile of plot TLS within 2 m", "tls_points": len(raw), "tls_points_thinned": len(P),
           "tls_height_published": metric(t, "TLS", "Height")[0], "tls_top_above_ground": float(raw[:, 2].max() - gz),
           "uls_height_published": metric(t, "ULS", "Height")[0], "als_height_published": metric(t, "ALS", "Height")[0],
           "field_height": metric(t, "FI", "Height")[0], "dbh_tls_cm": dbh, "dbh_tls_values": ndbh,
           "dbh_tape_cm": metric(t, "FI", "Diameter at breast height")[0],
           "crown_base_m": None if stem is None else op.crown_base(P, stem, gz), "stem_slices": slices,
           "crown_base_field": metric(t, "FI", "Crown base height")[0],
           "crown_radius_m": op.equal_area_radius(P), "crown_diameter_field": metric(t, "FI", "Crown diameter")[0],
           "bands": len(cells["n"]), "counted_cells": int(cells["counted"].sum())}
    if t["uls"]:
        row["crown_radius_uls_m"] = op.equal_area_radius(op.thin(cloud(t, t["uls"]) - o))
    return row, {"n": cells["n"].tolist(), "r": np.round(cells["r"], 5).tolist()}


def main():
    root, ground, out = (Path(a) for a in sys.argv[1:4])
    out.mkdir(parents=True, exist_ok=True)
    T = [t for p in sorted(x.name for x in root.iterdir() if (x / "single_trees").is_dir()) for t in trees(root, p)]
    gz = {}
    for f in ground.glob("*.npz"):
        gz.update(scan_ground(f, {t["id"]: t["xyz"] for t in T}))
    with open(out / "weiser_stems.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["id", "plot", "species", "x", "y", "z", "als", "tls", "uls_on", "scored"])
        w.writerows([t["id"], t["plot"], t["species"], *t["xyz"], len(t["als"]), len(t["tls"]), len(t["uls"]),
                     int(bool(t["als"] and t["tls"]))] for t in T)
    jobs = [(t, gz.get(t["id"])) for t in T if t["als"] and t["tls"]]
    with ProcessPoolExecutor(3) as ex:
        res = list(ex.map(one, jobs, chunksize=4))
    with open(out / "weiser_truth.csv", "w", newline="") as f:
        w = csv.DictWriter(f, sorted({k for r, _ in res for k in r}, key=lambda k: list(res[0][0]).index(k)
                                     if k in res[0][0] else 99))
        w.writeheader()
        w.writerows(r for r, _ in res)
    (out / "weiser_cells.json").write_text(json.dumps({r["id"]: c for r, c in res}))
    for p in ("weiser_stems.csv", "weiser_truth.csv", "weiser_cells.json"):
        print(p, hashlib.sha256((out / p).read_bytes()).hexdigest())
    print(len(T), "trees with a position,", len(res), "scored")


if __name__ == "__main__":
    main()
