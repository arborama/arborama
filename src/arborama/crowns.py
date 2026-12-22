# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Individual crowns from the canopy height model: marker-controlled watershed.

1. Tree tops are local maxima of the CHM inside a circular window whose diameter grows with height, after
   Popescu and Wynne (2004), "Seeing the trees in the forest", Photogrammetric Engineering & Remote Sensing
   70(5): 589-604, doi:10.14358/PERS.70.5.589, mixed-forest crown-width model CW = 2.51503 + 0.00901 H^2 (m). Window = 0.8 CW, at least
   1.5 m; tops lower than min_height are ignored.
2. A watershed of the inverted CHM from the tops (scipy.ndimage.watershed_ift) splits the canopy between them;
   cells below 2 m are then cleared (they belong to no crown).
3. Crowns smaller than min_area are dropped (their cells go to no crown).

This is the same family of method ALTO uses (a CHM watershed); it is rules-based, not learned. A learned
segmenter can replace it through `arborama.crowns.segment`'s interface (labels raster + crown table).
"""
from __future__ import annotations

import math

import numpy as np
from scipy import ndimage


def window_m(h):
    return np.maximum(1.5, 0.8 * (2.51503 + 0.00901 * np.asarray(h, float) ** 2))


def tree_tops(chm: np.ndarray, cell: float, min_height: float = 3.0):
    """(rows, cols) of local maxima with the height-dependent window."""
    cand = chm >= min_height
    tops = np.zeros_like(cand)
    # a few window sizes, each applied to the heights it belongs to
    hb = np.arange(min_height, max(min_height + 1, float(chm.max()) + 4), 4.0)
    for lo in hb:
        hi = lo + 4
        w = float(window_m(hi))
        k = max(3, int(round(w / cell)) | 1)
        yy, xx = np.mgrid[-(k // 2):k // 2 + 1, -(k // 2):k // 2 + 1]
        fp = (xx * xx + yy * yy) <= (k // 2) ** 2
        mx = ndimage.maximum_filter(chm, footprint=fp, mode="nearest")
        sel = cand & (chm >= lo) & (chm < hi) & (chm >= mx - 1e-4)
        tops |= sel
    # plateaus: one top per connected piece of equal maxima
    lab, n = ndimage.label(tops)
    if n == 0:
        return np.zeros(0, int), np.zeros(0, int)
    cen = ndimage.center_of_mass(tops, lab, np.arange(1, n + 1))
    rc = np.round(np.asarray(cen)).astype(int)
    return rc[:, 0], rc[:, 1]


def merge_by_saddle(lab: np.ndarray, chm: np.ndarray, drop_m: float) -> np.ndarray:
    """Join neighbouring crowns whose shared boundary (the highest point where they meet) is within drop_m of the
    lower crown's top: one crown read as several, as a rough canopy model (leaf-off LiDAR) often gives."""
    n = int(lab.max())
    if n < 2 or drop_m <= 0:
        return lab
    tops = ndimage.maximum(chm, lab, np.arange(n + 1))
    tops = np.asarray(tops, float)
    pairs = []
    for a, b, ha, hb in ((lab[:, :-1], lab[:, 1:], chm[:, :-1], chm[:, 1:]), (lab[:-1], lab[1:], chm[:-1], chm[1:])):
        m = (a != b) & (a > 0) & (b > 0)
        pairs.append(np.c_[np.minimum(a[m], b[m]), np.maximum(a[m], b[m]), np.minimum(ha[m], hb[m])])
    P = np.vstack(pairs)
    if not len(P):
        return lab
    key = P[:, 0].astype(np.int64) * (n + 1) + P[:, 1].astype(np.int64)
    order = np.argsort(key)
    key, P = key[order], P[order]
    first = np.r_[True, key[1:] != key[:-1]]
    idx = np.flatnonzero(first)
    saddle = np.maximum.reduceat(P[:, 2], idx)
    A, B = P[idx, 0].astype(int), P[idx, 1].astype(int)
    parent = np.arange(n + 1)

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i
    # highest saddles first, so the strongest joins happen before weaker ones
    for k in np.argsort(-saddle):
        a, b = find(A[k]), find(B[k])
        if a != b and saddle[k] >= min(tops[a], tops[b]) - drop_m:
            hi, lo = (a, b) if tops[a] >= tops[b] else (b, a)
            parent[lo] = hi
    roots = np.array([find(i) for i in range(n + 1)])
    return roots[lab].astype(np.int32)


