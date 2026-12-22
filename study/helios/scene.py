#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""One simulated airborne scan over one reference tree (docs/calibration/PREREGISTRATION.md, section 7.1).

    python study/helios/scene.py write  PRESET FOLIAGE OUT --qsm qsm.mat [--leaves leaves.npz] --name ID
    python study/helios/scene.py trace  OUT           (needs $HELIOS, the path of the HELIOS++ 2.2.2 program)
    python study/helios/scene.py cloud  OUT --source Wytham|TreeML     (survey noise, then LAS 1.4)

HELIOS++ is an external program under its own licence (GPL/LGPL). These scripts write its input files and run it; no
part of it is included here. Presets are in presets.json; the scanner file is written from the preset.

FOLIAGE is F1 (explicit two-sided leaf triangles), F2 (the same leaves as 0.5 m voxels of foliage) or W (wood alone).
F2 writes each voxel's leaf area as small leaves of random place and orientation inside it, which is what a voxel of
foliage stands for (amendment of 23 December 2026, docs/calibration/A0_DECISIONS.md). HELIOS++ 2.2.2's own voxel grid
cannot be used: a ray that crosses one voxel skips the next, so every second layer of a crown catches nothing
(check_voxels.py, the only use of the grid, "F2-grid", here). The
tree's base stands at (0, 0, 0) on a flat 60 m x 60 m ground plane, wood as closed 16-sided cylinders. Three parallel
strips run east; the tree's place across the swath is drawn uniformly over the part of it that keeps the whole plane in
view from every strip. A circular scan (optics "conic") also looks ahead and behind, so its strips are flown longer. Every draw is seeded by the tree's name and the preset, so one simulation can be repeated alone."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SEED = 20261220
HALF = 30.0                                     # half the plane's side
VERSION = "2.2.2"
GROUND, WOOD, LEAF = 1, 2, 3                    # scene part ids, which are the returns' hit objects
STREAM = {"phase": 0, "trace": 1, "noise": 2, "scatter": 3}
G_SPHERICAL = 0.5                               # mean projection of a spherical leaf angle distribution, any direction


def generator(stream: str, name: str, preset: str):
    return np.random.default_rng([SEED, 7, STREAM[stream], zlib.crc32(name.encode()), zlib.crc32(preset.encode())])


def load_preset(name: str, path: Path = HERE / "presets.json") -> dict:
    p = json.loads(Path(path).read_text())["presets"][name]
    if "thin_of" in p:
        raise ValueError(f"{name} is thinned from {p['thin_of']}: no simulation of its own")
    flat = {**p, **p.get("scanner", {}), **p.get("noise", {})}
    missing = [k for k, v in flat.items() if v is None]
    if missing:
        raise ValueError(f"preset {name} is a draft: {', '.join(missing)} not set")
    return p


# ------------------------------------------------------------------ geometry

def cylinder_mesh(p0, p1, r, sides: int = 16):
    """Closed cylinders as triangles (vertices, faces from 0), normals outwards."""
    p0, p1, r = np.asarray(p0, float), np.asarray(p1, float), np.asarray(r, float)
    a = (p1 - p0) / np.linalg.norm(p1 - p0, axis=1)[:, None]
    u = np.cross(a, np.eye(3)[np.abs(a).argmin(1)])
    u /= np.linalg.norm(u, axis=1)[:, None]
    b = np.cross(a, u)
    t = np.arange(sides)[None, :, None] * 2 * np.pi / sides
    ring = (u[:, None] * np.cos(t) + b[:, None] * np.sin(t)) * r[:, None, None]
    v = np.concatenate([p0[:, None] + ring, p1[:, None] + ring], axis=1)
    f = []
    for k in range(sides):
        m = (k + 1) % sides
        f += [(k, m, k + sides), (k + sides, m, m + sides)]
        if 0 < k < sides - 1:
            f += [(0, m, k), (sides, k + sides, m + sides)]
    return v.reshape(-1, 3), (np.array(f)[None] + (np.arange(len(r)) * 2 * sides)[:, None, None]).reshape(-1, 3)


def write_obj(path: Path, v, f, two_sided: bool = False) -> None:
    with open(path, "w") as fh:
        np.savetxt(fh, v, fmt="v %.7f %.7f %.7f")
        for g in (f, f[:, ::-1]) if two_sided else (f,):
            np.savetxt(fh, np.asarray(g) + 1, fmt="f %d %d %d")


