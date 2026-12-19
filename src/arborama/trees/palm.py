# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Palm template: a straight stem and a crown of fronds on a 137.5-degree spiral (young fronds near upright,
older ones arching out and hanging), whose frond length, angles and curl are fitted so the crown's top, base and
spread match the tree's own height, crown base and spread. Fronds are folded ribbons with a drawn leaflet
texture. Every part is labelled guessed except the sizes it was fitted to."""
from __future__ import annotations

import numpy as np
from scipy import ndimage

from .mesh import Mesh, tube


def stem_mesh(axis: np.ndarray, radius_base: float, tile_m: float) -> Mesh:
    n = len(axis)
    r = radius_base * np.linspace(1.08, 0.85, n)
    p, nrm, uv, f = tube(axis, r, 24, tile_m, cap_start=True, cap_end=True)
    return Mesh(p.astype(np.float32), nrm.astype(np.float32), uv.astype(np.float32), f.astype(np.uint32))


# ------------------------------------------------------------------ template crown (v2)
#
# The returns of a palm standing among other trees hold more of its neighbours' crowns
# than of its own fronds, so fitting one frond per sector to the points follows the
# neighbours. Instead the crown is a species template (Phoenix canariensis: 70-100
# fronds on a 137.5-degree spiral, young fronds near upright, older ones arching out
# and hanging) whose length, angles and curvature are fitted to this tree's own sizes:
# total height, crown height (so the crown base), crown spread and trunk height.


def _frond_points(C, phi, elev0_deg, length, curl_deg, n=16, attach_r=0.0):
    s = np.linspace(0, 1, n)
    el = np.radians(elev0_deg - curl_deg * s ** 1.4)
    ds = length / (n - 1)
    dxy = np.cos(el) * ds
    dz = np.sin(el) * ds
    rho = attach_r + np.r_[0, np.cumsum(dxy[:-1])]
    h = np.r_[0, np.cumsum(dz[:-1])]
    d = np.array([np.cos(phi), np.sin(phi), 0])
    return C + rho[:, None] * d + h[:, None] * np.array([0, 0, 1.0])


def template_fronds(C, total_h, crown_h, spread_m, n: int = 84, stem_r: float = 0.5, seed: int = 0,
                    length_bounds=(4.0, 6.0), length_prior: float = 5.0):
    """Frond curves and per-frond age (0 youngest .. 1 oldest), fitted so the crown top,
    crown base and spread match the tree's sizes. Returns (curves, ages, fit info).
    length_bounds / length_prior: frond length range and preferred length (m). The
    defaults are a guess, not fitted to any data."""
    from scipy.optimize import minimize
    rng = np.random.default_rng(seed)
    zc = C[2]
    rise_t = total_h - zc
    drop_t = max(0.5, zc - (total_h - crown_h)) if crown_h else 2.0
    reach_t = spread_m / 2
    ages = np.linspace(0, 1, n) ** 0.9
    phis = np.radians(np.arange(n) * 137.508) + rng.normal(0, 0.05, n)
    jitter_len = rng.normal(1, 0.06, n)
    jitter_el = rng.normal(0, 4, n)

    def build(p):
        L, e_young, e_old, curl_y, curl_o = p
        curves = []
        for a, ph, jl, je in zip(ages, phis, jitter_len, jitter_el):
            Lk = L * jl * (0.7 + 0.3 * np.sin(np.pi * min(1.0, 0.25 + a * 1.1)))
            e0 = e_young + (e_old - e_young) * a + je
            curl = curl_y + (curl_o - curl_y) * a
            Ca = C + np.array([0, 0, 0.25 - 1.0 * a])
            curves.append(_frond_points(Ca, ph, e0, Lk, curl, attach_r=stem_r * 1.1))
        return curves

    def measure(curves):
        allp = np.vstack(curves)
        rise = allp[:, 2].max() - zc
        drop = zc - allp[:, 2].min()
        reach = np.percentile(np.hypot(*(allp[:, :2] - C[:2]).T), 95)
        return rise, drop, reach

    def loss(p):
        rise, drop, reach = measure(build(p))
        return ((rise - rise_t) / 1.0) ** 2 + ((drop - drop_t) / 0.7) ** 2 + ((reach - reach_t) / 0.8) ** 2 + \
            0.02 * (p[0] - length_prior) ** 2
    p0 = np.array([float(np.clip(length_prior, *length_bounds)), 75.0, -10.0, 25.0, 70.0])
    bounds = [tuple(length_bounds), (55, 88), (-40, 25), (5, 60), (30, 120)]
    res = minimize(loss, p0, method="Powell", bounds=bounds, options={"maxiter": 3000, "xtol": 1e-2, "ftol": 1e-4})
    p = res.x
    curves = build(p)
    rise, drop, reach = measure(curves)
    info = {"fronds": n, "frond_length_m": round(float(p[0]), 2), "elevation_young_deg": round(float(p[1]), 1),
            "elevation_old_deg": round(float(p[2]), 1), "curl_young_deg": round(float(p[3]), 1),
            "curl_old_deg": round(float(p[4]), 1),
            "crown_top_model_m": round(float(zc + rise), 2), "crown_top_inventory_m": total_h,
            "crown_base_model_m": round(float(zc - drop), 2),
            "crown_base_inventory_m": round(float(total_h - crown_h), 2) if crown_h else None,
            "crown_radius_p95_model_m": round(float(reach), 2), "crown_radius_inventory_m": round(reach_t, 2)}
    return curves, ages, info


def frond_mesh_v2(curves, ages, width_m: float = 0.85, fold_deg: float = 35.0, rows: int = 4, seed: int = 0) -> Mesh:
    """Each frond: a V-folded ribbon (leaflets angled up, as in Phoenix) plus a narrower
    upright ribbon along the rib, so the crown is not see-through from below. Width
    tapers to the tip and is narrow at the base (the spiny zone). Texture row by age."""
    rng = np.random.default_rng(seed)
    P, N, UV, F = [], [], [], []
    off = 0
    for c, a in zip(curves, ages):
        n = len(c)
        t = np.gradient(c, axis=0)
        t /= np.maximum(np.linalg.norm(t, axis=1, keepdims=True), 1e-9)
        side = np.cross(t, np.array([0, 0, 1.0]))
        side /= np.maximum(np.linalg.norm(side, axis=1, keepdims=True), 1e-9)
        roll = np.radians(rng.normal(0, 12))
        up = np.cross(side, t)
        side, up = np.cos(roll) * side + np.sin(roll) * up, -np.sin(roll) * side + np.cos(roll) * up
        s = np.linspace(0, 1, n)
        w = width_m * rng.uniform(0.75, 1.15) * 0.5 * np.clip(np.sin(np.pi * np.clip(s * 1.05, 0, 1)) ** 0.5, 0.06, 1)
        w[s < 0.12] *= np.clip(s[s < 0.12] / 0.12, 0.2, 1)
        row = min(rows - 1, int(a * rows))
        v0, v1 = row / rows, (row + 1) / rows
        lift = np.tan(np.radians(fold_deg))
        strips = [(side, up, lift, 1.0), (-side, up, lift, 1.0), (up, -side, 0.0, 0.45)]
        for k, (ax, nrm_ax, lf, wf) in enumerate(strips):
            edge = c + (w * wf)[:, None] * ax + (w * wf * lf)[:, None] * up
            verts = np.concatenate([c, edge])
            nrm = np.concatenate([nrm_ax, nrm_ax])
            vmid = 0.5 * (v0 + v1)
            vedge = v1 - 0.5 / 512 if k != 1 else v0 + 0.5 / 512
            uv = np.concatenate([np.c_[s, np.full(n, vmid)], np.c_[s, np.full(n, vedge)]])
            i = np.arange(n - 1)
            f = np.r_[np.c_[i, i + n, i + 1], np.c_[i + 1, i + n, i + n + 1]]
            P.append(verts); N.append(nrm); UV.append(uv); F.append(f + off)
            off += len(verts)
    return Mesh(np.concatenate(P).astype(np.float32), np.concatenate(N).astype(np.float32),
                np.concatenate(UV).astype(np.float32), np.concatenate(F).astype(np.uint32))


def frond_atlas(colour, rows: int = 4, size=(512, 128), n_leaflets: int = 90, seed: int = 0):
    """RGBA atlas, one row per frond age: young bright green, mid, older yellower,
    oldest yellow-brown. Leaflets are thin blades angled forward, short spines at
    the base."""
    rng = np.random.default_rng(seed)
    W, Hh = size
    tints = [np.array([0.95, 1.06, 0.9]), np.array([1.0, 1.0, 1.0]), np.array([1.04, 1.0, 0.88]),
             np.array([1.14, 1.0, 0.74])]
    out = np.zeros((Hh * rows, W, 4), np.float32)
    yy, xx = np.mgrid[0:Hh, 0:W]
    for r in range(rows):
        base = np.clip(np.asarray(colour) * tints[min(r, 3)], 0, 1)
        alpha = np.zeros((Hh, W), np.float32)
        rgb = np.zeros((Hh, W, 3), np.float32)
        rib = np.abs(yy - Hh / 2) < 2.5
        alpha[rib] = 1
        rgb[rib] = base * 0.75 + np.array([0.08, 0.06, 0.0])
        for k in range(n_leaflets):
            x0 = (k + rng.uniform(0, 1)) / n_leaflets * W * 0.96 + W * 0.02
            spine = x0 < 0.12 * W
            for sgn in (1, -1):
                ang = np.radians(rng.uniform(28, 42))
                full = (Hh / 2) / np.sin(ang)
                length = full * (0.25 if spine else rng.uniform(0.85, 1.0) * np.sin(np.pi * min(1, x0 / W * 1.03)) ** 0.35)
                dx, dy = np.cos(ang), sgn * np.sin(ang)
                px_, py_ = xx - x0, yy - Hh / 2
                along = px_ * dx + py_ * dy
                across = np.abs(-px_ * dy + py_ * dx)
                half_w = (1.0 if spine else 2.4) * (1 - np.clip(along / max(length, 1), 0, 1)) + 0.5
                m = (along > 0) & (along < length) & (across < half_w)
                alpha[m] = 1
                shade = 0.8 + 0.35 * (along[m] / max(length, 1)) + rng.normal(0, 0.04)
                rgb[m] = np.clip(base[None, :] * shade[:, None], 0, 1)
        alpha = ndimage.gaussian_filter(alpha, 0.6)
        solid = alpha > 0.3
        _, (iy, ix) = ndimage.distance_transform_edt(~solid, return_indices=True)
        rgb = np.where(solid[..., None], rgb, rgb[iy, ix])
        out[r * Hh:(r + 1) * Hh] = np.dstack([rgb, alpha])
    return (np.clip(out, 0, 1) * 255).astype(np.uint8)


def leaf_base_mesh(axis_pt, direction, r_stem, z_lo, z_hi, tile_m=0.5, sides=32) -> Mesh:
    """The swollen 'pineapple' of old leaf bases under a Phoenix crown."""
    n = 14
    s = np.linspace(0, 1, n)
    pts = axis_pt[None, :] + ((z_lo + (z_hi - z_lo) * s) - axis_pt[2])[:, None] * direction[None, :] / direction[2]
    rad = r_stem * (1.05 + 0.35 * np.sin(np.pi * np.clip(s * 1.15, 0, 1)) ** 0.7)
    rad[-1] = r_stem * 0.6
    p, nrm, uv, f = tube(pts, rad, sides, tile_m, cap_start=False, cap_end=True)
    return Mesh(p.astype(np.float32), nrm.astype(np.float32), uv.astype(np.float32), f.astype(np.uint32))


def straight_stem_mesh(base_xy, direction, r0, z_top, tile_m, tile_v_m, sides=32) -> Mesh:
    n = max(8, int(z_top / 0.4))
    z = np.r_[-0.1, np.linspace(0, z_top, n)]
    pts = np.c_[base_xy[0] + z * direction[0] / direction[2], base_xy[1] + z * direction[1] / direction[2], z]
    # Phoenix: columnar, a little thicker under the crown, flared at the ground
    rad = r0 * (1.0 + 0.05 * np.clip(z / max(z_top, 1), 0, 1) + 0.25 * np.clip(1 - np.maximum(z, 0) / 0.5, 0, 1) ** 2)
    p, nrm, uv, f = tube(pts, rad, sides, tile_m, cap_start=True, cap_end=True, tile_v_m=tile_v_m)
    return Mesh(p.astype(np.float32), nrm.astype(np.float32), uv.astype(np.float32), f.astype(np.uint32))
