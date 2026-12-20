# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Tim Welch
"""Build an Arborama scene in Blender from its manifest.json, and render a still in Cycles.

Everything comes from the manifest (arborama.scene-manifest/1) and the files beside it:
  terrain     the ground model (terrain/dem_local.npy) as one mesh, the orthophoto draped from above
  buildings   buildings/buildings.npz (LiDAR roofs, guessed walls), coloured from the photo
  trees       every tree's GLB: LOD0 (bowed leaf cards, full wood) within `near_m` of the camera, LOD1 (fewer, larger
              flat cards, thick wood only) out to `far_m`, nothing behind the camera beyond 40 m
  light       the sun lamp and Blender's physical sky for the job's date and time at the scene (sun.py), scaled to
              textbook clear-sky irradiance; exposure by a light-meter rule (18% grey under the global irradiance)
  horizon     a flat disc in the photo's mean colour beyond the data, so oblique views end in land, not sky

Every object carries `evidence` (measured / estimated / guessed), `basis` and per-part labels. The build writes
evidence.json and evidence.csv beside the render and stops if any object is untagged. Ideas adapted from
blender-anything (MIT; see NOTICE.md in this folder): the GPU backend order and the evidence tags.
"""
import csv
import json
import math
import os
import time
from pathlib import Path

import bpy
import numpy as np

try:
    from . import glb_io, sun as sunmod
except ImportError:  # run as a plain script (-P run.py puts this folder's parent on sys.path)
    from arborama_blender import glb_io, sun as sunmod

EVIDENCE = ("measured", "estimated", "guessed")
SHADE = (0.6, 0.8, 1.0)


class Options:
    def __init__(self, manifest, job=None):
        self.manifest_path = Path(manifest)
        self.root = self.manifest_path.parent
        self.m = json.loads(self.manifest_path.read_text())
        j = dict(job or {})
        self.job = j
        lat = (self.m.get("centre_lonlat") or [0, -1])[1]
        self.when = j.get("when") or self.m.get("render_when") or ("2027-01-20T13:00" if lat < 0 else "2027-07-20T13:00")
        self.size = tuple(j.get("size") or (1920, 1080))
        self.samples = int(j.get("samples") or 128)
        self.near_m = float(j.get("near_m") or 120.0)
        self.far_m = float(j.get("far_m") or 2000.0)
        self.terrain_cell = float(j.get("terrain_cell_m") or 1.0)
        self.exposure_offset = float(j.get("exposure_offset") or 0.0)
        self.device = j.get("device") or "auto"
        self.tree_limit = int(j.get("tree_limit") or 0)
        cam = j.get("camera") or overview_camera(self.m)
        self.cam_pos = np.asarray(cam["position"], float)
        self.cam_look = np.asarray(cam["look_at"], float)
        self.lens_mm = float(cam.get("lens_mm") or 30.0)


def overview_camera(m):
    """An oblique view of the whole scene from the side the sun lights (north in the southern hemisphere, south in
    the northern), 30 degrees down, far enough to frame the bounding box."""
    x0, y0, x1, y1 = m["bbox_local"]
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    z = float(np.median([t["z"] for t in m["trees"]])) if m["trees"] else 0.0
    r = 0.62 * math.hypot(x1 - x0, y1 - y0)
    side = 1.0 if m["centre_lonlat"][1] < 0 else -1.0
    az = math.radians(200 if side < 0 else 20)       # camera bearing from the centre
    pos = [cx + r * math.sin(az) * 0.9, cy + side * r * 0.9 * abs(math.cos(az)), z + r * math.tan(math.radians(30))]
    return {"position": pos, "look_at": [cx, cy, z], "lens_mm": 28}


# ------------------------------------------------------------------ helpers

def reset():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.unit_settings.system = "METRIC"
    for name in ("Terrain", "Buildings", "Trees", "Light"):
        c = bpy.data.collections.new(name)
        sc.collection.children.link(c)
    sc.view_settings.view_transform = "AgX"
    try:
        sc.view_settings.look = "AgX - Medium High Contrast"
    except TypeError:
        pass
    return sc


