#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The Munich track's truth table and gate G2 (section 7.3), from TreeML and the Bavarian airborne points alone. No Arborama
output is read.

    PYTHONPATH=study:src python study/truth/munich.py TREEML BAVARIA CLOUDS OUT

TREEML holds the dataset's CSV and Dataset_QSM.zip, BAVARIA the laser tiles, CLOUDS treeml_clouds.py's trees. Every tree is
listed, for the matching. The scored set is the trees with a TreeQSM model that pass G2, less the 30 development trees.
G2 leaves out a tree with no vegetation return (class 20) higher than 2 m inside its TLS crown projection (0.25 m
raster); heights there are above the airborne ground (class 2, median within 3 m of the stem). Positions are before the
offset of gate G1, which registration.py estimates: 'provisional' until it is applied."""
from __future__ import annotations

import csv
import datetime as dt
import hashlib
import json
import sys
import zipfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
VEGETATION, GROUND, REACH = 20, 2, 25.0
DBH_FACTOR = 1.25                                               # T14: how far a published DBH may lie from its tree's model


def dbh_usable(published_cm, model_cm) -> bool:
    """T14: the published DBH is a number, and within a factor of 1.25 of the stem diameter of the tree's model at 1.3 m. The table
    marks a missing value with 2.7e308 m, which is infinite in cm."""
    return bool(model_cm and published_cm and np.isfinite(published_cm) and 1 / DBH_FACTOR <= published_cm / model_cm <= DBH_FACTOR)


def tile_facts(las, name):
    t = np.asarray(las.gps_time)
    t0 = dt.datetime(1980, 1, 6) + dt.timedelta(seconds=1e9 - 18)
    days = sorted({str((t0 + dt.timedelta(seconds=float(s))).date()) for s in np.unique(np.floor(t / 3600)) * 3600})
    return {"tile": name, "points": len(t), "first_returns": int((np.asarray(las.return_number) == 1).sum()),
            "flight_dates_utc": days, "adjusted_standard_time": bool(las.header.global_encoding.gps_time_type.value)}


def airborne(folder, xy):
    """Per tree, the vegetation returns within 25 m and the ground returns within 3 m, over every tile, as metres from the
    stem (east, north), height and class; and each tile's facts."""
    import laspy
    from scipy.spatial import cKDTree
    tree, got, facts = cKDTree(xy), [[] for _ in xy], []
    for f in sorted(Path(folder).glob("laser_*.laz")):
        a = laspy.read(f)
        facts.append(tile_facts(a, f.name))
        c = np.asarray(a.classification)
        k = (c == VEGETATION) | (c == GROUND)
        P = np.c_[np.asarray(a.x)[k], np.asarray(a.y)[k], np.asarray(a.z)[k], c[k]]
        lo, hi = P[:, :2].min(0) - REACH, P[:, :2].max(0) + REACH
        near = np.flatnonzero(((xy >= lo) & (xy <= hi)).all(1))
        if len(near):
            pt = cKDTree(P[:, :2])
            for i, j in zip(near, pt.query_ball_point(xy[near], REACH)):
                if j:
                    q = P[j] - [*xy[i], 0, 0]
                    got[i].append(np.float32(q[(q[:, 3] == VEGETATION) | (np.hypot(q[:, 0], q[:, 1]) <= 3.0)]))
    del tree
    return [np.concatenate(g) if g else np.zeros((0, 4)) for g in got], facts


def g2(cloud_xy, als, stem_xy, base_z):
    """(vegetation returns above 2 m inside the crown projection, ground height used)."""
    g = als[(als[:, 3] == GROUND) & (np.hypot(*(als[:, :2] - stem_xy).T) <= 3.0)]
    z = float(np.median(g[:, 2])) if len(g) else base_z
    v = als[(als[:, 3] == VEGETATION) & (als[:, 2] > z + 2.0)]
    cells = {tuple(c) for c in np.unique(np.floor(cloud_xy / 0.25).astype(np.int64), axis=0)}
    return sum(tuple(c) in cells for c in np.floor(v[:, :2] / 0.25).astype(np.int64)), z


