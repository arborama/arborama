#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Does the F2 voxel grid stop as many rays as the leaves it was made from? (section 7.1, F1 against F2)

    HELIOS=/path/to/helios++ python study/helios/check_voxels.py OUT

A 10 m x 10 m x 2 m block of small leaves with spherical orientations and a leaf area density of 1 m2/m3 is flown over
three times with one ray a pulse: as explicit leaves, as the grid scene.py writes (0.5 x density), and as a grid holding
the plain density. Theory: the share of rays that pass is exp(-0.5 x 1 x path). Writes OUT/voxel_check.json."""
from __future__ import annotations

import json
import math
import subprocess
import sys
from os import environ
from pathlib import Path

import numpy as np

import scene as sim

PRESET = {"height_m": 1000, "speed_m_s": 60, "pulse_hz": 300000, "scan_hz": 100, "scan_angle_deg": 5,
          "strip_spacing_m": 0, "scanner": {"optics": "rotating", "beam_divergence_rad": 0.0001, "pulse_length_ns": 4,
                                            "max_returns": 7}}
LOW, DEPTH, LAD, LEAF = 10.0, 2.0, 1.0, 0.002


def leaves(g):
    """Triangles of LEAF m2 with random centres and spherical normals."""
    n = int(LAD * 100 * DEPTH / LEAF)
    c = np.c_[g.uniform(-5, 5, (n, 2)), g.uniform(LOW, LOW + DEPTH, n)]
    a = g.normal(size=(n, 3))
    a /= np.linalg.norm(a, axis=1)[:, None]
    b = np.cross(a, g.normal(size=(n, 3)))
    b /= np.linalg.norm(b, axis=1)[:, None]
    s = math.sqrt(4 * LEAF / math.sqrt(3))              # equilateral
    P = np.stack([c + s / math.sqrt(3) * (math.cos(t) * a + math.sin(t) * b) for t in (0, 2 * math.pi / 3, 4 * math.pi / 3)], 1)
    return P.reshape(-1, 3), np.arange(3 * n).reshape(-1, 3)


def fly(out: Path, kind: str, v, f) -> dict:
    d = out / kind / "data"
    d.mkdir(parents=True)
    sim.write_obj(d / "ground.obj", sim.HALF * np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0.0]]),
                  np.array([[0, 1, 2], [2, 3, 0]]))
    if kind == "leaves":
        sim.write_obj(d / "leaves.obj", v, f, two_sided=True)
    else:
        lo, shape, cell, lad = sim.leaf_area_grid(v, f)
        sim.write_vox(d / "leaves.vox", lo, shape, cell, lad / (sim.G_SPHERICAL if kind == "plain density" else 1))
    xml = sim.scene_xml("F1" if kind == "leaves" else "F2")
    (d / "scene.xml").write_text("\n".join(x for x in xml.splitlines() if "wood.obj" not in x))
    (d / "scanner.xml").write_text(sim.scanner_xml(PRESET))
    (d / "survey.xml").write_text(sim.survey_xml(PRESET, [0.0]).replace('beamSampleQuality="3"', 'beamSampleQuality="1"'))
    with open(out / kind / "helios.log", "w") as fh:
        subprocess.run([environ["HELIOS"], "data/survey.xml", "--output", "out", "--seed", "1", "--gpsStartTime",
                        "1700000000", "-j", "2"], cwd=out / kind, stdout=fh, stderr=subprocess.STDOUT, check=True)
    a = np.loadtxt(next((out / kind).glob("out/scan/*/leg000_points.xyz")))
    # rays whose path crosses the middle of the block: by where they would meet its mid-height plane
    H = PRESET["height_m"]
    t = (H - LOW - DEPTH / 2) / (H - a[:, 2])
    y = a[:, 1] * t
    k = (np.abs(a[:, 0]) < 4) & (np.abs(y) < 4)
    hit = np.unique(a[k & (a[:, 8] == sim.LEAF), 7])
    every = np.unique(a[k, 7])
    p = 1 - len(hit) / len(every)
    z = a[k & (a[:, 8] == sim.LEAF), 2]
    return {"rays": len(every), "share_passed": p, "se": math.sqrt(p * (1 - p) / len(every)),
            "mean_hit_depth_m": float(LOW + DEPTH - z.mean())}


def main() -> None:
    out = Path(sys.argv[1])
    v, f = leaves(np.random.default_rng(sim.SEED))
    r = {k: fly(out, k, v, f) for k in ("leaves", "grid as written", "plain density")}
    r["theory"] = {"share_passed": math.exp(-0.5 * LAD * DEPTH), "share_passed_at_plain_density": math.exp(-LAD * DEPTH)}
    (out / "voxel_check.json").write_text(json.dumps(r, indent=1))
    print(json.dumps(r, indent=1))


if __name__ == "__main__":
    main()
