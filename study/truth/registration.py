#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Gate G1 of the Munich track (section 7.3): the horizontal offset between TreeML and the Bavarian data, in two ways.
No Arborama output is read.

    PYTHONPATH=study:src python study/truth/registration.py TREEML BAVARIA BUILDINGS OUT.json

Stems. The displacement from each TreeML stem to every airborne return 0.5 to 3 m above ground within 2.5 m of it. The
returns of the stems themselves pile up at the offset, everything else spreads out. The offset is the peak of the density
(Gaussian, 0.15 m), each tree with the same weight.
Buildings. TreeML's building points where a 0.25 m column holds points at 8 or more heights (house fronts), moved onto the
nearest LoD2 wall by least squares across the walls (Tukey weights, 0.5 m), from nine starting places.
Each is fitted for a project alone and for all projects together. The 95% interval of the joint offset comes from 2,000
resamples of whole projects. The offset is what is added to TreeML's positions."""
from __future__ import annotations

import csv
import json
import re
import sys
from pathlib import Path

import numpy as np

REACH, GRID, KERNEL, TUKEY, N_BOOT, SEED = 2.5, 0.02, 0.15, 0.5, 2000, 20261220
AXIS = np.arange(-REACH, REACH + GRID / 2, GRID)


# --------------------------------------------------------------------- stems

def stem_density(stems, returns):
    """(density on the grid, trees with a return): returns (n, 2) already cut to 0.5 to 3 m above ground."""
    from scipy.ndimage import gaussian_filter
    from scipy.spatial import cKDTree
    H, n = np.zeros((len(AXIS), len(AXIS))), 0
    if len(returns):
        tree = cKDTree(returns)
        for s, j in zip(stems, tree.query_ball_point(stems, REACH)):
            if len(j):
                k = np.rint((returns[j] - s + REACH) / GRID).astype(int)
                np.add.at(H, (k[:, 0], k[:, 1]), 1 / len(j))
                n += 1
    return gaussian_filter(H, KERNEL / GRID, mode="constant"), n


def peak(H):
    i = np.unravel_index(np.argmax(H), H.shape)
    return np.array([AXIS[i[0]], AXIS[i[1]]])


# --------------------------------------------------------------------- buildings

def walls(path):
    """The horizontal lines of a CityGML tile's wall surfaces, (n, 2, 2). 'posList' holds x y z."""
    text, out = Path(path).read_text(encoding="utf-8"), set()
    for m in re.finditer(r"<bldg:WallSurface.*?</bldg:WallSurface>", text, re.S):
        for ring in re.findall(r"<gml:posList[^>]*>([^<]+)<", m[0]):
            p = np.array(ring.split(), float).reshape(-1, 3)[:, :2]
            d = p - p[0]
            v = d[np.argmax((d ** 2).sum(1))]
            if np.hypot(*v) < 1.0:                       # walls under 1 m say little about either direction
                continue
            t = d @ v / (v @ v)
            a, b = p[0] + t.min() * v, p[0] + t.max() * v
            out.add(tuple(np.round(min((*a, *b), (*b, *a)), 2)))
    return np.array(sorted(out)).reshape(-1, 2, 2)


def fronts(xyz, cell=0.25, levels=8):
    """The mean place of each 0.25 m column that holds points at 8 or more heights."""
    k = np.floor(xyz / cell).astype(np.int64)
    _, i = np.unique(k, axis=0, return_index=True)
    c, at, n = np.unique(k[i][:, :2], axis=0, return_inverse=True, return_counts=True)
    at = at.ravel()
    mean = np.stack([np.bincount(at, xyz[i][:, a]) / n for a in (0, 1)], 1)
    return mean[n >= levels]


