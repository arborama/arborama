# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Branch skeleton by geodesic level sets (after Xu, Gossett and Chen 2007).

1. Build a k-nearest-neighbour graph over the wood points; bridge gaps between
   pieces the point cloud split apart.
2. Shortest paths (Dijkstra) from the stem base.
3. Bin points by path length; inside each bin, each connected piece is one
   skeleton node at its centroid. A node's parent is the node its points'
   shortest paths came through.
4. Prune short spurs; smooth node positions along the branches.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components, dijkstra
from scipy.spatial import cKDTree


@dataclass
class Skeleton:
    pos: np.ndarray        # (M,3) node positions; node 0 is the root on the ground
    parent: np.ndarray     # (M,) parent index, -1 for the root
    geo: np.ndarray        # (M,) path length from the root (m)
    npts: np.ndarray       # (M,) wood points per node
    point_node: np.ndarray  # (P,) node of each input point (-1 when dropped)
    bin_width: float

    def children(self) -> list[list[int]]:
        ch = [[] for _ in range(len(self.pos))]
        for i, p in enumerate(self.parent):
            if p >= 0:
                ch[p].append(i)
        return ch

    def tips(self) -> np.ndarray:
        has_child = np.zeros(len(self.pos), bool)
        has_child[self.parent[self.parent >= 0]] = True
        return np.flatnonzero(~has_child)

    def segment_lengths(self) -> np.ndarray:
        L = np.zeros(len(self.pos))
        m = self.parent >= 0
        L[m] = np.linalg.norm(self.pos[m] - self.pos[self.parent[m]], axis=1)
        return L


def knn_graph(p: np.ndarray, k: int, max_edge: float):
    tree = cKDTree(p)
    d, j = tree.query(p, k=k + 1, distance_upper_bound=max_edge)
    i = np.repeat(np.arange(len(p)), k + 1)
    d = d.ravel()
    j = j.ravel()
    ok = np.isfinite(d) & (j != i) & (j < len(p))
    return i[ok], j[ok], d[ok]


def bridge_components(p: np.ndarray, rows, cols, w, root_set: np.ndarray, max_gap: float,
                      min_size: int = 8, rounds: int = 12):
    """Join pieces to the piece holding the root by their shortest gaps.

    Returns the extended edge lists and a mask of points that ended up connected.
    """
    n = len(p)
    rows, cols, w = list(rows), list(cols), list(w)
    for _ in range(rounds):
        g = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
        ncomp, lab = connected_components(g, directed=False)
        main = np.isin(lab, np.unique(lab[root_set]))
        if main.all():
            break
        sizes = np.bincount(lab, minlength=ncomp)
        others = (~main) & (sizes[lab] >= min_size)
        if not others.any():
            break
        tree = cKDTree(p[main])
        main_idx = np.flatnonzero(main)
        oidx = np.flatnonzero(others)
        d, j = tree.query(p[oidx], k=1)
        # per component, its closest point to the main piece
        comp = lab[oidx]
        order = np.lexsort((d, comp))
        first = np.r_[True, comp[order][1:] != comp[order][:-1]]
        best = order[first]
        best = best[d[best] <= max_gap * (1 + _ / 4)]
        if len(best) == 0:
            continue
        # attach the nearer half each round so later pieces can chain through earlier ones
        cut = np.median(d[best])
        best = best[d[best] <= cut]
        for b in best:
            rows.append(oidx[b])
            cols.append(main_idx[j[b]])
            w.append(d[b] * 3.0)          # bridges are guesses: paths avoid them when they can
    g = coo_matrix((np.ones(len(rows)), (rows, cols)), shape=(n, n))
    _, lab = connected_components(g, directed=False)
    connected = np.isin(lab, np.unique(lab[root_set]))
    return np.array(rows), np.array(cols), np.array(w), connected