def col(name):
    return bpy.data.collections[name]


def tag(obj, status, basis, parts=None, key=None):
    """Evidence on an object (idea adapted from blender-anything's evidence tags, per part here)."""
    if status not in EVIDENCE:
        raise ValueError(f"{obj.name}: evidence {status!r} is not one of {EVIDENCE}")
    obj["evidence"] = status
    obj["basis"] = basis
    if parts:
        for k, v in parts.items():
            if k.endswith("_basis") or k in ("how_we_know", "summary") or not isinstance(v, str) or " " in v:
                continue
            if v not in EVIDENCE:
                raise ValueError(f"{obj.name}: part {k} has evidence {v!r}")
        obj["evidence_parts"] = json.dumps(parts, ensure_ascii=False)
    if key:
        obj["tree_key"] = key
    return obj


def mesh_from_arrays(name, verts, tris, uvs=None, smooth=True, mat_index=None, attrs=None):
    me = bpy.data.meshes.new(name)
    nv, nt = len(verts), len(tris)
    me.vertices.add(nv)
    me.vertices.foreach_set("co", np.ascontiguousarray(verts, np.float32).ravel())
    me.loops.add(nt * 3)
    me.loops.foreach_set("vertex_index", np.ascontiguousarray(tris, np.int32).ravel())
    me.polygons.add(nt)
    me.polygons.foreach_set("loop_start", np.arange(0, nt * 3, 3, dtype=np.int32))
    me.polygons.foreach_set("use_smooth", np.full(nt, smooth, bool))
    if mat_index is not None:
        me.polygons.foreach_set("material_index", np.ascontiguousarray(mat_index, np.int32))
    if uvs is not None:
        uv = me.uv_layers.new(name="UVMap")
        uv.data.foreach_set("uv", np.ascontiguousarray(uvs[np.asarray(tris).ravel()], np.float32).ravel())
    for aname, (domain, kind, data) in (attrs or {}).items():
        a = me.attributes.new(aname, kind, domain)
        key = {"FLOAT_COLOR": "color", "FLOAT_VECTOR": "vector", "FLOAT": "value"}[kind]
        a.data.foreach_set(key, np.ascontiguousarray(data, np.float32).ravel())
    me.update(calc_edges=True)
    me.validate(clean_customdata=False)
    return me


def link(name, me, collection):
    o = bpy.data.objects.new(name, me)
    collection.objects.link(o)
    return o


def image_from_bytes(data, name):
    """A packed Blender image from PNG/JPEG bytes."""
    import tempfile
    with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as f:
        f.write(data)
        path = f.name
    im = bpy.data.images.load(path)
    im.name = name
    im.pack()
    os.unlink(path)
    return im


def srgb_to_linear(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


# ------------------------------------------------------------------ materials

def drape_material(path):
    m = bpy.data.materials.new("ground_drape")
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(path), check_existing=True)
    tex.extension = "EXTEND"
    tex.interpolation = "Cubic"
    bsdf.inputs["Roughness"].default_value = 0.92
    bsdf.inputs["Specular IOR Level"].default_value = 0.25
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs[0], out.inputs["Surface"])
    return m


def attribute_material(name, attr="col", roughness=0.85):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    a = nt.nodes.new("ShaderNodeAttribute")
    a.attribute_name = attr
    nt.links.new(a.outputs["Color"], bsdf.inputs["Base Color"])
    bsdf.inputs["Roughness"].default_value = roughness
    return m