def nearest_wall(p, W, tree, r_max):
    """(wall, normal, signed distance across it) of each point; wall -1 where none lies within reach."""
    a, v = W[:, 0], W[:, 1] - W[:, 0]
    L = np.hypot(*v.T)
    _, near = tree.query(p, k=min(12, tree.n))
    best, at = np.full(len(p), np.inf), np.full(len(p), -1)
    for j in np.atleast_2d(near.T):
        w = tree.wall[j]
        t = np.clip(((p - a[w]) * v[w]).sum(1) / L[w] ** 2, 0, 1)
        d = np.hypot(*(p - a[w] - t[:, None] * v[w]).T)
        k = d < best
        best[k], at[k] = d[k], w[k]
    at[best > r_max] = -1
    nrm = np.stack([-v[:, 1], v[:, 0]], 1) / L[:, None]
    return at, nrm[at], ((p - a[at]) * nrm[at]).sum(1)


def wall_tree(W, step=1.0):
    """A search tree of places every metre along the walls, each knowing its wall."""
    from scipy.spatial import KDTree
    P, w = [], []
    for i, (a, b) in enumerate(W):
        n = max(1, int(np.hypot(*(b - a)) / step)) + 1
        P.append(a + (b - a) * np.linspace(0, 1, n)[:, None])
        w.append(np.full(n, i))
    t = KDTree(np.concatenate(P))
    t.wall = np.concatenate(w)
    return t


def normal_equations(p, W, tree, d):
    """(A, b, cost) of the weighted least squares step at offset d."""
    at, n, e = nearest_wall(p + d, W, tree, 1.0)
    k = (at >= 0) & (np.abs(e) < TUKEY)
    w = (1 - (e[k] / TUKEY) ** 2) ** 2
    n = n[k]
    cost = float(np.minimum(np.where(at >= 0, np.abs(e), TUKEY), TUKEY).sum())
    return (n * w[:, None]).T @ n, -(n * w[:, None]).T @ e[k], cost


def fit(parts, start=(0.0, 0.0)):
    """The joint offset of several (points, walls, tree), from nine starts around `start`; the lowest cost wins."""
    best = (np.inf, None)
    for dx in (-0.8, 0, 0.8):
        for dy in (-0.8, 0, 0.8):
            d = np.array(start, float) + (dx, dy)
            for _ in range(30):
                E = [normal_equations(*q, d) for q in parts]
                A, b = sum(e[0] for e in E), sum(e[1] for e in E)
                if np.linalg.cond(A) > 1e6:
                    break
                step = np.linalg.solve(A, b)
                d = d + step
                if np.hypot(*step) < 1e-4:
                    break
            if np.hypot(*(d - start)) > REACH:
                continue
            c = sum(normal_equations(*q, d)[2] for q in parts)
            if c < best[0]:
                best = (c, d)
    return best[1]


def interval(draws):
    lo, hi = np.percentile(draws, [2.5, 97.5], axis=0)
    return {"ci95_east": [float(lo[0]), float(hi[0])], "ci95_north": [float(lo[1]), float(hi[1])],
            "half_width_m": float(((hi - lo) / 2).max())}


def joint(name, d, draws, per):
    v = np.array([p for p in per.values() if p is not None])
    return {"method": name, "offset_m": [float(x) for x in d], **interval(draws), "projects": len(per),
            "project_offsets_median": np.median(v, axis=0).tolist(), "project_offsets_sd": np.std(v, axis=0, ddof=1).tolist(),
            "per_project": {k: None if p is None else [round(float(x), 3) for x in p] for k, p in per.items()}}


def low_returns(folder, xy):
    """Airborne returns (any class but ground and noise) 0.5 to 3 m above the ground near the stems."""
    import laspy
    from scipy.spatial import cKDTree
    stems, out = cKDTree(xy), []
    for f in sorted(Path(folder).glob("laser_*.laz")):
        a = laspy.read(f)
        P, c = np.c_[a.x, a.y, a.z], np.asarray(a.classification)
        k = np.isfinite(stems.query(P[:, :2], distance_upper_bound=REACH + 1)[0])
        P, c = P[k], c[k]
        g = P[c == 2]
        if not len(g):
            continue
        _, j = cKDTree(g[:, :2]).query(P[:, :2], k=5)
        h = P[:, 2] - np.median(g[np.minimum(j, len(g) - 1), 2], axis=1)
        out.append(P[(h > 0.5) & (h < 3.0) & ~np.isin(c, (2, 7, 18)), :2])
    return np.concatenate(out) if out else np.zeros((0, 2))