def leaf_area_grid(v, f, size: float = 0.5):
    """(origin, shape, index (n, 3), leaf area density) of the leaves on a grid of size m, aligned to the tree's base.
    A leaf's area goes to the voxel holding its triangle's centre, as in the port's validation, and is conserved."""
    T = np.asarray(v, float)[np.asarray(f, int)]
    area = 0.5 * np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    k = np.floor(T.mean(1) / size).astype(int)
    lo, shape = k.min(0), k.max(0) - k.min(0) + 1
    cell, inv = np.unique(k - lo, axis=0, return_inverse=True)
    return lo * size, shape, cell, np.bincount(inv.ravel(), area) / size ** 3


def scattered_leaves(v, f, g, size: float = 0.5, leaf_m2: float = 0.002):
    """The leaves' area, voxel by voxel, as equilateral triangles of about leaf_m2 with uniform places and spherical
    orientations. Each voxel keeps its leaf area exactly. (vertices, faces); a leaf's centre lies inside its voxel."""
    lo, _, cell, lad = leaf_area_grid(v, f, size)
    area = lad * size ** 3
    n = np.maximum(1, np.round(area / leaf_m2)).astype(int)
    j = np.repeat(np.arange(len(n)), n)
    c = lo + (cell[j] + g.random((len(j), 3))) * size
    a = g.normal(size=(len(j), 3))
    a /= np.linalg.norm(a, axis=1)[:, None]
    b = np.cross(a, g.normal(size=(len(j), 3)))
    b /= np.linalg.norm(b, axis=1)[:, None]
    r = np.sqrt((area / n)[j] * 4 / (3 * math.sqrt(3)))[:, None]             # an equilateral triangle's circumradius
    P = np.stack([c + r * (math.cos(t) * a + math.sin(t) * b) for t in (0, 2 * math.pi / 3, 4 * math.pi / 3)], 1)
    return P.reshape(-1, 3), np.arange(3 * len(j)).reshape(-1, 3)


def write_vox(path: Path, origin, shape, cell, lad, size: float = 0.5) -> None:
    """HELIOS++'s detailed-voxel file, holding the extinction coefficient G x LAD (G = 0.5 for spherical leaf angles),
    which is what 2.2.2 takes the field PadBVTotal for in the voxels it does not skip."""
    head = ["VOXEL SPACE"] + [f"#{n}: " + " ".join(f"{x:.6f}" for x in p) for n, p in (
        ("min_corner", origin), ("max_corner", np.asarray(origin) + np.asarray(shape) * size))]
    head += ["#split: " + " ".join(str(int(x)) for x in shape), f"#res: {size:.6f}",
             "i j k PadBVTotal angleMean bsEntering bsIntercepted bsPotential ground_distance lMeanTotal lgTotal "
             "nbEchos nbSampling transmittance attenuation attenuationBiasCorrection"]
    rows = [f"{i} {j} {k} {G_SPHERICAL * d:.9g} 0 0 0 0 0 0 0 0 0 0 0 0" for (i, j, k), d in zip(cell, lad)]
    path.write_text("\n".join(head + rows) + "\n")


# ------------------------------------------------------------------ HELIOS++ input

def swath_half(preset: dict) -> float:
    return preset["height_m"] * math.tan(math.radians(preset["scan_angle_deg"]))


def first_return_density(preset: dict, y) -> float:
    """First returns a m2 on flat ground at distance y from the strip's line, one strip: even across the swath for
    straight scan lines, and rising towards the edge for a circular scan at a constant pulse rate."""
    r, rate = swath_half(preset), preset["pulse_hz"] / preset["speed_m_s"]
    if preset["scanner"]["optics"] == "conic":
        return rate / (math.pi * np.sqrt(r * r - np.asarray(y, float) ** 2))
    return rate / (2 * r) * np.ones_like(np.asarray(y, float))


def strips(preset: dict, name: str, label: str):
    """The three strips' y. With the tree at y = 0, each strip sees the whole plane when |y| + 30 m lies within the
    swath's half width (or usable_half_m, for a circular scan, whose edges are far denser than its middle); the middle
    strip's y is drawn uniformly over the places where all three do."""
    half = preset.get("usable_half_m") or swath_half(preset)
    d = preset["strip_spacing_m"]
    room = half - HALF - d
    if room <= 0:
        raise ValueError("the strips are too far apart for all three to see the plane")
    return generator("phase", name, label).uniform(-room, room) + np.array([-d, 0.0, d])


