# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Drawn leaf atlases: textures drawn by code, one per foliage type, for genera or growth forms with no
photographed leaf atlas in the library (and as an offline fallback). Released with Arborama under CC0.

  broadleaf       twigs carrying alternate elliptic leaves, overlapping in clusters (any broadleaf)
  needle_pine     bottlebrush shoots: long needles in bundles round each shoot, a dense
                  tuft at the tip (Pinus, Cedrus, Picea, Abies, Larix)
  scale_spray     flat sprays: alternate branchlets carrying two-ranked short needles or
                  scale leaves (Sequoia, Sequoiadendron, Metasequoia, Taxodium, Cupressus,
                  Chamaecyparis, Juniperus, Thuja, Cryptomeria, Callitropsis)
  araucaria       rope branchlets: cylinders of overlapping scale leaves curving up from
                  a branch (Araucaria)

Layout as every library atlas: 4 x 2 tiles of 256 px, sorted dark to light, so the shade levels work
unchanged. Colour: a base colour given by the caller (a default green, or the scene's own canopy colour);
each tree is then tinted from its own crown in the orthophoto. Evidence: texture 'guessed' (drawn, not
photographed). Drawn at 4 x and box-filtered down, premultiplied.
"""
from __future__ import annotations

import math

import numpy as np
from PIL import Image, ImageDraw

TILE = 256
SS = 4                      # supersampling
TYPES = {
    "broadleaf": {"label": "broadleaf (drawn)", "genera": []},
    "needle_pine": {"label": "needle (pine)",
                    "genera": ["Pinus", "Cedrus", "Picea", "Abies", "Larix", "Pseudotsuga"]},
    "scale_spray": {"label": "flat spray (redwood, cypress)",
                    "genera": ["Sequoia", "Sequoiadendron", "Metasequoia", "Taxodium", "Cupressus", "Chamaecyparis",
                               "Juniperus", "Thuja", "Cryptomeria", "Callitropsis", "Hesperocyparis", "Taxus"]},
    "araucaria": {"label": "rope branchlets (Araucaria)", "genera": ["Araucaria"]},
}
TWIG = np.array([0.36, 0.28, 0.19])


def _col(base, f, rng, jitter=0.06):
    c = np.clip(np.asarray(base) * f * (1 + rng.normal(0, jitter, 3) * [1, 0.6, 1]), 0.02, 1)
    return tuple(int(round(255 * v)) for v in c) + (255,)


def _curve(p0, d0, length, bend, n=16):
    """Points along a gently bending line from p0 in direction d0 (radians)."""
    pts = [np.asarray(p0, float)]
    a = d0
    step = length / n
    for _ in range(n):
        a += bend / n
        pts.append(pts[-1] + step * np.array([math.cos(a), math.sin(a)]))
    return np.array(pts)


def _line(draw, P, col, w):
    draw.line([tuple(map(float, p)) for p in P], fill=col, width=max(1, int(round(w))), joint="curve")


def _needle_pine(draw, S, base, rng):
    n_shoots = int(rng.integers(6, 9))
    for k in range(n_shoots):
        # shoots enter from the lower half and point up and across, spread over the tile
        p0 = np.array([(0.12 + 0.76 * (k + rng.uniform(0, 1)) / n_shoots) * S, rng.uniform(0.82, 0.98) * S])
        ang = -math.pi / 2 + rng.uniform(-0.6, 0.6) + 0.5 * (0.5 - p0[0] / S)
        L = rng.uniform(0.4, 0.62) * S
        axis = _curve(p0, ang, L, rng.uniform(-0.4, 0.4))
        _line(draw, axis, _col(TWIG, rng.uniform(0.7, 1.0), rng), 0.012 * S)
        # needle bundles along the outer 70%, then a tuft at the tip; inner (lower) needles
        # are drawn first and darker
        seg = np.diff(axis, axis=0)
        cum = np.r_[0, np.cumsum(np.hypot(*seg.T))]
        nl = 0.15 * S
        for s in np.arange(0.3 * L, L, 0.018 * S):
            i = min(int(np.searchsorted(cum, s)), len(axis) - 1)
            p = axis[i]
            d = math.atan2(*(seg[min(i, len(seg) - 1)][::-1]))
            frac = s / L
            for side in (-1, 1):
                for _ in range(int(rng.integers(2, 4))):
                    a = d + side * rng.uniform(0.4, 1.15) * (1.15 - 0.4 * frac)
                    ln = nl * rng.uniform(0.75, 1.1) * (0.8 + 0.3 * frac)
                    P = _curve(p, a, ln, -side * rng.uniform(0.0, 0.35), n=6)
                    _line(draw, P, _col(base, rng.uniform(0.55, 1.0) * (0.8 + 0.3 * frac), rng, 0.08), 0.0085 * S)
        tip = axis[-1]
        d = math.atan2(axis[-1][1] - axis[-2][1], axis[-1][0] - axis[-2][0])
        for _ in range(int(rng.integers(40, 60))):
            a = d + rng.normal(0, 0.9)
            ln = nl * rng.uniform(0.7, 1.15)
            P = _curve(tip - 0.02 * S * np.array([math.cos(d), math.sin(d)]), a, ln, rng.normal(0, 0.25), n=6)
            _line(draw, P, _col(base, rng.uniform(0.75, 1.25), rng, 0.08), 0.0085 * S)


def _scale_spray(draw, S, base, rng):
    n_sprays = int(rng.integers(4, 6))
    for k in range(n_sprays):
        p0 = np.array([(0.1 + 0.8 * (k + rng.uniform(0, 1)) / n_sprays) * S, rng.uniform(0.85, 0.98) * S])
        ang = -math.pi / 2 + rng.uniform(-0.5, 0.5) + 0.6 * (0.5 - p0[0] / S)
        L = rng.uniform(0.55, 0.8) * S
        axis = _curve(p0, ang, L, rng.uniform(-0.5, 0.5), n=24)
        seg = np.diff(axis, axis=0)
        _line(draw, axis, _col(TWIG, rng.uniform(0.8, 1.0), rng), 0.008 * S)
        side = 1
        for i in range(3, len(axis) - 1, 2):
            frac = i / len(axis)
            d = math.atan2(seg[i][1], seg[i][0])
            a = d + side * rng.uniform(0.7, 1.05)
            ln = (0.26 - 0.18 * frac) * S * rng.uniform(0.8, 1.1)
            br = _curve(axis[i], a, ln, -side * rng.uniform(0.1, 0.4), n=10)
            _line(draw, br, _col(base, 0.7, rng), 0.006 * S)
            bseg = np.diff(br, axis=0)
            # two-ranked short flat needles (or scale leaves) along the branchlet
            for j in range(1, len(br)):
                bd = math.atan2(bseg[j - 1][1], bseg[j - 1][0])
                f = rng.uniform(0.6, 1.15) * (0.8 + 0.3 * frac)
                for s2 in (-1, 1):
                    na = bd + s2 * rng.uniform(1.05, 1.45)
                    nl = 0.04 * S * rng.uniform(0.8, 1.2) * (1.0 - 0.35 * j / len(br))
                    P = _curve(br[j], na, nl, 0.0, n=3)
                    _line(draw, P, _col(base, f, rng, 0.04), 0.014 * S)
            side = -side
        # the leading shoot carries needles too
        for i in range(len(axis) - 6, len(axis)):
            d = math.atan2(seg[min(i, len(seg) - 1)][1], seg[min(i, len(seg) - 1)][0])
            for s2 in (-1, 1):
                P = _curve(axis[i], d + s2 * 1.2, 0.04 * S, 0.0, n=3)
                _line(draw, P, _col(base, rng.uniform(0.85, 1.15), rng, 0.04), 0.014 * S)


def _araucaria(draw, S, base, rng):
    # a branch across the tile with rope branchlets rising from it in a comb
    for _b in range(2):
        _araucaria_branch(draw, S, base, rng, rng.uniform(0.5, 0.62) * S if _b == 0 else rng.uniform(0.84, 0.92) * S)


def _araucaria_branch(draw, S, base, rng, y0):
    branch = _curve(np.array([0.06 * S, y0]), rng.uniform(-0.1, 0.1), 0.88 * S, rng.uniform(-0.12, 0.12), n=30)
    _line(draw, branch, _col(TWIG, rng.uniform(0.8, 1.0), rng), 0.016 * S)
    seg = np.diff(branch, axis=0)
    starts = sorted(rng.choice(np.arange(1, len(branch) - 1), size=int(rng.integers(14, 20)), replace=False))
    for k, i in enumerate(starts):
        d = math.atan2(seg[i][1], seg[i][0])
        side = -1 if rng.random() < 0.75 else 1       # most rise above the branch
        a = d + side * rng.uniform(0.5, 1.25)
        L = rng.uniform(0.22, 0.42) * S
        rope = _curve(branch[i], a, L, side * rng.uniform(0.3, 0.9) * -1, n=max(4, int(L / (0.012 * S))))
        rope = rope[(rope[:, 0] > 0.03 * S) & (rope[:, 0] < 0.97 * S) & (rope[:, 1] > 0.03 * S)]
        if len(rope) < 3:
            continue
        w = 0.034 * S * rng.uniform(0.85, 1.15)
        fbase = rng.uniform(0.75, 1.05)
        for j in range(len(rope) - 1):
            p, q = rope[j], rope[j + 1]
            t = j / max(len(rope) - 2, 1)
            ww = w * (1.0 - 0.45 * t)
            d2 = math.atan2(q[1] - p[1], q[0] - p[0])
            # overlapping scale leaves: a dark underside, a lit face, a pale tip
            for f, off, sc in ((0.62, 0.18, 1.0), (1.0 * fbase, -0.05, 0.78), (1.18 * fbase, -0.2, 0.42)):
                cx = p[0] - math.sin(d2) * off * ww
                cy = p[1] + math.cos(d2) * off * ww
                r = 0.5 * ww * sc
                draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=_col(base, f * (0.9 + 0.2 * t), rng, 0.04))


def _broadleaf(draw, S, base, rng):
    """Twigs from the lower edge curving up, each with alternate elliptic leaves on short stalks; leaves
    overlap into a cluster that fills most of the tile with gaps between."""
    for _ in range(int(rng.integers(8, 12))):
        p0 = np.array([rng.uniform(0.1, 0.9) * S, rng.uniform(0.55, 1.0) * S])
        P = _curve(p0, -math.pi / 2 + rng.normal(0, 0.45), rng.uniform(0.45, 0.8) * S, rng.normal(0, 0.8), n=18)
        _line(draw, P, _col(TWIG, 1.0, rng, 0.05), 0.006 * S)
        for k in range(2, len(P) - 1):
            t = k / (len(P) - 1)
            d = P[k + 1] - P[k]
            a = math.atan2(d[1], d[0]) + (1 if k % 2 else -1) * rng.uniform(0.6, 1.1)
            L = S * rng.uniform(0.09, 0.14) * (0.75 + 0.35 * t)
            W = L * rng.uniform(0.38, 0.5)
            c = P[k] + 0.55 * L * np.array([math.cos(a), math.sin(a)])
            f = rng.uniform(0.82, 1.12) * (0.9 + 0.2 * t)
            pts = []
            for q in range(24):
                u = 2 * math.pi * q / 24
                x, y = 0.5 * L * math.cos(u), 0.5 * W * math.sin(u) * (1 - 0.25 * math.cos(u))
                pts.append((c[0] + x * math.cos(a) - y * math.sin(a), c[1] + x * math.sin(a) + y * math.cos(a)))
            draw.polygon(pts, fill=_col(base, f, rng, 0.05))
            # midrib, a touch lighter
            e = 0.45 * L * np.array([math.cos(a), math.sin(a)])
            _line(draw, np.array([c - e, c + e]), _col(base, f * 1.15, rng, 0.03), 0.003 * S)


DRAW = {"broadleaf": _broadleaf, "needle_pine": _needle_pine, "scale_spray": _scale_spray, "araucaria": _araucaria}


def draw_tile(kind: str, base_srgb, seed: int) -> np.ndarray:
    rng = np.random.default_rng(seed)
    S = TILE * SS
    im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    DRAW[kind](ImageDraw.Draw(im), S, np.asarray(base_srgb, float), rng)
    small = np.asarray(im.convert("RGBa").resize((TILE, TILE), Image.BOX).convert("RGBA")).copy()
    # fade to nothing over the outer 4% so no card shows a straight cut where a shoot ran off
    # the tile
    e = np.minimum(np.arange(TILE), np.arange(TILE)[::-1]) / (0.04 * TILE)
    fade = np.clip(np.minimum(e[:, None], e[None, :]), 0, 1)
    small[..., 3] = (small[..., 3] * fade + 0.5).astype(np.uint8)
    return small


def draw_atlas(kind: str, base_srgb, seed: int = 0, grid=(4, 2)) -> np.ndarray:
    """4 x 2 tiles, sorted dark to light (the shade levels use the darker tiles first): the
    tiles are drawn at brightness 0.78 ... 1.12 of the base colour."""
    from .leafclean import bleed_rgb
    nx, ny = grid
    n = nx * ny
    levels = np.linspace(0.78, 1.12, n)
    out = np.zeros((ny * TILE, nx * TILE, 4), np.uint8)
    for k in range(n):
        t = draw_tile(kind, np.clip(np.asarray(base_srgb) * levels[k], 0, 1), seed * 101 + k)
        y, x = divmod(k, nx)
        out[y * TILE:(y + 1) * TILE, x * TILE:(x + 1) * TILE] = t
    f = out.astype(np.float32) / 255
    f = bleed_rgb(f)
    return (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8)


def genus_type(genus: str | None) -> str | None:
    for t, d in TYPES.items():
        if genus in d["genera"]:
            return t
    return None
