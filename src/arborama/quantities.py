# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Quantities measured on a built tree model, as the calibration study scores them
(docs/calibration/PREREGISTRATION.md, section 3). All work on the model in its stem-base frame (x east, y grid north,
z above the stem's ground) unless a function says otherwise.

  stem_at            centre and diameter of the model stem at a height (trunk position; DBH at the measuring height)
  wood_volume_over   sum of pi r^2 L over the model's segments of at least a given diameter
  sun_directions     the sun every 30 minutes over the local summer solstice while at least 10 degrees up
  shadow_day         the tree's shadow on flat ground summed over those sun positions, m^2 h
  sample_cards, sample_wood   points uniformly by area on the leaf cards (at their opaque area) and wood cylinders
  voxel_thin         one point per voxel, the one nearest the voxel's centre
  envelope_cells     the envelope scoring operator: 95th percentile radius per 1 m height band and 22.5 degree sector
                     about a given vertical stem line, with each cell's envelope class
"""
from __future__ import annotations

import math

import numpy as np

CLASS_CODES = "pbm"          # profile, blended, measured (procedural.ENVELOPE_CLASSES); "o" = outside crown


# ------------------------------------------------------------------ stem

def stem_at(pos, parent, r, h: float, multi: bool = False):
    """((x, y), diameter) of the model stem at height h, with the rule the build uses to set the DBH
    (procedural.pipe_radii): the segments that cross h and carry at least 4% of the tree's tips, radii interpolated
    along each; one stem: the diameter of the summed cross-sections ('area' rule); several stems: the largest. The
    centre is the cross-section-weighted mean of the crossing points. At or below the root's height: the root."""
    from .trees.procedural import subtree_tips
    pos, parent, r = np.asarray(pos, float), np.asarray(parent), np.asarray(r, float)
    if h <= pos[0, 2] + 1e-9:
        return pos[0, :2].copy(), float(2 * r[0])
    nt = subtree_tips(parent)
    i = np.arange(1, len(pos))
    z0, z1 = pos[parent[i], 2], pos[i, 2]
    cross = i[(z0 < h) & (z1 >= h)]
    cross = cross[nt[cross] >= 0.04 * nt[0]] if len(cross) else cross
    if len(cross) == 0:
        return pos[0, :2].copy(), float(2 * r[0])
    f = (h - pos[parent[cross], 2]) / np.maximum(pos[cross, 2] - pos[parent[cross], 2], 1e-9)
    c = pos[parent[cross]] * (1 - f)[:, None] + pos[cross] * f[:, None]
    rh = r[parent[cross]] * (1 - f) + r[cross] * f
    w = rh ** 2
    xy = (c[:, :2] * w[:, None]).sum(0) / max(w.sum(), 1e-12)
    d = 2 * float(rh.max()) if multi else 2 * math.sqrt(float(w.sum()))
    return xy, d


def wood_volume_over(pos, parent, r, min_diameter_m: float = 0.05) -> float:
    """Sum of pi r^2 L over the segments (parent to node, the node's radius) with diameter >= min_diameter_m."""
    pos, parent, r = np.asarray(pos, float), np.asarray(parent), np.asarray(r, float)
    i = np.arange(1, len(pos))
    L = np.linalg.norm(pos[i] - pos[parent[i]], axis=1)
    keep = 2 * r[i] >= min_diameter_m - 1e-12
    return float((math.pi * r[i][keep] ** 2 * L[keep]).sum())


# ------------------------------------------------------------------ shadow

def solstice_declination(lat_deg: float) -> float:
    """Solar declination (radians) on the local summer solstice: 21 June (day 172) at or north of the equator,
    21 December (day 355) south of it, by Spencer's (1971) series."""
    n = 172 if lat_deg >= 0 else 355
    g = 2 * math.pi * (n - 1) / 365
    return (0.006918 - 0.399912 * math.cos(g) + 0.070257 * math.sin(g) - 0.006758 * math.cos(2 * g)
            + 0.000907 * math.sin(2 * g) - 0.002697 * math.cos(3 * g) + 0.00148 * math.sin(3 * g))


def sun_directions(lat_deg: float, convergence_deg: float = 0.0, step_h: float = 0.5, min_el_deg: float = 10.0):
    """Unit vectors towards the sun in the scene's grid frame (x grid east, y grid north, z up), at local solar
    times 00:00, 00:30, ... 23:30 of the local summer solstice, keeping those with the sun at least min_el_deg up.
    convergence_deg: grid bearing of true north (outputs.grid_convergence; a grid bearing is the true bearing plus
    it)."""
    phi, dec = math.radians(lat_deg), solstice_declination(lat_deg)
    out = []
    for t in np.arange(0.0, 24.0, step_h):
        H = math.radians(15.0 * (t - 12.0))
        e = -math.cos(dec) * math.sin(H)
        n = math.sin(dec) * math.cos(phi) - math.cos(dec) * math.sin(phi) * math.cos(H)
        u = math.sin(dec) * math.sin(phi) + math.cos(dec) * math.cos(phi) * math.cos(H)
        if u < math.sin(math.radians(min_el_deg)):
            continue
        az = math.atan2(e, n) + math.radians(convergence_deg)
        ch = math.hypot(e, n)
        out.append(np.array([math.sin(az) * ch, math.cos(az) * ch, u]))
    return out


def _project(P, d):
    """Ground positions (z = 0) of points P shadowed along the sun direction d."""
    P = np.asarray(P, float)
    return P[:, :2] - (np.maximum(P[:, 2], 0.0) / d[2])[:, None] * d[:2]


def shadow_mask(cards, opaque: float, pos, parent, r, d, px: float = 0.25):
    """(mask, lo) of the tree's shadow on flat ground for the sun direction d, px raster. Leaf cards are discs of
    their opaque area on the ground; a cell is in shadow when its centre lies inside one, however small the disc, so
    the shadow's area is not raised by cards smaller than a cell (uncertainty.shade_area stamps at least five
    cells a card). Wood segments are opaque cylinders with round ends
    (each node's radius from its parent to it): sampled every px / 2 along their ground shadow, each sample's sphere
    of radius r shadows an ellipse (r across the sun's bearing, r / sin(elevation) along it), and a cell is in
    shadow when its centre lies inside one."""
    pos, parent, r = np.asarray(pos, float), np.asarray(parent), np.asarray(r, float)
    sin_el = float(d[2])
    i = np.arange(1, len(pos))
    ga, gb = _project(pos[parent[i]], d), _project(pos[i], d)
    rw = r[i]
    Gc = _project(cards.pos, d) if len(cards.pos) else np.zeros((0, 2))
    rad = cards.scale * math.sqrt(max(opaque, 0.05) / math.pi) if len(cards.pos) else np.zeros(0)
    along = rw / sin_el
    pts = [Gc, ga, gb]
    allp = np.vstack([p for p in pts if len(p)]) if any(len(p) for p in pts) else np.zeros((1, 2))
    pad = max(float(rad.max()) if len(rad) else 0.0, float(along.max()) if len(along) else 0.0) + 1.0
    lo = allp.min(0) - pad
    shp = tuple(np.ceil((allp.max(0) + pad - lo) / px).astype(int) + 1)
    m = np.zeros(shp, bool)
    if len(Gc):                                    # cards: every cell whose centre lies in the disc
        w = np.ceil(rad / px).astype(int) + 1
        for wi in np.unique(w):
            sel = np.flatnonzero(w == wi)
            oy, ox = np.mgrid[-wi:wi + 1, -wi:wi + 1]
            off = np.c_[ox.ravel(), oy.ravel()]
            step = max(1, 2_000_000 // len(off))
            for a in range(0, len(sel), step):
                j = sel[a:a + step]
                cc = np.floor((Gc[j] - lo) / px).astype(int)[:, None, :] + off[None, :, :]
                q = lo + (cc + 0.5) * px - Gc[j][:, None, :]
                hit = cc[(q ** 2).sum(-1) <= rad[j][:, None] ** 2]
                ok = (hit >= 0).all(1) & (hit < shp).all(1)
                m[hit[ok, 0], hit[ok, 1]] = True
    if len(i):                                     # wood
        L = np.linalg.norm(gb - ga, axis=1)
        ns = np.maximum(1, np.ceil(L / (px / 2)).astype(int)) + 1
        seg = np.repeat(np.arange(len(i)), ns)
        t = (np.arange(len(seg)) - np.repeat(np.cumsum(ns) - ns, ns)) / np.repeat(ns - 1, ns)
        C = ga[seg] + (gb[seg] - ga[seg]) * t[:, None]
        R, A = rw[seg], along[seg]
        hd = math.hypot(d[0], d[1])
        u = np.array([d[0], d[1]]) / hd if hd > 1e-9 else np.array([0.0, 1.0])
        v = np.array([-u[1], u[0]])
        w = np.ceil(A / px).astype(int) + 1
        for wi in np.unique(w):
            sel = np.flatnonzero(w == wi)
            oy, ox = np.mgrid[-wi:wi + 1, -wi:wi + 1]
            off = np.c_[ox.ravel(), oy.ravel()]
            step = max(1, 2_000_000 // len(off))
            for a in range(0, len(sel), step):
                s = sel[a:a + step]
                cell = np.floor((C[s] - lo) / px).astype(int)
                cc = cell[:, None, :] + off[None, :, :]
                q = lo + (cc + 0.5) * px - C[s][:, None, :]
                inside = ((q @ u) / A[s][:, None]) ** 2 + ((q @ v) / R[s][:, None]) ** 2 <= 1.0
                hit = cc[inside]
                ok = (hit[:, 0] >= 0) & (hit[:, 0] < shp[0]) & (hit[:, 1] >= 0) & (hit[:, 1] < shp[1])
                m[hit[ok, 0], hit[ok, 1]] = True
    return m, lo


def shadow_day(cards, opaque: float, pos, parent, r, lat_deg: float, convergence_deg: float = 0.0,
               px: float = 0.25, step_h: float = 0.5, min_el_deg: float = 10.0) -> float:
    """One-day shadow area (m^2 h): the shadow on flat ground (shadow_mask) summed every step_h hours over the local
    summer solstice while the sun is at least min_el_deg up."""
    tot = 0.0
    for d in sun_directions(lat_deg, convergence_deg, step_h, min_el_deg):
        m, _ = shadow_mask(cards, opaque, pos, parent, r, d, px)
        tot += float(m.sum()) * px * px * step_h
    return tot


# ------------------------------------------------------------------ surfaces and the envelope operator

def _perp(n):
    n = np.asarray(n, float)
    n = n / np.maximum(np.linalg.norm(n, axis=1, keepdims=True), 1e-12)
    a = np.where(np.abs(n[:, 0:1]) < 0.9, np.array([[1.0, 0, 0]]), np.array([[0, 1.0, 0]]))
    e1 = np.cross(n, a)
    e1 /= np.maximum(np.linalg.norm(e1, axis=1, keepdims=True), 1e-12)
    return e1, np.cross(n, e1)


def _counts(area, density, rng):
    x = np.asarray(area, float) * density
    n = np.floor(x).astype(int)
    return n + (rng.random(len(x)) < (x - n))


def sample_cards(cards, opaque: float, density: float, rng) -> np.ndarray:
    """Points uniformly by area on the leaf cards, each card a disc of its opaque area (scale^2 x opaque) in its own
    plane, centred on the card."""
    if len(cards.pos) == 0:
        return np.zeros((0, 3))
    a = cards.scale ** 2 * max(opaque, 0.0)
    n = _counts(a, density, rng)
    j = np.repeat(np.arange(len(a)), n)
    e1, e2 = _perp(cards.normal[j])
    rho = np.sqrt(a[j] / math.pi) * np.sqrt(rng.random(len(j)))
    phi = rng.uniform(0, 2 * math.pi, len(j))
    return cards.pos[j] + (rho * np.cos(phi))[:, None] * e1 + (rho * np.sin(phi))[:, None] * e2


def sample_wood(pos, parent, r, density: float, rng) -> np.ndarray:
    """Points uniformly by area on the side of each wood cylinder (parent to node, the node's radius)."""
    pos, parent, r = np.asarray(pos, float), np.asarray(parent), np.asarray(r, float)
    i = np.arange(1, len(pos))
    if len(i) == 0:
        return np.zeros((0, 3))
    a, b = pos[parent[i]], pos[i]
    L = np.linalg.norm(b - a, axis=1)
    n = _counts(2 * math.pi * r[i] * L, density, rng)
    j = np.repeat(np.arange(len(i)), n)
    e1, e2 = _perp(b[j] - a[j])
    t = rng.random(len(j))
    phi = rng.uniform(0, 2 * math.pi, len(j))
    rr = r[i][j]
    return (a[j] + (b[j] - a[j]) * t[:, None] + (rr * np.cos(phi))[:, None] * e1
            + (rr * np.sin(phi))[:, None] * e2)


def voxel_thin(points, size: float = 0.05) -> np.ndarray:
    """One point per voxel of the given size: the point nearest the voxel's centre (the thinning the study applies to
    terrestrial truth clouds and to the model samples on the real tracks). Returns the indices kept, in voxel order."""
    P = np.asarray(points, float).reshape(-1, 3)
    if len(P) == 0:
        return np.zeros(0, int)
    v = np.floor(P / size).astype(np.int64)
    d = np.sum((P - (v + 0.5) * size) ** 2, axis=1)
    order = np.lexsort((d, v[:, 2], v[:, 1], v[:, 0]))
    vs = v[order]
    first = np.r_[True, np.any(vs[1:] != vs[:-1], axis=1)]
    return order[first]


def envelope_cells(samples, sample_class, stem_xy, ground_z: float, band_m: float = 1.0, sectors: int = 16,
                   pct: float = 95.0) -> dict:
    """The envelope scoring operator over sample points (scene frame): cells of band_m height bands above ground_z
    and `sectors` sectors numbered clockwise from grid north around the vertical line through stem_xy. Per cell:
    the pct-th percentile of the samples' horizontal distances from that line ('r_m'), the sample count ('n') and
    the class most of its samples carry ('class': one letter a sector, CLASS_CODES; ties go to the less measured
    class; '.' where no sample carries a class). sample_class: per sample 0 profile, 1 blended, 2 measured, -1 none
    (outside the model crown's height span). Samples below ground_z are left out."""
    P = np.asarray(samples, float).reshape(-1, 3)
    cls = np.asarray(sample_class, int).reshape(-1)
    dz = P[:, 2] - ground_z
    keep = dz >= 0
    P, cls, dz = P[keep], cls[keep], dz[keep]
    rel = P[:, :2] - np.asarray(stem_xy, float)
    rad = np.hypot(rel[:, 0], rel[:, 1])
    k = np.floor(dz / band_m).astype(int)
    s = ((np.arctan2(rel[:, 0], rel[:, 1]) % (2 * math.pi)) / (2 * math.pi) * sectors).astype(int) % sectors
    nb = int(k.max()) + 1 if len(k) else 0
    rr = [[None] * sectors for _ in range(nb)]
    nn = np.zeros((nb, sectors), int)
    cl = [["."] * sectors for _ in range(nb)]
    if len(k):
        cid = k * sectors + s
        order = np.argsort(cid, kind="stable")
        cs = cid[order]
        starts = np.flatnonzero(np.r_[True, cs[1:] != cs[:-1]])
        ends = np.r_[starts[1:], len(cs)]
        for a, b in zip(starts, ends):
            c = int(cs[a])
            kk, ss = divmod(c, sectors)
            idx = order[a:b]
            nn[kk, ss] = b - a
            rr[kk][ss] = round(float(np.percentile(rad[idx], pct)), 4)
            votes = np.bincount(cls[idx][cls[idx] >= 0], minlength=3)
            if votes.sum():
                cl[kk][ss] = CLASS_CODES[int(np.argmax(votes))]   # argmax takes the first: profile, blended, measured
    return {"bands": nb, "r_m": rr, "n": nn.tolist(), "class": ["".join(row) for row in cl]}


def empty_cell_class(env_info: dict, band: int, sector: int, ground_ref_z: float, ground_model_z: float,
                     band_m: float = 1.0, sectors: int = 16) -> str:
    """Class of a counted cell with no model sample: that of the model band-sector containing the cell's mid-height
    and mid-bearing (about the model stem), or 'o' (outside crown) when the mid-height lies outside the model crown's
    height span. Heights: the cell is band_m bands above ground_ref_z; the model's bands are above its own stem's
    ground ground_model_z (both scene-frame z)."""
    h = (band + 0.5) * band_m + ground_ref_z - ground_model_z
    cb, top, dz, nb = env_info["crown_base_m"], env_info["top_m"], env_info["band_m"], env_info["bands"]
    if h < cb or h > top:
        return "o"
    k = min(int((h - cb) // dz), nb - 1)
    ns = env_info["sectors"]
    bearing = (sector + 0.5) * 360.0 / sectors
    sm = int(bearing // (360.0 / ns)) % ns
    return env_info["class"][k][sm]
