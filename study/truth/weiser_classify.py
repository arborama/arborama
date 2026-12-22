#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Ground points for the thinned Weiser clouds (reading T2 in docs/calibration/A0_DECISIONS.md). No Arborama output is read.

    PYTHONPATH=study:src python study/truth/weiser_classify.py THINNED OUT [WORKERS]

Runs PDAL's filters.smrf with the settings fixed in the record on each cloud weiser_inputs.py wrote and copies the cloud with
class 2 for ground and 1 for the rest. Nothing else in a cloud changes. PDAL gets a bare copy whose GPS time holds the point's
number, because it cannot read the clouds' extra fields and does not keep the order of the points. Safe to run again."""
from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
import tempfile
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import laspy
import numpy as np

SMRF = {"type": "filters.smrf", "cell": 1.0, "slope": 0.15, "scalar": 1.25, "threshold": 0.5, "window": 18.0, "cut": 0.0,
        "returns": "last, only"}


def ground(a: laspy.LasData) -> np.ndarray:
    """True for each point the filter calls ground, in the cloud's own order."""
    h = laspy.LasHeader(point_format=6, version="1.4")
    h.scales, h.offsets = a.header.scales, a.header.offsets
    h.global_encoding.wkt = True                                       # PDAL refuses point format 6 without it
    b = laspy.LasData(h)
    b.X, b.Y, b.Z = a.X, a.Y, a.Z
    b.return_number, b.number_of_returns = a.return_number, a.number_of_returns
    b.classification = np.ones(len(a), np.uint8)
    b.gps_time = np.arange(len(a), dtype=float)
    with tempfile.TemporaryDirectory() as d:
        b.write(f"{d}/in.las")
        steps = [f"{d}/in.las", SMRF, {"type": "writers.las", "filename": f"{d}/out.las", "minor_version": 4, "dataformat_id": 6,
                                       "forward": "scale,offset"}]
        r = subprocess.run(["pdal", "pipeline", "--stdin"], input=json.dumps(steps), text=True, capture_output=True)
        if r.returncode or "all returns" in r.stderr or "further return filtering" in r.stderr:      # it must use last returns
            raise RuntimeError(r.stderr[-2000:])
        c = laspy.read(f"{d}/out.las")
        i, k = np.asarray(c.gps_time).astype(np.int64), np.asarray(c.classification)
    if len(i) != len(a) or not np.array_equal(np.sort(i), np.arange(len(a))):
        raise RuntimeError("the filter lost or repeated points")
    out = np.zeros(len(a), bool)
    out[i] = k == 2
    return out


def one(job):
    f, to = job
    a = laspy.read(f)
    if set(np.unique(a.classification)) != {1}:
        raise ValueError(f"{f} already has classes")
    if not to.exists():
        g = ground(a)
        a.classification = np.where(g, 2, 1).astype(np.uint8)
        to.parent.mkdir(parents=True, exist_ok=True)
        tmp = to.with_suffix(".part.laz")
        a.write(tmp)
        tmp.rename(to)
    k = np.asarray(laspy.read(to).classification)
    return {"density": f.parent.name, "cloud": f.stem, "returns": len(k), "ground": int((k == 2).sum()),
            "ground_share": round(float((k == 2).mean()), 4), "source_sha256": hashlib.sha256(f.read_bytes()).hexdigest(),
            "sha256": hashlib.sha256(to.read_bytes()).hexdigest()}


def main():
    root, out = Path(sys.argv[1]), Path(sys.argv[2])
    jobs = [(f, out / f.parent.name / f.name) for f in sorted(root.glob("*/*.laz"))]
    with ProcessPoolExecutor(int(sys.argv[3]) if len(sys.argv) > 3 else 1) as ex:
        rows = list(ex.map(one, jobs))
    with open(out / "ground.csv", "w", newline="") as f:
        w = csv.DictWriter(f, list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    version = subprocess.run(["pdal", "--version"], capture_output=True, text=True).stdout.split("pdal ")[-1].split()[0]
    (out / "ground.json").write_text(json.dumps({"pdal": version, "smrf": SMRF, "clouds": len(rows), "table_sha256":
                                                 hashlib.sha256((out / "ground.csv").read_bytes()).hexdigest()}, indent=1))
    for d in sorted({r["density"] for r in rows}):
        s = [r["ground_share"] for r in rows if r["density"] == d]
        print(d, len(s), "clouds, ground share", min(s), "to", max(s))
    print("JOBDONE")


if __name__ == "__main__":
    main()