def scanner_xml(preset: dict) -> str:
    s = preset["scanner"]
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<document>
  <scanner id="study" name="calibration study preset" optics="{s['optics']}" accuracy_m="0"
    beamDivergence_rad="{s['beam_divergence_rad']}" pulseFreqs_Hz="{preset['pulse_hz']}" pulseLength_ns="{s['pulse_length_ns']}"
    rangeMin_m="100" scanAngleMax_deg="{preset['scan_angle_deg']}" scanAngleEffectiveMax_deg="{preset['scan_angle_deg']}"
    scanFreqMin_Hz="{min(20, preset['scan_hz'])}" scanFreqMax_Hz="{preset['scan_hz']}" maxNOR="{s['max_returns']}"/>
</document>
"""


def survey_xml(preset: dict, ys) -> str:
    leg = ""
    end = 45 + (math.ceil(swath_half(preset)) if preset["scanner"]["optics"] == "conic" else 0)
    for y in ys:
        for x, on in ((-end, "true"), (end, "false")):
            leg += (f'<leg><platformSettings x="{x}" y="{y}" z="{preset["height_m"] - 0.7:g}" onGround="false" '
                    f'movePerSec_m="{preset["speed_m_s"]}"/><scannerSettings active="{on}" pulseFreq_hz="{preset["pulse_hz"]}" '
                    f'scanAngle_deg="{preset["scan_angle_deg"]}" scanFreq_hz="{preset["scan_hz"]}" '
                    f'trajectoryTimeInterval_s="0.005"/></leg>\n')
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<document><survey name="scan" platform="data/platforms.xml#sr22" '
            'scanner="data/scanner.xml#study" scene="data/scene.xml#scene"><FWFSettings beamSampleQuality="3" '
            'binSize_ns="0.25" winSize_ns="1.5"/>\n' + leg + "</survey></document>\n")


def scene_xml(foliage: str) -> str:
    def obj(i, f):
        return f'<part id="{i}"><filter type="objloader"><param type="string" key="filepath" value="data/{f}.obj"/></filter></part>\n'
    p = obj(GROUND, "ground") + obj(WOOD, "wood")
    if foliage in ("F1", "F2"):
        p += obj(LEAF, "leaves")
    elif foliage == "F2-grid":
        # no intersectionMode: 2.2.2 drops empty voxels only when the default, transmittive, is left unnamed
        p += (f'<part id="{LEAF}"><filter type="detailedvoxels"><param type="string" key="filepath" '
              'value="data/leaves.vox"/></filter></part>\n')
    return f'<?xml version="1.0" encoding="UTF-8"?>\n<document><scene id="scene" name="scene">\n{p}</scene></document>\n'


def digest(p: Path) -> str:
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def write(preset_name: str, foliage: str, out: Path, qsm: dict, leaves, name: str, preset: dict | None = None) -> dict:
    """Write one simulation's folder. qsm: start, axis, length, radius; leaves: (vertices, faces from 0) in its frame."""
    if foliage not in ("F1", "F2", "F2-grid", "W"):
        raise ValueError(foliage)
    preset = preset or load_preset(preset_name)
    d = out / "data"
    d.mkdir(parents=True)
    base = np.asarray(qsm["start"], float)[0]
    a = np.asarray(qsm["axis"], float)
    p0 = np.asarray(qsm["start"], float) - base
    p1 = p0 + a / np.linalg.norm(a, axis=1)[:, None] * np.asarray(qsm["length"], float)[:, None]
    write_obj(d / "wood.obj", *cylinder_mesh(p0, p1, qsm["radius"]))
    write_obj(d / "ground.obj", HALF * np.array([[-1, -1, 0], [1, -1, 0], [1, 1, 0], [-1, 1, 0.0]]),
              np.array([[0, 1, 2], [2, 3, 0]]))
    area = None
    if foliage != "W":
        v, f = np.asarray(leaves[0], float) - base, np.asarray(leaves[1], int)
        T = v[f]
        area = float(0.5 * np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1).sum())
        if foliage == "F1":
            write_obj(d / "leaves.obj", v, f, two_sided=True)
        elif foliage == "F2":
            write_obj(d / "leaves.obj", *scattered_leaves(v, f, generator("scatter", name, "")), two_sided=True)
        else:
            write_vox(d / "leaves.vox", *leaf_area_grid(v, f))
    ys = strips(preset, name, preset_name)
    (d / "scanner.xml").write_text(scanner_xml(preset))
    (d / "scene.xml").write_text(scene_xml(foliage))
    (d / "survey.xml").write_text(survey_xml(preset, ys))
    meta = {"name": name, "preset": preset_name, "foliage": foliage, "settings": preset, "strip_y_m": ys.tolist(),
            "leaf_area_m2": area, "helios_seed": int(generator("trace", name, preset_name).integers(1, 2 ** 31 - 1)),
            "sha256": {p.name: digest(p) for p in sorted(d.iterdir())}}
    (out / "flight.json").write_text(json.dumps(meta, indent=1))
    return meta


