# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Leaf-card placement from the foliage points.

Cards go where foliage points are, at a density that follows the points: the
foliage is binned into voxels a little smaller than a card; a voxel keeps a card
with a probability that rises with its point count (sparse voxels mostly stay
empty, so the gaps the points show stay open), and voxels buried inside the crown
(all six face neighbours full) keep one only 15% of the time. Card facing mixes
"outward from the crown axis", "up" and a random tilt.

Each card gets an openness value from rays through the crown towards the sky
(crown.ambient): cards deep inside or low in the crown are drawn darker (three
shade levels, as separate materials so every glTF viewer shows them) and with
the atlas tiles cut from shaded foliage. Finally the card size is tuned so the
share of sky seen through the crown from the side matches a target (the
inventory's foliage transparency, capped).
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from . import crown as crown_mod


@dataclass
class Cards:
    pos: np.ndarray       # (C,3) local frame, z up
    normal: np.ndarray    # (C,3) unit
    roll: np.ndarray      # (C,) radians
    scale: np.ndarray     # (C,) metres (card edge)
    variant: np.ndarray   # (C,) atlas tile index
    shade: np.ndarray | None = None      # (C,) 0 dark, 1 mid, 2 lit
    inferred: np.ndarray | None = None   # (C,) bool, from inferred (filled-in) points
    openness: np.ndarray | None = None   # (C,) 0..1


SHADE_FACTORS = (0.6, 0.8, 1.0)


def place_cards(fol: np.ndarray, card_m: float, n_variants: int, seed: int = 0,
                inferred: np.ndarray | None = None, interior_keep: float = 0.15,
                full_pct: float = 70.0, min_keep: float = 0.08, per_voxel: float = 1.0) -> tuple[Cards, dict]:
    rng = np.random.default_rng(seed)
    vs = card_m / 1.2
    key = np.floor(fol / vs).astype(np.int64)
    uk, inv, cnt = np.unique(key, axis=0, return_inverse=True, return_counts=True)
    inv = inv.ravel()
    cen = np.zeros((len(uk), 3))
    for a in range(3):
        cen[:, a] = np.bincount(inv, weights=fol[:, a], minlength=len(uk)) / cnt
    inf_v = (np.bincount(inv, weights=inferred.astype(float), minlength=len(uk)) / cnt > 0.5
             if inferred is not None else np.zeros(len(uk), bool))
    full = max(2.0, float(np.percentile(cnt, full_pct)))
    p_keep = np.clip(cnt / full, min_keep, 1.0) ** 0.8
    p_keep[cnt < 2] = 0
    occ = {tuple(k) for k in uk[cnt >= 2]}
    nb = np.array([[1, 0, 0], [-1, 0, 0], [0, 1, 0], [0, -1, 0], [0, 0, 1], [0, 0, -1]])
    interior = np.array([all(tuple(k + d) in occ for d in nb) for k in uk])
    p_keep = np.where(interior, p_keep * interior_keep, p_keep)
    # expected cards per voxel = p_keep x per_voxel (sparse voxels stay mostly empty)
    lam = p_keep * per_voxel
    ncard = np.floor(lam + rng.random(len(uk))).astype(int)
    keep = ncard > 0
    idx = np.repeat(np.arange(len(uk)), ncard)
    dens = np.clip(cnt / full, 0, 1)
    P = cen[idx] + rng.normal(0, 1, (len(idx), 3)) * (vs * (0.2 + 0.15 * (ncard[idx] > 1)))[:, None]
    axis_xy = np.median(fol[:, :2], axis=0)
    out = P.copy()
    out[:, :2] -= axis_xy
    out[:, 2] = 0.35 * (P[:, 2] - np.median(fol[:, 2]))
    out /= np.maximum(np.linalg.norm(out, axis=1, keepdims=True), 1e-6)
    rnd = rng.normal(0, 1, (len(idx), 3))
    rnd /= np.linalg.norm(rnd, axis=1, keepdims=True)
    up = np.array([0, 0, 1.0])
    n = 0.55 * out + 0.25 * up + 0.45 * rnd
    n /= np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-6)
    roll = rng.uniform(0, 2 * np.pi, len(idx))
    scale = card_m * rng.uniform(0.85, 1.15, len(idx)) * (0.8 + 0.3 * dens[idx])
    # openness from rays through the whole foliage (real + inferred)
    occg = crown_mod.Occupancy(fol, cell=max(0.4, 1.2 * vs), min_pts=2)
    openv = crown_mod.ambient(occg, P)
    # lower crown is darker too (skylight from above only)
    zrel = (P[:, 2] - P[:, 2].min()) / max(np.ptp(P[:, 2]), 1e-6)
    light = np.clip(0.75 * openv + 0.25 * zrel, 0, 1)
    q = np.quantile(light, [0.3, 0.65]) if len(light) > 10 else np.array([0.3, 0.6])
    shade = np.digitize(light, q).astype(int)
    # atlas tiles are sorted dark -> light: shade level picks from the matching third
    t = np.arange(n_variants)
    groups = np.array_split(t, 3)
    var = np.array([rng.choice(groups[s]) for s in shade]) if len(idx) else np.zeros(0, int)
    cards = Cards(P, n, roll, scale, var, shade, inf_v[idx], openv)
    info = {"voxel_m": round(vs, 3), "occupied_voxels": int(len(uk)), "voxels_with_cards": int(keep.sum()),
            "interior_voxels": int(interior.sum()), "cards": int(len(idx)), "card_m": card_m,
            "full_voxel_points": full, "inferred_cards": int(inf_v[idx].sum()),
            "inferred_card_fraction": round(float(inf_v[idx].mean()) if len(idx) else 0.0, 4),
            "shade_level_counts": np.bincount(shade, minlength=3).tolist()}
    return cards, info


