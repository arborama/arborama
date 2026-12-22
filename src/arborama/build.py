# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The build: from the fetched LiDAR and orthophoto to every tree, the terrain, the buildings and the manifest.

Stages (each resumable, see arborama.stages):
  surfaces   ground (DEM), canopy height model and building heights from the classified LiDAR
  ortho      the orthophoto mosaicked over the scene
  crowns     crown segmentation, each crown's own returns, its crown-top colour, a growth-form guess
  trees      one model per crown (arborama.trees.procedural), in parallel
  terrain    terrain tiles with the photo drape, for Blender and the viewer
  buildings  buildings from the LiDAR's building class (roofs measured, walls guessed)
  manifest   manifest.json (arborama.scene-manifest/1) and evidence.csv

Coordinates. Outputs use a local frame: x east, y north (the working CRS's grid axes), z up, metres, origin at
`origin` in the manifest (working-CRS easting, northing and a height datum offset). Grid north differs from true
north by the CRS's meridian convergence at the scene centre, recorded as `grid_convergence_deg`.
"""
from __future__ import annotations

import json
import math
import os
import time
from pathlib import Path

import numpy as np

from . import crowns as crowns_mod
from . import lidar
from .stages import Stage

PAD_M = 25.0


def _box(scene, pad=PAD_M):
    x0, y0, x1, y1 = scene.bbox_working()
    return (x0 - pad, y0 - pad, x1 + pad, y1 + pad)


def _write_json(path: Path, obj):
    tmp = Path(str(path) + ".partial")
    tmp.write_text(json.dumps(obj, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o)))
    os.replace(tmp, path)


def read_grid(scene) -> dict:
    return json.loads(scene.path("work", "grid.json").read_text())


# ------------------------------------------------------------------ surfaces

def vegetation_classes(scene):
    """[lidar] vegetation_classes, else the provider's default: a tuple of classes, () (the survey has none:
    Arborama classifies) or "auto" (the survey's 3-5 if it has them, else Arborama classifies)."""
    v = scene.lidar.get("vegetation_classes")
    if v is None:
        from .providers import UnknownProvider, get
        try:
            v = get(scene.lidar.get("provider", "linz")).vegetation_classes
        except UnknownProvider:
            v = lidar.VEG
    if isinstance(v, str):
        if v.strip().lower() != "auto":
            raise ValueError(f'[lidar] vegetation_classes = "{v}": give a list of classes, [] or "auto"')
        return "auto"
    return tuple(int(c) for c in v)


def stage_surfaces(scene, force=False, log=print):
    box = _box(scene)
    files = lidar.laz_files(scene.path("raw", "lidar", "x").parent, scene.crs, scene.lidar.get("crs"), box=box)
    veg_classes = vegetation_classes(scene)
    keep = float(scene.lidar.get("keep_pulses", 1.0))      # < 1: thin by pulse (sparsity tests)
    if not files:
        raise RuntimeError("no LiDAR files: run `arborama fetch` first")
    cell = float(scene.build["dem_cell_m"])
    st = Stage(scene, "surfaces", [f[0] for f in files], {"cell": cell, "box": box, "veg": veg_classes,
                                                           "keep": keep, "classifier": 2,
                                                           "src_crs": scene.lidar.get("crs")}, force, log)
    # veg_gps.npy and veg_psid.npy (GPS time and flight strip of each vegetation return, in veg_xyz order) and the
    # other_*.npy arrays (every return in the box that is not a vegetation return: position, class, GPS time and
    # strip) are read only by `arborama uncertainty`: arm M resamples every pulse near a tree, ground-only pulses
    # included, and given segments drawn as masks take every return inside the mask
    out = [scene.path("work", n) for n in ("grid.json", "dem.npy", "chm.npy", "bld.npy", "veg_xyz.npy",
                                            "veg_attr.npy", "veg_gps.npy", "veg_psid.npy", "other_xyz.npy",
                                            "other_cls.npy", "other_gps.npy", "other_psid.npy")]
    if st.done():
        return
    st.status(f"reading ground returns from {len(files)} files")
    g = lidar.read_points(files, box, classes=(lidar.GROUND,), fields=("x", "y", "z", "gps", "psid"), keep=keep)
    if len(g["x"]) < 1000:
        inside = [f for f in files if not (f[1][2] < box[0] or f[1][0] > box[2] or f[1][3] < box[1] or f[1][1] > box[3])]
        if not inside:
            raise RuntimeError(f"none of the {len(files)} LiDAR files meets the scene's box in {scene.crs}: check the "
                               "scene's crs, or set [lidar] crs to the files' CRS")
        raise RuntimeError(f"almost no ground returns (class 2) in the box ({len(g['x'])} from {len(inside)} files): "
                           "is the LiDAR classified?")
    dem, have = lidar.ground_grid(g["x"], g["y"], g["z"], box, cell)
    origin = [math.floor(box[0] / 10) * 10, math.floor(box[1] / 10) * 10, math.floor(float(dem.min()))]
    other = []                     # (xyz local float32, class, GPS time, strip) of every non-vegetation return

    def _other(x, y, z, cls, gps, psid):
        other.append((np.c_[x - origin[0], y - origin[1], z - origin[2]].astype(np.float32),
                      np.asarray(cls, np.uint8), np.asarray(gps, np.float64), np.asarray(psid, np.uint16)))

    ground_other = (g["x"], g["y"], g["z"], np.full(len(g["x"]), lidar.GROUND), g["gps"], g["psid"])
    del g
    st.status("reading vegetation returns")
    if veg_classes == "auto":
        n = len(lidar.read_points(files, box, classes=lidar.VEG, fields=("x",), keep=keep)["x"])
        veg_classes = lidar.VEG if n >= 1000 else ()
        st.status(f"vegetation_classes auto: {n} returns in classes 3-5, so "
                  + ("the survey's own classes" if veg_classes else "Arborama's rule"))
    if veg_classes:
        v = lidar.read_points(files, box, classes=veg_classes, fields=("x", "y", "z", "cls", "rn", "gps", "psid"),
                              keep=keep)
        hag = v["z"] - lidar.bilinear(dem, box[0], box[1], cell, v["x"], v["y"])
        ok = (hag > 0.3) & (hag < 120)
        vegetation = f"the survey's own vegetation classes {list(veg_classes)}"
    else:
        v = lidar.read_points(files, box, classes=(0, 1), fields=("x", "y", "z", "cls", "rn", "nr", "gps", "psid"),
                              keep=keep)
        hag = v["z"] - lidar.bilinear(dem, box[0], box[1], cell, v["x"], v["y"])
        bxy = lidar.read_points(files, box, classes=(lidar.BUILDING,), fields=("x", "y"), keep=keep)
        ok = lidar.classify_vegetation(v["x"], v["y"], hag, v["cls"], v["rn"], v["nr"], box,
                                       building_xy=(bxy["x"], bxy["y"])) & (hag < 120)
        del bxy
        vegetation = ("Arborama's rule (lidar.classify_vegetation, 1.5 m clear of buildings): the survey has no "
                      "vegetation class")
    if not ok.any():
        raise RuntimeError(
            f"no vegetation returns in the box: the survey has no points in classes {list(veg_classes)}; if it has no "
            "vegetation class, set [lidar] vegetation_classes = [] (Arborama then classifies)" if veg_classes else
            "no vegetation returns in the box: Arborama's rule found no unclassified points above the ground that look "
            "like vegetation (is there any tree in the box?)")
    veg_read = tuple(veg_classes) if veg_classes else (0, 1)
    if lidar.GROUND not in veg_read:
        _other(*ground_other)
    del ground_other
    _other(v["x"][~ok], v["y"][~ok], v["z"][~ok], v["cls"][~ok], v["gps"][~ok], v["psid"][~ok])
    xyz = np.c_[v["x"][ok] - origin[0], v["y"][ok] - origin[1], v["z"][ok] - origin[2]].astype(np.float32)
    attr = np.c_[hag[ok].astype(np.float32), v["cls"][ok].astype(np.float32), v["rn"][ok].astype(np.float32)]
    chm = lidar.canopy_height_model(v["x"][ok], v["y"][ok], hag[ok], box, float(scene.build["chm_cell_m"]))
    gps, psid = v["gps"][ok].astype(np.float64), v["psid"][ok].astype(np.uint16)
    n_veg = int(ok.sum())
    del v
    st.status("reading building returns")
    b = lidar.read_points(files, box, classes=(lidar.BUILDING,), fields=("x", "y", "z", "gps", "psid"), keep=keep)
    bld = lidar.max_grid(b["x"], b["y"], b["z"], box, cell) if len(b["x"]) else np.full(dem.shape, np.nan, np.float32)
    n_bld = int(len(b["x"]))
    if lidar.BUILDING not in veg_read:
        _other(b["x"], b["y"], b["z"], np.full(len(b["x"]), lidar.BUILDING), b["gps"], b["psid"])
    del b
    st.status("reading the other returns (every class not read above)")
    rest = [c for c in range(256) if c not in (lidar.GROUND, lidar.BUILDING) + veg_read]
    o = lidar.read_points(files, box, classes=rest, fields=("x", "y", "z", "cls", "gps", "psid"), keep=keep)
    _other(o["x"], o["y"], o["z"], o["cls"], o["gps"], o["psid"])
    del o
    oxyz, ocls, ogps, opsid = (np.concatenate(a) for a in zip(*other))
    other.clear()
    np.save(out[1], dem)
    np.save(out[2], chm)
    np.save(out[3], bld)
    np.save(out[4], xyz)
    np.save(out[5], attr)
    np.save(out[6], gps)
    np.save(out[7], psid)
    np.save(out[8], oxyz)
    np.save(out[9], ocls)
    np.save(out[10], ogps)
    np.save(out[11], opsid)
    area = (box[2] - box[0]) * (box[3] - box[1])
    grid = {"box": box, "cell": cell, "chm_cell": float(scene.build["chm_cell_m"]), "origin": origin,
            "shape": list(dem.shape), "ground_cover_share": round(float(have.mean()), 3),
            "veg_returns": n_veg, "building_returns": n_bld, "vegetation": vegetation, "keep_pulses": keep, "veg_density_pts_m2": round(n_veg / area, 2)}
    _write_json(out[0], grid)
    st.finish(out, **{k: grid[k] for k in ("veg_returns", "building_returns", "ground_cover_share")})


# ------------------------------------------------------------------ ortho

def stage_ortho(scene, force=False, log=print):
    import rasterio
    from rasterio.merge import merge
    from rasterio.enums import Resampling
    folder = scene.path("raw", "ortho", "x").parent
    tifs = sorted(p for p in folder.glob("*.tif*") if not p.name.startswith("._"))
    if not tifs:
        raise RuntimeError("no orthophoto files: run `arborama fetch` first")
    cell = float(scene.build["drape_cell_m"])
    st = Stage(scene, "ortho", tifs, {"cell": cell, "box": _box(scene)}, force, log)
    out = scene.path("work", "ortho.tif")
    if st.done():
        return
    box = _box(scene)
    st.status(f"mosaic of {len(tifs)} tiles at {cell} m")
    from rasterio.vrt import WarpedVRT
    opened = [rasterio.open(p) for p in tifs]
    srcs = [s if s.crs and s.crs.to_string() == rasterio.crs.CRS.from_user_input(scene.crs).to_string()
            else WarpedVRT(s, crs=scene.crs, resampling=Resampling.bilinear) for s in opened]
    try:
        arr, tr = merge(srcs, bounds=box, res=cell, indexes=[1, 2, 3], resampling=Resampling.average, nodata=0)
        crs = rasterio.crs.CRS.from_user_input(scene.crs)
    finally:
        for s in srcs + opened:
            s.close()
    prof = {"driver": "GTiff", "height": arr.shape[1], "width": arr.shape[2], "count": 3, "dtype": "uint8",
            "crs": crs, "transform": tr, "compress": "deflate", "tiled": True, "photometric": "RGB"}
    with rasterio.open(out, "w", **prof) as d:
        d.write(arr.astype(np.uint8))
    st.finish([out], shape=list(arr.shape))


def read_ortho(scene):
    """(rgb uint8 (h, w, 3) with row 0 SOUTH, box, cell) of the scene mosaic."""
    import rasterio
    with rasterio.open(scene.path("work", "ortho.tif")) as d:
        a = d.read().transpose(1, 2, 0)
        b = d.bounds
        cell = d.res[0]
    return a[::-1].copy(), (b.left, b.bottom, b.right, b.top), cell


# ------------------------------------------------------------------ crowns

def stage_crowns(scene, force=False, log=print):
    w = scene.path("work", "x").parent
    ins = [w / "chm.npy", w / "veg_xyz.npy", scene.path("work", "ortho.tif")]
    prm = {k: scene.build[k] for k in ("min_tree_height_m", "min_crown_area_m2", "chm_cell_m")}
    stem_rule = scene.build.get("stem_rule", "top")       # top: the crown's highest point; centroid: of its returns
    prm["stem_rule"] = stem_rule
    merge = float(scene.build.get("crown_merge_drop_m", 0.0))   # > 0: join crowns split by a rough canopy model
    prm["crown_merge_drop_m"] = merge
    # 2: world coordinates in float64 (Arborama 0.2). Part of the stage's key, so a scene built with 0.1, whose
    # crowns were assigned in float32, rebuilds its crowns (and, through crowns.json, its trees)
    prm["world_xy"] = 2
    prm["radius_decimals"] = 6     # the crown radius as the outline's area gives it, no longer rounded to 1 cm
    st = Stage(scene, "crowns", ins, prm, force, log)
    out = [w / "crowns.json", w / "crown_labels.npy", w / "crown_xyz.npy", w / "crown_starts.npy"]
    if st.done():
        return
    grid = read_grid(scene)
    box, origin, ccell = grid["box"], grid["origin"], grid["chm_cell"]
    chm = np.load(w / "chm.npy")
    st.status("segmenting crowns")
    lab, table = crowns_mod.segment(chm, ccell, float(scene.build["min_tree_height_m"]),
                                    float(scene.build["min_crown_area_m2"]), merge_drop_m=merge)
    inner = scene.bbox_working()
    xyz = np.load(w / "veg_xyz.npy")
    attr = np.load(w / "veg_attr.npy")
    hag = attr[:, 0]
    # world coordinates in float64: float32 local values plus an integer origin stay float32 in NumPy 2, which at
    # national grid coordinates puts returns up to half a metre off and into the wrong cell
    wx, wy = xyz[:, 0].astype(np.float64) + origin[0], xyz[:, 1].astype(np.float64) + origin[1]
    r, c, ok = lidar.cell_index(wx, wy, box, ccell, lab.shape)
    owner = np.zeros(len(xyz), np.int32)
    owner[ok] = lab[r[ok], c[ok]]
    owner[hag < 1.0] = 0
    order = np.argsort(owner, kind="stable")
    sorted_owner = owner[order]
    n = len(table)
    starts = np.searchsorted(sorted_owner, np.arange(0, n + 2))
    np.save(out[2], xyz[order])
    np.save(out[3], starts)
    np.save(w / "crown_hag.npy", hag[order])
    st.status("crown-top colours from the orthophoto")
    rgb, obox, ocell = read_ortho(scene)
    tcell = 0.3
    top = lidar.top_owner(wx[hag >= 1.0], wy[hag >= 1.0], xyz[hag >= 1.0, 2], owner[hag >= 1.0], box, tcell)
    rows, cols = np.nonzero(top > 0)
    tx = box[0] + (cols + 0.5) * tcell
    ty = box[1] + (rows + 0.5) * tcell
    orr = np.clip(((ty - obox[1]) / ocell).astype(int), 0, rgb.shape[0] - 1)
    occ = np.clip(((tx - obox[0]) / ocell).astype(int), 0, rgb.shape[1] - 1)
    pix = rgb[orr, occ]
    tid = top[rows, cols]
    po = np.argsort(tid, kind="stable")
    ps = np.searchsorted(tid[po], np.arange(0, n + 2))
    dem = np.load(w / "dem.npy")
    crowns = []
    for t in table:
        i = t["id"]
        rr, cc = t["top_rc"]
        x = box[0] + (cc + 0.5) * ccell
        y = box[1] + (rr + 0.5) * ccell
        seed = [round(x - origin[0], 3), round(y - origin[1], 3)]      # the crown's top in the CHM
        if not (inner[0] <= x <= inner[2] and inner[1] <= y <= inner[3]):
            continue
        z = float(lidar.bilinear(dem, box[0], box[1], grid["cell"], np.array([x]), np.array([y]))[0])
        P = xyz[order[starts[i]:starts[i + 1]]]
        pos_basis = None
        if stem_rule == "centroid" and len(P) >= 30:
            x, y = float(P[:, 0].mean(dtype=np.float64) + origin[0]), float(P[:, 1].mean(dtype=np.float64) + origin[1])
            z = float(lidar.bilinear(dem, box[0], box[1], grid["cell"], np.array([x]), np.array([y]))[0])
            pos_basis = ("centroid of the crown's own airborne returns; the real stem may stand elsewhere under "
                         "the crown")
        rel = np.c_[P[:, 0] - (x - origin[0]), P[:, 1] - (y - origin[1]), hag[order[starts[i]:starts[i + 1]]]]
        form, fbasis = crowns_mod.growth_form(rel, t["height"], t["radius_m"])
        col = lidar.canopy_colour(pix[po[ps[i]:ps[i + 1]]])
        ring = crowns_mod.outline(lab, i, t["slice"], box, ccell)
        crowns.append({"id": i, "key": f"t{i:05d}", "x": round(x - origin[0], 3), "y": round(y - origin[1], 3),
                       "z": round(z - origin[2], 3), "height": t["height"], "crown_area_m2": t["area_m2"],
                       "crown_radius": t["radius_m"], "returns": int(starts[i + 1] - starts[i]),
                       "form": form, "form_basis": fbasis, "photo": col,
                       "photo_colour": col.get("lit_mean_srgb"),
                       "outline": np.round(ring - [origin[0], origin[1]], 2).tolist(), "seed": seed,
                       **({"position_basis": pos_basis} if pos_basis else {})})
    np.save(out[1], lab)
    _write_json(out[0], {"schema": "arborama.crowns/1", "method": crowns_mod.__doc__.strip().split("\n")[0],
                         "origin": origin, "crowns": crowns})
    st.finish(out, crowns=len(crowns), segments=len(table),
              conifer_guesses=sum(1 for c in crowns if c["form"] == "conifer"))


# ------------------------------------------------------------------ trees

_W = {}


def _init_worker(scene_root, data_dir):
    os.environ.setdefault("OMP_NUM_THREADS", "1")
    from . import config
    sc = config.load(scene_root)
    if data_dir:
        sc.data_dir = Path(data_dir)
    w = sc.path("work", "x").parent
    _W["scene"] = sc
    _W["xyz"] = np.load(w / "crown_xyz.npy", mmap_mode="r")
    _W["starts"] = np.load(w / "crown_starts.npy")


def _build_one(job):
    from .trees import procedural
    entry, allom, sources, tint_ref, out_dir, debug = job
    i = entry["id"]
    P = np.asarray(_W["xyz"][_W["starts"][i]:_W["starts"][i + 1]], float)
    t0 = time.time()
    try:
        spec = procedural.make_spec(entry, P, None, allom, tint_ref=tint_ref, sources=sources,
                                    outline_world=np.asarray(entry["outline"]) if entry.get("outline") else None)
        spec.basis["growth_form"] = dict(entry.get("form_basis") or {"status": "guessed", "basis": "default"})
        st = procedural.build_tree(spec, out_dir, log=lambda *a: None, render_debug=debug,
                                   shared_dir=str(Path(out_dir).parent.parent / "textures"))
        return {"key": entry["key"], "ok": True, "seconds": round(time.time() - t0, 1),
                "checks": st.get("checks", {}).get("passed"), "of": st.get("checks", {}).get("of")}
    except Exception as e:  # one bad crown must not stop the scene
        return {"key": entry["key"], "ok": False, "error": f"{type(e).__name__}: {e}"}


def stage_trees(scene, force=False, log=print, limit: int | None = None, workers: int | None = None,
                keys_file: str | None = None):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from . import library
    from .trees import allometry
    w = scene.path("work", "x").parent
    crowns = json.loads((w / "crowns.json").read_text())["crowns"]
    keys_file = keys_file or scene.build.get("keys_file")
    if keys_file:
        # build only the listed trees (one key per line, or a JSON list), e.g. those near a camera or a site
        txt = Path(keys_file).read_text()
        want = set(json.loads(txt)) if txt.lstrip().startswith("[") else {k.strip() for k in txt.split() if k.strip()}
        crowns = [c for c in crowns if c["key"] in want]
    limit = limit if limit is not None else int(scene.build.get("tree_limit") or 0)
    if limit:
        # the tallest first, so a short test run still shows the scene's main trees
        crowns = sorted(crowns, key=lambda c: -c["height"])[:limit]
    lib = library.load()
    sources = scene_sources(scene)
    allom = allometry.params(scene.build.get("allometry", "global"))
    groups = {}
    for c in crowns:
        c["crown_base_rule"] = scene.build.get("crown_base_rule", "p5")     # p5 or lowest
        a = library.atlas_for(lib, c.get("genus"), c["form"], c["key"])
        c["atlas"] = a
        groups.setdefault(a["path"], []).append(c.get("photo_colour"))
    tint_ref = {k: (np.median([v for v in vs if v], axis=0).tolist() if any(vs) else None) for k, vs in groups.items()}
    prm = {"n": len(crowns), "allometry": allom, "library": lib.get("version"), "code": _code_version(),
           "crown_base_rule": scene.build.get("crown_base_rule", "p5")}
    # no whole-stage skip: each tree is skipped on its own when its model exists and is not older than the crowns it was
    # grown from (delete a tree's folder, or use --force, to rebuild it)
    st = Stage(scene, "trees", [w / "crowns.json", w / "crown_xyz.npy"], prm, force, log)
    out_root = scene.path("out", "trees", "x").parent
    crowns_at = (w / "crowns.json").stat().st_mtime_ns

    def current(d):
        f = d / "stats.json"
        return f.exists() and (d / "lod0.glb").exists() and f.stat().st_mtime_ns >= crowns_at

    todo = []
    for c in crowns:
        d = out_root / c["key"]
        if not force and current(d):
            continue
        todo.append((c, allom, sources, tint_ref[c["atlas"]["path"]], str(d), bool(scene.build.get("debug_png"))))
    workers = workers or int(scene.build.get("workers") or 4)
    st.status(f"{len(todo)} of {len(crowns)} trees to build on {workers} workers")
    res, failed = [], []
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=workers, initializer=_init_worker,
                             initargs=(str(scene.root), str(scene.data_dir) if scene.data_dir else None)) as ex:
        futs = [ex.submit(_build_one, j) for j in todo]
        for k, f in enumerate(as_completed(futs), 1):
            r = f.result()
            res.append(r)
            if not r["ok"]:
                failed.append(r)
                log(f"  failed {r['key']}: {r['error']}")
            if k % 25 == 0 or k == len(futs):
                el = time.time() - t0
                st.status(f"{k}/{len(futs)} trees, {el / 60:.1f} min, about {el / k * (len(futs) - k) / 60:.0f} min left")
    _write_json(w / "trees_run.json", {"results": res, "failed": failed})
    built = [c["key"] for c in crowns if (out_root / c["key"] / "stats.json").exists()]
    st.finish([w / "trees_run.json"], built=len(built), failed=len(failed))


def _code_version():
    from . import __version__
    return __version__


def scene_sources(scene) -> dict:
    """Short names of the LiDAR and photo for evidence text."""
    p = scene.path("sources.json")
    out = {"lidar": "airborne LiDAR", "ortho": "orthophoto"}
    if p.exists():
        for s in json.loads(p.read_text())["sources"]:
            if s["role"] == "lidar" and s.get("title"):
                out["lidar"] = s["title"].replace(" point cloud", "")
            if s["role"] == "ortho":
                out["ortho"] = s.get("title") or out["ortho"]
    return out
