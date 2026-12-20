# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Arm M of `arborama uncertainty`: each member resamples the airborne returns around the tree, then rebuilds its
crown from them (docs/calibration/PREREGISTRATION.md, section 5). Also the intake of given tree segments.

1. Pulses. "Every pulse within 10 m of the tree's crown outline from the full-data build (the tree's own returns and
   its neighbours') is resampled with replacement, keeping every return of a pulse together. A pulse is identified
   by its GPS time; where GPS time is missing, single returns are resampled." Every pulse means every pulse the
   survey recorded there, not only those with a vegetation return: pulses that reached only the ground (or a roof,
   or anything else) are drawn too, so the number of vegetation pulses in a member is itself random. A pulse is
   within 10 m when any of its returns is. Returns with no GPS time (a point format without one, or a time of
   exactly 0, which files that do not fill the field carry) are resampled one by one. The strip variant resamples
   whole flight strips (point source ID) instead, each strip's returns within 10 m, on trees whose own returns come
   from 3 or more strips.
2. Rebuild. "From the resampled pulses the member rebuilds the local canopy height model, then re-runs crown
   outline, crown seed and segmentation inside that buffer." The canopy height model is built from the drawn
   vegetation returns on the scene's CHM grid (so the full data give back the scene's own CHM away from the
   buffer's edge), then arborama.crowns.segment runs with the scene's settings. The member's tree is the crown whose
   seed is nearest the full-data seed; if no seed lies within 5 m of it, the member fails.
3. Ground. Section 5 lists what a member rebuilds (the canopy height model, crown outline, crown seed,
   segmentation, and the estimators "height, overall crown radius, crown base, envelope and trunk position"); the
   ground model is not among them, so it is held fixed at the full-data build's, and the drawn ground returns
   change no height.
4. Given segments. "Where a track uses given tree segments (sections 7.2 and 7.3), the member resamples only the
   pulses in that segment and skips segmentation." A given segment is read from a file (load_given; the format is
   in docs/options.md, "Given segments"): either the tree's own points, or a mask that takes every return of the
   scene inside it. Returns the provider classed as ground (class 2) set the ground; every other return is the
   tree's. A member draws the segment's pulses, and its tree is every drawn non-ground return: no 1 m return floor,
   no 2 m canopy floor, no minimum crown size and no 5 m seed rule. Its canopy height model is built from those
   returns on the scene's CHM grid; the crown is every cell that holds a return above the ground (with the
   canopy height model's own pit filling), the seed its highest cell.

The growth-form guess is the full-data build's. The estimators of a normal build
(arborama.trees.procedural.make_spec) then run on the member's returns.
"""
from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable

import numpy as np
from scipy import ndimage

from . import crowns as crowns_mod
from . import lidar

BUFFER_M = 10.0
MATCH_M = 5.0
MIN_STRIPS = 3
GIVEN_SCHEMA = "arborama.given-segment/1"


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


WORK_ARRAYS = {"veg_xyz": "veg_xyz.npy", "veg_gps": "veg_gps.npy", "veg_psid": "veg_psid.npy",
               "other_xyz": "other_xyz.npy", "other_cls": "other_cls.npy", "other_gps": "other_gps.npy",
               "other_psid": "other_psid.npy", "crown_labels": "crown_labels.npy"}


def missing_work(w: Path) -> list[str]:
    """The work files arm M and given segments read that a scene built before Arborama 0.2 lacks."""
    return [n for n in WORK_ARRAYS.values() if not (Path(w) / n).exists()]


def work_arrays(w: Path) -> dict:
    """The scene's work arrays a member reads (memory-mapped): every return in the box, vegetation (veg_*, with
    its height above ground) and the rest (other_*, with its class), the full-data crown labels, the ground model
    and the grid."""
    w = Path(w)
    W = {k: np.load(w / n, mmap_mode="r") for k, n in WORK_ARRAYS.items()}
    W["veg_hag"] = np.load(w / "veg_attr.npy", mmap_mode="r")[:, 0]
    W["dem"] = np.load(w / "dem.npy")
    W["grid"] = json.loads((w / "grid.json").read_text())
    return W


@dataclass
class Context:
    entry: dict
    xyz: np.ndarray              # (n, 3) local frame, the returns that can be drawn
    hag: np.ndarray              # (n,) height above the (fixed) ground model; NaN for returns that give no height
    tree: np.ndarray             # (n,) bool: a return that can build canopy (vegetation; given: not ground)
    unit: np.ndarray             # (n,) resampling unit (0 .. n_units - 1)
    n_units: int
    unit_name: str               # "pulse" or "strip"
    box: tuple                   # local CHM box, world coordinates, on the scene's CHM grid
    rc0: tuple                   # (row, column) of the local box's first cell in the scene's CHM grid
    shape: tuple                 # the local CHM's shape
    origin: list
    seed_world: np.ndarray
    grid: dict
    ground: Callable             # ground height (local frame) at local x, y: the full-data ground model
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


def _local_box(grid: dict, bx) -> tuple:
    """The local CHM box (world), its first cell in the scene's CHM grid and its shape, for a local-frame box."""
    box, origin, ccell = grid["box"], grid["origin"], float(grid["chm_cell"])
    c0 = math.floor((bx[0] + origin[0] - box[0]) / ccell)
    r0 = math.floor((bx[1] + origin[1] - box[1]) / ccell)
    c1 = math.ceil((bx[2] + origin[0] - box[0]) / ccell)
    r1 = math.ceil((bx[3] + origin[1] - box[1]) / ccell)
    lbox = (box[0] + c0 * ccell, box[1] + r0 * ccell, box[0] + c1 * ccell, box[1] + r1 * ccell)
    return lbox, (r0, c0), (r1 - r0, c1 - c0)


