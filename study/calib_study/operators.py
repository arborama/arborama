# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The truth and model operators of section 3, with the truths of sections 7.1 to 7.3.

Frames: x east, y grid north, z up, metres. A stem is a list of cylinders from the ground up: p0, p1 (n, 3) and r (n,).
Percentiles over samples use numpy's default rule; type 6 is for the ensemble bands only."""
from __future__ import annotations

import math
from types import SimpleNamespace

import numpy as np

from arborama import quantities as Q

DENSITY = 400.0          # samples a m2 of surface
MIN_SAMPLES = 10         # a cell counts when the truth holds at least this many
VOXEL_M = 0.05
RASTER_M = 0.25
STEM_MARGIN_M = 0.10


# ------------------------------------------------------------------ surfaces

def sample_cylinders(p0, p1, r, generator, density: float = DENSITY):
    """Points uniformly by area on the sides of cylinders."""
    p0, p1, r = np.asarray(p0, float), np.asarray(p1, float), np.asarray(r, float)
    n = Q._counts(2 * math.pi * r * np.linalg.norm(p1 - p0, axis=1), density, generator)
    j = np.repeat(np.arange(len(r)), n)
    if not len(j):
        return np.zeros((0, 3))
    e1, e2 = Q._perp(p1[j] - p0[j])
    t, phi = generator.random(len(j)), generator.uniform(0, 2 * math.pi, len(j))
    return (p0[j] + (p1[j] - p0[j]) * t[:, None] + (r[j] * np.cos(phi))[:, None] * e1
            + (r[j] * np.sin(phi))[:, None] * e2)


def sample_triangles(vertices, faces, generator, density: float = DENSITY):
    """Points uniformly by area on triangles (0-based faces), counted on one side."""
    T = np.asarray(vertices, float)[np.asarray(faces, int)]
    if not len(T):
        return np.zeros((0, 3))
    a = 0.5 * np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)
    j = np.repeat(np.arange(len(T)), Q._counts(a, density, generator))
    u, v = generator.random(len(j)), generator.random(len(j))
    flip = u + v > 1
    u[flip], v[flip] = 1 - u[flip], 1 - v[flip]
    return T[j, 0] + u[:, None] * (T[j, 1] - T[j, 0]) + v[:, None] * (T[j, 2] - T[j, 0])


def thin(points):
    """One point per 0.05 m voxel, the one nearest its centre (real tracks: the truth cloud and the model samples)."""
    P = np.asarray(points, float).reshape(-1, 3)
    return P[Q.voxel_thin(P, VOXEL_M)]


# ------------------------------------------------------------------ the envelope scoring operator

def truth_cells(samples, stem_xy, ground_z: float) -> dict:
    """The truth's cells: radius (95th percentile distance from the vertical line through the true stem) and count
    per 1 m band and sector; 'counted' marks those with at least 10 samples."""
    c = Q.envelope_cells(samples, np.full(len(samples), -1), stem_xy, ground_z)
    n = np.asarray(c["n"], int).reshape(-1, 16)
    r = np.array([[np.nan if v is None else v for v in row] for row in c["r_m"]], float).reshape(-1, 16)
    return {"n": n, "r": r, "counted": n >= MIN_SAMPLES}


def model_samples(surfaces: dict, env: dict, generator, leaf_on: bool = True, voxel: bool = False):
    """(points, class) sampled on one member's exported surfaces (`--surfaces`): leaf cards, as discs of their opaque
    area, and wood in leaf-on cells; wood alone in leaf-off cells. env is the member's envelope record: a sample
    carries the class (0 profile, 1 blended, 2 measured) of the model band-sector it lies in, -1 outside the crown's
    height span. voxel: thin as a real track's truth cloud is thinned."""
    S = [sample_cylinders(surfaces["wood_p0"], surfaces["wood_p1"], surfaces["wood_r"], generator)]
    if leaf_on:
        cards = SimpleNamespace(pos=np.asarray(surfaces["card_pos"], float),
                                normal=np.asarray(surfaces["card_normal"], float),
                                scale=np.asarray(surfaces["card_scale"], float))
        S.append(Q.sample_cards(cards, float(np.ravel(surfaces["card_opaque"])[0]), DENSITY, generator))
    P = np.vstack(S)
    if voxel:
        P = thin(P)
    return P, band_sector_class(P, env)