def main():
    from pyproj import Transformer
    tm, bav, bld, out = (Path(a) for a in sys.argv[1:5])
    with open(tm / "231025_TreeML_Dataset.csv", encoding="utf-8-sig", newline="") as f:
        R = list(csv.DictReader(f))
    xy = np.stack(Transformer.from_crs("EPSG:4258", "EPSG:25832", always_xy=True).transform(
        [float(r["location.longitude"]) for r in R], [float(r["location.latitude"]) for r in R]), axis=1)
    proj = np.array([r["treeID"].rsplit("_", 1)[0] for r in R])
    names, g, doc = sorted(set(proj)), np.random.default_rng(SEED), {}

    kept = out.with_name("munich_low_returns.npz")              # the airborne tiles do not change between runs
    if not kept.is_file():
        np.savez_compressed(kept, xy=low_returns(bav, xy))
    low = np.load(kept)["xy"]
    D = {p: stem_density(xy[proj == p], low) for p in names}
    H = np.array([D[p][0] for p in names])
    small = H[:, ::2, ::2]                                                     # resampled on a 0.04 m grid
    draws = []
    for _ in range(N_BOOT):
        w = np.bincount(g.integers(0, len(names), len(names)), minlength=len(names)).astype(float)
        i = np.unravel_index(np.argmax(np.tensordot(w, small, 1)), small.shape[1:])
        draws.append([AXIS[::2][i[0]], AXIS[::2][i[1]]])
    S = H.sum(0)
    doc["stems"] = joint("stems", peak(S), draws, {p: peak(D[p][0]) if D[p][1] >= 10 else None for p in names})
    doc["stems"].update(trees_with_low_returns=int(sum(D[p][1] for p in names)), trees=len(R),
                        peak_over_background=float(S.max() / np.median(S[S > 0])))

    W = [walls(f) for f in sorted(bav.glob("lod2_*.gml"))]
    W = np.unique(np.concatenate(W), axis=0)
    parts, missing = {}, []
    for p in names:
        f = bld / f"{p}_building.npz"
        if not f.is_file():
            missing.append(p)
            continue
        z = np.load(f)
        o = z["origin"]
        P = fronts(z["xyz"].astype(float)) + o[:2]
        k = ((W > P.min(0) - 5) & (W < P.max(0) + 5)).all(2).any(1) if len(P) else np.zeros(len(W), bool)
        if k.any():
            c = P.mean(0)
            parts[p] = (P - c, W[k] - c, wall_tree(W[k] - c))
    if parts:
        d = fit(list(parts.values()))
        E = [normal_equations(*q, d) for q in parts.values()]
        A, b = np.array([e[0] for e in E]), np.array([e[1] for e in E])
        draws = []
        for _ in range(N_BOOT):
            w = np.bincount(g.integers(0, len(E), len(E)), minlength=len(E)).astype(float)
            draws.append(d + np.linalg.solve(np.tensordot(w, A, 1), w @ b))
        doc["buildings"] = joint("buildings", d, draws, {p: fit([q]) for p, q in parts.items()})
        doc["buildings"].update(columns=int(sum(len(q[0]) for q in parts.values())), projects_without_cloud=missing)
        both = [doc[k]["offset_m"] for k in ("stems", "buildings")]
        doc["difference_m"] = float(np.hypot(*np.subtract(*both)))
        doc["passes"] = bool(not missing and all(doc[k]["half_width_m"] <= 0.3 for k in ("stems", "buildings")))
    doc["complete"] = bool(parts and not missing)
    out.write_text(json.dumps(doc, indent=1))
    for k in ("stems", "buildings"):
        if k in doc:
            print(k, {a: doc[k][a] for a in ("offset_m", "half_width_m", "project_offsets_median", "project_offsets_sd")})
    print("complete" if doc["complete"] else f"PROVISIONAL: {len(missing)} projects without a building cloud")


if __name__ == "__main__":
    main()
