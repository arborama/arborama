#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The virtual track's simulations, tree by tree, on the study's server (section 7.1). Safe to stop and start again.

    HELIOS=... PYTHONPATH=study:src python study/run_virtual.py fly RUNS LEAVES GROUP PRESET FOLIAGE [--workers 14]
    PYTHONPATH=study:src python study/run_virtual.py thin RUNS GROUP FOLIAGE [--workers 14]
    PYTHONPATH=study:src python study/run_virtual.py parts CELL.json N

fly writes RUNS/<preset>/<foliage>/<tree>/raw/lidar/scan.las with its flight.json and audit.json, and drops the meshes and raw strips,
which scene.py makes again from the same seeds. LEAVES is leaves.py's folder: <tree>.npz and qsm/<tree>.mat. thin makes LINZ-mid-6 from the
LINZ-mid clouds: each pulse is kept with probability 6 / D, D the returns of every class over the 3,600 m2 plane, with a fresh
generator of seed 20261220 a cloud. parts splits a cell file into N files with every Nth scene, so that track.py build can run N times at once;
each scene is in one part only. GROUP is development or confirmatory. Confirmatory trees are refused until the presets are frozen and the package is the
released 0.2.0 at its tag."""
from __future__ import annotations

import argparse
import functools
import hashlib
import json
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SCENE, SEED, HALF = HERE / "helios" / "scene.py", 20261220, 30.0


def drawn(group: str) -> list[tuple[str, str]]:
    D = json.loads((HERE / "truth" / "draw.json").read_text())["sources"]
    return [(s, t["id"]) for s, d in D.items() for t in d["trees"] if t["group"] == group]


def allowed(group: str) -> None:
    if group == "development":
        return
    if not json.loads((HERE / "helios" / "presets.json").read_text())["frozen"]:
        raise SystemExit("the presets are not frozen")
    from track import released
    why = released()
    if why:
        raise SystemExit(f"refused: {why}")


def scan_angles(p: dict) -> np.ndarray:
    """One mirror cycle's angles off nadir, across the strip, as HELIOS++ 2.2.2 moves its mirrors: a polygon turns evenly; an oscillating
    mirror moves evenly but for its turns, where it slows over 50 pulses on each side (OscillatingMirrorBeamDeflector.cpp, turningPulses = 100);
    a conic scanner keeps its angle and turns round, so its angle across the strip is that of the point it aims at."""
    a = np.radians(p["scan_angle_deg"])
    if p["scanner"]["optics"] == "conic":
        return np.arctan(np.tan(a) * np.sin(np.linspace(0, 2 * np.pi, 200001)[:-1]))
    if p["scanner"]["optics"] == "rotating":
        return np.linspace(-a, a, 200001)
    n, turn = int(p["pulse_hz"] / p["scan_hz"]), 100
    half, k = n // 2, turn // 2
    lin = half - k - k                                                   # from firstLinear to firstDecelerate
    step = 2 * a / (lin + (k - 1 + half + 1 - (half - k) - 1) / 2)
    up = np.r_[0, np.arange(0, k - 1) / (k - 1), np.ones(lin), np.arange(k, 0, -1) / k]          # each pulse's share of a full step
    s = np.clip(-a + step * np.cumsum(up), -a, a)
    return np.r_[s, -s]


@functools.lru_cache(maxsize=16)
def reach(preset: str) -> np.ndarray:
    """How far to the side each pulse of a mirror cycle lands, sorted. preset: its settings as JSON."""
    p = json.loads(preset)
    return np.sort(p["height_m"] * np.tan(scan_angles(p)))


def filed_pulses(p: dict, y: float) -> float:
    """Pulses a m2 that a strip y m to the side puts on the 60 m x 60 m plane, from the filed height, speed, pulse rate and scan."""
    across = reach(json.dumps(p, sort_keys=True))
    a, b = np.searchsorted(across, [abs(y) - HALF, abs(y) + HALF])
    return float(p["pulse_hz"] / p["speed_m_s"] * (b - a) / len(across) / (2 * HALF))


def settings(d: Path, preset: str, tree: str) -> str | None:
    """Why a finished flight is not the filed one, or None: its settings, its tree and its pulse rate."""
    m, p = json.loads((d / "flight.json").read_text()), json.loads((HERE / "helios" / "presets.json").read_text())["presets"][preset]
    if m["settings"] != p or (m["name"], m["preset"], m["foliage"]) != (tree, preset, d.parent.name):
        return "flown with other settings: move the folder away and fly again"
    # pulses, not returns: a crown with many leaves splits its pulses into more returns, and that is no fault of the flight
    want = sum(filed_pulses(p, y) for y in m["strip_y_m"])
    got = sum(s["pulses"] for s in json.loads((d / "audit.json").read_text())["strips"]) / (2 * HALF) ** 2
    if not 0.95 <= got / want <= 1.05:
        return f"{got:.1f} pulses a m2, {want:.1f} filed"
    return None


def fly_one(a, source: str, tree: str) -> str | None:
    d = a.runs / a.preset / a.foliage / tree
    if (d / "raw/lidar/scan.las").is_file() and (d / "audit.json").is_file():
        return settings(d, a.preset, tree)
    shutil.rmtree(d, ignore_errors=True)
    tmp = d.with_name(d.name + ".part")
    shutil.rmtree(tmp, ignore_errors=True)
    cmd = [[sys.executable, str(SCENE), "write", a.preset, a.foliage, str(tmp), "--qsm", str(a.leaves / "qsm" / f"{tree}.mat"), "--name", tree]
           + ([] if a.foliage == "W" else ["--leaves", str(a.leaves / f"{tree}.npz")]),
           [sys.executable, str(SCENE), "trace", str(tmp)], [sys.executable, str(SCENE), "cloud", str(tmp), "--source", source]]
    for c in cmd:
        r = subprocess.run(c, capture_output=True, text=True)
        if r.returncode:
            return (r.stderr.strip().splitlines() or ["stopped"])[-1][:300]
    shutil.rmtree(tmp / "data", ignore_errors=True)
    shutil.rmtree(tmp / "out", ignore_errors=True)
    tmp.rename(d)
    return settings(d, a.preset, tree)


def fly(a) -> int:
    allowed(a.group)
    if a.preset == "Bavaria-like" and a.foliage != "W":
        raise SystemExit("Bavaria-like is flown without leaves only")
    jobs = [(s, t) for s, t in drawn(a.group) if a.preset != "Bavaria-like" or s == "TreeML"]
    return run(a, jobs, lambda j: fly_one(a, *j), f"{a.preset} {a.foliage}")


def thin_cloud(src: Path, dst: Path) -> dict:
    import laspy
    from calib_study.thinning import keep_pulses
    c = laspy.read(src)
    keep, facts = keep_pulses(c.gps_time, 6.0, (2 * HALF) ** 2, np.random.default_rng(SEED))
    b = laspy.LasData(c.header)
    b.points = c.points[keep].copy()
    dst.parent.mkdir(parents=True, exist_ok=True)
    tmp = dst.parents[1] / "thin.part.las"                               # outside raw/lidar, where Arborama reads every cloud
    b.write(tmp)
    tmp.rename(dst)
    return {**facts, "source_sha256": hashlib.sha256(src.read_bytes()).hexdigest(), "las_sha256": hashlib.sha256(dst.read_bytes()).hexdigest()}


def thin(a) -> int:
    allowed(a.group)

    def one(j):
        src, d = (a.runs / p / a.foliage / j[1] for p in ("LINZ-mid", "LINZ-mid-6"))
        if (d / "audit.json").is_file():
            return None
        if not (src / "audit.json").is_file():
            return "no LINZ-mid cloud"
        facts = thin_cloud(src / "raw/lidar/scan.las", d / "raw/lidar/scan.las")
        (d / "audit.json").write_text(json.dumps(facts, indent=1))
        return None
    return run(a, drawn(a.group), one, f"LINZ-mid-6 {a.foliage}")


def run(a, jobs, one, label) -> int:
    bad = 0
    with ThreadPoolExecutor(a.workers) as ex:
        for n, (j, why) in enumerate(zip(jobs, ex.map(one, jobs)), 1):
            if why:
                bad += 1
                print(label, j[1], "FAILED", why, flush=True)
            elif n % 25 == 0:
                print(label, n, "of", len(jobs), flush=True)
    print(label, a.group, len(jobs) - bad, "of", len(jobs), "done", flush=True)
    return 1 if bad else 0


def parts(a) -> int:
    c = json.loads(a.cell.read_text())
    for old in a.cell.parent.glob(f"{a.cell.stem}.part*.json"):
        old.unlink()
    for k in range(a.n):
        a.cell.with_name(f"{a.cell.stem}.part{k}.json").write_text(json.dumps({**c, "scenes": c["scenes"][k::a.n]}))
    return 0


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="do", required=True)
    f = sub.add_parser("fly")
    for x in ("runs", "leaves"):
        f.add_argument(x, type=Path)
    t = sub.add_parser("thin")
    t.add_argument("runs", type=Path)
    for p in (f, t):
        p.add_argument("group", choices=("development", "confirmatory"))
    f.add_argument("preset", choices=("LINZ-mid", "LINZ-low", "AHN4-like", "3DEP-like", "Bavaria-like"))
    for p in (f, t):
        p.add_argument("foliage", choices=("F1", "F2", "W"))
        p.add_argument("--workers", type=int, default=4)
    s = sub.add_parser("parts")
    s.add_argument("cell", type=Path)
    s.add_argument("n", type=int)
    a = ap.parse_args()
    sys.exit({"fly": fly, "thin": thin, "parts": parts}[a.do](a))


if __name__ == "__main__":
    main()
