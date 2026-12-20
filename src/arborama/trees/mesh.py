# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Wood mesh: tapered swept tubes along skeleton chains.

The skeleton is split into chains: at each fork the child carrying the most tips
continues the parent's chain, other children start new chains at the fork node,
so every branch tube starts inside its parent. Rings use parallel-transport
frames (no twisting). UVs: u runs round the branch (whole number of bark tiles),
v runs along it in metres / tile size, so the bark keeps its scale.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .skeleton import Skeleton, subtree_tips


@dataclass
class Mesh:
    positions: np.ndarray   # (V,3) float32, local frame (z up)
    normals: np.ndarray     # (V,3)
    uvs: np.ndarray         # (V,2)
    faces: np.ndarray       # (F,3) uint32

    @property
    def triangles(self) -> int:
        return int(len(self.faces))


def chains(sk: Skeleton) -> list[list[int]]:
    ntip = subtree_tips(sk)
    ch = sk.children()
    out = []
    stack = [[0]]
    while stack:
        chain = stack.pop()
        cur = chain[-1]
        while ch[cur]:
            kids = sorted(ch[cur], key=lambda j: -ntip[j])
            for k in kids[1:]:
                stack.append([cur, k])
            chain.append(kids[0])
            cur = kids[0]
        out.append(chain)
    return out


def sides_for(r: float) -> int:
    if r > 0.25:
        return 24
    if r > 0.1:
        return 16
    if r > 0.04:
        return 10
    if r > 0.015:
        return 6
    if r > 0.008:
        return 5
    return 4


def _resample(pts: np.ndarray, rad: np.ndarray, step: float):
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.r_[0, np.cumsum(seg)]
    if s[-1] < 1e-6:
        return pts[:1], rad[:1], s[:1]
    n = max(2, int(np.ceil(s[-1] / step)) + 1)
    t = np.linspace(0, s[-1], n)
    P = np.c_[[np.interp(t, s, pts[:, a]) for a in range(3)]].T
    R = np.interp(t, s, rad)
    return P, R, t