def leaf_material(name, img, shade, cutoff=0.45):
    """Leaf cards: atlas colour x per-card tint (attribute 'tint') x shade level (square root, since Cycles adds its
    own occlusion), into a 0.3 mix of diffuse and translucent; alpha cut at the model's cutoff. Texels that are
    clearly sky or grey are cut out as well (photo atlases can hold sky in leaf gaps): this removes colour, never
    adds it."""
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    nt.nodes.clear()
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = img
    tex.extension = "CLIP"
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "tint"
    mul = nt.nodes.new("ShaderNodeMix")
    mul.data_type = "RGBA"
    mul.blend_type = "MULTIPLY"
    mul.inputs["Factor"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], mul.inputs[6])
    nt.links.new(attr.outputs["Color"], mul.inputs[7])
    sc = nt.nodes.new("ShaderNodeVectorMath")
    sc.operation = "SCALE"
    sc.inputs["Scale"].default_value = math.sqrt(shade)
    nt.links.new(mul.outputs[2], sc.inputs[0])
    diff = nt.nodes.new("ShaderNodeBsdfDiffuse")
    trans = nt.nodes.new("ShaderNodeBsdfTranslucent")
    mix = nt.nodes.new("ShaderNodeMixShader")
    mix.inputs["Fac"].default_value = 0.3
    nt.links.new(sc.outputs[0], diff.inputs["Color"])
    nt.links.new(sc.outputs[0], trans.inputs["Color"])
    nt.links.new(diff.outputs[0], mix.inputs[1])
    nt.links.new(trans.outputs[0], mix.inputs[2])
    transp = nt.nodes.new("ShaderNodeBsdfTransparent")
    cut = nt.nodes.new("ShaderNodeMixShader")
    gt = nt.nodes.new("ShaderNodeMath")
    gt.operation = "GREATER_THAN"
    gt.inputs[1].default_value = cutoff
    nt.links.new(tex.outputs["Alpha"], gt.inputs[0])
    hsv = nt.nodes.new("ShaderNodeSeparateColor")
    hsv.mode = "HSV"
    nt.links.new(tex.outputs["Color"], hsv.inputs[0])

    def mnode(op, a, b):
        n = nt.nodes.new("ShaderNodeMath")
        n.operation = op
        for i, v in enumerate((a, b)):
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                nt.links.new(v, n.inputs[i])
        return n.outputs[0]
    grey = mnode("MULTIPLY", mnode("LESS_THAN", hsv.outputs[1], 0.16), mnode("GREATER_THAN", hsv.outputs[2], 0.45))
    blue = mnode("MULTIPLY", mnode("MULTIPLY", mnode("GREATER_THAN", hsv.outputs[0], 0.45),
                                   mnode("LESS_THAN", hsv.outputs[0], 0.72)), mnode("GREATER_THAN", hsv.outputs[2], 0.35))
    keep = mnode("MULTIPLY", gt.outputs[0], mnode("SUBTRACT", 1.0, mnode("MAXIMUM", grey, blue)))
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    nt.links.new(keep, cut.inputs["Fac"])
    nt.links.new(transp.outputs[0], cut.inputs[1])
    nt.links.new(mix.outputs[0], cut.inputs[2])
    nt.links.new(cut.outputs[0], out.inputs["Surface"])
    try:
        m.surface_render_method = "DITHERED"
    except AttributeError:
        pass
    return m


def bark_material(name, img, roughness=0.95):
    m = bpy.data.materials.new(name)
    nt = m.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    bsdf.inputs["Roughness"].default_value = roughness
    if img is not None:
        tex = nt.nodes.new("ShaderNodeTexImage")
        tex.image = img
        tex.extension = "MIRROR"
        nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    return m


# ------------------------------------------------------------------ parts

