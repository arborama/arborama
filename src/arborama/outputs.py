# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Terrain, buildings, the scene manifest and the credits."""
from __future__ import annotations

import csv
import io
import json
import time
from pathlib import Path

import numpy as np
from scipy import ndimage

from . import __version__
from .build import _write_json, read_grid, read_ortho
from .config import render_when
from .stages import Stage

TILE_M = 160.0
SCHEMA_MANIFEST = "arborama.scene-manifest/1"


def _pack(path) -> int:
    import os
    if os.environ.get("ARBORAMA_PACK", "1") == "0":
        return path.stat().st_size
    from .trees.glbpack import pack
    return pack(str(path))["after"]


def repack(scene, workers: int = 4, log=print) -> dict:
    """Quantise every GLB of a built scene in place (arborama.trees.glbpack); already packed files are skipped."""
    from concurrent.futures import ProcessPoolExecutor
    from .trees.glbpack import pack
    out = scene.path("out", "x").parent
    files = sorted(str(p) for p in out.rglob("*.glb"))
    before = after = 0
    with ProcessPoolExecutor(max_workers=workers) as ex:
        for k, r in enumerate(ex.map(pack, files, chunksize=64), 1):
            before += r["before"]
            after += r["after"]
            if k % 2000 == 0:
                log(f"[repack] {k}/{len(files)}")
    log(f"[repack] {len(files)} files: {before / 1e9:.2f} GB -> {after / 1e9:.2f} GB")
    m = out / "manifest.json"
    if m.exists():
        import json
        doc = json.loads(m.read_text())
        for t in doc["trees"]:
            f = out / t["model"]
            if f.exists():
                t["bytes"] = f.stat().st_size
        _write_json(m, doc)
    return {"files": len(files), "before": before, "after": after}


# ------------------------------------------------------------------ terrain

def grid_normals(h: np.ndarray, cell: float) -> np.ndarray:
    gy, gx = np.gradient(h.astype(np.float64), cell)
    n = np.dstack([-gx, -gy, np.ones_like(h, dtype=np.float64)])
    return (n / np.linalg.norm(n, axis=2, keepdims=True)).astype(np.float32)


def heightfield_mesh(h: np.ndarray, x0: float, y0: float, cell: float, skirt: float = 2.0):
    """Vertices at cell centres (row 0 south), two triangles a cell, and a skirt hanging `skirt` m below the
    edge so tiles never show a crack. Returns verts (n,3), normals, uvs (0..1 over the tile), tris."""
    ny, nx = h.shape
    yy, xx = np.mgrid[0:ny, 0:nx]
    V = np.c_[x0 + (xx.ravel() + 0.5) * cell, y0 + (yy.ravel() + 0.5) * cell, h.ravel()].astype(np.float32)
    N = grid_normals(h, cell).reshape(-1, 3)
    U = np.c_[(xx.ravel() + 0.5) / nx, (yy.ravel() + 0.5) / ny].astype(np.float32)
    i = (yy[:-1, :-1] * nx + xx[:-1, :-1]).ravel()
    T = np.r_[np.c_[i, i + 1, i + nx + 1], np.c_[i, i + nx + 1, i + nx]].astype(np.uint32)
    ring = np.r_[np.arange(nx), (np.arange(1, ny) * nx + nx - 1), (ny - 1) * nx + np.arange(nx - 2, -1, -1),
                 np.arange(ny - 2, 0, -1) * nx]
    base = len(V)
    Vs = V[ring].copy()
    Vs[:, 2] -= skirt
    V = np.r_[V, Vs]
    N = np.r_[N, N[ring]]
    U = np.r_[U, U[ring]]
    k = len(ring)
    a = ring
    b = np.roll(ring, -1)
    sa = base + np.arange(k)
    sb = base + np.roll(np.arange(k), -1)
    T = np.r_[T, np.c_[a, sa, sb], np.c_[a, sb, b]].astype(np.uint32)
    return V, N, U, T


