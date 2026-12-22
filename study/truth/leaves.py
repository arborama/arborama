#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Explicit leaves (F1) for the reference trees (section 7.1), made by the separate GPL program leafgen-py, which is run and
never imported. No Arborama output is read, and none is built.

    python study/truth/leaves.py WYTHAM TREEML TREES_SUMMARY_ZIP LEAFGEN OUT [--group development] [--workers 4]

LEAFGEN is a checkout of leafgen-py. Settings are those of its test on the Wytham trees: the demo's targets, spherical leaf
angles and an oversampling factor of eight. A tree's leaf area is its LAI in draw.json times the crown projection area its
authors publish. Seeds are 30001 up for Wytham and 40001 up for TreeML, in the drawn order. OUT/<id>.npz holds the leaves and
OUT/manifest.jsonl a line a tree; a tree whose leaves fall more than 1% short of its area is marked 'short'."""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import subprocess
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FACTOR, FIRST_SEED = 8, {"Wytham": 30001, "TreeML": 40001}


def tidy(c):
    """Cylinders of no length left out, their children joined to their parents, and every parent before its children.
    parent is 1-based, 0 for none."""
    par, n = np.asarray(c["parent"], int).copy(), len(c["radius"])
    keep = np.asarray(c["length"]) > 0
    for i in range(n):
        seen = 0
        while par[i] and not keep[par[i] - 1]:
            par[i] = par[par[i] - 1]
            seen += 1
            if seen > n:
                raise ValueError("the parents run in a circle")
    depth = np.full(n, -1)
    depth[par == 0] = 0
    while (depth < 0).any():
        new = (depth < 0) & (depth[par - 1] >= 0)
        if not new.any():
            raise ValueError("the parents run in a circle")
        depth[new] = depth[par[new] - 1] + 1
    order = np.arange(n)
    if (par > order).any():                                     # a parent listed after its child
        order = np.argsort(depth, kind="stable")
    order = order[keep[order]]
    place = np.zeros(n + 1, int)
    place[order + 1] = np.arange(1, len(order) + 1)
    out = {k: np.asarray(v)[order] for k, v in c.items()}
    out["parent"] = place[par[order]]
    return out


def wytham(path):
    from scipy.io import loadmat
    m = loadmat(path)
    return {"start": m["Sta"], "axis": m["Axe"], "length": m["Len"].ravel(), "radius": m["Rad"].ravel(),
            "parent": m["CPar"].ravel().astype(int), "added": m["Added"].ravel(), "branch": m["BoC"][:, 0].astype(int)}


def treeml(text):
    R = list(csv.DictReader(io.StringIO(text)))
    if [int(r["cylinderID"]) for r in R] != list(range(1, len(R) + 1)):
        raise ValueError("cylinders are not numbered in order")
    f = {"length": "length", "radius": "radius", "parent": "parentCylID", "branch": "branchID"}
    out = {k: np.array([float(r[v]) for r in R]) for k, v in f.items()}
    out.update({k: np.array([[float(r[f"{k}_{a}"]) for a in "xyz"] for r in R]) for k in ("start", "axis")})
    out["added"] = np.array([r["addedVirtual"].strip().lower() in ("true", "1") for r in R])
    return {k: v.astype(int) if k in ("parent", "branch") else v for k, v in out.items()}


def areas(summary, table):
    with zipfile.ZipFile(summary) as z, z.open("analysis_and_figures/trees_summary.csv") as f:
        W = {r["TLS_ID"]: float(r["VerticalCrownProjectedArea_pts_[m2]"]) for r in csv.DictReader(io.TextIOWrapper(f))}
    with open(table, encoding="utf-8-sig", newline="") as f:
        T = {r["treeID"]: float(r["crownProjectionArea_m2_"]) for r in csv.DictReader(f)}
    return {"Wytham": W, "TreeML": T}


def main():
    from scipy.io import savemat
    ap = argparse.ArgumentParser()
    for a in ("wytham", "treeml", "summary", "leafgen", "out"):
        ap.add_argument(a, type=Path)
    ap.add_argument("--group", default="")
    ap.add_argument("--source", default="")
    ap.add_argument("--first", type=int, default=10 ** 6, help="only the first so many of each source")
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args()
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / "qsm").mkdir(exist_ok=True)
    D, A = json.loads((HERE / "draw.json").read_text())["sources"], areas(a.summary, a.treeml / "231025_TreeML_Dataset.csv")
    qz = zipfile.ZipFile(a.treeml / "Dataset_QSM.zip")
    names = {Path(n).stem.removeprefix("OptQSM_"): n for n in qz.namelist() if "/optcsv/" in n and n.endswith(".csv")}
    run = a.leafgen.resolve() / "validation/run_port_demo.py"
    code = hashlib.sha256(b"".join(p.read_bytes() for p in [run, *sorted((a.leafgen / "src/leafgen").glob("*.py"))])).hexdigest()
    man, jobs = a.out / "manifest.jsonl", []
    for source, d in D.items():
        rows = [(i, t) for i, t in enumerate(d["trees"]) if (not a.group or t["group"] == a.group)]
        for i, t in rows[:a.first] if source.startswith(a.source) else []:
            if not (a.out / f"{t['id']}.npz").is_file():
                jobs.append((t["group"] != "development", i, source, t))
    jobs.sort(key=lambda j: j[:2])

    def one(job):
        _, i, source, t = job
        c = wytham(a.wytham / f"{t['id']}_run01.mat") if source == "Wytham" else treeml(qz.open(names[t["id"]]).read().decode())
        n = len(c["radius"])
        c, q = tidy(c), a.out / "qsm" / f"{t['id']}.mat"
        savemat(q, {"QSM": {"cylinder": {k: np.asarray(v, float).reshape(len(c["radius"]), -1) for k, v in c.items()}}})
        area, seed, tmp = t["lai"] * A[source][t["id"]], FIRST_SEED[source] + i, a.out / f"{t['id']}.part.npz"
        t0 = time.time()
        r = subprocess.run(["nice", "-n", "12", sys.executable, "-I", str(run), "-", str(seed), str(tmp), "f1", str(q), repr(area),
                            str(FACTOR)], capture_output=True, text=True)
        row = {"id": t["id"], "source": source, "group": t["group"], "lai": t["lai"], "crown_projection_published_m2":
               A[source][t["id"]], "area_asked_m2": area, "seed": seed, "factor": FACTOR, "leafgen_sha256": code,
               "cylinders": n, "cylinders_used": len(c["radius"]), "seconds": round(time.time() - t0, 1)}
        if r.returncode:
            return {**row, "problem": (r.stderr.strip().splitlines() or ["stopped"])[-1][:200]}
        with np.load(tmp) as z:
            row.update(leaves=int(z["leaf_count"]), area_m2=float(z["leaf_area_total"]))
        row["short"] = int(abs(row["area_m2"] - area) > 0.01 * area)
        tmp.rename(a.out / f"{t['id']}.npz")
        row["sha256"] = hashlib.sha256((a.out / f"{t['id']}.npz").read_bytes()).hexdigest()
        return row

    with ThreadPoolExecutor(a.workers) as ex:
        for f in as_completed([ex.submit(one, j) for j in jobs]):
            row = f.result()
            with open(man, "a") as w:
                w.write(json.dumps(row) + "\n")
            print(row["id"], row.get("problem") or f"{row['leaves']} leaves, {row['area_m2']:.1f} of {row['area_asked_m2']:.1f} m2",
                  row["seconds"], "s", flush=True)
    print("JOBDONE", flush=True)


if __name__ == "__main__":
    main()