def run_helios(folder: Path, seed: int, threads: int = 1) -> None:
    """Run HELIOS++ on data/survey.xml in a folder. $HELIOS is the program; $HELIOS_ASSETS, if the program does not know
    it, the folder that holds HELIOS++'s own data/platforms.xml."""
    assets = ["--assets", ".", "--assets", os.environ["HELIOS_ASSETS"]] if os.environ.get("HELIOS_ASSETS") else []
    with open(folder / "helios.log", "w") as fh:
        subprocess.run([os.environ["HELIOS"], "data/survey.xml", *assets, "--output", "out", "--seed", str(seed),
                        "--gpsStartTime", "1700000000", "-j", str(threads)], cwd=folder, stdout=fh,
                       stderr=subprocess.STDOUT, check=True)


def trace(out: Path, threads: int = 1) -> None:
    exe = os.environ["HELIOS"]
    v = subprocess.run([exe, "--version"], capture_output=True, text=True)
    if VERSION not in v.stdout + v.stderr:
        raise RuntimeError(f"HELIOS++ {VERSION} is the registered version")
    m = json.loads((out / "flight.json").read_text())
    for f, h in m["sha256"].items():
        if digest(out / "data" / f) != h:
            raise RuntimeError(f"{f} changed since the scene was written")
    run_helios(out, m["helios_seed"], threads)


# ------------------------------------------------------------------ survey noise and the point cloud

def platform_at(trajectory, times):
    """The scanner's position at each time, from HELIOS++'s trajectory rows (x y z time ...)."""
    t = np.asarray(trajectory, float)
    t = t[np.argsort(t[:, 3])]
    if times.min() < t[0, 3] - 0.006 or times.max() > t[-1, 3] + 0.006:
        raise ValueError("returns outside the recorded trajectory")
    return np.stack([np.interp(times, t[:, 3], t[:, i]) for i in range(3)], 1)


def noisy_strip(a, trajectory, preset: dict, g):
    """One strip's returns with survey noise. a: HELIOS++'s rows, x y z intensity width return number_of_returns
    pulse object class time. trajectory: the strip's own, so any scan pattern gets its true rays. Noise is one offset a strip, one platform error a pulse and one range error a
    return, along the ray. Returns (xyz, pulse index, scan angle, facts)."""
    n = preset["noise"]
    t, first, rev, count = np.unique(a[:, 7], return_index=True, return_inverse=True, return_counts=True)
    if not (np.isfinite(a).all() and (a[:, 6] == count[rev]).all() and set(a[:, 8]) <= {GROUND, WOOD, LEAF}
            and (a[:, 5] == np.arange(len(a)) - first[rev] + 1).all()):
        raise ValueError("returns do not group into whole pulses")
    ray = a[first, :3] - platform_at(trajectory, a[first, 10])
    angle = np.degrees(np.arctan2(ray[:, 1], -ray[:, 2]))
    ray /= np.linalg.norm(ray, axis=1)[:, None]
    offset = g.normal(size=3) * n["strip_sd_m"]
    platform = g.normal(size=(len(t), 3)) * [n["platform_xy_sd_m"], n["platform_xy_sd_m"], n["platform_z_sd_m"]]
    ranges = g.normal(size=(len(a), 1)) * n["range_sd_m"]
    return a[:, :3] + offset + platform[rev] + ray[rev] * ranges, rev, angle, {
        "offset_m": offset.tolist(), "returns": len(a), "pulses": len(t), "mean_angle_deg": float(angle.mean())}