def stage_terrain(scene, force=False, log=print):
    from PIL import Image
    from .trees import gltf
    w = scene.path("work", "x").parent
    st = Stage(scene, "terrain", [w / "dem.npy", w / "ortho.tif"], {"tile_m": TILE_M}, force, log)
    out_dir = scene.path("out", "terrain", "x").parent
    if st.done():
        return
    grid = read_grid(scene)
    box, origin, cell = grid["box"], grid["origin"], grid["cell"]
    dem = np.load(w / "dem.npy") - origin[2]
    rgb, obox, ocell = read_ortho(scene)
    Image.fromarray(rgb[::-1]).save(out_dir / "drape.jpg", quality=90)
    np.save(out_dir / "dem_local.npy", dem.astype(np.float32))
    ny, nx = dem.shape
    step = int(TILE_M / cell)
    tiles = []
    vcell = 1.0                      # viewer mesh: 1 m vertices; Blender reads dem_local.npy at full detail
    for r0 in range(0, ny, step):
        for c0 in range(0, nx, step):
            sub = dem[r0:min(ny, r0 + step + 1), c0:min(nx, c0 + step + 1)]
            k = int(round(vcell / cell))
            hs = sub[::k, ::k]
            tx0 = box[0] - origin[0] + c0 * cell + (cell * k - cell) / 2
            ty0 = box[1] - origin[1] + r0 * cell + (cell * k - cell) / 2
            V, N, U, T = heightfield_mesh(hs, tx0, ty0, cell * k)
            # texture: the drape under this tile
            wx0, wy0 = box[0] + c0 * cell, box[1] + r0 * cell
            wx1, wy1 = wx0 + sub.shape[1] * cell, wy0 + sub.shape[0] * cell
            oc0, oc1 = int((wx0 - obox[0]) / ocell), int((wx1 - obox[0]) / ocell)
            or0, or1 = int((wy0 - obox[1]) / ocell), int((wy1 - obox[1]) / ocell)
            img = Image.fromarray(rgb[max(or0, 0):or1, max(oc0, 0):oc1][::-1]).resize((1024, 1024), Image.LANCZOS)
            buf = io.BytesIO()
            img.save(buf, "JPEG", quality=85)
            g = gltf.GLB()
            t = g.image_bytes(buf.getvalue(), "drape")
            m = g.material("ground", t, rough=0.95)
            # UVs: glTF v runs down the image; our grid is row 0 south, so v = 1 - y
            Ug = np.c_[U[:, 0], 1 - U[:, 1]]
            me = g.mesh("terrain", gltf.to_gltf(V), gltf.to_gltf(N), Ug, T, m)
            name = f"tile_{r0 // step}_{c0 // step}.glb"
            g.save(str(out_dir / name), [g.node("terrain", me)],
                   extras={"evidence": {"shape": "measured", "colour": "measured"},
                           "basis": "ground returns of the LiDAR (1 m mesh); orthophoto drape"})
            size = _pack(out_dir / name)
            tiles.append({"file": f"terrain/{name}", "bytes": size,
                          "box": [round(float(V[:, 0].min()), 2), round(float(V[:, 1].min()), 2),
                                  round(float(V[:, 0].max()), 2), round(float(V[:, 1].max()), 2)]})
    info = {"tiles": tiles, "dem": "terrain/dem_local.npy", "dem_cell": cell,
            "dem_x0": box[0] - origin[0], "dem_y0": box[1] - origin[1], "drape": "terrain/drape.jpg",
            "drape_box": [obox[0] - origin[0], obox[1] - origin[1], obox[2] - origin[0], obox[3] - origin[1]],
            "evidence": {"shape": "measured", "shape_basis": "mean height of the LiDAR's ground returns per "
                         f"{cell} m cell; gaps under buildings and dense canopy filled by smoothing (estimated)",
                         "colour": "measured", "colour_basis": "orthophoto draped from above (shadows and the tops "
                         "of trees are baked into it)"}}
    _write_json(out_dir / "terrain.json", info)
    st.finish([out_dir / "terrain.json"], tiles=len(tiles))


# ------------------------------------------------------------------ buildings