def build(p: np.ndarray, bin_width: float, k: int = 10, max_edge: float | None = None,
          max_gap: float = 1.0, base_height: float = 0.4, spur_bins: float = 2.5,
          smooth_iters: int = 3, cost: np.ndarray | None = None, split_extent: float = 4.0,
          min_split_m: float = 0.0) -> Skeleton:
    """Skeleton of points p. cost: per-point multiplier on edge lengths (e.g. foliage
    points cost more, so paths keep to the wood where there is wood)."""
    n = len(p)
    if max_edge is None:
        max_edge = max(0.12, bin_width * 0.8)
    zmin = p[:, 2].min()
    base = np.flatnonzero(p[:, 2] < zmin + base_height)
    if cost is not None:
        # the stem base is wood: low foliage (suckers, shrubs) does not start a stem
        wb = base[cost[base] <= 1.0]
        if len(wb) >= 10:
            base = wb
    rows, cols, w = knn_graph(p, k, max_edge)
    rows, cols, w, connected = bridge_components(p, rows, cols, w, base, max_gap)
    if cost is not None:
        w = w * np.maximum(cost[rows], cost[cols])

    # virtual root (index n) joined to every base point at no cost
    R = n
    rows = np.r_[rows, np.full(len(base), R)]
    cols = np.r_[cols, base]
    w = np.r_[w, np.full(len(base), 1e-6)]
    G = coo_matrix((w, (rows, cols)), shape=(n + 1, n + 1)).tocsr()
    G = G.maximum(G.T)
    dist, pred = dijkstra(G, directed=False, indices=R, return_predecessors=True)
    dist = dist[:n]
    pred = pred[:n]
    ok = np.isfinite(dist)

    b = np.full(n, -1)
    b[ok] = np.floor(dist[ok] / bin_width).astype(int)
    # connected pieces inside each bin
    e_r, e_c = rows[(rows < n) & (cols < n)], cols[(rows < n) & (cols < n)]
    same = (b[e_r] == b[e_c]) & (b[e_r] >= 0)
    if cost is not None:
        # inside a bin, wood joins wood and foliage joins foliage: leaders running up
        # through the crown stay separate pieces instead of merging through the leaves
        same &= (cost[e_r] <= 1.0) == (cost[e_c] <= 1.0)
    g = coo_matrix((np.ones(same.sum()), (e_r[same], e_c[same])), shape=(n, n))
    _, clab = connected_components(g, directed=False)

    # walk bins upward; a node = (piece in this bin) x (node the paths entered from),
    # wide pieces split further by k-means
    node_of = np.full(n, -1)
    anc = np.full(n, -1)
    pos_l, parent_l, geo_l, cnt_l, ext_l = [[0, 0, zmin]], [-1], [0.0], [0], [min_split_m]
    order = np.flatnonzero(ok)
    order = order[np.argsort(dist[order], kind="stable")]
    bins_sorted = b[order]
    starts = np.flatnonzero(np.r_[True, bins_sorted[1:] != bins_sorted[:-1]])
    ends = np.r_[starts[1:], len(order)]
    rng = np.random.default_rng(0)
    for s0, s1 in zip(starts, ends):
        idx = order[s0:s1]
        for i in idx:                      # ascending path length: predecessors come first
            q = pred[i]
            if q == R or q < 0:
                anc[i] = 0
            elif b[q] < b[i]:
                anc[i] = node_of[q]
            else:
                anc[i] = anc[q]
        key = clab[idx].astype(np.int64) * (len(pos_l) + n + 1) + anc[idx]
        uk, inv = np.unique(key, return_inverse=True)
        pieces = [idx[inv == g_id] for g_id in range(len(uk))]
        pieces = _merge_same_parent(p, pieces, anc, ext_l, bin_width, root_ext=min_split_m)
        for members in pieces:
            P = p[members]
            ext = np.linalg.norm(np.ptp(P, axis=0))
            par_ext = ext_l[anc[members[0]]] if anc[members[0]] >= 0 else min_split_m
            # a piece wider than the stem it came from is split; the allowance grows with the
            # parent but is capped, so wide crown shells cannot grow from bin to bin
            lim = max(split_extent * bin_width, min(1.8 * par_ext, max(min_split_m, split_extent * bin_width) * 1.2))
            if ext > lim and len(members) > 6:
                kk = int(min(len(members) // 3, np.ceil(ext / (2.0 * bin_width))))
                labs = _kmeans(P, kk, rng)
                groups = [members[labs == j] for j in range(kk) if (labs == j).any()]
            else:
                groups = [members]
            for mem in groups:
                nid = len(pos_l)
                node_of[mem] = nid
                pos_l.append(p[mem].mean(axis=0))
                ext_l.append(float(np.linalg.norm(np.ptp(p[mem], axis=0))) if len(mem) > 1 else 0.0)
                parent_l.append(int(anc[mem[0]]) if anc[mem[0]] >= 0 else 0)
                geo_l.append(float(dist[mem].mean()))
                cnt_l.append(len(mem))
    pos = np.array(pos_l, dtype=float)
    pos[0] = [np.median(p[base, 0]), np.median(p[base, 1]), zmin]
    parent = np.array(parent_l)
    geo = np.array(geo_l)
    cnt = np.array(cnt_l)
    parent = _break_cycles(parent, geo)

    sk = Skeleton(pos, parent, geo, cnt.astype(int), node_of, bin_width)
    sk = prune_spurs(sk, min_len=spur_bins * bin_width)
    sk = prune_spurs(sk, min_len=spur_bins * bin_width)
    smooth(sk, smooth_iters)
    return sk


def _merge_same_parent(p, pieces, anc, ext_l, bin_width, root_ext):
    """Pieces of one bin that came from the same parent node and lie close together are
    one branch the point cloud split (a stem seen in arcs); merge them. 'Close' scales with the
    parent's width: max(1.5 bin widths, 0.6 x parent extent)."""
    if len(pieces) < 2:
        return pieces
    a = np.array([anc[m[0]] for m in pieces])
    out = []
    for av in np.unique(a):
        grp = [pieces[i] for i in np.flatnonzero(a == av)]
        if len(grp) == 1:
            out.append(grp[0])
            continue
        thr = max(1.5 * bin_width, 0.6 * (ext_l[av] if av > 0 else root_ext))
        cen = np.array([p[m].mean(axis=0) for m in grp])
        lab = np.arange(len(grp))
        d = np.linalg.norm(cen[:, None] - cen[None], axis=-1)
        par_ext = ext_l[av] if av > 0 else root_ext
        for i in range(len(grp)):
            for j in range(i + 1, len(grp)):
                if d[i, j] < thr:
                    # arcs of one stem: together no wider than the parent. Limbs leaving a
                    # fork spread wider than the stem they came from and stay apart.
                    both = np.vstack([p[grp[i]], p[grp[j]]])
                    if np.linalg.norm(np.ptp(both, axis=0)) > 1.15 * par_ext + bin_width:
                        continue
                    li, lj = lab[i], lab[j]
                    lab[lab == lj] = li
        for l in np.unique(lab):
            out.append(np.concatenate([grp[i] for i in np.flatnonzero(lab == l)]))
    return out


def _kmeans(P: np.ndarray, k: int, rng, iters: int = 8) -> np.ndarray:
    c = P[rng.choice(len(P), k, replace=False)]
    for _ in range(iters):
        lab = np.argmin(((P[:, None, :] - c[None]) ** 2).sum(-1), axis=1)
        for j in range(k):
            m = lab == j
            if m.any():
                c[j] = P[m].mean(axis=0)
    return lab


def _break_cycles(parent: np.ndarray, geo: np.ndarray) -> np.ndarray:
    """Parents must have a smaller path length; nodes the root cannot reach hang from the root."""
    bad = (parent >= 0) & (geo[np.maximum(parent, 0)] > geo)
    parent = parent.copy()
    parent[bad] = 0
    order = topo_order(parent)
    reached = np.zeros(len(parent), bool)
    reached[order] = True
    parent[~reached] = 0
    return parent


def topo_order(parent: np.ndarray) -> np.ndarray:
    """Breadth-first order from the root (node 0): parents before children."""
    M = len(parent)
    ch = [[] for _ in range(M)]
    for i, p in enumerate(parent):
        if p >= 0 and i != 0:
            ch[p].append(i)
    out = [0]
    k = 0
    while k < len(out):
        out.extend(ch[out[k]])
        k += 1
    return np.array(out[:M])


def prune_spurs(sk: Skeleton, min_len: float) -> Skeleton:
    """Remove side twigs shorter than min_len that end at a fork."""
    M = len(sk.pos)
    ch = sk.children()
    seglen = sk.segment_lengths()
    remove = np.zeros(M, bool)
    for t in sk.tips():
        chain = [t]
        L = 0.0
        cur = t
        while True:
            par = sk.parent[cur]
            if par < 0:
                chain = None
                break
            L += seglen[cur]
            if len(ch[par]) > 1:
                break
            cur = par
            chain.append(cur)
        if chain is not None and L < min_len:
            remove[chain] = True
    if not remove.any():
        return sk
    keep = ~remove
    newid = np.cumsum(keep) - 1
    parent = np.where(sk.parent[keep] >= 0, newid[np.maximum(sk.parent[keep], 0)], -1)
    # points of removed nodes go to the removed node's surviving ancestor
    anc = np.arange(M)
    for i in np.flatnonzero(remove):
        a = i
        while remove[a]:
            a = sk.parent[a]
        anc[i] = a
    pn = sk.point_node.copy()
    m = pn >= 0
    pn[m] = newid[anc[pn[m]]]
    npts = np.bincount(anc, weights=sk.npts, minlength=M)[keep].astype(int)
    return Skeleton(sk.pos[keep], parent, sk.geo[keep], npts, pn, sk.bin_width)


def smooth(sk: Skeleton, iters: int = 3, alpha: float = 0.5) -> None:
    ch = sk.children()
    M = len(sk.pos)
    for _ in range(iters):
        new = sk.pos.copy()
        for i in range(1, M):
            nb = [sk.pos[sk.parent[i]]]
            if len(ch[i]) == 1:
                nb.append(sk.pos[ch[i][0]])
            elif len(ch[i]) > 1:
                nb.append(np.mean(sk.pos[ch[i]], axis=0))
            new[i] = (1 - alpha) * sk.pos[i] + alpha * np.mean(nb, axis=0)
        sk.pos = new


def subtree_tips(sk: Skeleton) -> np.ndarray:
    """Number of tips at or above each node."""
    order = topo_order(sk.parent)[::-1]      # children before parents
    n = np.zeros(len(sk.pos))
    tips = np.zeros(len(sk.pos), bool)
    tips[sk.tips()] = True
    n[tips] = 1
    for i in order:
        p = sk.parent[i]
        if p >= 0:
            n[p] += n[i]
    return n


def _euler(parent):
    ch = [[] for _ in range(len(parent))]
    for i, p in enumerate(parent):
        if p >= 0:
            ch[p].append(i)
    tin = np.zeros(len(parent), int)
    tout = np.zeros(len(parent), int)
    t = 0
    stack = [(0, 0)]
    while stack:
        n, k = stack.pop()
        if k == 0:
            tin[n] = t
            t += 1
        if k < len(ch[n]):
            stack.append((n, k + 1))
            stack.append((ch[n][k], 0))
        else:
            tout[n] = t - 1
    return tin, tout


def repair_empty_segments(sk: Skeleton, pts: np.ndarray, gap: float = 0.4, search: float = 1.2,
                          max_drop_tips: int = 6):
    """Segments that cross empty space (a sample along them is more than `gap` from any
    point) are guesses the binning made, often long and level. The child is re-hung on
    the nearest lower node it can reach through points; failing that a small subtree is
    dropped. Returns (skeleton, info)."""
    tree = cKDTree(pts)
    M = len(sk.pos)

    def empty(a, b):
        t = np.linspace(0.2, 0.8, 4)[:, None]
        q = a[None] * (1 - t) + b[None] * t
        d, _ = tree.query(q, k=1)
        return d.max() > gap
    bad = [i for i in range(1, M) if sk.parent[i] >= 0 and empty(sk.pos[i], sk.pos[sk.parent[i]])]
    if not bad:
        return sk, {"empty_segments": 0, "rehung": 0, "dropped_subtrees": 0}
    parent = sk.parent.copy()
    tin, tout = _euler(parent)
    ntip = subtree_tips(sk)
    ntree = cKDTree(sk.pos)
    rehung = 0
    drop = np.zeros(M, bool)
    for c in bad:
        cand = ntree.query_ball_point(sk.pos[c], search)
        best = None
        for j in sorted(cand, key=lambda j: np.linalg.norm(sk.pos[j] - sk.pos[c])):
            if j == c or (tin[c] <= tin[j] <= tout[c]) or sk.geo[j] >= sk.geo[c] or drop[j]:
                continue
            if not empty(sk.pos[c], sk.pos[j]):
                best = j
                break
        if best is not None:
            parent[c] = best
            rehung += 1
        elif ntip[c] <= max_drop_tips:
            sub = (tin >= tin[c]) & (tin <= tout[c])
            drop |= sub
    out = Skeleton(sk.pos, parent, sk.geo, sk.npts, sk.point_node, sk.bin_width)
    if drop.any():
        keep = ~drop
        newid = np.cumsum(keep) - 1
        par = np.where(parent[keep] >= 0, newid[np.maximum(parent[keep], 0)], -1)
        pn = sk.point_node.copy()
        m = pn >= 0
        pn[m] = np.where(keep[pn[m]], newid[pn[m]], -1)
        out = Skeleton(sk.pos[keep], par, sk.geo[keep], sk.npts[keep], pn, sk.bin_width)
    # re-hanging can, rarely, leave a node whose parent comes later in path length: fix order
    out.parent = _break_cycles(out.parent, out.geo)
    return out, {"empty_segments": len(bad), "rehung": rehung, "dropped_subtrees_nodes": int(drop.sum())}
