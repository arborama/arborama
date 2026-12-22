#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The virtual track's truth table for the reference trees without leaves (section 7.1): the W cells, and every truth that
does not depend on the leaves. No Arborama output is read, and none is built.

    PYTHONPATH=study:src python study/truth/virtual.py WYTHAM TREEML_QSM_ZIP OUT [LEAVES [WORKERS]]

WYTHAM holds <id>_run01.mat (wytham_members.py draw). TREEML_QSM_ZIP is Dataset_QSM.zip. Trees whose model is not there
yet are listed as missing. With LEAVES (leaves.py) the leaf-on table is written instead: the F1 and F2 cells. A scene stands
at one place a source, which sets its latitude and the turn from true to grid north for the shadow."""
from __future__ import annotations

import csv
import hashlib
import io
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent


# east, north, EPSG of the virtual scenes: Wytham Woods, and the middle of the TreeML streets
SCENE = {"Wytham": (616000.0, 5737000.0, 32630), "TreeML": (691000.0, 5335000.0, 32632)}


def place(source):
    """(latitude, grid convergence) of a source's scenes, as Arborama works them out."""
    from pyproj import Transformer

    from arborama.outputs import grid_convergence
    e, n, epsg = SCENE[source]
    lon, lat = Transformer.from_crs(epsg, 4326, always_xy=True).transform(e, n)
    return lat, grid_convergence(f"EPSG:{epsg}", lon, lat)


def leaf_on(job):
    from calib_study import table
    t, source, kind, src, leaves = job
    try:
        q, _ = check(wytham_qsm(src) if kind == "wytham" else treeml_qsm(zipfile.ZipFile(src[0]).read(src[1]).decode()))
        with np.load(leaves / f"{t['id']}.npz") as z:
            f = z["faces"].astype(int)
            V, F, area, asked = z["vertices"], f - f.min(), float(z["leaf_area_total"]), float(z["requested_area"])
        lat, conv = place(source)
        v = table.virtual_truth(q, (V, F), lat, conv, source=source, name=t["id"])
    except (ValueError, KeyError, OSError) as e:
        return {"id": t["id"], "source": source, "group": t["group"], "problem": str(e)}, None
    c = v["cells"]
    row = {"id": t["id"], "source": source, "group": t["group"], "third": t["third"], "lai": t["lai"], "leaf_area_m2": area,
           "leaf_area_asked_m2": asked, "short_of_area": int(abs(area - asked) > 0.01 * asked), "leaf_triangles": len(F),
           "height_m": v["height_m"], "crown_base_m": v["crown_base_m"], "crown_radius_m": v["crown_radius_m"],
           "crown_radius_p95_m": v["crown_radius_p95_m"], "dbh_cm": v["dbh_cm"], "wood_volume_5cm_m3": v["wood_volume_5cm_m3"],
           "shadow_day_m2h": v["shadow_day_m2h"], "stem_x_from_foot_m": float(v["trunk_xy_m"][0]),
           "stem_y_from_foot_m": float(v["trunk_xy_m"][1]), "scene_latitude": lat, "scene_convergence_deg": conv,
           "bands": len(c["n"]), "counted_cells": int(c["counted"].sum())}
    return row, {"n": c["n"].tolist(), "r": np.round(c["r"], 5).tolist()}


def wytham_qsm(path):
    """TreeQSM's older arrays: Sta, Axe, Len, Rad and BoC (branch, order, position in branch)."""
    from scipy.io import loadmat
    m = loadmat(path)
    return {"start": m["Sta"].astype(float), "axis": m["Axe"].astype(float), "length": m["Len"].ravel().astype(float),
            "radius": m["Rad"].ravel().astype(float), "BranchOrder": m["BoC"][:, 1].astype(int),
            "branch": m["BoC"][:, 0].astype(int), "place": m["BoC"][:, 2].astype(int)}


def treeml_qsm(text: str):
    R = list(csv.DictReader(io.StringIO(text)))

    def c(*k):
        return np.array([[float(r[x]) for x in k] for r in R]).squeeze()

    return {"start": c("start_x", "start_y", "start_z"), "axis": c("axis_x", "axis_y", "axis_z"), "length": c("length"),
            "radius": c("radius"), "BranchOrder": c("branchOrder").astype(int), "branch": c("branchID").astype(int),
            "place": c("posInBranch").astype(int)}


DETACHED = 99            # the order given here to pieces with no parent, which TreeQSM calls order 0 like the stem


