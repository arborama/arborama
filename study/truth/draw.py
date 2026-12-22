#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Draw the reference trees of the virtual track (section 7.1), from the sources' own tables only.

    python study/truth/draw.py --wytham analysis_and_figures.zip --treeml 231025_TreeML_Dataset.csv --models models.txt \\
        --out study/truth/draw.json [--check]

"Each pool is split into thirds by height. Within each third the trees are put in a random order with the seed. The first
10 in each third are development trees. The next 67, 67 and 66 trees (from tallest third to lowest) are confirmatory."
Trees are sorted by height, then id. numpy.array_split makes the thirds, and one default_rng(20261220) a source orders the
tallest, the middle and the lowest third, in that order. This is the procedure recorded for Wytham on 20 December 2026
before its first run (leafgen-py validation/WYTHAM.md). models.txt lists the names of the TreeML models in
Dataset_QSM.zip, one a line.

Each tree's leaf area index is then drawn from its source's range, one uniform draw a tree in the drawn order, from a
fresh default_rng(20261220) a source. (The five trees of the LeafGen test had an earlier draw of their own, in
WYTHAM.md; that one stays with that test.)"""
from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import zipfile
from pathlib import Path

import numpy as np

SEED = 20261220
TAKE = (67, 67, 66)                       # confirmatory trees, tallest third to lowest
DEV = 10
LAI = {"Wytham": (2.8, 5.9), "TreeML": (1.2, 4.7)}          # section 7.1, "Total leaf area per tree"


def draw(trees):
    """trees: (height, id) of the pool. Returns the drawn rows, third by third, in drawn order."""
    pool = sorted(trees)
    if len({i for _, i in pool}) != len(pool) or not all(np.isfinite(h) and h > 0 for h, _ in pool):
        raise ValueError("repeated ids or bad heights")
    g, out = np.random.default_rng(SEED), []
    thirds = [pool[a[0]:a[-1] + 1] for a in np.array_split(np.arange(len(pool)), 3)]
    for name, rows, n in zip(("tallest", "middle", "lowest"), thirds[::-1], TAKE):
        for rank, k in enumerate(g.permutation(len(rows))[:DEV + n], 1):
            out.append({"id": rows[k][1], "third": name, "rank": rank, "height_m": rows[k][0],
                        "group": "development" if rank <= DEV else "confirmatory"})
    return out


def wytham(path):
    """Inside the 1.4 ha area, DBH of 10 cm or more, not dead and with no code (the authors' flags)."""
    with zipfile.ZipFile(path) as z, z.open("analysis_and_figures/trees_summary.csv") as f:
        rows = list(csv.DictReader(io.TextIOWrapper(f)))
    if len(rows) != 835:
        raise ValueError("not the table of version 1.0")
    return [(float(r["Hgt_pts_[m]"]), r["TLS_ID"]) for r in rows
            if r["Dead"] == "N" and not r["code"] and float(r["DBH_TLS_[m]"]) >= 0.1]


def treeml(path, models):
    have = {x.strip() for x in open(models) if x.strip()}
    with open(path, encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 3755:
        raise ValueError("not the main dataset")
    return [(float(r["treeHeight_m_"]), r["treeID"]) for r in rows if r["treeID"] in have]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for n in ("wytham", "treeml", "models", "out"):
        ap.add_argument("--" + n, type=Path, required=True)
    ap.add_argument("--check", action="store_true", help="compare with the frozen file instead of writing it")
    a = ap.parse_args()
    doc = {"seed": SEED, "rule": " ".join(__doc__.split("\n\n")[2].split()), "inputs": {
        p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (a.wytham, a.treeml, a.models)}, "sources": {}}
    for name, pool in (("Wytham", wytham(a.wytham)), ("TreeML", treeml(a.treeml, a.models))):
        rows = draw(pool)
        if len(rows) != 230:
            raise ValueError(f"{name}: {len(rows)} trees drawn")
        for r, x in zip(rows, np.random.default_rng(SEED).uniform(*LAI[name], len(rows))):
            r["lai"] = float(x)
        doc["sources"][name] = {"eligible": len(pool), "trees": rows}
    if a.check:
        same = json.loads(a.out.read_text()) == doc
        print("the draw repeats" if same else "THE DRAW DIFFERS")
        raise SystemExit(0 if same else 1)
    if a.out.exists():
        raise SystemExit("the draw is frozen: use --check")
    a.out.write_text(json.dumps(doc, indent=0) + "\n")
    print({k: (v["eligible"], len(v["trees"])) for k, v in doc["sources"].items()})


if __name__ == "__main__":
    main()