def _scene_ground(grid: dict, dem) -> Callable:
    g, o = grid, grid["origin"]

    def ground(x, y):
        return lidar.bilinear(dem, g["box"][0], g["box"][1], g["cell"], np.asarray(x, float) + o[0],
                              np.asarray(y, float) + o[1]) - o[2]
    return ground


def _units(uid, unit, own, info) -> tuple[np.ndarray, bool, str]:
    eligible, reason = True, ""
    if unit == "strip":
        strips = np.unique(uid[own])
        info["strips_over_tree"] = int(len(strips))
        if len(strips) < MIN_STRIPS:
            eligible, reason = False, (f"the strip variant needs the tree's own returns from {MIN_STRIPS} or more "
                                       f"flight strips; they come from {len(strips)}")
    _, units = np.unique(uid, return_inverse=True)
    return units.ravel(), eligible, reason


def context(entry: dict, W: dict, params: dict, unit: str = "pulse", buffer_m: float = BUFFER_M) -> Context:
    """The returns a member of this tree can draw (own segments). W: work_arrays(). params: the scene's crown
    settings (min_tree_height_m, min_crown_area_m2, crown_merge_drop_m, stem_rule)."""
    grid = W["grid"]
    box, origin, ccell = grid["box"], grid["origin"], float(grid["chm_cell"])
    ring = np.asarray(entry.get("outline") or [], float)
    seed = np.asarray(entry.get("seed") or [entry["x"], entry["y"]], float)
    if len(ring) < 3:                       # no outline: a circle of the crown radius about the seed
        a = np.linspace(0, 2 * math.pi, 24, endpoint=False)
        ring = seed + float(entry.get("crown_radius") or 1.0) * np.c_[np.sin(a), np.cos(a)]
    m = buffer_m + 2 * ccell
    bx = (ring[:, 0].min() - m, ring[:, 1].min() - m, ring[:, 0].max() + m, ring[:, 1].max() + m)
    iv, io = _select(W["veg_xyz"], bx), _select(W["other_xyz"], bx)
    xyz = np.vstack([np.asarray(W["veg_xyz"][iv], np.float64), np.asarray(W["other_xyz"][io], np.float64)])
    nv = len(iv)
    veg = np.r_[np.ones(nv, bool), np.zeros(len(io), bool)]
    hag = np.r_[np.asarray(W["veg_hag"][iv], np.float64), np.full(len(io), np.nan)]
    gps = np.r_[np.asarray(W["veg_gps"][iv], np.float64), np.asarray(W["other_gps"][io], np.float64)]
    psid = np.r_[np.asarray(W["veg_psid"][iv]), np.asarray(W["other_psid"][io])].astype(np.int64)
    # the full-data crowns: owner of each vegetation return as the crowns stage set it
    lab = W["crown_labels"]
    r_, c_, ok = lidar.cell_index(xyz[:nv, 0] + origin[0], xyz[:nv, 1] + origin[1], box, ccell, lab.shape)
    owner = np.zeros(len(xyz), np.int64)
    owner[:nv][ok] = lab[r_[ok], c_[ok]]
    owner[:nv][hag[:nv] < 1.0] = 0
    own = owner == entry["id"]
    pid, no_gps = pulse_ids(gps)
    info = {"buffer_m": buffer_m, "returns_without_gps_time": no_gps}
    inb = ring_distance(xyz[:, 0], xyz[:, 1], ring) <= buffer_m
    uid = psid if unit == "strip" else pid
    # pulses: every return of a pulse that reaches the buffer; strips: each strip's returns in the buffer
    keep = np.isin(uid, np.unique(uid[inb])) if unit == "pulse" else inb
    xyz, hag, veg, uid, own = xyz[keep], hag[keep], veg[keep], uid[keep], own[keep]
    units, eligible, reason = _units(uid, unit, own, info)
    n_units = int(units.max() + 1) if len(units) else 0
    info.update({"returns": int(len(xyz)), "vegetation_returns": int(veg.sum()), "units": n_units,
                 "units_with_vegetation": int(len(np.unique(units[veg]))), "own_returns": int(own.sum())})
    lbox, rc0, shape = _local_box(grid, bx)
    return Context(entry=entry, xyz=xyz, hag=hag, tree=veg, unit=units, n_units=n_units, unit_name=unit, box=lbox,
                   rc0=rc0, shape=shape, origin=origin, seed_world=seed + np.asarray(origin[:2], float), grid=grid,
                   ground=_scene_ground(grid, W["dem"]), params={**params, "segments": "own"}, eligible=eligible,
                   reason=reason, info=info)


