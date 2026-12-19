# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Leaf-atlas helpers: the colour check (sky-blue, grey or black texels in the opaque part of a leaf
texture), colour bleeding under transparent texels (so filtering and mip-maps do not pull a background colour
into leaf edges), and premultiplied resizing.

The sky/grey/black classes: sky-blue is hue 165-255 degrees with saturation above 0.12, grey is saturation below
0.08, black is value below 0.05; a leaf atlas passes when at most 5% of its opaque texels fall in them."""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy import ndimage

# The leaf check's colour classes (metrics.atlas_cyan_grey / textures._cyan_grey_black)
CYAN_HUE = (165.0, 255.0)
CYAN_SAT = 0.12
GREY_SAT = 0.08
BLACK_V = 0.05


def hsv(rgb: np.ndarray):
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    mx = rgb.max(-1)
    mn = rgb.min(-1)
    d = mx - mn
    h = np.zeros_like(mx)
    m = d > 1e-6
    rr = m & (mx == r)
    gg = m & (mx == g) & ~rr
    bb = m & ~rr & ~gg
    h[rr] = (60 * ((g[rr] - b[rr]) / d[rr])) % 360
    h[gg] = 60 * ((b[gg] - r[gg]) / d[gg]) + 120
    h[bb] = 60 * ((r[bb] - g[bb]) / d[bb]) + 240
    s = np.where(mx > 1e-6, d / np.maximum(mx, 1e-6), 0)
    return h, s, mx


def bad_classes(rgb: np.ndarray):
    """(cyan, grey, black) masks with the leaf check's definitions (classes exclusive in that order)."""
    h, s, v = hsv(rgb)
    cyan = (h >= CYAN_HUE[0]) & (h <= CYAN_HUE[1]) & (s > CYAN_SAT)
    grey = (s < GREY_SAT) & ~cyan
    black = (v < BLACK_V) & ~cyan & ~grey
    return cyan, grey, black


def contamination(rgba: np.ndarray, alpha_cut: float = 0.5) -> dict:
    """Shares of sky-blue, grey and black pixels in the opaque part (alpha > cut), as the
    leaf check counts them, plus how many of the bad pixels lie on the opaque edge."""
    a = rgba[..., 3]
    if a.dtype == np.uint8:
        a = a / 255.0
        rgb = rgba[..., :3] / 255.0
    else:
        rgb = rgba[..., :3]
    op = a > alpha_cut
    n = int(op.sum())
    if n == 0:
        return {"opaque_px": 0, "bad": 1.0, "cyan": 0.0, "grey": 0.0, "black": 0.0, "edge_share_of_bad": 0.0}
    cyan, grey, black = bad_classes(rgb)
    bad = (cyan | grey | black) & op
    edge = op & ~ndimage.binary_erosion(op, iterations=2)
    return {"opaque_px": n, "bad": round(float(bad.sum() / n), 4),
            "cyan": round(float((cyan & op).sum() / n), 4), "grey": round(float((grey & op).sum() / n), 4),
            "black": round(float((black & op).sum() / n), 4),
            "edge_share_of_bad": round(float((bad & edge).sum() / max(bad.sum(), 1)), 3)}


def bleed_rgb(rgba: np.ndarray, cut: float = 0.3) -> np.ndarray:
    """Fill the colour under transparent pixels from the nearest opaque pixel."""
    out = rgba.copy()
    solid = rgba[..., 3] > cut
    if solid.any() and (~solid).any():
        _, (iy, ix) = ndimage.distance_transform_edt(~solid, return_indices=True)
        out[..., :3] = np.where(solid[..., None], rgba[..., :3], rgba[..., :3][iy, ix])
    return out


def resize_rgba(rgba: np.ndarray, size: int) -> np.ndarray:
    """Square resize of a float RGBA patch on premultiplied colour (Lanczos)."""
    a = np.clip(rgba[..., 3:4], 0, 1)
    pre = np.clip(rgba[..., :3], 0, 1) * a
    def rs(x):
        return np.asarray(Image.fromarray(x.astype(np.float32), "F").resize((size, size), Image.LANCZOS))
    ch = [rs(pre[..., i]) for i in range(3)]
    ar = np.clip(rs(a[..., 0]), 0, 1)
    rgb = np.stack(ch, -1) / np.maximum(ar[..., None], 1e-4)
    rgb = np.where(ar[..., None] > 1e-3, rgb, 0)
    return np.dstack([np.clip(rgb, 0, 1), ar])