def build_terrain(o, rows, stats):
    t = o.m["terrain"]
    D = np.load(o.root / t["dem"])
    cell = float(t["dem_cell"])
    k = max(1, int(round(o.terrain_cell / cell)))
    H = D[::k, ::k]
    ny, nx = H.shape
    step = cell * k
    x0 = t["dem_x0"] + cell / 2
    y0 = t["dem_y0"] + cell / 2
    yy, xx = np.mgrid[0:ny, 0:nx]
    V = np.c_[x0 + xx.ravel() * step, y0 + yy.ravel() * step, H.ravel()].astype(np.float32)
    i = (yy[:-1, :-1] * nx + xx[:-1, :-1]).ravel()
    T = np.r_[np.c_[i, i + 1, i + nx + 1], np.c_[i, i + nx + 1, i + nx]].astype(np.int32)
    bx0, by0, bx1, by1 = t["drape_box"]
    U = np.c_[(V[:, 0] - bx0) / (bx1 - bx0), (V[:, 1] - by0) / (by1 - by0)].astype(np.float32)
    me = mesh_from_arrays("terrain", V, T, U)
    me.materials.append(drape_material(o.root / t["drape"]))
    ob = link("terrain", me, col("Terrain"))
    ev = t["evidence"]
    tag(ob, "measured", ev["shape_basis"], {"shape": ev["shape"], "colour": ev["colour"],
                                            "colour_basis": ev["colour_basis"]})
    rows.append(obj_row(ob))
    stats["terrain"] = {"vertices": int(len(V)), "cell_m": step}
    # horizon: a disc beyond the data in the photo's mean colour
    im = bpy.data.images[me.materials[0].node_tree.nodes["Image Texture"].image.name]
    px = np.asarray(im.pixels[:], np.float32).reshape(-1, 4)[::97, :3]
    rgb = px.mean(0)
    z0 = float(D.min()) - 1.0
    cx, cy = (bx0 + bx1) / 2, (by0 + by1) / 2
    n = 96
    a = np.linspace(0, 2 * np.pi, n, endpoint=False)
    hv = np.r_[[[cx, cy, z0]], np.c_[cx + 30000 * np.cos(a), cy + 30000 * np.sin(a), np.full(n, z0)]].astype(np.float32)
    ht = np.asarray([(0, 1 + q, 1 + (q + 1) % n) for q in range(n)], np.int32)
    hm = mesh_from_arrays("horizon", hv, ht, smooth=False)
    mat = bpy.data.materials.new("horizon")
    b = next(nd for nd in mat.node_tree.nodes if nd.type == "BSDF_PRINCIPLED")
    b.inputs["Base Color"].default_value = (*[float(c) for c in rgb], 1.0)
    b.inputs["Roughness"].default_value = 1.0
    hm.materials.append(mat)
    ho = link("horizon", hm, col("Terrain"))
    tag(ho, "guessed", "no data beyond the scene: a flat disc in the photo's mean colour",
        {"surface": "guessed", "colour": "estimated", "colour_basis": "mean colour of the orthophoto"})
    rows.append(obj_row(ho))


def build_buildings(o, rows, stats):
    b = o.m.get("buildings") or {}
    if not b.get("npz"):
        stats["buildings"] = 0
        return
    d = np.load(o.root / b["npz"])
    C = srgb_to_linear(d["colors"])
    me = mesh_from_arrays("buildings", d["verts"], d["tris"], smooth=False,
                          attrs={"col": ("POINT", "FLOAT_COLOR", np.c_[C, np.ones(len(C))])})
    me.materials.append(attribute_material("building"))
    ob = link("buildings", me, col("Buildings"))
    ev = b["evidence"]
    tag(ob, "measured", ev["roof_basis"], {"roof": ev["roof"], "walls": ev["walls"], "walls_basis": ev["walls_basis"],
                                           "colour": ev["colour"], "colour_basis": ev["colour_basis"]})
    rows.append(obj_row(ob))
    stats["buildings"] = int(b.get("buildings", 0))


_MATS = {}