def band_sector_class(P, env: dict):
    """The class code of the model band-sector each point lies in, as procedural.Envelope.cell_of bins them."""
    cen, cls = np.asarray(env["centres_m"], float), np.array([["pbm".index(c) for c in row] for row in env["class"]])
    z = P[:, 2] - env["ground_z_m"]
    k = np.clip(np.floor((z - env["crown_base_m"]) / env["band_m"]).astype(int), 0, env["bands"] - 1)
    rel = P[:, :2] - np.asarray(env["stem_xy_m"], float) - cen[k]
    s = ((np.arctan2(rel[:, 0], rel[:, 1]) % (2 * math.pi)) / (2 * math.pi) * env["sectors"]).astype(int)
    span = (z >= env["crown_base_m"]) & (z <= env["top_m"])
    return np.where(span, cls[k, s % env["sectors"]], -1)


def model_cells(points, sample_class, stem_xy, ground_z: float, bands: int):
    """(radius, count, votes) of one member over the truth's bands, about the true stem: radius 0 where the member
    has no sample; votes (bands, 16, 3) of the samples that carry a class."""
    P = np.asarray(points, float).reshape(-1, 3)
    r, n, votes = np.zeros((bands, 16)), np.zeros((bands, 16), int), np.zeros((bands, 16, 3), int)
    c = Q.envelope_cells(P, sample_class, stem_xy, ground_z)
    b = min(bands, c["bands"])
    if b:
        n[:b] = np.asarray(c["n"], int)[:b]
        r[:b] = np.array([[v or 0.0 for v in row] for row in c["r_m"]], float)[:b]
    dz = P[:, 2] - ground_z
    rel = P[:, :2] - np.asarray(stem_xy, float)
    k = np.floor(dz).astype(int)
    s = ((np.arctan2(rel[:, 0], rel[:, 1]) % (2 * math.pi)) / (2 * math.pi) * 16).astype(int) % 16
    cl = np.asarray(sample_class, int)
    ok = (k >= 0) & (k < bands) & (cl >= 0)
    np.add.at(votes, (k[ok], s[ok], cl[ok]), 1)
    return r, n, votes


def cell_class(votes, envs, band: int, sector: int, ground_z: float) -> str:
    """The class of one scored cell for a whole ensemble: that of most of its samples over all members, ties to the
    less measured; with no classed sample in any member, the class most members' own band-sector there has
    (quantities.empty_cell_class), ties to 'outside crown', then to the less measured. votes: summed over members."""
    if votes.sum():
        return "pbm"[int(np.argmax(votes))]
    c = [Q.empty_cell_class(e, band, sector, ground_z, e["ground_z_m"]) for e in envs]
    return max("opbm", key=c.count)


# ------------------------------------------------------------------ crown base after stem removal

def axis_distance(P, p0, p1, r):
    """Distance of each point from the stem's axis (its cylinders' centre lines) and the stem's radius at the point's
    height: that of the nearest cylinder spanning the height, or of the nearest of all where none does."""
    P, p0, p1, r = (np.asarray(a, float) for a in (P, p0, p1, r))
    best, rad = np.full(len(P), np.inf), np.zeros(len(P))
    at, level = np.full(len(P), np.inf), np.zeros(len(P))
    for a, b, ri in zip(p0, p1, r):
        u = b - a
        t = np.clip((P - a) @ u / max(u @ u, 1e-12), 0, 1)
        d = np.linalg.norm(P - (a + t[:, None] * u), axis=1)
        k = d < best
        best[k], rad[k] = d[k], ri
        k = (d < at) & (P[:, 2] >= min(a[2], b[2])) & (P[:, 2] <= max(a[2], b[2]))
        at[k], level[k] = d[k], ri
    return best, np.where(np.isfinite(at), level, rad)


def crown_base(samples, stem, ground_z: float) -> float | None:
    """Truth crown base: the 5th percentile height, above 1 m, of the samples left when those within (stem radius +
    0.10 m) of the stem axis are removed. stem: (p0, p1, r). None when nothing is left."""
    P = np.asarray(samples, float).reshape(-1, 3)
    P = P[P[:, 2] - ground_z > 1.0]
    if not len(P):
        return None
    d, r = axis_distance(P, *stem)
    P = P[d > r + STEM_MARGIN_M]
    return float(np.percentile(P[:, 2] - ground_z, 5)) if len(P) else None