def segment(chm: np.ndarray, cell: float, min_height: float = 3.0, min_area: float = 4.0, canopy_floor: float = 2.0,
            merge_drop_m: float = 0.0):
    """Returns (labels int32 raster, 0 = no crown, crown ids 1..n; table list of dicts). merge_drop_m > 0 joins
    neighbouring crowns by merge_by_saddle."""
    r, c = tree_tops(chm, cell, min_height)
    markers = np.zeros(chm.shape, np.int32)
    markers[r, c] = np.arange(1, len(r) + 1)
    top = float(max(chm.max(), 1.0))
    inv = np.round((1 - np.clip(chm, 0, top) / top) * 65000).astype(np.uint16)
    lab = ndimage.watershed_ift(inv, markers).astype(np.int32)
    lab[lab < 0] = 0
    lab[chm < canopy_floor] = 0
    if merge_drop_m > 0:
        lab = merge_by_saddle(lab, chm, merge_drop_m)
    # drop small crowns, renumber
    n = len(r)
    area = np.bincount(lab.ravel(), minlength=n + 1) * cell * cell
    keep = np.flatnonzero(area >= min_area)
    keep = keep[keep > 0]
    remap = np.zeros(n + 1, np.int32)
    remap[keep] = np.arange(1, len(keep) + 1)
    lab = remap[lab]
    table = []
    objs = ndimage.find_objects(lab)
    for new, old in enumerate(keep, start=1):
        sl = objs[new - 1]
        if sl is None:
            continue
        m = lab[sl] == new
        h = chm[sl][m]
        table.append({"id": int(new), "top_rc": [int(r[old - 1]), int(c[old - 1])], "height": round(float(h.max()), 2),
                      "area_m2": round(float(m.sum() * cell * cell), 2),
                      "radius_m": round(math.sqrt(m.sum() * cell * cell / math.pi), 6),
                      "slice": [sl[0].start, sl[0].stop, sl[1].start, sl[1].stop]})
    return lab, table


def outline(lab: np.ndarray, cid: int, sl, box, cell: float) -> np.ndarray:
    """Convex hull ring (world x, y) of one crown's cells."""
    from scipy.spatial import ConvexHull
    r0, r1, c0, c1 = sl
    rr, cc = np.nonzero(lab[r0:r1, c0:c1] == cid)
    x = box[0] + (cc + c0 + 0.5) * cell
    y = box[1] + (rr + r0 + 0.5) * cell
    P = np.c_[x, y]
    # cell corners, so a one-cell-wide crown still has area
    h = cell / 2
    P = np.vstack([P + [h, h], P + [h, -h], P + [-h, h], P + [-h, -h]])
    if len(P) < 3:
        return P
    try:
        return P[ConvexHull(P).vertices]
    except Exception:
        return P


def growth_form(pts_hag: np.ndarray, height: float, radius: float) -> tuple[str, dict]:
    """A guess at the growth form from the crown's shape alone (no species is known): a crown much taller than
    wide whose radius shrinks steadily towards a narrow top reads as a conifer; anything else as a broadleaf.
    Labelled 'guessed' wherever it is used."""
    if len(pts_hag) < 60 or height < 6:
        return "broadleaf", {"status": "guessed", "basis": "too few returns or too short to read a crown shape"}
    z = pts_hag[:, 2]
    zb = np.percentile(z, 5)
    span = max(height - zb, 1.0)
    rad = np.hypot(pts_hag[:, 0] - np.median(pts_hag[:, 0]), pts_hag[:, 1] - np.median(pts_hag[:, 1]))
    bands = []
    for t in (0.2, 0.45, 0.7, 0.9):
        m = np.abs(z - (zb + t * span)) < 0.1 * span
        bands.append(float(np.percentile(rad[m], 90)) if m.sum() >= 8 else np.nan)
    b = np.asarray(bands)
    slender = (height - zb) / max(2 * radius, 0.5)
    cone = np.isfinite(b).all() and b[3] < 0.45 * b[0] and b[2] < 0.8 * b[0] and np.all(np.diff(b) < 0.25)
    form = "conifer" if (cone and slender > 1.3) or slender > 2.6 else "broadleaf"
    return form, {"status": "guessed", "basis": "crown shape in the airborne returns (height to width "
                  f"{slender:.2f}, band radii {[round(v, 1) if np.isfinite(v) else None for v in b]})"}