def check(q):
    """The model ready for the truth operators, and what was changed. Its first cylinder must be the stem's foot: every
    truth is measured from it. The stem is the first branch. TreeML's models also give order 0 to pieces that join
    nothing; those stay in the model (volume, crown) but are not stem. Cylinders of no length have no surface or
    volume and are left out (11 of the drawn Wytham models hold a few)."""
    n = len(q["radius"])
    if not all(np.isfinite(q[k]).all() and len(q[k]) == n for k in ("start", "axis", "length", "radius")):
        raise ValueError("gaps in the model")
    if q["BranchOrder"][0] or q["place"][0] != 1 or (q["length"] < 0).any() or (q["radius"] <= 0).any() or not q["length"][0]:
        raise ValueError("the first cylinder is not the stem's foot, or a cylinder has no size")
    k = q["length"] > 0
    q = {a: v[k] for a, v in q.items()}
    loose = (q["BranchOrder"] == 0) & (q["branch"] != q["branch"][0])
    pieces = len(set(q["branch"][loose]))
    q["BranchOrder"] = np.where(loose, DETACHED, q["BranchOrder"])
    return q, {"cylinders_without_length": int(n - k.sum()), "detached_pieces": pieces, "detached_cylinders": int(loose.sum())}


def one(job):
    from calib_study import table
    t, source, kind, src = job
    try:
        if kind == "wytham":
            q = wytham_qsm(src)
        else:
            with zipfile.ZipFile(src[0]) as z:
                q = treeml_qsm(z.read(src[1]).decode())
        q, changed = check(q)
        v = table.virtual_truth(q, None, source=source, name=t["id"])
        other = v["crown_base_m"]
        if changed["detached_pieces"]:              # the other reading: every order-0 cylinder is stem
            other = table.virtual_truth({**q, "BranchOrder": np.where(q["BranchOrder"] == DETACHED, 0, q["BranchOrder"])}, None,
                                        source=source, name=t["id"])["crown_base_m"]
    except (ValueError, KeyError) as e:
        return {"id": t["id"], "source": source, "group": t["group"], "problem": str(e)}, None
    c = v["cells"]
    row = {"id": t["id"], "source": source, "group": t["group"], "third": t["third"], "cylinders": len(q["radius"]),
           "height_table_m": t["height_m"], "height_wood_m": v["height_m"], "crown_base_wood_m": v["crown_base_m"],
           "crown_radius_wood_m": v["crown_radius_m"], "crown_radius_p95_wood_m": v["crown_radius_p95_m"],
           "dbh_cm": v["dbh_cm"], "wood_volume_5cm_m3": v["wood_volume_5cm_m3"],
           "stem_x_from_foot_m": float(v["trunk_xy_m"][0]), "stem_y_from_foot_m": float(v["trunk_xy_m"][1]),
           "lai": t["lai"], "bands": len(c["n"]), "counted_cells_wood": int(c["counted"].sum()),
           **changed, "crown_base_wood_all_order0_m": other}
    return row, {"n": c["n"].tolist(), "r": np.round(c["r"], 5).tolist()}


def main():
    wy, tm, out = (Path(a) for a in sys.argv[1:4])
    leaves = Path(sys.argv[4]) if len(sys.argv) > 4 else None
    f, tag = (leaf_on, "leaf_on") if leaves else (one, "wood")
    out.mkdir(parents=True, exist_ok=True)
    D = json.loads((HERE / "draw.json").read_text())["sources"]
    jobs, missing = [], []
    for t in D["Wytham"]["trees"]:
        p = wy / f"{t['id']}_run01.mat"
        (jobs.append((t, "Wytham", "wytham", p)) if p.is_file() else missing.append(t["id"]))
    names = {}
    if tm.is_file():
        with zipfile.ZipFile(tm) as z:
            names = {Path(n).stem.removeprefix("OptQSM_"): n for n in z.namelist() if "/optcsv/" in n and n.endswith(".csv")}
    for t in D["TreeML"]["trees"]:
        (jobs.append((t, "TreeML", "treeml", (tm, names[t["id"]]))) if t["id"] in names else missing.append(t["id"]))
    if leaves:
        missing += [j[0]["id"] for j in jobs if not (leaves / f"{j[0]['id']}.npz").is_file()]
        jobs = [(*j, leaves) for j in jobs if (leaves / f"{j[0]['id']}.npz").is_file()]
    with ProcessPoolExecutor(int(sys.argv[5]) if len(sys.argv) > 5 else 3) as ex:
        res = list(ex.map(f, jobs, chunksize=2))
    keys = max((list(r) for r, _ in res), key=len)
    with open(out / f"virtual_truth_{tag}.csv", "w", newline="") as h:
        w = csv.DictWriter(h, [*keys, "problem"])
        w.writeheader()
        w.writerows(r for r, _ in res)
    (out / f"virtual_cells_{tag}.json").write_text(json.dumps({r["id"]: c for r, c in res if c}))
    for p in (f"virtual_truth_{tag}.csv", f"virtual_cells_{tag}.json"):
        print(p, hashlib.sha256((out / p).read_bytes()).hexdigest())
    print(len(res), "trees,", sum(c is None for _, c in res), "with a problem,", len(missing), "models missing")
    for r, c in res:
        if c is None:
            print("  ", r["id"], r["problem"])


if __name__ == "__main__":
    main()