def roof_mesh(have, roof, ground, x0, y0, cell):
    """A 2.5D building mesh from a roof-height grid: the roof as a heightfield over the building cells with shared
    corners (each corner at the mean height of the building cells round it, so pitched roofs come out sloped and
    flat roofs flat), and vertical walls round every building edge down to the ground. Grids row 0 south.
    Returns verts (n,3), tris (m,3), kind (n,) 0 roof / 1 wall."""
    ny, nx = have.shape
    H = np.where(have, roof, 0.0)
    W = have.astype(float)
    S = np.zeros((ny + 1, nx + 1))
    N = np.zeros((ny + 1, nx + 1))
    for dr in (0, 1):
        for dc in (0, 1):
            S[dr:dr + ny, dc:dc + nx] += H
            N[dr:dr + ny, dc:dc + nx] += W
    used = N > 0
    cz = np.where(used, S / np.maximum(N, 1), 0.0)
    vid = np.full(used.shape, -1, np.int64)
    vid[used] = np.arange(int(used.sum()))
    rr, cc = np.nonzero(used)
    V = [np.c_[x0 + cc * cell, y0 + rr * cell, cz[rr, cc]]]
    kind = [np.zeros(len(rr), np.int8)]
    br, bc = np.nonzero(have)
    a, b, c, d = vid[br, bc], vid[br, bc + 1], vid[br + 1, bc + 1], vid[br + 1, bc]
    T = [np.c_[a, b, c], np.c_[a, c, d]]
    n0 = len(rr)
    # walls: edges between a building cell and a non-building cell (or the grid edge)
    pad = np.pad(have, 1, constant_values=False)
    gpad = np.pad(ground, 1, mode="edge")
    walls = []
    for dr, dc, ca, cb in ((0, 1, (0, 1), (1, 1)), (0, -1, (1, 0), (0, 0)), (1, 0, (1, 1), (1, 0)),
                           (-1, 0, (0, 0), (0, 1))):
        m = have & ~pad[1 + dr:1 + dr + ny, 1 + dc:1 + dc + nx]
        r_, c_ = np.nonzero(m)
        if not len(r_):
            continue
        g = np.minimum(gpad[1 + r_ + dr, 1 + c_ + dc], ground[r_, c_])
        pa = np.c_[r_ + ca[0], c_ + ca[1]]
        pb = np.c_[r_ + cb[0], c_ + cb[1]]
        walls.append((pa, pb, g))
    off = n0
    for pa, pb, g in walls:
        k = len(pa)
        ta = np.c_[x0 + pa[:, 1] * cell, y0 + pa[:, 0] * cell, cz[pa[:, 0], pa[:, 1]]]
        tb = np.c_[x0 + pb[:, 1] * cell, y0 + pb[:, 0] * cell, cz[pb[:, 0], pb[:, 1]]]
        ba = ta.copy()
        bb = tb.copy()
        ba[:, 2] = np.minimum(g, ta[:, 2])
        bb[:, 2] = np.minimum(g, tb[:, 2])
        V.append(np.r_[ta, tb, bb, ba])
        kind.append(np.ones(4 * k, np.int8))
        q = off + np.arange(k)
        T += [np.c_[q, q + k, q + 2 * k], np.c_[q, q + 2 * k, q + 3 * k]]
        off += 4 * k
    return np.concatenate(V).astype(np.float32), np.concatenate(T).astype(np.uint32), np.concatenate(kind)