def _draw(ctx: Context, rng) -> np.ndarray:
    draw = rng.integers(0, ctx.n_units, ctx.n_units)
    cnt = np.bincount(draw, minlength=ctx.n_units)
    return np.repeat(np.arange(len(ctx.xyz)), cnt[ctx.unit])


def _chm(ctx: Context, X, hag):
    """(raw highest-return grid, canopy height model, row, column, in-box mask) of the returns X on the context's
    local box, indexed from the scene's grid (as the crowns stage did), so a return on a cell edge falls in the same
    cell as in the full-data build."""
    ccell = float(ctx.grid["chm_cell"])
    o = ctx.origin
    r_, c_, _ = lidar.cell_index(X[:, 0] + o[0], X[:, 1] + o[1], ctx.grid["box"], ccell, (1 << 40, 1 << 40))
    r_, c_ = r_ - ctx.rc0[0], c_ - ctx.rc0[1]
    ok = (r_ >= 0) & (r_ < ctx.shape[0]) & (c_ >= 0) & (c_ < ctx.shape[1])
    top = np.full(ctx.shape[0] * ctx.shape[1], -np.inf)
    np.maximum.at(top, r_[ok] * ctx.shape[1] + c_[ok], hag[ok])
    top[~np.isfinite(top)] = 0.0
    raw = np.maximum(top.reshape(ctx.shape), 0).astype(np.float32)
    return raw, lidar.finish_chm(raw, ccell), r_, c_, ok


def member_crown(ctx: Context, rng):
    """One draw: (entry, returns (local frame), info) for the member's tree, or (None, None, info) when the member
    fails (info['failed'] says why). rng.integers(0, n, n) draws the units."""
    if not ctx.eligible:
        return None, None, {"failed": ctx.reason}
    if ctx.n_units == 0:
        return None, None, {"failed": "no returns to draw"}
    rows = _draw(ctx, rng)
    if ctx.params["segments"] == "given":
        return _given_crown(ctx, rows)
    t = ctx.tree[rows]
    X, hag = ctx.xyz[rows][t], ctx.hag[rows][t]
    info = {"units_drawn": int(ctx.n_units), "returns_drawn": int(len(rows)),
            "vegetation_returns_drawn": int(len(X))}
    ccell = float(ctx.grid["chm_cell"])
    _, chm, r_, c_, ok = _chm(ctx, X, hag)
    p = ctx.params
    lab, table = crowns_mod.segment(chm, ccell, float(p["min_tree_height_m"]), float(p["min_crown_area_m2"]),
                                    merge_drop_m=float(p.get("crown_merge_drop_m") or 0.0))
    info["crowns_in_buffer"] = len(table)
    if not table:
        return None, None, {**info, "failed": "no crown in the member's canopy height model"}
    gbox, ox, oy = ctx.grid["box"], ctx.origin[0], ctx.origin[1]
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
    z = float(ctx.ground(np.array([x - ox]), np.array([y - oy]))[0])
    ring = crowns_mod.outline(lab, t["id"], t["slice"], ctx.box, ccell)
    e = dict(ctx.entry)
    e.update({"x": round(x - ox, 3), "y": round(y - oy, 3), "z": round(z, 3),
              "height": t["height"], "crown_area_m2": t["area_m2"], "crown_radius": t["radius_m"],
              "returns": int(len(P)), "outline": np.round(ring - [ox, oy], 2).tolist(),
              "seed": [round(float(seeds[j][0] - ox), 3), round(float(seeds[j][1] - oy), 3)]})
    info["returns"] = int(len(P))
    return e, P, info