def coverage(cards: Cards, region_pts: np.ndarray, opaque_frac: float, scale_mult: float = 1.0,
             views=(0, 45, 90, 135), px: float = 0.04, close_m: float = 0.6):
    """Share of the crown outline covered by cards, averaged over side views.

    The outline is the cloud's silhouette (all points), closed by close_m and with
    holes filled; a card covers a disc of the area its opaque pixels would cover
    seen from that side."""
    from scipy import ndimage
    res = []
    for b in views:
        a = np.radians(b)
        right = np.array([np.cos(a), -np.sin(a), 0.0])
        view = np.array([np.sin(a), np.cos(a), 0.0])
        def uv(p):
            return np.c_[p @ right, p[:, 2]]
        U = uv(region_pts)
        lo = U.min(0) - 1
        shp = (np.ceil((U.max(0) + 1 - lo) / px)).astype(int) + 1
        reg = np.zeros(shp, bool)
        k = ((U - lo) / px).astype(int)
        reg[k[:, 0], k[:, 1]] = True
        it = max(1, int(round(close_m / px / 2)))
        reg = ndimage.binary_closing(reg, iterations=it)
        reg = ndimage.binary_fill_holes(reg)
        cov = np.zeros(shp, bool)
        Cc = uv(cards.pos)
        cosv = np.abs(cards.normal @ view)
        area = (cards.scale * scale_mult) ** 2 * opaque_frac * np.clip(cosv, 0.15, 1)
        rp = np.sqrt(area / np.pi) / px
        kc = ((Cc - lo) / px).astype(int)
        ok = np.all((kc >= 0) & (kc < shp), axis=1)
        kc, rp = kc[ok], rp[ok]
        for r_i in np.unique(np.round(rp).astype(int)):
            sel = np.round(rp).astype(int) == r_i
            base = kc[sel]
            rr = max(r_i, 0)
            for dx in range(-rr, rr + 1):
                for dy in range(-rr, rr + 1):
                    if dx * dx + dy * dy <= rr * rr:
                        x = np.clip(base[:, 0] + dx, 0, shp[0] - 1)
                        y = np.clip(base[:, 1] + dy, 0, shp[1] - 1)
                        cov[x, y] = True
        res.append(float((cov & reg).sum() / max(reg.sum(), 1)))
    return float(np.mean(res)), res


def tune_scale(cards: Cards, region_pts: np.ndarray, opaque_frac: float, target_cover: float,
               lo: float = 0.6, hi: float = 1.8, iters: int = 6):
    """Scale multiplier so the side-view cover matches target_cover (bisection)."""
    c_lo, _ = coverage(cards, region_pts, opaque_frac, lo)
    c_hi, _ = coverage(cards, region_pts, opaque_frac, hi)
    if c_lo >= target_cover:
        return lo, c_lo
    if c_hi <= target_cover:
        return hi, c_hi
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        c, _ = coverage(cards, region_pts, opaque_frac, mid)
        if c < target_cover:
            lo = mid
        else:
            hi = mid
    s = 0.5 * (lo + hi)
    return s, coverage(cards, region_pts, opaque_frac, s)[0]


def card_size_for(height_m: float) -> float:
    """Card edge length: ~0.3 m on a 5 m tree up to ~0.5 m on a 20 m tree."""
    return float(np.clip(0.22 + 0.014 * height_m, 0.3, 0.5))


def card_axes(normal: np.ndarray, roll: np.ndarray):
    """The two in-plane axes (local frame, z up) of each card as gltf.card_rotations lays
    the quad out: xr runs along the atlas u direction, yr along -v."""
    from .gltf import to_gltf
    n = to_gltf(normal).astype(np.float64)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    hint = np.where(np.abs(n[:, 1:2]) > 0.95, np.array([1.0, 0, 0]), np.array([0, 1.0, 0]))
    x = np.cross(hint, n)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    y = np.cross(n, x)
    c, s = np.cos(roll)[:, None], np.sin(roll)[:, None]
    xr = c * x + s * y
    yr = -s * x + c * y
    back = lambda g: np.c_[g[:, 0], -g[:, 2], g[:, 1]]  # noqa: E731  glTF (x, y, z) -> local (x, -z, y)
    return back(xr), back(yr)


