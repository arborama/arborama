#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Wood volume and crown base of every QSM run of the eligible Wytham trees (section 7): the noise in the reference trees,
and the truth error of the Munich track. No Arborama output is read.

    PYTHONPATH=study:src python study/truth/spread.py RUNS OUT.csv [WORKERS]          (RUNS: wytham_members.py ... spread)"""
from __future__ import annotations

import csv
import hashlib
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path


def one(p):
    from calib_study import operators as op
    from calib_study import rng
    from virtual import check, wytham_qsm
    tree, run = p.stem.rsplit("_run", 1)
    try:
        q, _ = check(wytham_qsm(p))
        a = q["axis"] / (q["axis"] ** 2).sum(1)[:, None] ** 0.5
        p0 = q["start"] - q["start"][0]
        p1, st = p0 + a * q["length"][:, None], q["BranchOrder"] == 0
        P = op.sample_cylinders(p0, p1, q["radius"], rng("truth_samples", f"{tree}_run{run}", "wood"))
        stem = (p0[st], p1[st], q["radius"][st])
        at = op.stem_at(stem, 1.3, 0.0)
        return {"id": tree, "run": int(run), "wood_volume_5cm_m3": op.wood_volume(p0, p1, q["radius"]),
                "crown_base_m": op.crown_base(P, stem, 0.0), "dbh_cm": None if at is None else 100 * at[1],
                "height_m": op.top_height(p0, p1, q["radius"])}
    except Exception as e:                                              # listed, not dropped: a model that cannot be read
        return {"id": tree, "run": int(run), "problem": f"{type(e).__name__}: {e}"[:200]}


def main():
    files = sorted(Path(sys.argv[1]).glob("*_run*.mat"))
    with ProcessPoolExecutor(int(sys.argv[3]) if len(sys.argv) > 3 else 3) as ex:
        rows = list(ex.map(one, files, chunksize=20))
    out = Path(sys.argv[2])
    with open(out, "w", newline="") as f:
        w = csv.DictWriter(f, ["id", "run", "wood_volume_5cm_m3", "crown_base_m", "dbh_cm", "height_m", "problem"])
        w.writeheader()
        w.writerows(rows)
    print(out.name, hashlib.sha256(out.read_bytes()).hexdigest())
    print(len(rows), "runs of", len({r["id"] for r in rows}), "trees,", sum("problem" in r for r in rows), "with a problem")


if __name__ == "__main__":
    main()