# ------------------------------------------------------------------ given segments

@dataclass
class Segment:
    key: str
    xyz: np.ndarray              # (n, 3) local frame: every return of the segment, ground included
    ground_ret: np.ndarray       # (n,) bool: a return the provider classed as ground (class 2)
    gps: np.ndarray
    psid: np.ndarray
    ground: Callable             # ground height (local frame) at local x, y
    source: dict


def _sha256(p: Path) -> str:
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def given_files(d) -> list[Path]:
    d = Path(d)
    if not d.is_dir():
        raise ValueError(f"--given {d}: not a folder of given segments (<key>.npz, one a tree)")
    fs = sorted(p for p in d.glob("*.npz") if not p.name.startswith("."))
    if not fs:
        raise ValueError(f"--given {d}: no <key>.npz files")
    return fs


def given_fingerprint(files) -> str:
    h = hashlib.sha256()
    for p in files:
        h.update(f"{Path(p).name}:{_sha256(p)}\n".encode())
    return h.hexdigest()[:16]


def _provider_ground(G: np.ndarray, grid: dict, origin) -> Callable:
    """The ground under a given segment from the provider's ground returns G (world x, y, z): the build's ground
    rule (lidar.ground_grid, at the scene's DEM cell) on their box."""
    cell = float(grid["cell"])
    b = (G[:, 0].min() - cell, G[:, 1].min() - cell, G[:, 0].max() + cell, G[:, 1].max() + cell)
    dem, _ = lidar.ground_grid(G[:, 0], G[:, 1], G[:, 2], b, cell)

    def ground(x, y):
        return lidar.bilinear(dem, b[0], b[1], cell, np.asarray(x, float) + origin[0],
                              np.asarray(y, float) + origin[1]) - origin[2]
    return ground