def one(job):
    from calib_study import operators as op
    from virtual import check, treeml_qsm
    r, cloud, qsm, als = job
    row = dict(r)
    s = np.array([r["x"], r["y"]])
    cells = None
    if cloud:
        z = np.load(cloud)
        o = np.array([*np.floor(s), 0.0])
        P = z["xyz"].astype(float) + (z["origin"] - o)
        foot = P[P[:, 2] < np.percentile(P[:, 2], 1) + 0.5]                   # the cloud must stand on the authors' stem
        row["cloud_foot_from_stem_m"] = float(np.hypot(*(np.median(foot[:, :2], axis=0) - (s - o[:2]))))
        n, ground = g2(P[:, :2] + o[:2], als + np.array([*s, 0.0, 0.0]), s, r["base_z"])
        c = op.truth_cells(P, s - o[:2], r["base_z"])
        row.update(cloud_points=int(z["raw_points"]), cloud_points_thinned=len(P), cloud_top_above_base=float(
            z["raw_top"] - r["base_z"]), als_ground_z=ground, als_vegetation_over_2m_in_crown=n, passes_g2=int(n > 0),
            bands=len(c["n"]), counted_cells=int(c["counted"].sum()))
        cells = {"n": c["n"].tolist(), "r": np.round(c["r"], 5).tolist()}
    if qsm:
        try:
            with zipfile.ZipFile(qsm[0]) as zf:
                q = treeml_qsm(zf.read(qsm[1]).decode())
            q, changed = check(q)
            row.update(changed)
            a = q["axis"] / np.linalg.norm(q["axis"], axis=1)[:, None]
            p0 = q["start"] - q["start"][0]
            p1 = p0 + a * q["length"][:, None]
            st = q["BranchOrder"] == 0
            at = op.stem_at((p0[st], p1[st], q["radius"][st]), 1.3)
            row["dbh_model_cm"] = None if at is None else 100 * at[1]
            g = np.random.default_rng([20261220, 11, int(r["row"])])
            row.update(wood_volume_5cm_m3=op.wood_volume(p0, p1, q["radius"]), crown_base_m=op.crown_base(
                op.sample_cylinders(p0, p1, q["radius"], g), (p0[st], p1[st], q["radius"][st]), 0.0))
        except (ValueError, KeyError) as e:
            row["problem"] = str(e)
    return row, cells


def main():
    from pyproj import Transformer
    tm, bav, clouds, out = (Path(a) for a in sys.argv[1:5])
    out.mkdir(parents=True, exist_ok=True)
    with open(tm / "231025_TreeML_Dataset.csv", encoding="utf-8-sig", newline="") as f:
        R = list(csv.DictReader(f))
    e, n = Transformer.from_crs("EPSG:4258", "EPSG:25832", always_xy=True).transform(
        [float(r["location.longitude"]) for r in R], [float(r["location.latitude"]) for r in R])
    dev = {t["id"] for t in json.loads((HERE / "draw.json").read_text())["sources"]["TreeML"]["trees"]
           if t["group"] == "development"}
    drawn = {t["id"]: t["group"] for t in json.loads((HERE / "draw.json").read_text())["sources"]["TreeML"]["trees"]}
    models = set((HERE / "treeml_models.txt").read_text().split())
    qz = tm / "Dataset_QSM.zip"
    names = {}
    if qz.is_file():
        with zipfile.ZipFile(qz) as z:
            names = {Path(x).stem.removeprefix("OptQSM_"): x for x in z.namelist() if "/optcsv/" in x and x.endswith(".csv")}
    als, facts = airborne(bav, np.c_[e, n])
    jobs = []
    for i, r in enumerate(R):
        t = r["treeID"]
        base = {"row": i, "id": t, "project": t.rsplit("_", 1)[0], "species": r["botanical_name"], "x": e[i], "y": n[i],
                "base_z": float(r["location.altitude"]), "height_m": float(r["treeHeight_m_"]),
                "dbh_cm": 100 * float(r["DBH_m_"]), "has_model": int(t in models), "draw": drawn.get(t, "")}
        c = clouds / f"{t}.npz"
        jobs.append((base, c if c.is_file() else None, (qz, names[t]) if t in names else None, als[i]))
    with ProcessPoolExecutor(3) as ex:
        res = list(ex.map(one, jobs, chunksize=16))
    for r, _ in res:
        r["scored"] = int(bool(r["has_model"] and r.get("passes_g2") and r["id"] not in dev and "problem" not in r))
        r["dbh_scored"] = int(bool(r["scored"] and dbh_usable(r["dbh_cm"], r.get("dbh_model_cm"))))
        if not np.isfinite(r["dbh_cm"]):
            r["dbh_cm"] = None
    keys = list(dict.fromkeys(k for r, _ in res for k in r))
    with open(out / "munich_truth.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, keys)
        w.writeheader()
        w.writerows(r for r, _ in res)
    (out / "munich_cells.json").write_text(json.dumps({r["id"]: c for r, c in res if c}))
    (out / "munich_tiles.json").write_text(json.dumps(facts, indent=1))
    for p in ("munich_truth.csv", "munich_cells.json", "munich_tiles.json"):
        print(p, hashlib.sha256((out / p).read_bytes()).hexdigest())
    n_c = sum("passes_g2" in r for r, _ in res)
    print(len(res), "trees,", n_c, "with a cloud,", sum(r.get("passes_g2", 0) for r, _ in res), "pass G2,",
          sum(r["scored"] for r, _ in res), "scored,", sum(r["dbh_scored"] for r, _ in res), "of them for DBH")


if __name__ == "__main__":
    main()
