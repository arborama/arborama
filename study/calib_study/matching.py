# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""One-to-one matching of truth stems and Arborama crowns (section 7)."""
from __future__ import annotations

import numpy as np
from scipy.optimize import linear_sum_assignment
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components
from scipy.spatial import cKDTree

LIMIT_M = 5.0


def match(stems, seeds, limit: float = LIMIT_M):
    """Pairs (stem index, seed index, distance) by the Hungarian method: as many pairs as the 5 m limit allows, and
    among those the least total horizontal distance. Every truth stem and every crown of the scene goes in, scored or
    not. Stems and crowns further apart than the limit never compete, so each connected group is solved alone."""
    A, B = np.asarray(stems, float).reshape(-1, 2), np.asarray(seeds, float).reshape(-1, 2)
    if not len(A) or not len(B):
        return []
    near = cKDTree(A).query_ball_tree(cKDTree(B), limit * (1 + 1e-9))
    i = np.repeat(np.arange(len(A)), [len(x) for x in near])
    j = np.array([b for x in near for b in x], int)
    d = np.hypot(*(A[i] - B[j]).T)
    ok = d <= limit
    i, j, d = i[ok], j[ok], d[ok]
    if not len(i):
        return []
    n = len(A) + len(B)
    lab = connected_components(coo_matrix((np.ones(len(i)), (i, len(A) + j)), shape=(n, n)), directed=False)[1]
    out = []
    edge = lab[i]
    order = np.argsort(edge, kind="stable")
    for e in np.split(order, np.flatnonzero(np.diff(edge[order])) + 1):
        ai, bj = np.unique(i[e]), np.unique(j[e])
        far = limit * (min(len(ai), len(bj)) + 1)        # dearer than any full set of allowed pairs
        C = np.full((len(ai), len(bj)), far)
        C[np.searchsorted(ai, i[e]), np.searchsorted(bj, j[e])] = d[e]
        r, c = linear_sum_assignment(C)
        out += [(int(ai[x]), int(bj[y]), float(C[x, y])) for x, y in zip(r, c) if C[x, y] < far]
    return sorted(out)


def nearest_crown(stem, seeds):
    """Single-tree scenes: (index of the crown whose seed is nearest the stem, its distance, number of crowns);
    (None, None, 0) with no crown."""
    B = np.asarray(seeds, float).reshape(-1, 2)
    if not len(B):
        return None, None, 0
    d = np.hypot(*(B - np.asarray(stem, float)).T)
    return int(d.argmin()), float(d.min()), len(B)


def report(pairs, scored, heights, stems, outlines) -> dict:
    """What is reported beside each coverage figure: the unmatched scored truth trees by height third (thirds of the
    scored trees' truth heights), the unmatched crowns, and the crowns whose outline holds two or more truth stems.
    scored: one bool a stem. outlines: one ring (n, 2) or None a crown, in the stems' frame."""
    from arborama.trees.procedural import points_in_ring
    scored, h = np.asarray(scored, bool), np.asarray(heights, float)
    P = np.asarray(stems, float).reshape(-1, 2)
    hit = np.zeros(len(P), bool)
    hit[[a for a, _, _ in pairs]] = True
    k = np.flatnonzero(scored)
    k = k[np.argsort(h[k], kind="stable")]
    thirds = {n: {"scored": len(t), "unmatched": int((~hit[t]).sum())}
              for n, t in zip(("lowest", "middle", "tallest"), np.array_split(k, 3))}
    inside = [int(points_in_ring(P[:, 0], P[:, 1], np.asarray(o, float)).sum()) if o is not None and len(P) else 0
              for o in outlines]
    return {"scored_trees": len(k), "matched_scored_trees": int(hit[k].sum()), "unmatched_by_height_third": thirds,
            "crowns": len(outlines), "unmatched_crowns": len(outlines) - len({b for _, b, _ in pairs}),
            "crowns_with_two_or_more_truth_stems": int(sum(n >= 2 for n in inside))}