def load_given(path, W: dict) -> Segment:
    """One given segment (docs/options.md, "Given segments"). path: <key>.npz with either

    points  xyz (n, 3) world coordinates in the scene's CRS (metres): every return of the tree's segment;
            optional gps (n,) GPS time (NaN or 0 where missing), psid (n,) point source ID, cls (n,) class.
            Returns of class 2 are the provider's ground. Optional ground_xyz (m, 3): more provider ground returns
            (held fixed, never drawn). The ground model is built from the provider ground, or is the scene's when
            there is none.
    mask    ring (k, 2) world polygon, or mask (ny, nx) bool, row 0 south, with mask_origin (x0, y0), the world
            position of its south-west corner, and mask_cell (m). The segment is every return of the scene inside
            the mask; class 2 returns are ground, and the ground model is the scene's (built from the provider's
            class 2 returns).

    W: work_arrays() of the scene (its grid always; its returns for a mask)."""
    from .trees.procedural import points_in_ring
    path = Path(path)
    grid = W["grid"]
    o = grid["origin"]
    src = {"file": path.name, "sha256": _sha256(path)}
    with np.load(path, allow_pickle=False) as z:
        d = {k: np.asarray(z[k]) for k in z.files}
    if "xyz" in d:
        X = np.asarray(d["xyz"], np.float64).reshape(-1, 3)
        n = len(X)
        cls = np.asarray(d["cls"]).astype(np.int64) if "cls" in d else np.zeros(n, np.int64)
        gps = np.asarray(d["gps"], np.float64) if "gps" in d else np.full(n, np.nan)
        psid = np.asarray(d["psid"]).astype(np.int64) if "psid" in d else np.zeros(n, np.int64)
        gr = cls == lidar.GROUND
        G = X[gr]
        if "ground_xyz" in d:
            G = np.vstack([G, np.asarray(d["ground_xyz"], np.float64).reshape(-1, 3)])
        ground = _provider_ground(G, grid, o) if len(G) >= 3 else _scene_ground(grid, W["dem"])
        src.update({"form": "points", "ground": "the provider's ground returns" if len(G) >= 3 else
                    "the scene's ground model (the segment has no ground returns)", "ground_returns": int(len(G))})
        xyz = X - np.asarray(o, float)
    elif "ring" in d or "mask" in d:
        if "ring" in d:
            ring = np.asarray(d["ring"], np.float64).reshape(-1, 2)
            wb = (*ring.min(0), *ring.max(0))
        else:
            M = np.asarray(d["mask"]).astype(bool)
            x0, y0 = (float(v) for v in np.asarray(d["mask_origin"], float).ravel()[:2])
            cell = float(np.asarray(d["mask_cell"]).ravel()[0])
            wb = (x0, y0, x0 + M.shape[1] * cell, y0 + M.shape[0] * cell)
        bx = (wb[0] - o[0], wb[1] - o[1], wb[2] - o[0], wb[3] - o[1])
        iv, io = _select(W["veg_xyz"], bx), _select(W["other_xyz"], bx)
        V = np.vstack([np.asarray(W["veg_xyz"][iv], np.float64), np.asarray(W["other_xyz"][io], np.float64)])
        cls = np.r_[np.full(len(iv), -1), np.asarray(W["other_cls"][io]).astype(np.int64)]
        gps = np.r_[np.asarray(W["veg_gps"][iv], np.float64), np.asarray(W["other_gps"][io], np.float64)]
        psid = np.r_[np.asarray(W["veg_psid"][iv]), np.asarray(W["other_psid"][io])].astype(np.int64)
        wx, wy = V[:, 0] + o[0], V[:, 1] + o[1]
        if "ring" in d:
            inside = points_in_ring(wx, wy, ring)
            src["form"] = "mask (polygon)"
        else:
            r, c, ok = lidar.cell_index(wx, wy, wb, cell, M.shape)
            inside = np.zeros(len(V), bool)
            inside[ok] = M[r[ok], c[ok]]
            src["form"] = f"mask (raster, {cell:g} m)"
        xyz, cls, gps, psid = V[inside], cls[inside], gps[inside], psid[inside]
        gr = cls == lidar.GROUND
        ground = _scene_ground(grid, W["dem"])
        src["ground"] = "the scene's ground model (from the provider's class 2 returns)"
    else:
        raise ValueError(f"{path.name}: a given segment holds xyz (the tree's points) or ring / mask (a mask); "
                         f"it has {sorted(d)}")
    src.update({"returns": int(len(xyz)), "ground_returns_in_segment": int(gr.sum())})
    return Segment(key=path.stem, xyz=xyz, ground_ret=gr, gps=gps, psid=psid, ground=ground, source=src)


def given_context(seg: Segment, entry: dict | None, grid: dict, params: dict, unit: str = "pulse") -> Context:
    """The returns a member of a given segment draws: the segment's pulses (or strips), and only those."""
    xyz = seg.xyz
    tree = ~seg.ground_ret
    hag = np.full(len(xyz), np.nan)
    if tree.any():
        hag[tree] = xyz[tree, 2] - seg.ground(xyz[tree, 0], xyz[tree, 1])
    pid, no_gps = pulse_ids(seg.gps)
    info = {"returns_without_gps_time": no_gps, "segment": seg.source}
    uid = seg.psid if unit == "strip" else pid
    units, eligible, reason = _units(uid, unit, tree, info)
    n_units = int(units.max() + 1) if len(units) else 0
    info.update({"returns": int(len(xyz)), "tree_returns": int(tree.sum()), "units": n_units})
    if len(xyz):
        c = 2 * float(grid["chm_cell"])
        bx = (xyz[:, 0].min() - c, xyz[:, 1].min() - c, xyz[:, 0].max() + c, xyz[:, 1].max() + c)
    else:
        bx = (0.0, 0.0, 1.0, 1.0)
    lbox, rc0, shape = _local_box(grid, bx)
    e = entry or {"key": seg.key}
    seed = np.asarray(e.get("seed") or [e.get("x", 0.0), e.get("y", 0.0)], float)
    return Context(entry=e, xyz=xyz, hag=hag, tree=tree, unit=units, n_units=n_units, unit_name=unit, box=lbox,
                   rc0=rc0, shape=shape, origin=grid["origin"], seed_world=seed + np.asarray(grid["origin"][:2]),
                   grid=grid, ground=seg.ground, params={**params, "segments": "given"}, eligible=eligible,
                   reason=reason, info=info)


