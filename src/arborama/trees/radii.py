# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Branch radii.

Per node: fit a circle to the node's wood points in the plane across the branch.
Fits are trusted only with enough points, enough arc and a sane size.
Pipe model: a node's cross-section area equals the sum of its children's
(da Vinci; Shinozaki et al. 1964, doi:10.18960/seitai.14.3_97); areas are
counted from the tips and scaled so the stem area at 1.4 m equals the measured
DBH (sum over stems for a multi-stem tree).
Final radius: log-space blend of fit and pipe value (fits weigh more on thick
branches with many points), then children are never thicker than their parent and
a fork's children never hold more than 1.25x the parent's area.
"""
from __future__ import annotations

import numpy as np

from .skeleton import Skeleton, subtree_tips, topo_order


def node_directions(sk: Skeleton) -> np.ndarray:
    ch = sk.children()
    d = np.zeros_like(sk.pos)
    for i in range(len(sk.pos)):
        v = np.zeros(3)
        if sk.parent[i] >= 0:
            v += sk.pos[i] - sk.pos[sk.parent[i]]
        if ch[i]:
            # follow the child with the most points (the continuing branch)
            c = max(ch[i], key=lambda j: sk.npts[j])
            v += sk.pos[c] - sk.pos[i]
        nrm = np.linalg.norm(v)
        d[i] = v / nrm if nrm > 1e-9 else np.array([0, 0, 1.0])
    return d


def fit_circle_2d(q: np.ndarray):
    """Algebraic (Kasa) circle fit; returns centre (2,), radius, rms residual."""
    A = np.c_[2 * q, np.ones(len(q))]
    bvec = (q ** 2).sum(axis=1)
    sol, *_ = np.linalg.lstsq(A, bvec, rcond=None)
    c = sol[:2]
    r = np.sqrt(max(sol[2] + c @ c, 1e-12))
    res = np.abs(np.linalg.norm(q - c, axis=1) - r)
    return c, r, float(np.sqrt((res ** 2).mean()))


def _frame(d: np.ndarray):
    a = np.array([1.0, 0, 0]) if abs(d[0]) < 0.9 else np.array([0, 1.0, 0])
    u = np.cross(d, a)
    u /= np.linalg.norm(u)
    v = np.cross(d, u)
    return u, v


def measure(sk: Skeleton, p: np.ndarray, spacing: float, recentre: bool = True, wood: np.ndarray | None = None):
    """Circle-fit radius and a 0..1 trust weight per node (wood points only when a mask is given)."""
    M = len(sk.pos)
    r = np.full(M, np.nan)
    wt = np.zeros(M)
    d = node_directions(sk)
    order = np.argsort(sk.point_node)
    pn = sk.point_node[order]
    starts = np.searchsorted(pn, np.arange(M))
    ends = np.searchsorted(pn, np.arange(M), side="right")
    for i in range(1, M):
        idx = order[starts[i]:ends[i]]
        if wood is not None:
            idx = idx[wood[idx]]
        if len(idx) < 8:
            continue
        u, v = _frame(d[i])
        rel = p[idx] - sk.pos[i]
        q = np.c_[rel @ u, rel @ v]
        ext = np.ptp(q, axis=0).max()
        c, rad, rms = fit_circle_2d(q)
        ang = np.arctan2(*(q - c).T[::-1])
        hist = np.histogram(ang, bins=12, range=(-np.pi, np.pi))[0]
        cover = (hist > 0).mean()
        ok = (rad < 0.75 * ext + spacing) and (rad > 0.5 * spacing) and (rms < 0.3 * rad + 0.5 * spacing) and cover >= 0.25
        if ok:
            r[i] = rad
            wt[i] = min(1.0, cover * 1.5) * min(1.0, rad / (3 * spacing))
            shift = np.hypot(*c)
            if recentre and wt[i] > 0.5 and rad > 4 * spacing and shift < 0.9 * rad:
                sk.pos[i] = sk.pos[i] + c[0] * u + c[1] * v
        else:
            # half the extent across the branch, weak trust
            r[i] = max(0.5 * ext, 0.5 * spacing)
            wt[i] = 0.1
    return r, wt


def stem_crossings(sk: Skeleton, h: float = 1.4, min_share: float = 0.04) -> np.ndarray:
    """Nodes whose segment to the parent crosses height h and that carry at least
    min_share of all tips (stems, not low shoots)."""
    par = sk.parent
    m = par >= 0
    i = np.flatnonzero(m)
    z0 = sk.pos[par[i], 2]
    z1 = sk.pos[i, 2]
    c = i[(z0 < h) & (z1 >= h)]
    if len(c) == 0:
        return c
    nt = subtree_tips(sk)
    big = c[nt[c] >= min_share * nt[0]]
    return big if len(big) else c[[int(np.argmax(nt[c]))]]


def pipe_radii(sk: Skeleton, dbh_m: float | None, tip_radius: float = 0.006) -> np.ndarray:
    ntip = subtree_tips(sk)
    area = ntip * np.pi * tip_radius ** 2
    cross = stem_crossings(sk)
    if dbh_m and len(cross):
        target = np.pi * (dbh_m / 2) ** 2
        k = target / area[cross].sum()
        area = area * k
    return np.sqrt(area / np.pi)


def _dbh_factor(r_stems: np.ndarray, dbh_m: float, rule: str) -> float:
    """Scale factor so the stems at 1.4 m match the DBH.
    rule 'area': the stems' summed cross-section equals the DBH circle (single stem).
    rule 'largest': the largest stem's diameter equals the DBH (multi-stem trees, where
    the inventory DBH is that of the main stem)."""
    if rule == "largest":
        return (dbh_m / 2) / float(r_stems.max())
    return float(np.sqrt((dbh_m / 2) ** 2 / (r_stems ** 2).sum()))


def solve(sk: Skeleton, p: np.ndarray, spacing: float, dbh_m: float | None, min_radius: float = 0.006,
          wood: np.ndarray | None = None, dbh_rule: str = "area"):
    from .skeleton import smooth
    r_fit, w_fit = measure(sk, p, spacing, wood=wood)
    smooth(sk, 2, alpha=0.4)
    r_pipe = pipe_radii(sk, dbh_m if dbh_rule == "area" else None)
    M = len(sk.pos)
    r = r_pipe.copy()
    m = np.isfinite(r_fit) & (w_fit > 0)
    w = 2.0 * w_fit[m]
    r[m] = np.exp((w * np.log(r_fit[m]) + 1.0 * np.log(r_pipe[m])) / (w + 1.0))
    r = np.maximum(r, min_radius)

    # stems at breast height match the measured DBH
    cross = stem_crossings(sk)
    if dbh_m and len(cross):
        r *= _dbh_factor(r[cross], dbh_m, dbh_rule)
        r = np.maximum(r, min_radius)

    # top-down limits: no child thicker than its parent; fork children hold <= 1.25x parent area
    ch = sk.children()
    order = topo_order(sk.parent)
    r[0] = max(r[0], r[ch[0]].max() if ch[0] else r[0])
    nt = subtree_tips(sk)
    for i in order:
        if not ch[i]:
            continue
        c = np.array(ch[i])
        r[c] = np.minimum(r[c], r[i])
        if len(c) > 1:
            # at a fork each limb takes a share of the parent's cross-section that follows
            # the share of tips it carries (pipe model), so the stem's girth is divided
            share = nt[c] / max(nt[c].sum(), 1)
            r[c] = np.minimum(r[c], r[i] * np.sqrt(np.clip(1.3 * share, 0.02, 1.0)))
        a = (r[c] ** 2).sum()
        lim = 1.25 * r[i] ** 2
        if len(c) > 1 and a > lim:
            r[c] *= np.sqrt(lim / a)
        r[c] = np.maximum(r[c], min_radius)
    # gentle smoothing along chains (keeps the limits: average with parent only shrinks)
    for _ in range(2):
        rn = r.copy()
        for i in range(1, M):
            if len(ch[i]) == 1:
                rn[i] = min(r[i], (r[sk.parent[i]] + r[i] + r[ch[i][0]]) / 3)
        r = rn
    # final uniform rescale so the stems at 1.4 m match the DBH again (keeps all limits)
    if dbh_m and len(cross):
        r *= _dbh_factor(r[cross], dbh_m, dbh_rule)
        r = np.maximum(r, min_radius)
    info = {
        "dbh_rule": dbh_rule,
        "circle_fit_radius_at_1_4m_m": [None if not np.isfinite(r_fit[c]) else round(float(r_fit[c]), 3) for c in cross],
        "circle_fit_trust_at_1_4m": [round(float(w_fit[c]), 2) for c in cross],
        "fit_nodes": int(m.sum()),
        "trusted_fit_nodes": int((w_fit > 0.5).sum()),
        "stems_at_1_4m": int(len(cross)),
        "dbh_used_m": dbh_m,
        "stem_radius_at_1_4m_m": [round(float(x), 3) for x in r[cross]],
    }
    return r, info
