# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Arm M of `arborama uncertainty`: each member resamples the airborne returns around the tree, then rebuilds its
crown from them (docs/calibration/PREREGISTRATION.md, section 5).

1. Pulses. Every pulse within 10 m of the tree's crown outline from the full-data build (the tree's own vegetation
   returns and its neighbours', as the crowns stage read them) is resampled with replacement, keeping every return
   of a pulse together. A pulse is identified by its GPS time; returns with no GPS time (a point format without one,
   or a time of exactly 0, which files that do not fill the field carry) are resampled one by one. The strip
   variant resamples whole flight strips (point source ID) instead, on trees whose own returns come from 3 or more
   strips.
2. Rebuild. From the drawn returns the member rebuilds the local canopy height model (on the scene's CHM grid, so
   the full data give back the scene's own CHM away from the buffer's edge), then the crown outline, crown seed
   and segmentation (arborama.crowns.segment, with the scene's settings) inside that buffer. The member's tree is
   the crown whose seed is nearest the full-data seed; if no seed lies within 5 m of it, the member fails.
3. Given segments ('given'): the member resamples only the pulses of the tree's own returns, keeps only those
   returns, and skips segmentation: every CHM cell of 2 m or more is the crown, its highest cell the seed.

The ground model and the growth-form guess are those of the full-data build. The estimators of a normal build
(arborama.trees.procedural.make_spec) then run on the member's returns.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import crowns as crowns_mod
from . import lidar

BUFFER_M = 10.0
MATCH_M = 5.0
MIN_STRIPS = 3
CANOPY_FLOOR_M = 2.0


def pulse_ids(gps) -> tuple[np.ndarray, int]:
    """(pulse id per return, returns without a GPS time). Returns sharing a GPS time share an id; a return with
    no GPS time (NaN, or exactly 0) gets an id of its own."""
    g = np.asarray(gps, np.float64)
    miss = ~np.isfinite(g) | (g == 0)
    ids = np.empty(len(g), np.int64)
    u, inv = np.unique(g[~miss], return_inverse=True)
    ids[~miss] = inv.ravel()
    ids[miss] = len(u) + np.arange(int(miss.sum()))
    return ids, int(miss.sum())


def ring_distance(x, y, ring) -> np.ndarray:
    """Horizontal distance from points to a closed ring (n, 2); 0 inside it."""
    from .trees.procedural import points_in_ring
    x, y = np.asarray(x, float), np.asarray(y, float)
    ring = np.asarray(ring, float)
    a, b = ring, np.roll(ring, -1, axis=0)
    best = np.full(len(x), np.inf)
    for (ax, ay), (bx, by) in zip(a, b):
        ex, ey = bx - ax, by - ay
        L2 = ex * ex + ey * ey
        t = np.clip(((x - ax) * ex + (y - ay) * ey) / L2, 0, 1) if L2 > 0 else np.zeros(len(x))
        best = np.minimum(best, np.hypot(x - ax - t * ex, y - ay - t * ey))
    if len(ring) >= 3:
        best[points_in_ring(x, y, ring)] = 0.0
    return best


@dataclass
class Context:
    entry: dict
    xyz: np.ndarray              # (n, 3) local frame, the returns that can be drawn
    hag: np.ndarray              # (n,) height above ground
    unit: np.ndarray             # (n,) resampling unit (0 .. n_units - 1)
    n_units: int
    unit_name: str               # "pulse" or "strip"
    box: tuple                   # local CHM box, world coordinates, on the scene's CHM grid
    rc0: tuple                   # (row, column) of the local box's first cell in the scene's CHM grid
    shape: tuple                 # the local CHM's shape
    origin: list
    seed_world: np.ndarray
    grid: dict
    dem: np.ndarray
    params: dict
    eligible: bool = True
    reason: str = ""
    info: dict = field(default_factory=dict)


def _select(xyz, bx, chunk: int = 4_000_000) -> np.ndarray:
    out = []
    for a in range(0, len(xyz), chunk):
        x = np.asarray(xyz[a:a + chunk, 0])
        y = np.asarray(xyz[a:a + chunk, 1])
        out.append(a + np.flatnonzero((x >= bx[0]) & (x <= bx[2]) & (y >= bx[1]) & (y <= bx[3])))
    return np.concatenate(out) if out else np.zeros(0, int)


def context(entry: dict, W: dict, params: dict, unit: str = "pulse", segments: str = "own",
            buffer_m: float = BUFFER_M) -> Context:
    """The returns a member of this tree can draw. W: the scene's work arrays (veg_xyz, veg_hag, veg_gps, veg_psid,
    crown_labels, dem, grid). params: the scene's crown settings (min_tree_height_m, min_crown_area_m2,
    crown_merge_drop_m, stem_rule)."""
    grid = W["grid"]
    box, origin, ccell = grid["box"], grid["origin"], float(grid["chm_cell"])
    ring = np.asarray(entry.get("outline") or [], float)
    seed = np.asarray(entry.get("seed") or [entry["x"], entry["y"]], float)
    if len(ring) < 3:                       # no outline: a circle of the crown radius about the seed
        a = np.linspace(0, 2 * math.pi, 24, endpoint=False)
        ring = seed + float(entry.get("crown_radius") or 1.0) * np.c_[np.sin(a), np.cos(a)]
    m = buffer_m + 2 * ccell
    bx = (ring[:, 0].min() - m, ring[:, 1].min() - m, ring[:, 0].max() + m, ring[:, 1].max() + m)
    idx = _select(W["veg_xyz"], bx)
    xyz = np.asarray(W["veg_xyz"][idx], np.float64)
    hag = np.asarray(W["veg_hag"][idx], np.float64)
    # the full-data crowns: owner of each return as the crowns stage set it
    lab = W["crown_labels"]
    r_, c_, ok = lidar.cell_index(xyz[:, 0] + origin[0], xyz[:, 1] + origin[1], box, ccell, lab.shape)
    owner = np.zeros(len(xyz), np.int64)
    owner[ok] = lab[r_[ok], c_[ok]]
    owner[hag < 1.0] = 0
    own = owner == entry["id"]
    pid, no_gps = pulse_ids(W["veg_gps"][idx])
    psid = np.asarray(W["veg_psid"][idx]).astype(np.int64)
    info = {"buffer_m": buffer_m, "returns_without_gps_time": no_gps}
    eligible, reason = True, ""
    if unit == "strip":
        strips = np.unique(psid[own])
        info["strips_over_tree"] = int(len(strips))
        if len(strips) < MIN_STRIPS:
            eligible, reason = False, (f"the strip variant needs the tree's own returns from {MIN_STRIPS} or more "
                                       f"flight strips; they come from {len(strips)}")
        uid = psid
    else:
        uid = pid
    if segments == "given":
        keep = own
    else:
        inb = ring_distance(xyz[:, 0], xyz[:, 1], ring) <= buffer_m
        # pulses: every return of a pulse that reaches the buffer; strips: each strip's returns in the buffer
        keep = np.isin(uid, np.unique(uid[inb])) if unit == "pulse" else inb
    xyz, hag, uid = xyz[keep], hag[keep], uid[keep]
    _, units = np.unique(uid, return_inverse=True)
    units = units.ravel()
    # the local CHM box: the buffer's box, snapped to the scene's CHM grid
    wx0, wy0 = bx[0] + origin[0], bx[1] + origin[1]
    wx1, wy1 = bx[2] + origin[0], bx[3] + origin[1]
    c0 = math.floor((wx0 - box[0]) / ccell)
    r0 = math.floor((wy0 - box[1]) / ccell)
    c1 = math.ceil((wx1 - box[0]) / ccell)
    r1 = math.ceil((wy1 - box[1]) / ccell)
    lbox = (box[0] + c0 * ccell, box[1] + r0 * ccell, box[0] + c1 * ccell, box[1] + r1 * ccell)
    shape = (r1 - r0, c1 - c0)
    info.update({"returns": int(len(xyz)), "units": int(units.max() + 1) if len(units) else 0,
                 "own_returns": int(own.sum())})
    return Context(entry=entry, xyz=xyz, hag=hag, unit=units, n_units=int(units.max() + 1) if len(units) else 0,
                   unit_name=unit, box=lbox, rc0=(r0, c0), shape=shape, origin=origin, seed_world=seed + np.asarray(origin[:2], float),
                   grid=grid, dem=W["dem"], params={**params, "segments": segments}, eligible=eligible,
                   reason=reason, info=info)


def _given_segment(chm: np.ndarray, cell: float):
    m = chm >= CANOPY_FLOOR_M
    if not m.any():
        return np.zeros(chm.shape, np.int32), []
    lab = m.astype(np.int32)
    top = np.unravel_index(int(np.argmax(np.where(m, chm, -np.inf))), chm.shape)
    rr, cc = np.nonzero(m)
    area = float(m.sum() * cell * cell)
    return lab, [{"id": 1, "top_rc": [int(top[0]), int(top[1])], "height": round(float(chm[top]), 2),
                  "area_m2": round(area, 2), "radius_m": round(math.sqrt(area / math.pi), 2),
                  "slice": [int(rr.min()), int(rr.max()) + 1, int(cc.min()), int(cc.max()) + 1]}]


def member_crown(ctx: Context, rng):
    """One draw: (entry, returns (local frame), info) for the member's tree, or (None, None, info) when the member
    fails (info['failed'] says why)."""
    if not ctx.eligible:
        return None, None, {"failed": ctx.reason}
    if ctx.n_units == 0:
        return None, None, {"failed": "no returns to draw"}
    draw = rng.integers(0, ctx.n_units, ctx.n_units)
    cnt = np.bincount(draw, minlength=ctx.n_units)
    rows = np.repeat(np.arange(len(ctx.xyz)), cnt[ctx.unit])
    X, hag = ctx.xyz[rows], ctx.hag[rows]
    ox, oy = ctx.origin[0], ctx.origin[1]
    wx, wy = X[:, 0] + ox, X[:, 1] + oy
    ccell = float(ctx.grid["chm_cell"])
    box, gbox = ctx.box, ctx.grid["box"]
    # cells indexed from the scene's grid (as the crowns stage did), so a return on a cell edge falls in the same
    # cell as in the full-data build
    r_, c_, _ = lidar.cell_index(wx, wy, gbox, ccell, (1 << 40, 1 << 40))
    r_, c_ = r_ - ctx.rc0[0], c_ - ctx.rc0[1]
    ok = (r_ >= 0) & (r_ < ctx.shape[0]) & (c_ >= 0) & (c_ < ctx.shape[1])
    top = np.full(ctx.shape[0] * ctx.shape[1], -np.inf)
    np.maximum.at(top, r_[ok] * ctx.shape[1] + c_[ok], hag[ok])
    top[~np.isfinite(top)] = 0.0
    chm = lidar.finish_chm(top.reshape(ctx.shape).astype(np.float32), ccell)
    p = ctx.params
    if p["segments"] == "given":
        lab, table = _given_segment(chm, ccell)
    else:
        lab, table = crowns_mod.segment(chm, ccell, float(p["min_tree_height_m"]), float(p["min_crown_area_m2"]),
                                        merge_drop_m=float(p.get("crown_merge_drop_m") or 0.0))
    info = {"units_drawn": int(ctx.n_units), "returns_drawn": int(len(rows)), "crowns_in_buffer": len(table)}
    if not table:
        return None, None, {**info, "failed": "no crown in the member's canopy height model"}
    seeds = np.array([[gbox[0] + (t["top_rc"][1] + ctx.rc0[1] + 0.5) * ccell,
                       gbox[1] + (t["top_rc"][0] + ctx.rc0[0] + 0.5) * ccell] for t in table])
    dist = np.hypot(*(seeds - ctx.seed_world).T)
    j = int(np.argmin(dist))
    info["seed_offset_m"] = round(float(dist[j]), 4)
    if dist[j] > MATCH_M:
        return None, None, {**info, "failed": f"no member crown seed within {MATCH_M:g} m of the full-data seed "
                                              f"(nearest {dist[j]:.2f} m)"}
    t = table[j]
    owner = np.zeros(len(X), np.int64)
    owner[ok] = lab[r_[ok], c_[ok]]
    owner[hag < 1.0] = 0
    P = X[owner == t["id"]]
    x, y = seeds[j]
    if p.get("stem_rule", "top") == "centroid" and len(P) >= 30:
        x, y = float(P[:, 0].mean() + ox), float(P[:, 1].mean() + oy)
    g = ctx.grid
    z = float(lidar.bilinear(ctx.dem, g["box"][0], g["box"][1], g["cell"], np.array([x]), np.array([y]))[0])
    ring = crowns_mod.outline(lab, t["id"], t["slice"], box, ccell)
    e = dict(ctx.entry)
    e.update({"x": round(x - ox, 3), "y": round(y - oy, 3), "z": round(z - ctx.origin[2], 3),
              "height": t["height"], "crown_area_m2": t["area_m2"], "crown_radius": t["radius_m"],
              "returns": int(len(P)), "outline": np.round(ring - [ox, oy], 2).tolist(),
              "seed": [round(float(seeds[j][0] - ox), 3), round(float(seeds[j][1] - oy), 3)]})
    info["returns"] = int(len(P))
    return e, P, info