def _given_crown(ctx: Context, rows):
    """The member's tree from a given segment: every drawn non-ground return, no segmentation."""
    t = ctx.tree[rows]
    X, hag = ctx.xyz[rows][t], ctx.hag[rows][t]
    info = {"units_drawn": int(ctx.n_units), "returns_drawn": int(len(rows)), "returns": int(len(X))}
    if not len(X):
        return None, None, {**info, "failed": "the draw holds no return of the tree (only ground returns)"}
    ccell = float(ctx.grid["chm_cell"])
    raw, chm, _, _, _ = _chm(ctx, X, hag)
    # the crown: every cell holding a return above the ground, plus the canopy height model's pit filling
    # (lidar.finish_chm: an empty cell beside a cell over 2 m is a pit between returns, not a gap)
    crown = (raw > 0) | ((raw == 0) & (ndimage.maximum_filter(raw, size=3) > 2.0))
    if not crown.any():
        return None, None, {**info, "failed": "no return of the tree lies above the ground"}
    top = np.unravel_index(int(np.argmax(np.where(crown, chm, -np.inf))), chm.shape)
    rr, cc = np.nonzero(crown)
    area = float(crown.sum() * ccell * ccell)
    sl = [int(rr.min()), int(rr.max()) + 1, int(cc.min()), int(cc.max()) + 1]
    ring = crowns_mod.outline(crown.astype(np.int32), 1, sl, ctx.box, ccell)
    gbox, ox, oy = ctx.grid["box"], ctx.origin[0], ctx.origin[1]
    sx = gbox[0] + (top[1] + ctx.rc0[1] + 0.5) * ccell
    sy = gbox[1] + (top[0] + ctx.rc0[0] + 0.5) * ccell
    x, y = sx, sy
    basis = ("crown seed (highest point of the given segment's canopy height model); the real stem may stand "
             "elsewhere under the crown")
    if ctx.params.get("stem_rule", "top") == "centroid" and len(X) >= 30:
        x, y = float(X[:, 0].mean() + ox), float(X[:, 1].mean() + oy)
        basis = "centroid of the given segment's returns; the real stem may stand elsewhere under the crown"
    z = float(ctx.ground(np.array([x - ox]), np.array([y - oy]))[0])
    e = dict(ctx.entry)
    e.update({"x": round(x - ox, 3), "y": round(y - oy, 3), "z": round(z, 3),
              "height": round(float(chm[top]), 2), "crown_area_m2": round(area, 2),
              "crown_radius": round(math.sqrt(area / math.pi), 2), "returns": int(len(X)),
              "outline": np.round(ring - [ox, oy], 2).tolist(),
              "seed": [round(sx - ox, 3), round(sy - oy, 3)], "position_basis": basis})
    return e, X, info


class _All:
    """A 'draw' that takes every unit exactly once: the full data."""
    def integers(self, lo, hi, n):
        return np.arange(n)


def given_entry(seg: Segment, grid: dict, params: dict) -> tuple[dict, np.ndarray]:
    """The full-data build of a given segment: (crown entry, the tree's returns), as the crowns stage would write
    them for a crown (with a growth-form guess); raises ValueError when the segment holds no tree."""
    ctx = given_context(seg, None, grid, params)
    if ctx.n_units == 0:
        raise ValueError(f"given segment {seg.source['file']}: no returns")
    e, P, info = _given_crown(ctx, _draw(ctx, _All()))
    if e is None:
        raise ValueError(f"given segment {seg.source['file']}: {info['failed']}")
    rel = np.c_[P[:, 0] - e["x"], P[:, 1] - e["y"], P[:, 2] - seg.ground(P[:, 0], P[:, 1])]  # as the crowns stage
    form, fbasis = crowns_mod.growth_form(rel, e["height"], e["crown_radius"])
    e.update({"id": None, "key": seg.key, "form": form, "form_basis": fbasis, "photo_colour": None,
              "given_segment": seg.source})
    return e, P