def fit_circle(xy):
    """(centre, radius, rms) by least squares on the distances, started from the algebraic fit; None if degenerate."""
    from scipy.optimize import least_squares
    xy = np.asarray(xy, float)
    m = xy.mean(0)
    q = xy - m
    A = np.c_[2 * q, np.ones(len(q))]
    if np.linalg.matrix_rank(A) < 3:
        return None
    c = np.linalg.lstsq(A, (q ** 2).sum(1), rcond=None)[0]
    r2 = c[2] + c[0] ** 2 + c[1] ** 2
    if r2 <= 0:
        return None
    f = least_squares(lambda p: np.hypot(q[:, 0] - p[0], q[:, 1] - p[1]) - p[2], [c[0], c[1], math.sqrt(r2)])
    return m + f.x[:2], abs(float(f.x[2])), float(np.sqrt(np.mean(f.fun ** 2)))


def stem_from_cloud(points, stem_xy, ground_z: float, start_m: float = 1.3, slice_m: float = 0.5,
                    reach_m: float = 1.0, max_rms_m: float = 0.05, min_points: int = 10, max_radius_m: float = 1.0,
                    dbh_m: float | None = None):
    """The Weiser track's stem: circles fitted to 0.5 m slices of the thinned TLS cloud from 1.3 m up, each on the
    points within 1 m of the previous centre, accepted when the RMS residual is under 0.05 m. It stops at the first
    slice not accepted; above it the axis goes on straight up from the last centre with the last radius, and below
    the first slice straight down. A slice of under 10 points, or a circle of over 1 m radius (wider than the points it
    is fitted to), is not accepted. With no slice accepted the axis is vertical through stem_xy with the TLS DBH, dbh_m, if it is given.
    Returns ((p0, p1, r) or None, slices accepted)."""
    P = np.asarray(points, float).reshape(-1, 3)
    h = P[:, 2] - ground_z
    c, C = np.asarray(stem_xy, float), []
    top = h.max() if len(h) else 0.0
    z = start_m
    while z < top:
        k = (h >= z) & (h < z + slice_m) & (np.hypot(*(P[:, :2] - c).T) <= reach_m)
        f = fit_circle(P[k, :2]) if k.sum() >= min_points else None
        if f is None or f[2] >= max_rms_m or f[1] > max_radius_m:
            break
        c = f[0]
        C.append((c[0], c[1], ground_z + z + slice_m / 2, f[1]))
        z += slice_m
    if not C:
        if dbh_m is None:
            return None, 0
        x, y = np.asarray(stem_xy, float)
        return (np.array([[x, y, ground_z]]), np.array([[x, y, ground_z + top + 1.0]]), np.array([dbh_m / 2])), 0
    C = np.array(C)
    nodes = np.vstack([[C[0, 0], C[0, 1], ground_z], C[:, :3], [C[-1, 0], C[-1, 1], ground_z + max(top, z) + 1.0]])
    return (nodes[:-1], nodes[1:], np.r_[C[:, 3], C[-1, 3]]), len(C)


# ------------------------------------------------------------------ other truths

def equal_area_radius(points, px: float = RASTER_M) -> float:
    """Radius of the circle with the area of the points' vertical projection, on a raster of px cells."""
    k = np.floor(np.asarray(points, float)[:, :2] / px).astype(np.int64)
    return math.sqrt(len(np.unique(k, axis=0)) * px * px / math.pi)


def top_height(p0, p1, r, vertices=None, ground_z: float = 0.0) -> float:
    """Top of the reference tree, wood and leaves, above the ground: a cylinder reaches r x sin(its lean) above its
    axis."""
    u = np.asarray(p1, float) - np.asarray(p0, float)
    lean = np.sqrt(np.maximum(0, 1 - (u[:, 2] / np.maximum(np.linalg.norm(u, axis=1), 1e-12)) ** 2))
    z = float((np.maximum(p0[:, 2], p1[:, 2]) + np.asarray(r) * lean).max())
    if vertices is not None and len(vertices):
        z = max(z, float(np.asarray(vertices)[:, 2].max()))
    return z - ground_z


