# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Automatic checks per tree, written to stats.json and printed on the contact sheet,
so a model that fails is caught before anyone looks at it.

  base_gap_m           lowest wood vertex above the ground (must be <= 0.05)
  outline_iou          side-view outline of the model (cards + wood) against the
                       point cloud's, mean of 8 views (want >= 0.80)
  sky_through          share of the crown outline not covered by leaves, side views,
                       against the target (inventory foliage transparency, capped)
  thick_flat_share     share of thick (r > 0.15 m) skeleton segments longer than 0.3 m
                       that run within ~17 degrees of horizontal (want < 1%; real
                       trunk-thick limbs rise)
  crown_width_diff_m   largest difference, per 1 m height band, between the model's
                       leaf-card width and the cloud's foliage width (8 bearings)
  atlas_cyan_grey      share of sky-blue, grey or black pixels in the leaf texture's
                       opaque part (want <= 0.05); atlas hue in 55-130 degrees
"""
from __future__ import annotations

import numpy as np
from scipy import ndimage


def _raster(U, lo, shp, px):
    g = np.zeros(shp, bool)
    k = ((U - lo) / px).astype(int)
    ok = np.all((k >= 0) & (k < shp), axis=1)
    g[k[ok, 0], k[ok, 1]] = True
    return g


def outline_iou(cloud: np.ndarray, model_pts: np.ndarray, model_r: np.ndarray, views=range(0, 360, 45),
                px: float = 0.1, close_m: float = 0.6):
    out = []
    for b in views:
        a = np.radians(b)
        right = np.array([np.cos(a), -np.sin(a), 0.0])
        Uc = np.c_[cloud @ right, cloud[:, 2]]
        Um = np.c_[model_pts @ right, model_pts[:, 2]]
        lo = np.minimum(Uc.min(0), Um.min(0)) - 1.5
        hi = np.maximum(Uc.max(0), Um.max(0)) + 1.5
        shp = np.ceil((hi - lo) / px).astype(int) + 1
        it = max(1, int(round(close_m / px / 2)))
        gc = ndimage.binary_fill_holes(ndimage.binary_closing(_raster(Uc, lo, shp, px), iterations=it))
        gm = np.zeros(shp, bool)
        rp = np.round(model_r / px).astype(int)
        km = ((Um - lo) / px).astype(int)
        for r_i in np.unique(rp):
            base = km[rp == r_i]
            for dx in range(-r_i, r_i + 1):
                for dy in range(-r_i, r_i + 1):
                    if dx * dx + dy * dy <= r_i * r_i + r_i:
                        gm[np.clip(base[:, 0] + dx, 0, shp[0] - 1), np.clip(base[:, 1] + dy, 0, shp[1] - 1)] = True
        gm = ndimage.binary_fill_holes(ndimage.binary_closing(gm, iterations=it))
        out.append(float((gc & gm).sum() / max((gc | gm).sum(), 1)))
    return float(np.mean(out)), out


def thick_flat(sk, r, r_min: float = 0.15, L_min: float = 0.3):
    m = sk.parent >= 0
    i = np.flatnonzero(m)
    d = sk.pos[i] - sk.pos[sk.parent[i]]
    L = np.linalg.norm(d, axis=1)
    thick = (r[i] > r_min) & (L > L_min)
    flat = thick & (np.abs(d[:, 2]) / np.maximum(L, 1e-9) < 0.3)
    return int(flat.sum()), int(thick.sum())


def crown_widths(F: np.ndarray, C: np.ndarray, band: float = 1.0):
    """Per band: max over 8 bearings of |model width - cloud width| (2.5-97.5% span)."""
    res = []
    zmax = max(F[:, 2].max(), C[:, 2].max()) if len(C) else F[:, 2].max()
    for z0 in np.arange(0, zmax, band):
        f = F[(F[:, 2] >= z0) & (F[:, 2] < z0 + band)]
        c = C[(C[:, 2] >= z0) & (C[:, 2] < z0 + band)]
        if len(f) < 50 or len(c) < 5:
            continue
        diffs = []
        for b in range(0, 180, 22):
            a = np.radians(b)
            right = np.array([np.cos(a), -np.sin(a), 0.0])
            wf = np.subtract(*np.percentile(f @ right, [97.5, 2.5]))
            wc = np.subtract(*np.percentile(c @ right, [97.5, 2.5]))
            diffs.append(wc - wf)
        k = int(np.argmax(np.abs(diffs)))
        res.append((round(float(z0), 1), round(float(diffs[k]), 2)))
    return res


def evaluate(cloud_all, fol_real, cards, card_scale_mult, opaque_frac, wood_mesh, sk, r, atlas_info,
             sky_target, sky_model):
    model_pts = np.vstack([cards.pos, sk.pos])
    card_r = np.sqrt((cards.scale * card_scale_mult) ** 2 * opaque_frac * 0.6 / np.pi)
    model_r = np.r_[card_r, r]
    iou, per = outline_iou(cloud_all, model_pts, model_r)
    nflat, nthick = thick_flat(sk, r)
    cw = crown_widths(fol_real, cards.pos)
    worst = max(cw, key=lambda t: abs(t[1])) if cw else (None, 0.0)
    base_gap = float(wood_mesh.positions[:, 2].min())
    checks = {
        "base_gap_m": {"value": round(base_gap, 3), "pass": base_gap <= 0.05},
        "outline_iou": {"value": round(iou, 3), "per_view": [round(x, 3) for x in per], "pass": iou >= 0.8},
        "sky_through": {"model": round(sky_model, 3), "target": round(sky_target, 3),
                        "pass": abs(sky_model - sky_target) <= 0.10},
        "thick_flat_share": {"flat": nflat, "thick": nthick,
                             "value": round(nflat / max(nthick, 1), 4), "pass": nflat / max(nthick, 1) < 0.01},
        "crown_width_diff_m": {"worst_band_z": worst[0], "worst_diff_m": worst[1], "bands": cw,
                               "pass": abs(worst[1]) <= 1.5},
        "atlas_cyan_grey": {"value": atlas_info.get("check_cyan_grey_black_fraction"),
                            "median_hue_deg": atlas_info.get("check_median_hue_deg"),
                            "pass": (atlas_info.get("check_cyan_grey_black_fraction", 1) <= 0.05
                                     and 55 <= atlas_info.get("check_median_hue_deg", 0) <= 130)},
    }
    checks["passed"] = int(sum(1 for v in checks.values() if isinstance(v, dict) and v.get("pass")))
    checks["of"] = 6
    return checks