def _tree_materials(model, tree):
    """Shared materials: bark by its texture's look, leaves by atlas id and shade level. A tree's own colour (its
    atlas tint) goes into the per-card 'tint' attribute relative to the tree that made the shared material."""
    st = tree.get("_stats") or {}
    bt = st.get("bark_texture") or {}
    bkey = ("bark", bt.get("id") or bt.get("style"), tuple(bt.get("colour_srgb") or ()))
    mats = model["materials"]
    imgs = model["images"]
    slots, ratio = {}, np.ones(3)
    for i, mm in enumerate(mats):
        nm = mm["name"]
        if nm == "bark":
            if bkey not in _MATS:
                im = image_from_bytes(imgs[mm["image"]][0], f"bark_{len(_MATS)}") if mm["image"] is not None else None
                _MATS[bkey] = bark_material(f"bark_{len(_MATS)}", im)
            slots[i] = _MATS[bkey]
        elif nm.startswith("foliage_shade"):
            at = (st.get("foliage") or {}).get("atlas") or {}
            akey = ("leaf", at.get("id") or at.get("file"))
            # a shared (untinted) atlas: the tree's tint is already in each card's colour
            mine = (np.ones(3) if st.get("shared_textures") else
                    np.asarray(at.get("tint_ratio_linear") or [1, 1, 1], float))
            if akey not in _MATS:
                im = image_from_bytes(imgs[mm["image"]][0], f"leaves_{len(_MATS)}")
                _MATS[akey] = {"img": im, "ratio": mine, "mats": {}}
            e = _MATS[akey]
            lv = int(nm[-1])
            if lv not in e["mats"]:
                e["mats"][lv] = leaf_material(f"leaves_{akey[1]}_{lv}", e["img"], SHADE[lv])
            slots[i] = e["mats"][lv]
            ratio = mine / np.maximum(e["ratio"], 1e-4)
        else:   # fronds, leaf bases, crownshafts: their own material, from their own image
            im = image_from_bytes(imgs[mm["image"]][0], f"{nm}") if mm.get("image") is not None else None
            slots[i] = leaf_material(nm, im, 1.0) if mm.get("alpha_cutoff") else bark_material(nm, im)
    return slots, ratio


def build_trees(o, rows, stats):
    cam = o.cam_pos
    fwd = o.cam_look - cam
    fwd2 = fwd[:2] / max(np.linalg.norm(fwd[:2]), 1e-6)
    trees = o.m["trees"]
    if o.tree_limit:
        trees = sorted(trees, key=lambda t: math.hypot(t["x"] - cam[0], t["y"] - cam[1]))[:o.tree_limit]
    n0 = n1 = skipped = tris = 0
    t0 = time.time()
    for t in trees:
        d = math.hypot(t["x"] - cam[0], t["y"] - cam[1])
        rel = np.array([t["x"] - cam[0], t["y"] - cam[1]])
        if d > o.far_m or (d > 40 and rel @ fwd2 < -0.2 * d):
            skipped += 1
            continue
        lod = 0 if d <= o.near_m else 1
        folder = (o.root / t["model"]).parent
        path = folder / ("lod0.glb" if lod == 0 else "lod1.glb")
        if not path.exists():
            path = folder / "lod0.glb"
        t["_stats"] = json.loads((folder / "stats.json").read_text())
        model = glb_io.read_tree(path, bow=(lod == 0))
        slots, ratio = _tree_materials(model, t)
        V, F, U, MI, TINT = [], [], [], [], []
        off = 0
        order = sorted(set(slots.values()), key=lambda m: m.name)
        midx = {m.name: k for k, m in enumerate(order)}
        for part in model["wood"] + model["leaves"]:
            v = part["verts"]
            V.append(v)
            F.append(part["tris"] + off)
            U.append(part["uvs"] if part["uvs"] is not None else np.zeros((len(v), 2), np.float32))
            MI.append(np.full(len(part["tris"]), midx[slots[part["material"]].name], np.int32))
            tint = part.get("tint")
            TINT.append((tint * ratio) if tint is not None else np.ones((len(v), 3), np.float32))
            off += len(v)
        V = np.concatenate(V) + np.array([t["x"], t["y"], t["z"]], np.float32)
        F = np.concatenate(F)
        TI = np.concatenate(TINT)
        me = mesh_from_arrays(t["key"], V, F, np.concatenate(U), smooth=True, mat_index=np.concatenate(MI),
                              attrs={"tint": ("POINT", "FLOAT_COLOR", np.c_[TI, np.ones(len(TI))])})
        for mm in order:
            me.materials.append(mm)
        ob = link(t["key"], me, col("Trees"))
        ev = t["evidence"]
        tag(ob, ev.get("geometry", "guessed"), ev.get("how_we_know", ""),
            {k: v for k, v in ev.items() if k != "how_we_know"}, key=t["key"])
        ob["lod"] = lod
        rows.append(obj_row(ob))
        tris += len(F)
        n0 += lod == 0
        n1 += lod == 1
    stats["trees"] = {"lod0": n0, "lod1": n1, "skipped": skipped, "triangles": int(tris),
                      "seconds": round(time.time() - t0, 1)}