def cloud(out: Path, centre=(616000.0, 5737000.0, 0.0), epsg: int = 32630) -> dict:
    """The strips with noise as one LAS 1.4 file (format 6): class 2 ground and 5 tree from the hit object, GPS time,
    scan angle, return number and a point source ID a strip."""
    import laspy
    from pyproj import CRS
    m = json.loads((out / "flight.json").read_text())
    g = generator("noise", m["name"], m["preset"])
    files = sorted(out.glob("out/scan/*/leg*_points.xyz"))
    if len(files) != 3:
        raise ValueError(f"{len(files)} strips in {out}, not 3")
    parts, facts = [], []
    for i, (f, y) in enumerate(zip(files, m["strip_y_m"]), 1):
        a = np.loadtxt(f, ndmin=2)
        a = a[np.lexsort((a[:, 5], a[:, 7]))]
        track = np.loadtxt(f.with_name(f.name.replace("_points.xyz", "_trajectory.txt")), ndmin=2)
        if abs(np.median(track[:, 1]) - y) > 1:
            raise ValueError(f"{f.name} is not the strip at {y:.0f} m")
        xyz, rev, angle, s = noisy_strip(a, track, m["settings"], g)
        time = a[np.unique(a[:, 7], return_index=True)[1], 10]
        parts.append(np.c_[xyz, np.where(a[:, 8] == GROUND, 2, 5), a[:, 5:7], time[rev], np.rint(angle[rev] / 0.006),
                           np.full(len(a), i)])
        facts.append(s)
    p = np.concatenate(parts)
    if len(np.unique(p[:, 6])) != sum(s["pulses"] for s in facts):
        raise ValueError("two pulses share a GPS time")
    h = laspy.LasHeader(version="1.4", point_format=6)
    h.add_crs(CRS.from_epsg(epsg))
    h.scales, h.offsets = np.full(3, 0.0001), np.asarray(centre)
    las = laspy.LasData(h)
    las.xyz = p[:, :3] + centre
    las.gps_time = p[:, 6]
    for k, c in (("classification", 3), ("return_number", 4), ("number_of_returns", 5), ("scan_angle", 7),
                 ("point_source_id", 8)):
        setattr(las, k, p[:, c].astype(int))
    dest = out / "raw" / "lidar" / "scan.las"
    dest.parent.mkdir(parents=True, exist_ok=True)
    las.write(dest)
    audit = {"las_sha256": digest(dest), "returns_per_m2": len(p) / (2 * HALF) ** 2, "tree_returns": int((p[:, 3] == 5).sum()),
             "max_returns": int(p[:, 5].max()), "strips": facts}
    (out / "audit.json").write_text(json.dumps(audit, indent=1))
    return audit


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=re.split(r"\n\n", __doc__)[0])
    sub = ap.add_subparsers(dest="do", required=True)
    w = sub.add_parser("write")
    w.add_argument("preset")
    w.add_argument("foliage", choices=("F1", "F2", "W"))
    w.add_argument("out", type=Path)
    w.add_argument("--qsm", type=Path, required=True)
    w.add_argument("--leaves", type=Path)
    w.add_argument("--name", required=True)
    sub.add_parser("trace").add_argument("out", type=Path)
    c = sub.add_parser("cloud")
    c.add_argument("out", type=Path)
    c.add_argument("--source", choices=("Wytham", "TreeML"), required=True, help="where the scene stands: Wytham, or Munich for TreeML")
    a = ap.parse_args(argv)
    if a.do == "write":
        from scipy.io import loadmat
        q = loadmat(a.qsm, simplify_cells=True)["QSM"]["cylinder"]
        leaves = None
        if a.foliage != "W":
            z = np.load(a.leaves)
            f = z["faces"].astype(int)
            leaves = z["vertices"], f - f.min()
        print(json.dumps(write(a.preset, a.foliage, a.out, q, leaves, a.name), indent=1))
    elif a.do == "trace":
        trace(a.out)
    else:
        sys.path.insert(0, str(HERE.parent / "truth"))
        from virtual import SCENE
        e, n, epsg = SCENE[a.source]
        print(json.dumps(cloud(a.out, (e, n, 0.0), epsg), indent=1))


if __name__ == "__main__":
    main()
