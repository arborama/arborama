# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Texture helpers: colour conversions, simple light and tiling fixes, normal maps from height, and the
procedural bark used when no photo bark is installed."""
from __future__ import annotations

import numpy as np
from PIL import Image
from scipy import ndimage


# ---------------------------------------------------------------- colour helpers

def load_rgb(path: str, max_side: int | None = 1600) -> np.ndarray:
    im = Image.open(path).convert("RGB")
    if max_side:
        s = max_side / max(im.size)
        if s < 1:
            im = im.resize((int(im.size[0] * s), int(im.size[1] * s)), Image.LANCZOS)
    return np.asarray(im).astype(np.float32) / 255.0


def hsv(rgb: np.ndarray):
    """Hue (degrees), saturation, value."""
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


def masks(rgb: np.ndarray):
    """(sky, foliage, bark) boolean masks."""
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    h, s, v = hsv(rgb)
    exg = 2 * g - r - b
    sky_hue = (h >= 165) & (h <= 255) & (s > 0.18) & (v > 0.25)
    sky = sky_hue | ((b > r + 0.06) & (b > g) & (v > 0.45)) | ((v > 0.82) & (s < 0.18))
    foliage = (exg > 0.03) & ~sky & (v > 0.06) & (h >= 45) & (h < 165)
    bark = (~sky) & (exg < 0.02) & (s < 0.4) & (v > 0.10) & (v < 0.9) & ~((h >= 165) & (h <= 255) & (s > 0.12))
    return sky, foliage, bark




def srgb_to_lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def match_luminance(img: np.ndarray, target: float, mask: np.ndarray | None = None) -> np.ndarray:
    """Scale colours so the median luminance (over mask) hits target (sRGB 0..1)."""
    lum = img[..., :3].mean(-1)
    m = lum[mask] if mask is not None and mask.any() else lum.ravel()
    med = float(np.median(m)) if len(m) else target
    out = img.copy()
    out[..., :3] = np.clip(img[..., :3] * float(np.clip(target / max(med, 1e-3), 0.4, 2.5)), 0, 1)
    return out


def flatten_light(img: np.ndarray, sigma: float) -> np.ndarray:
    """Remove large-scale light fall-off (luminance only, gain limited to 0.5-2x)."""
    lum = img.mean(-1)
    low = ndimage.gaussian_filter(lum, sigma)
    gain = np.clip(lum.mean() / np.maximum(low, 1e-3), 0.5, 2.0)
    return np.clip(img * gain[..., None], 0, 1)


def make_tileable(img: np.ndarray) -> np.ndarray:
    """Blend with a half-offset copy using a weight that is 0 at the borders (kept for
    the palm and for tests; bark now tiles by mirroring instead)."""
    H, W = img.shape[:2]
    sh = np.roll(np.roll(img, H // 2, axis=0), W // 2, axis=1)
    wy = np.sin(np.linspace(0, np.pi, H))
    wx = np.sin(np.linspace(0, np.pi, W))
    w = np.minimum(wy[:, None], wx[None, :])[..., None]
    w = np.clip(w * 1.6, 0, 1)
    return img * w + sh * (1 - w)


def normal_map(height: np.ndarray, strength: float = 3.0) -> np.ndarray:
    """Tangent-space normal map (uint8 RGB) from a 0..1 height field."""
    gx = ndimage.sobel(height, axis=1) / 8.0
    gy = ndimage.sobel(height, axis=0) / 8.0
    n = np.dstack([-gx * strength * height.shape[1] / 64, gy * strength * height.shape[0] / 64, np.ones_like(height)])
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    return ((n * 0.5 + 0.5) * 255).astype(np.uint8)


# ---------------------------------------------------------------- bark


def procedural_bark(colour_srgb, size=(256, 512), style: str = "furrowed", seed: int = 0):
    """Bark albedo (RGB uint8) and height (0..1): vertical furrows from noise stretched
    along the stem; 'smooth' = faint mottling; 'diamond' = palm leaf-base scars."""
    rng = np.random.default_rng(seed)
    W, H = size
    if style == "diamond":
        yy, xx = np.mgrid[0:H, 0:W].astype(float)
        nx, ny = 4, 4                      # diamonds across / down one tile
        u = (xx / W * nx + yy / H * ny / 2) % 1
        v = (xx / W * nx - yy / H * ny / 2) % 1
        d = np.minimum(np.minimum(u, 1 - u), np.minimum(v, 1 - v))   # distance to diamond edge
        hgt = np.clip(d * 6, 0, 1) ** 0.7
        hgt = hgt * 0.8 + 0.2 * ndimage.gaussian_filter(rng.random((H, W)), 2)
    else:
        n1 = ndimage.gaussian_filter(rng.random((H, W)), (H / 18, W / 60), mode="wrap")
        n2 = ndimage.gaussian_filter(rng.random((H, W)), (H / 60, W / 150), mode="wrap")
        n3 = ndimage.gaussian_filter(rng.random((H, W)), 1.2, mode="wrap")
        def z(a):
            return (a - a.mean()) / (a.std() + 1e-6)
        if style == "smooth":
            hgt = 0.5 + 0.12 * z(n1) + 0.08 * z(n3)
        else:
            hgt = 0.5 + 0.25 * np.tanh(1.5 * z(n1)) + 0.12 * z(n2) + 0.06 * z(n3)
        hgt = np.clip(hgt, 0, 1)
    base = np.asarray(colour_srgb, float)
    shade = 0.55 + 0.75 * hgt
    jitter = 1 + 0.06 * (ndimage.gaussian_filter(rng.random((H, W, 3)), (H / 30, W / 30, 0), mode="wrap") - 0.5) * 4
    rgb = np.clip(base[None, None, :] * shade[..., None] * jitter, 0, 1)
    return (rgb * 255).astype(np.uint8), hgt


# ---------------------------------------------------------------- foliage