def stem_at(stem, height_m: float, ground_z: float = 0.0):
    """((x, y), diameter) of the reference stem at a height: the axis of the first stem cylinder, from the ground up,
    that crosses it. Where the cylinders leave a gap there, the end nearest in height within 0.10 m; else None."""
    p0, p1, r = (np.asarray(a, float) for a in stem)
    z = ground_z + height_m
    for a, b, ri in zip(p0, p1, r):
        if min(a[2], b[2]) <= z <= max(a[2], b[2]) and abs(b[2] - a[2]) > 1e-9:
            return (a + (b - a) * (z - a[2]) / (b[2] - a[2]))[:2], 2 * float(ri)
    ends = np.vstack([p0, p1])
    j = int(np.abs(ends[:, 2] - z).argmin())
    return (ends[j, :2].copy(), 2 * float(np.r_[r, r][j])) if abs(ends[j, 2] - z) <= 0.10 else None


def wood_volume(p0, p1, r, min_diameter_m: float = 0.05) -> float:
    r = np.asarray(r, float)
    k = 2 * r >= min_diameter_m - 1e-12
    return float((math.pi * r[k] ** 2 * np.linalg.norm(np.asarray(p1, float) - p0, axis=1)[k]).sum())


def _triangle_mask(T, lo, shape, px):
    """Cells whose centre lies in one of the plane triangles T (n, 3, 2)."""
    m = np.zeros(shape, bool)
    a = np.floor((T.min(1) - lo) / px - 0.5).astype(int) + 1
    b = np.floor((T.max(1) - lo) / px - 0.5).astype(int)
    span = b - a + 1
    ok = (span > 0).all(1)
    T, a, span = T[ok], a[ok], span[ok]
    if not len(T):
        return m
    for i in range(int(span[:, 0].max())):
        for j in range(int(span[:, 1].max())):
            k = (span[:, 0] > i) & (span[:, 1] > j)
            if not k.any():
                continue
            cell = a[k] + [i, j]
            q = lo + (cell + 0.5) * px
            s = [(T[k, (e + 1) % 3, 0] - T[k, e, 0]) * (q[:, 1] - T[k, e, 1])
                 - (T[k, (e + 1) % 3, 1] - T[k, e, 1]) * (q[:, 0] - T[k, e, 0]) for e in range(3)]
            hit = (np.min(s, 0) >= 0) | (np.max(s, 0) <= 0)
            c = cell[hit]
            m[c[:, 0], c[:, 1]] = True
    return m


def shadow_day(p0, p1, r, vertices, faces, lat_deg: float, convergence_deg: float = 0.0, ground_z: float = 0.0,
               px: float = RASTER_M) -> float:
    """Shadow truth (m2 h): explicit leaves (triangles) and wood (round-ended cylinders), both opaque, on flat ground
    at the study's sun positions. A cell is in shadow when its centre is, for leaves as for wood, so the area is not
    inflated by leaves far smaller than a cell."""
    p0, p1 = np.asarray(p0, float) - [0, 0, ground_z], np.asarray(p1, float) - [0, 0, ground_z]
    n = len(p0)
    pos, parent = np.vstack([p0, p1]), np.r_[np.arange(n), np.arange(n)]
    rr = np.r_[r, r]
    none = SimpleNamespace(pos=np.zeros((0, 3)))
    V = np.asarray(vertices, float) - [0, 0, ground_z]
    F = np.asarray(faces, int)
    tot = 0.0
    for d in Q.sun_directions(lat_deg, convergence_deg):
        wood, lo = Q.shadow_mask(none, 1.0, pos, parent, rr, d, px)
        if len(F):
            G = Q._project(V, d)
            a = np.minimum(np.floor((G.min(0) - lo) / px).astype(int), 0)
            b = np.maximum(np.ceil((G.max(0) - lo) / px).astype(int) + 1, wood.shape)
            m = _triangle_mask(G[F], lo + a * px, tuple(b - a), px)
            m[-a[0]:-a[0] + wood.shape[0], -a[1]:-a[1] + wood.shape[1]] |= wood
            wood = m
        tot += float(wood.sum()) * px * px * 0.5
    return tot