def stage_buildings(scene, force=False, log=print, min_area_m2: float = 12.0, cell_out: float = 1.0):
    from .trees import gltf
    w = scene.path("work", "x").parent
    # "colour_xy": 2, the photo-colour lookup in float64 (Arborama 0.2); part of the key, so 0.1 scenes rebuild
    st = Stage(scene, "buildings", [w / "bld.npy", w / "dem.npy", w / "ortho.tif"],
               {"min_area": min_area_m2, "cell": cell_out, "colour_xy": 2}, force, log)
    out_dir = scene.path("out", "buildings", "x").parent
    if st.done():
        return
    grid = read_grid(scene)
    box, origin, cell = grid["box"], grid["origin"], grid["cell"]
    bld = np.load(w / "bld.npy")
    dem = np.load(w / "dem.npy")
    have = np.isfinite(bld) & (bld - dem > 2.0)
    have = ndimage.binary_opening(ndimage.binary_closing(have, iterations=1) | have, iterations=1)
    lab, n = ndimage.label(have)
    area = np.bincount(lab.ravel(), minlength=n + 1) * cell * cell
    keep = area >= min_area_m2
    keep[0] = False
    have = keep[lab]
    # roof height: 3 x 3 median within the building (cells outside take their nearest building cell's height
    # first, so an edge is not pulled down by the ground)
    src = np.where(have & np.isfinite(bld), bld, np.nan)
    if np.isfinite(src).any():
        _, (iy, ix) = ndimage.distance_transform_edt(~np.isfinite(src), return_indices=True)
        roof = ndimage.median_filter(src[iy, ix], size=3)
    else:
        roof = dem + 3.0
    # to the output cell: a cell is building when at least half its fine cells are; its roof is their highest
    k = max(1, int(round(cell_out / cell)))
    ny, nx = (have.shape[0] // k) * k, (have.shape[1] // k) * k
    hv = have[:ny, :nx].reshape(ny // k, k, nx // k, k)
    rf = np.where(have, roof, -np.inf)[:ny, :nx].reshape(ny // k, k, nx // k, k)
    have2 = hv.mean(axis=(1, 3)) >= 0.5
    roof2 = rf.max(axis=(1, 3))
    gr2 = dem[:ny, :nx].reshape(ny // k, k, nx // k, k).mean(axis=(1, 3))
    have2 &= np.isfinite(roof2)
    roof2 = np.where(have2, roof2, gr2)
    V, T, kind = roof_mesh(have2, roof2 - origin[2], gr2 - origin[2], box[0] - origin[0], box[1] - origin[1],
                           cell * k)
    rgb, obox, ocell = read_ortho(scene)
    info = {"buildings": int(keep.sum()), "cells": int(have2.sum()), "cell_m": cell * k,
            "evidence": {"roof": "measured", "roof_basis": f"highest building-class LiDAR return per {cell} m cell "
                         f"(3 x 3 median within the building), gridded at {cell * k} m with shared corners",
                         "walls": "guessed",
                         "walls_basis": "vertical walls from each roof edge down to the ground",
                         "colour": "measured", "colour_basis": "orthophoto colour under each roof corner (walls: a "
                         "lighter copy of the roof colour, guessed)"}}
    if len(T):
        # world coordinates in float64: V is float32, and float32 plus an integer origin stays float32 in NumPy 2,
        # which at national grid coordinates puts a corner up to half a metre off and on the wrong photo pixel
        vx, vy = V[:, 0].astype(np.float64) + origin[0], V[:, 1].astype(np.float64) + origin[1]
        orr = np.clip(((vy - obox[1]) / ocell).astype(int), 0, rgb.shape[0] - 1)
        occ = np.clip(((vx - obox[0]) / ocell).astype(int), 0, rgb.shape[1] - 1)
        C = ndimage.uniform_filter(rgb.astype(np.float32), size=(5, 5, 1))[orr, occ] / 255
        C[kind == 1] = np.clip(C[kind == 1] * 0.85 + 0.08, 0, 1)
        np.savez_compressed(out_dir / "buildings.npz", verts=V, tris=T, colors=C.astype(np.float16))
        fn = np.cross(V[T[:, 1]] - V[T[:, 0]], V[T[:, 2]] - V[T[:, 0]])
        N = np.zeros_like(V)
        for q in range(3):
            np.add.at(N, T[:, q], fn)
        N /= np.maximum(np.linalg.norm(N, axis=1, keepdims=True), 1e-9)
        g = gltf.GLB()
        m = g.material("building", None, rough=0.85)
        me = g.mesh("buildings", gltf.to_gltf(V), gltf.to_gltf(N), None, T, m, colors=C)
        g.save(str(out_dir / "buildings.glb"), [g.node("buildings", me)], extras=info["evidence"])
        info["bytes"] = _pack(out_dir / "buildings.glb")
        info["file"] = "buildings/buildings.glb"
        info["npz"] = "buildings/buildings.npz"
    _write_json(out_dir / "buildings.json", info)
    st.finish([out_dir / "buildings.json"], buildings=info["buildings"])


# ------------------------------------------------------------------ manifest and credits

def grid_convergence(crs: str, lon: float, lat: float) -> float:
    """Grid bearing of true north at (lon, lat), degrees, positive when true north lies clockwise of grid north."""
    from pyproj import CRS, Proj
    p = Proj(CRS.from_user_input(crs))
    return -float(p.get_factors(lon, lat).meridian_convergence)


def stage_manifest(scene, force=False, log=print):
    w = scene.path("work", "x").parent
    out = scene.path("out", "x").parent
    st = Stage(scene, "manifest", [w / "crowns.json", w / "trees_run.json", out / "terrain" / "terrain.json",
                                   out / "buildings" / "buildings.json"], {"v": __version__, "t": time.time()},
               True, log)
    grid = read_grid(scene)
    crowns = json.loads((w / "crowns.json").read_text())["crowns"]
    lon, lat = scene.centre_lonlat()
    trees, rows = [], []
    for c in crowns:
        d = out / "trees" / c["key"]
        if not (d / "evidence.json").exists():
            continue
        ev = json.loads((d / "evidence.json").read_text())
        stt = json.loads((d / "stats.json").read_text())
        s = ev["summary"]
        trees.append({"key": c["key"], "x": c["x"], "y": c["y"], "z": c["z"],
                      "height": round(float(stt.get("height_target_m") or c["height"]), 2),
                      "crown_radius": round(float(c["crown_radius"]), 2), "form": c["form"], "class": "lidar_crown",
                      "photo_colour": c.get("photo_colour"), "model": f"trees/{c['key']}/lod0.glb",
                      "bytes": stt.get("glb_bytes"), "triangles": (stt.get("triangles") or {}).get("total"),
                      "evidence": s, "checks": ev.get("checks")})
        rows.append({"key": c["key"], **{k: v for k, v in s.items() if k != "how_we_know"}})
    terrain = json.loads((out / "terrain" / "terrain.json").read_text())
    blds = json.loads((out / "buildings" / "buildings.json").read_text())
    srcs = json.loads(scene.path("sources.json").read_text())["sources"]
    m = {"schema": SCHEMA_MANIFEST, "generator": f"arborama {__version__}", "scene": scene.name, "title": scene.title,
         "crs": scene.crs, "origin": grid["origin"], "frame": "x grid east, y grid north, z up, metres from origin",
         "centre_lonlat": [round(lon, 6), round(lat, 6)],
         "grid_convergence_deg": round(grid_convergence(scene.crs, lon, lat), 4),
         "timezone": scene.timezone, "render_when": render_when(scene), "bbox_local": [round(v, 2) for v in _local_bbox(scene, grid["origin"])],
         "terrain": terrain, "buildings": blds, "trees": trees,
         "sources": [{k: s[k] for k in ("role", "title", "licence", "licence_url", "attribution", "captured")}
                     for s in srcs],
         "textures": _textures(out / "trees"),
         "evidence_labels": {"measured": "read directly from a source dataset (LiDAR returns, the photo)",
                             "estimated": "computed from measured data by a stated method (allometry, a fit)",
                             "guessed": "a default, a template or a growth model's choice; not measured"},
         "not_an_inventory": "Scene for visualisation. Trees are segmented from LiDAR by a rules-based method and "
                             "their branches and leaves are drawn by a growth model; this is not a tree inventory."}
    _write_json(out / "manifest.json", m)
    with open(out / "evidence.csv", "w", newline="") as f:
        cols = sorted({k for r in rows for k in r})
        wr = csv.DictWriter(f, fieldnames=["key"] + [c for c in cols if c != "key"])
        wr.writeheader()
        wr.writerows(rows)
    st.finish([out / "manifest.json", out / "evidence.csv"], trees=len(trees))


def _local_bbox(scene, origin):
    x0, y0, x1, y1 = scene.bbox_working()
    return [x0 - origin[0], y0 - origin[1], x1 - origin[0], y1 - origin[1]]


def _textures(trees_dir: Path) -> list:
    from . import library
    return library.used(trees_dir)


def credit_warnings(scene) -> list[str]:
    """What is missing from a scene's credits (printed on stderr by `arborama credits`)."""
    out = []
    p = scene.path("sources.json")
    srcs = json.loads(p.read_text())["sources"] if p.exists() else []
    for s in srcs:
        if s.get("provider") == "linz" and s["role"] == "lidar" and "licensor not named" in s.get("notes", ""):
            out.append("the LiDAR credit does not name the survey's licensor: set [lidar] stac (`arborama find` "
                       "lists it) and run `arborama fetch` again")
    return out


def credits_text(scene) -> str:
    srcs = json.loads(scene.path("sources.json").read_text())["sources"]
    lines = [f"{scene.title}: made with Arborama {__version__}.", "", "Data:"]
    for s in srcs:
        lines.append(f"- {s['attribution']} ({s['licence']}, {s['licence_url']})"
                     + (f"; captured {s['captured']}" if s.get("captured") else ""))
    tex = _textures(scene.path("out", "trees", "x").parent)
    if tex:
        lines += ["", "Textures:"]
        for t in tex:
            lines.append(f"- {t.get('basis') or t.get('id')}" + (f" <{t['source']}>" if t.get("source") else ""))
    lines += ["", "Trees: segmented from the LiDAR's canopy height model (marker-controlled watershed) and grown by "
              "space colonisation (Runions, Lane and Prusinkiewicz 2007) inside each crown's own returns. "
              "Not a tree inventory."]
    return "\n".join(lines)