def tube(pts: np.ndarray, rad: np.ndarray, sides: int, tile_m: float, cap_start: bool, cap_end: bool,
         v0: float = 0.0, tile_v_m: float | None = None):
    n = len(pts)
    t = np.gradient(pts, axis=0)
    t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
    # parallel transport frame
    a = np.array([1.0, 0, 0]) if abs(t[0, 0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(t[0], a)
    u /= np.linalg.norm(u)
    U = np.zeros_like(pts)
    U[0] = u
    for i in range(1, n):
        u = u - (u @ t[i]) * t[i]
        nu = np.linalg.norm(u)
        if nu < 1e-6:
            a = np.array([1.0, 0, 0]) if abs(t[i, 0]) < 0.9 else np.array([0, 1.0, 0])
            u = np.cross(t[i], a)
            nu = np.linalg.norm(u)
        u = u / nu
        U[i] = u
    V = np.cross(t, U)
    ang = np.linspace(0, 2 * np.pi, sides + 1)          # seam duplicated for UVs
    ca, sa = np.cos(ang), np.sin(ang)
    nrm = ca[None, :, None] * U[:, None, :] + sa[None, :, None] * V[:, None, :]   # (n, s+1, 3)
    pos = pts[:, None, :] + rad[:, None, None] * nrm
    seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
    s = np.r_[0, np.cumsum(seg)]
    # an even number of tiles round the branch: mirrored tiling meets itself at the seam
    urep = max(2, 2 * int(round(np.pi * rad[0] / tile_m)))
    tv = tile_v_m or tile_m
    uu = np.broadcast_to(ang / (2 * np.pi) * urep, (n, sides + 1))
    vv = np.broadcast_to((v0 + s / tv)[:, None], (n, sides + 1))
    P = pos.reshape(-1, 3)
    N = nrm.reshape(-1, 3)
    UV = np.c_[uu.ravel(), vv.ravel()]
    i = np.arange(n - 1)[:, None]
    j = np.arange(sides)[None, :]
    a0 = i * (sides + 1) + j
    a1 = a0 + 1
    b0 = a0 + (sides + 1)
    b1 = b0 + 1
    F = np.concatenate([np.stack([a0, a1, b1], -1).reshape(-1, 3), np.stack([a0, b1, b0], -1).reshape(-1, 3)])
    extraP, extraN, extraUV, extraF = [P], [N], [UV], [F]
    base = len(P)
    for flag, k, sign in ((cap_start, 0, -1), (cap_end, n - 1, 1)):
        if not flag:
            continue
        c = len(np.concatenate(extraP))
        extraP.append(pts[k][None])
        extraN.append((sign * t[k])[None])
        extraUV.append(np.array([[0.5 * urep, v0 + s[k] / tv]]))
        ring = k * (sides + 1) + np.arange(sides)
        if sign > 0:
            extraF.append(np.c_[ring, ring + 1, np.full(sides, c)])
        else:
            extraF.append(np.c_[ring + 1, ring, np.full(sides, c)])
    P = np.concatenate(extraP)
    N = np.concatenate(extraN)
    UV = np.concatenate(extraUV)
    F = np.concatenate(extraF)
    return P, N, UV, F


def _tortuosity(pts: np.ndarray) -> float:
    L = np.linalg.norm(np.diff(pts, axis=0), axis=1).sum()
    return float(L / max(np.linalg.norm(pts[-1] - pts[0]), 1e-6))


def wood_mesh(sk: Skeleton, radius: np.ndarray, tile_m: float = 0.5, min_radius_mesh: float = 0.004,
              step_scale: float = 1.5, tile_v_m: float | None = None, hide_radius: float = 0.0,
              hidden=None, trunk_start_z: float | None = None, trunk_start_xy=None) -> tuple[Mesh, dict]:
    """Tubes along the skeleton chains.

    hide_radius / hidden(points)->bool: chains no thicker than hide_radius whose nodes
    mostly lie inside dense foliage are not meshed (they cannot be seen; their
    triangles are better spent on leaves). trunk_start_z: the chain from the root
    starts just below this height (a lofted bole covers the stem below it)."""
    Ps, Ns, UVs, Fs = [], [], [], []
    off = 0
    nchains = 0
    hidden_chains = 0
    smoothed = 0
    multi_root = len(sk.children()[0]) > 1
    for chain in chains(sk):
        c = np.array(chain)
        if len(c) < 2:
            continue
        pts = sk.pos[c].copy()
        rad = radius[c].copy()
        # a side branch starts at its fork with its own radius, not the parent's
        if len(c) > 1 and c[0] != 0:
            rad[0] = rad[1]
        if rad.max() < min_radius_mesh:
            continue
        if c[0] != 0 and hide_radius > 0 and hidden is not None and rad.max() <= hide_radius:
            if hidden(pts).mean() >= 0.8:
                hidden_chains += 1
                continue
        if c[0] == 0 and trunk_start_z is not None:
            if multi_root:
                # multi-stem: each stem starts inside the shared bole
                pts[0] = np.r_[trunk_start_xy if trunk_start_xy is not None else pts[0, :2], 0.6 * trunk_start_z]
            else:
                below = np.flatnonzero(pts[:, 2] < trunk_start_z - 0.3)
                first = int(below[-1]) if len(below) else 0
                pts, rad = pts[first:], rad[first:]
                if len(pts) < 2:
                    continue
        # curled thin chains: smooth them
        if len(pts) >= 5 and rad.max() < 0.05 and _tortuosity(pts) > 1.6:
            k = np.ones(5) / 5
            sm = np.c_[[np.convolve(np.pad(pts[:, a], 2, mode="edge"), k, mode="valid") for a in range(3)]].T
            sm[0] = pts[0]
            pts = sm
            smoothed += 1
        # resample: never finer than the skeleton's own node spacing; thick limbs a
        # little finer so bends stay round
        seg = np.linalg.norm(np.diff(pts, axis=0), axis=1)
        step = float(max(0.7 * np.median(seg), min(step_scale * np.median(rad), 0.6)))
        P, R, _ = _resample(pts, rad, step)
        if len(P) < 2:
            continue
        # tips taper to a point-ish end
        R[-1] = max(R[-1] * 0.5, min_radius_mesh * 0.5)
        sides = sides_for(float(R[0]))
        p, n, uv, f = tube(P, R, sides, tile_m, cap_start=(c[0] == 0 and trunk_start_z is None), cap_end=True,
                           tile_v_m=tile_v_m)
        Ps.append(p)
        Ns.append(n)
        UVs.append(uv)
        Fs.append(f + off)
        off += len(p)
        nchains += 1
    m = Mesh(np.concatenate(Ps).astype(np.float32), np.concatenate(Ns).astype(np.float32),
             np.concatenate(UVs).astype(np.float32), np.concatenate(Fs).astype(np.uint32))
    return m, {"chains": nchains, "hidden_thin_chains_skipped": hidden_chains, "curled_chains_smoothed": smoothed,
               "vertices": int(len(m.positions)), "triangles": m.triangles}


def merge(meshes: list[Mesh]) -> Mesh:
    off = 0
    P, N, U, F = [], [], [], []
    for m in meshes:
        P.append(m.positions); N.append(m.normals); U.append(m.uvs); F.append(m.faces + off)
        off += len(m.positions)
    return Mesh(np.concatenate(P), np.concatenate(N), np.concatenate(U), np.concatenate(F).astype(np.uint32))