def coverage_textured(cards: Cards, atlas_alpha: np.ndarray, grid, region_pts: np.ndarray, scale_mult: float = 1.0,
                      views=(0, 45, 90, 135), px: float | None = None, close_m: float = 0.6, k: int = 12,
                      cutoff: float = 0.45, max_cards: int = 60000, seed: int = 0):
    """Share of the crown outline covered by opaque leaf texels, averaged over side views.

    Unlike coverage(), each card is sampled on a k x k grid over its quad with the atlas
    alpha at those texels (alpha cut as the material's), so holes inside the leaf
    clusters count as sky. The outline is the region's silhouette closed by close_m and
    hole-filled, as coverage()."""
    from scipy import ndimage
    if len(cards.pos) == 0:
        return 0.0, [0.0 for _ in views]
    rng = np.random.default_rng(seed)
    idx = np.arange(len(cards.pos))
    w = 1.0
    if len(idx) > max_cards:
        idx = np.sort(rng.choice(len(idx), max_cards, replace=False))
        w = len(cards.pos) / max_cards
    pos, sc, var = cards.pos[idx], cards.scale[idx] * scale_mult, cards.variant[idx]
    xr, yr = card_axes(cards.normal[idx], cards.roll[idx])
    nx, ny = grid
    Ha, Wa = atlas_alpha.shape
    st = (np.arange(k) + 0.5) / k - 0.5
    S, T = np.meshgrid(st, st, indexing="xy")
    S, T = S.ravel(), T.ravel()
    ty, tx = np.divmod(var, nx)
    # texel of every sample: u along xr, v down the tile as t goes from +0.5 to -0.5
    col = ((tx[:, None] + (S[None, :] + 0.5)) / nx * Wa).astype(int).clip(0, Wa - 1)
    row = ((ty[:, None] + (0.5 - T[None, :])) / ny * Ha).astype(int).clip(0, Ha - 1)
    opaque = atlas_alpha[row, col] >= cutoff * 255
    P = (pos[:, None, :] + sc[:, None, None] * (S[None, :, None] * xr[:, None, :] + T[None, :, None] * yr[:, None, :]))
    nrm = np.cross(xr, yr)
    dA = np.broadcast_to(((sc / k) ** 2 * w)[:, None], opaque.shape)
    P, dA, nP = P[opaque], dA[opaque], np.broadcast_to(np.arange(len(idx))[:, None], opaque.shape)[opaque]
    if px is None:
        px = float(max(0.04, np.median(sc) / 8))
    res = []
    for b in views:
        a = np.radians(b)
        right = np.array([np.cos(a), -np.sin(a), 0.0])
        view = np.array([np.sin(a), np.cos(a), 0.0])
        Ur = np.c_[region_pts @ right, region_pts[:, 2]]
        lo = Ur.min(0) - 1
        shp = (np.ceil((Ur.max(0) + 1 - lo) / px)).astype(int) + 1
        reg = np.zeros(shp, bool)
        kk = ((Ur - lo) / px).astype(int)
        reg[kk[:, 0], kk[:, 1]] = True
        it = max(1, int(round(close_m / px / 2)))
        reg = ndimage.binary_fill_holes(ndimage.binary_closing(reg, iterations=it))
        # projected leaf area of each card in each pixel (texel area x |cos| to the view),
        # as a share of the pixel (at most 1); cards then combine as independent layers:
        # covered = 1 - prod(1 - share)
        Up = np.c_[P @ right, P[:, 2]]
        kc = ((Up - lo) / px).astype(int)
        ok = np.all((kc >= 0) & (kc < shp), axis=1)
        pix = kc[ok, 0] * shp[1] + kc[ok, 1]
        wgt = dA[ok] * np.abs(nrm[nP[ok]] @ view)
        key = nP[ok].astype(np.int64) * (shp[0] * shp[1]) + pix
        uk, inv = np.unique(key, return_inverse=True)
        share = np.minimum(np.bincount(inv, weights=wgt) / (px * px), 1.0)
        logs = np.log(np.maximum(1 - share, 1e-9))
        acc = np.bincount(uk % (shp[0] * shp[1]), weights=logs, minlength=shp[0] * shp[1]).reshape(shp)
        cov = 1 - np.exp(acc)
        res.append(float((cov * reg).sum() / max(reg.sum(), 1)))
    return float(np.mean(res)), res


def tune_scale_textured(cards: Cards, atlas_alpha, grid, region_pts, target_cover: float, lo: float = 0.6,
                        hi: float = 1.35, iters: int = 6):
    c_lo, _ = coverage_textured(cards, atlas_alpha, grid, region_pts, lo)
    c_hi, _ = coverage_textured(cards, atlas_alpha, grid, region_pts, hi)
    if c_lo >= target_cover:
        return lo, c_lo
    if c_hi <= target_cover:
        return hi, c_hi
    for _ in range(iters):
        mid = 0.5 * (lo + hi)
        c, _ = coverage_textured(cards, atlas_alpha, grid, region_pts, mid)
        if c < target_cover:
            lo = mid
        else:
            hi = mid
    s = 0.5 * (lo + hi)
    return s, coverage_textured(cards, atlas_alpha, grid, region_pts, s)[0]
