#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Score the five frozen Wytham development trees, to test the scoring code on real outputs before the 0.2.0 tag.

    PYTHONPATH=study:src python study/score_development.py RUN REFERENCES OUT.json [--arm M] [--boot 2000]

RUN holds one folder a tree, as study/helios/scene.py and the development runs lay them out (work/grid.json, key.txt,
out/uncertainty/[M/]KEY.json, and out/uncertainty/[M/]surfaces/KEY/ when run with --surfaces). REFERENCES holds
TREE/qsm.mat and TREE/port101.npz (LeafGen port, seed 101, factor eight). Only these five trees are accepted, and the
version check is the one relaxation: a development build is scored, and the output says which. Five trees say nothing
about calibration; every verdict is 'insufficient data'."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from scipy.io import loadmat

from calib_study import table

TREES = ("927e", "416a", "1390b", "1179", "727")          # leafgen-py validation/WYTHAM.md
CENTRE = np.array([616000.0, 5737000.0])                   # where the scenes stand (EPSG:32630)


def reference(folder: Path):
    q = loadmat(folder / "qsm.mat", simplify_cells=True)["QSM"]["cylinder"]
    leaf = np.load(folder / "port101.npz")
    if int(leaf["oversampling_factor"]) != 8 or int(leaf["seed"]) != 101:
        raise ValueError(f"{folder.name}: not the factor-eight leaves of seed 101")
    f = leaf["faces"].astype(int)
    return q, (leaf["vertices"], f - f.min())


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("references", type=Path)
    ap.add_argument("out", type=Path)
    ap.add_argument("--arm", choices=("G", "M"), default="M")
    ap.add_argument("--boot", type=int, default=2000)
    a = ap.parse_args()
    files, truths, folder = {}, {}, {}
    for t in TREES:
        d = a.run / t
        key = (d / "key.txt").read_text().strip()
        o = d / "out" / "uncertainty" / ("M" if a.arm == "M" else "")
        files[t] = json.loads((o / f"{key}.json").read_text())
        folder[t] = o / "surfaces" / key
        shift = np.r_[CENTRE - json.loads((d / "work" / "grid.json").read_text())["origin"][:2], 0.0]
        q, leaves = reference(a.references / t)
        truths[t] = {**table.virtual_truth(q, leaves, files[t]["latitude_deg"], files[t]["grid_convergence_deg"], shift,
                                           "Wytham", t), "key": key}
    r0 = files[TREES[0]]["run"]
    build = {files[t]["run"]["arborama"] for t in TREES}
    if len(build) != 1:
        raise ValueError(f"the trees come from different builds: {build}")
    version, source = build.pop().split("+src.")
    # everything but the release version is checked as a study cell is
    for f in files.values():
        f["run"]["arborama"] = f"0.0.0+src.{source}"
    base = {"version": "0.0.0", "source_hash": source, "arm": a.arm, "seed": 20261220, "dbh_height_m": 1.3,
            "trunk_height_m": 1.3, "unit": "pulse", "segments": "own", "library": r0["library"],
            "crown_params": r0["crown_params"]}
    res, cases = table.score_cell(
        files, truths, lambda t: {**base, "inputs": files[t]["run"]["inputs"]},
        folder.get, n_boot=a.boot)
    per = {q: {c.id: table.tree_scores(c, q) for c in cs} for q, cs in cases.items()}
    for q in per:
        for v in per[q].values():
            if q == "envelope":
                v["pit"] = None
    doc = {"what": "development check of the scoring code; no confirmatory tree, no calibration estimate",
           "build": f"{version}+src.{source}", "arm": a.arm, "results": res, "trees": per,
           "truth": {t: {k: (v.tolist() if isinstance(v, np.ndarray) else v) for k, v in x.items() if k not in ("cells", "key")}
                     | {"counted_cells": int(x["cells"]["counted"].sum())} for t, x in truths.items()}}
    a.out.write_text(json.dumps(doc, indent=1))
    for q, r in res.items():
        if r["n"]:
            print(f"{q:20s} n {r['n']}  90% coverage {r['coverage']['90']['coverage']:.3f}  "
                  f"MAE {r['point_error']['mae']:.3g}  CRPS {r['crps']['mean']:.3g}  covered "
                  + " ".join(f"{t}:{per[q][t]['cov90']:.2g}" for t in TREES if t in per[q]))


if __name__ == "__main__":
    main()