def sky_calibration(cache_dir, sky_type, elevation_deg, altitude_m):
    """Horizontal irradiance (W/m2 per unit Background strength) of Blender's sky with the sun disc off, measured by
    rendering a white diffuse plane from above in a scene of its own; cached by (type, elevation to 0.5 deg)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    cf = cache_dir / "sky_calibration.json"
    cache = json.loads(cf.read_text()) if cf.exists() else {}
    k = f"{sky_type}|{round(elevation_deg * 2) / 2:.1f}|{int(altitude_m)}|{bpy.app.version_string}"
    if k in cache:
        return cache[k]
    main = bpy.context.scene
    sc = bpy.data.scenes.new("_skycal")
    sc.render.engine = "CYCLES"
    sc.cycles.samples = 256
    sc.cycles.use_denoising = False
    sc.cycles.device = "CPU"
    sc.render.resolution_x = sc.render.resolution_y = 8
    sc.view_settings.view_transform = "Standard"
    w = bpy.data.worlds.new("_skycal")
    sc.world = w
    nt = w.node_tree
    nt.nodes.clear()
    sky = nt.nodes.new("ShaderNodeTexSky")
    sky.sky_type = sky_type
    sky.sun_disc = False
    sky.sun_elevation = math.radians(elevation_deg)
    sky.altitude = altitude_m
    bg = nt.nodes.new("ShaderNodeBackground")
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(sky.outputs[0], bg.inputs[0])
    nt.links.new(bg.outputs[0], out.inputs[0])
    me = bpy.data.meshes.new("_skycal_plane")
    me.from_pydata([(-50, -50, 0), (50, -50, 0), (50, 50, 0), (-50, 50, 0)], [], [(0, 1, 2, 3)])
    pm = bpy.data.materials.new("_skycal_white")
    pb = next(n for n in pm.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    pb.inputs["Base Color"].default_value = (1, 1, 1, 1)
    pb.inputs["Roughness"].default_value = 1.0
    pb.inputs["Specular IOR Level"].default_value = 0.0
    me.materials.append(pm)
    po = bpy.data.objects.new("_skycal_plane", me)
    sc.collection.objects.link(po)
    cam = bpy.data.objects.new("_skycal_cam", bpy.data.cameras.new("_skycal_cam"))
    cam.data.type = "ORTHO"
    cam.data.ortho_scale = 2.0
    cam.location = (0, 0, 0.5)
    sc.collection.objects.link(cam)
    sc.camera = cam
    f = cache_dir / "_skycal.exr"
    sc.render.image_settings.file_format = "OPEN_EXR"
    sc.render.filepath = str(f)
    bpy.ops.render.render(write_still=True, scene=sc.name)
    im = bpy.data.images.load(str(f))
    px = np.asarray(im.pixels[:], np.float32).reshape(-1, 4)[:, :3]
    E = math.pi * float((px @ np.array([0.2126, 0.7152, 0.0722], np.float32)).mean())
    bpy.data.images.remove(im)
    for x in (cam, po):
        bpy.data.objects.remove(x)
    bpy.data.meshes.remove(me)
    bpy.data.materials.remove(pm)
    bpy.data.worlds.remove(w)
    bpy.data.scenes.remove(sc)
    bpy.context.window_manager.windows[0].scene = main if bpy.context.window_manager.windows else main
    f.unlink(missing_ok=True)
    cache[k] = E
    cf.write_text(json.dumps(cache, indent=1))
    return E


def build_light(o, sc, rows, stats, cache_dir):
    lon, lat = o.m["centre_lonlat"]
    alt = float(np.median([t["z"] for t in o.m["trees"]]) + o.m["origin"][2]) if o.m["trees"] else 0.0
    s = sunmod.sun_for(o.when, lat, lon, tz=o.m.get("timezone", "UTC"),
                       convergence_deg=o.m.get("grid_convergence_deg", 0.0), altitude_m=max(alt, 0.0))
    el, az = s["elevation"], s["azimuth_grid"]
    light = s["clear_sky_w_m2"]
    sky_type = "MULTIPLE_SCATTERING"
    w = bpy.data.worlds.new("sky")
    sc.world = w
    nt = w.node_tree
    nt.nodes.clear()
    sky = nt.nodes.new("ShaderNodeTexSky")
    try:
        sky.sky_type = sky_type
    except TypeError:
        sky_type = "NISHITA"
        sky.sky_type = sky_type
    sky.sun_disc = False
    sky.altitude = max(alt, 0.0)
    sky.sun_elevation = math.radians(max(el, 0.0))
    sky.sun_rotation = math.radians(az % 360.0)
    bg = nt.nodes.new("ShaderNodeBackground")
    out = nt.nodes.new("ShaderNodeOutputWorld")
    nt.links.new(sky.outputs[0], bg.inputs[0])
    nt.links.new(bg.outputs[0], out.inputs[0])
    SCALE = 1.0 / 1000.0
    if el > 0:
        e1 = sky_calibration(cache_dir, sky_type, el, max(alt, 0.0))
        bg.inputs["Strength"].default_value = (light["dhi"] * SCALE) / max(e1, 1e-9)
        sun_energy = light["dni"] * SCALE
    else:
        bg.inputs["Strength"].default_value = 0.02
        sun_energy = 0.0
    ld = bpy.data.lights.new("sun", "SUN")
    ld.angle = math.radians(0.545)
    ld.energy = sun_energy
    am = sunmod.air_mass(el) if el > 0 else 40.0
    ld.color = (1.0, math.exp(-0.0478 * am), math.exp(-0.1706 * am))
    ob = bpy.data.objects.new("sun", ld)
    col("Light").objects.link(ob)
    from mathutils import Vector
    ob.rotation_euler = (-Vector(sunmod.direction(az, el))).to_track_quat("-Z", "Y").to_euler()
    tag(ob, "estimated", f"sun for {o.when} ({o.m.get('timezone')}): azimuth {az:.2f} deg grid, elevation {el:.2f}",
        {"position": "estimated", "position_basis": s["evidence"]["position_basis"],
         "strength": "estimated", "strength_basis": s["evidence"]["light_basis"]})
    rows.append(obj_row(ob))
    rows.append({"object": "world:sky", "kind": "world", "evidence": "estimated",
                 "basis": "Blender physical sky scaled so its horizontal irradiance is the clear-sky diffuse estimate"})
    ghi = max(light["ghi"] * SCALE, 0.02)
    sc.view_settings.exposure = math.log2(math.pi / ghi) + o.exposure_offset
    stats["sun"] = {"utc": s["utc"], "azimuth_grid": round(az, 2), "elevation": round(el, 2),
                    "exposure": round(sc.view_settings.exposure, 3)}


def build_camera(o, sc, rows):
    from mathutils import Vector
    cd = bpy.data.cameras.new("camera")
    cd.lens = o.lens_mm
    cd.clip_start = 0.3
    cd.clip_end = 40000
    ob = bpy.data.objects.new("camera", cd)
    sc.collection.objects.link(ob)
    ob.location = Vector(o.cam_pos.tolist())
    ob.rotation_euler = (Vector(o.cam_look.tolist()) - ob.location).to_track_quat("-Z", "Y").to_euler()
    sc.camera = ob
    tag(ob, "measured", "camera placed by the render job", {"placement": "measured"})


def use_device(kind):
    """Cycles device: GPU backends tried in the order OptiX, CUDA, HIP, Metal, oneAPI (idea adapted from
    blender-anything, MIT); 'cpu' forces the CPU, 'gpu' fails loudly when no GPU is found."""
    sc = bpy.context.scene
    if kind == "cpu":
        sc.cycles.device = "CPU"
        return "CPU"
    p = bpy.context.preferences.addons["cycles"].preferences
    for k in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
        try:
            p.compute_device_type = k
        except TypeError:
            continue
        p.refresh_devices()
        g = [d for d in p.devices if d.type == k]
        if g:
            for d in p.devices:
                d.use = d.type == k
            sc.cycles.device = "GPU"
            return k
    if kind == "gpu":
        raise RuntimeError("device gpu asked for, but Cycles found no GPU")
    sc.cycles.device = "CPU"
    return "CPU"


# ------------------------------------------------------------------ evidence

def obj_row(ob):
    row = {"object": ob.name, "kind": ob.type.lower(), "evidence": ob.get("evidence", "UNTAGGED"),
           "basis": ob.get("basis", "")}
    if ob.get("tree_key"):
        row["key"] = ob["tree_key"]
    if ob.get("evidence_parts"):
        row["parts"] = json.loads(ob["evidence_parts"])
    return row


def write_evidence(out_dir, rows, stats):
    untagged = [o.name for o in bpy.data.objects if o.type in ("MESH", "LIGHT") and "evidence" not in o]
    if untagged:
        raise RuntimeError(f"untagged objects: {untagged[:10]} ({len(untagged)})")
    out_dir.mkdir(parents=True, exist_ok=True)
    counts = {}
    for r in rows:
        counts[r["evidence"]] = counts.get(r["evidence"], 0) + 1
    (out_dir / "evidence.json").write_text(json.dumps({"schema": "arborama.render-evidence/1", "counts": counts,
                                                       "stats": stats, "objects": rows}, indent=1))
    with open(out_dir / "evidence.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["object", "kind", "evidence", "basis", "key"])
        for r in rows:
            w.writerow([r["object"], r["kind"], r["evidence"], r["basis"], r.get("key", "")])


# ------------------------------------------------------------------ entry points

def build(manifest, job=None):
    o = Options(manifest, job)
    sc = reset()
    rows, stats = [], {}
    build_terrain(o, rows, stats)
    build_buildings(o, rows, stats)
    build_trees(o, rows, stats)
    build_camera(o, sc, rows)
    build_light(o, sc, rows, stats, o.root / "blender" / "cache")
    sc.render.resolution_x, sc.render.resolution_y = o.size
    sc.render.resolution_percentage = 100
    sc.cycles.samples = o.samples
    sc.cycles.use_denoising = True
    try:
        sc.cycles.denoiser = "OPENIMAGEDENOISE"
    except TypeError:
        pass
    sc.cycles.max_bounces = 6
    sc.cycles.transparent_max_bounces = 24
    sc.cycles.seed = 1
    stats["device"] = use_device(o.device)
    return o, sc, rows, stats


def render(manifest, job, out_png, save_blend=None):
    t0 = time.time()
    o, sc, rows, stats = build(manifest, job)
    out_png = Path(out_png)
    write_evidence(out_png.parent, rows, stats)
    if save_blend:
        bpy.ops.wm.save_as_mainfile(filepath=str(save_blend))
    sc.render.image_settings.file_format = "PNG"
    sc.render.filepath = str(out_png)
    stats["build_seconds"] = round(time.time() - t0, 1)
    bpy.ops.render.render(write_still=True)
    stats["seconds"] = round(time.time() - t0, 1)
    (out_png.parent / "render.json").write_text(json.dumps({"job": job, "stats": stats, "png": out_png.name,
                                                            "sources": o.m.get("sources")}, indent=1))
    return stats
