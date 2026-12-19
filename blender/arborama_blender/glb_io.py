# SPDX-License-Identifier: GPL-3.0-or-later
# Copyright 2026 Tim Welch
"""Read Arborama tree GLBs with numpy (no Blender needed), for scene.py and its tests.

Tree models (arborama.trees.gltf) hold the wood as one mesh (POSITION, NORMAL, TEXCOORD_0, bark texture + normal map) and
the foliage as leaf-card meshes, each a 4-vertex card instanced with EXT_mesh_gpu_instancing (TRANSLATION, ROTATION,
SCALE and a per-card _COLOR_0 tint), materials foliage_shade0..2. Blender's own glTF importer turns every instanced card
into a linked-duplicate object (thousands of objects a tree, millions for a scene); here the cards are
realised into one mesh per tree instead, each bowed into a 3 x 3 grid as the web viewer's bowCard does, so the
Cycles render and the viewer show the same card shapes.

Coordinates are returned in the model's own frame converted to z-up: (x, y, z)_blender = (gx, -gz, gy).
"""
import json
import struct

import numpy as np

COMP = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5121: np.uint8, 5122: np.int16, 5120: np.int8}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}
BOW = (-0.32, -0.21, 0.16)       # viewer bowCard: z = -.32 x^2 - .21 y^2 + .16 x y (card units)


def _read_glb_bytes(path, wait_s=30.0):
    """The file's bytes and its JSON chunk. A build may rewrite a tree's folder while a render reads it (a model can be
    missing or half-written for a moment), so a missing or unreadable file is retried for up to wait_s seconds."""
    import time
    t0 = time.time()
    while True:
        try:
            b = open(path, "rb").read()
            if b[:4] != b"glTF":
                raise ValueError(f"{path}: not a GLB")
            n = struct.unpack("<I", b[12:16])[0]
            if struct.unpack("<I", b[8:12])[0] != len(b):
                raise ValueError(f"{path}: length field does not match the file (being written?)")
            return b, n, json.loads(b[20:20 + n])
        except (FileNotFoundError, ValueError, struct.error):
            if time.time() - t0 > wait_s:
                raise
            time.sleep(1.0)


class Glb:
    def __init__(self, path):
        b, n, self.doc = _read_glb_bytes(path)
        off = 20 + n
        self.bin = b""
        while off < len(b):
            ln, kind = struct.unpack("<II", b[off:off + 8])
            if kind == 0x004E4942:
                self.bin = b[off + 8:off + 8 + ln]
            off += 8 + ln
        self.path = str(path)

    def accessor(self, i):
        a = self.doc["accessors"][i]
        v = self.doc["bufferViews"][a["bufferView"]]
        dt = np.dtype(COMP[a["componentType"]])
        k = NCOMP[a["type"]]
        start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
        stride = v.get("byteStride", 0)
        if stride and stride != dt.itemsize * k:
            raw = np.frombuffer(self.bin, np.uint8, count=stride * (a["count"] - 1) + dt.itemsize * k, offset=start)
            out = np.lib.stride_tricks.as_strided(raw, (a["count"], dt.itemsize * k), (stride, 1)).copy()
            arr = out.view(dt).reshape(a["count"], k)
        else:
            arr = np.frombuffer(self.bin, dt, count=a["count"] * k, offset=start).reshape(a["count"], k)
        if a.get("normalized"):
            info = np.iinfo(dt)
            arr = np.maximum(arr.astype(np.float32) / info.max, -1.0)
        return arr if k > 1 else arr[:, 0]

    def image_bytes(self, i):
        im = self.doc["images"][i]
        if "uri" in im:      # a texture shared between models: a file beside the model folders
            import os
            f = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(self.path)), im["uri"]))
            with open(f, "rb") as fh:
                return fh.read(), im.get("mimeType", "image/png"), im.get("name") or im["uri"]
        v = self.doc["bufferViews"][im["bufferView"]]
        o = v.get("byteOffset", 0)
        return self.bin[o:o + v["byteLength"]], im.get("mimeType", "image/png"), im.get("name") or f"image{i}"

    def material_image(self, mat_index, slot="base"):
        m = self.doc["materials"][mat_index]
        t = (m.get("pbrMetallicRoughness", {}).get("baseColorTexture") if slot == "base" else m.get("normalTexture"))
        if not t:
            return None
        return self.doc["textures"][t["index"]]["source"]


def yup_to_zup(p):
    return np.stack([p[:, 0], -p[:, 2], p[:, 1]], 1)


def quat_rotate(q, v):
    """Rotate vectors v (n,3) by unit quaternions q (n,4) as (x, y, z, w)."""
    u = q[:, :3]
    w = q[:, 3:4]
    t = 2.0 * np.cross(u, v)
    return v + w * t + np.cross(u, t)


def bowed_card(corners_p, corners_uv):
    """A 3 x 3 vertex grid over one card (4 corners as (-.5,-.5), (.5,-.5), (.5,.5), (-.5,.5) in card units), bowed as
    the viewer's bowCard. Returns local positions (9,3), uvs (9,2) and 8 triangles (indices into the 9)."""
    # find each corner by the sign of its card-space position
    order = []
    for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
        k = int(np.argmin((np.sign(corners_p[:, 0]) - sx) ** 2 + (np.sign(corners_p[:, 1]) - sy) ** 2))
        order.append(k)
    P = corners_p[order]
    U = corners_uv[order]
    pts, uvs = [], []
    for j in range(3):
        for i in range(3):
            fx, fy = i / 2, j / 2
            w = np.array([(1 - fx) * (1 - fy), fx * (1 - fy), fx * fy, (1 - fx) * fy])
            p = w @ P
            x, y = fx - 0.5, fy - 0.5
            p = p.copy()
            p[2] += BOW[0] * x * x + BOW[1] * y * y + BOW[2] * x * y
            pts.append(p)
            uvs.append(w @ U)
    tris = []
    for j in range(2):
        for i in range(2):
            a = j * 3 + i
            tris += [(a, a + 1, a + 4), (a, a + 4, a + 3)]
    return np.asarray(pts, np.float32), np.asarray(uvs, np.float32), np.asarray(tris, np.int32)


def read_tree(path, bow=True):
    """A tree GLB as plain arrays (z-up, model frame).

    Returns {'wood': {verts, normals, uvs, tris, material}, 'leaves': [{verts, uvs, tris, tint, material}],
             'materials': [{name, base_color, image, normal_image, alpha_cutoff}], 'images': [(bytes, mime, name)],
             'extras': asset extras}."""
    g = Glb(path)
    d = g.doc
    mats = []
    for i, m in enumerate(d.get("materials", [])):
        pbr = m.get("pbrMetallicRoughness", {})
        mats.append({"name": m.get("name", f"mat{i}"), "base_color": pbr.get("baseColorFactor", [1, 1, 1, 1]),
                     "roughness": pbr.get("roughnessFactor", 1.0), "image": g.material_image(i, "base"),
                     "normal_image": g.material_image(i, "normal"), "alpha_cutoff": m.get("alphaCutoff"),
                     "alpha_mode": m.get("alphaMode", "OPAQUE")})
    out = {"wood": [], "leaves": [], "materials": mats,
           "images": [g.image_bytes(i) for i in range(len(d.get("images", [])))],
           "extras": d.get("asset", {}).get("extras", {})}
    for node in d["nodes"]:
        if "mesh" not in node:
            continue
        if any(k in node for k in ("matrix", "rotation")):
            raise ValueError(f"{path}: node rotations are not expected in tree models")
        # translation and scale: quantised meshes (KHR_mesh_quantization) are dequantised by their node's transform
        T = np.asarray(node.get("translation", [0, 0, 0]), np.float64)
        S = np.asarray(node.get("scale", [1, 1, 1]), np.float64)
        for p in d["meshes"][node["mesh"]]["primitives"]:
            if p.get("mode", 4) != 4:
                continue
            pos = (g.accessor(p["attributes"]["POSITION"]).astype(np.float64) * S + T).astype(np.float32)
            uv = g.accessor(p["attributes"]["TEXCOORD_0"]).astype(np.float32) if "TEXCOORD_0" in p["attributes"] else None
            idx = g.accessor(p["indices"]).astype(np.int64).reshape(-1, 3)
            inst = node.get("extensions", {}).get("EXT_mesh_gpu_instancing", {}).get("attributes")
            if not inst:
                nrm = g.accessor(p["attributes"]["NORMAL"]).astype(np.float64) if "NORMAL" in p["attributes"] else None
                if nrm is not None:
                    nrm = nrm / np.maximum(np.abs(S), 1e-12)        # inverse-transpose of the node's scale
                    nrm = (nrm / np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)).astype(np.float32)
                out["wood"].append({"verts": yup_to_zup(pos), "normals": None if nrm is None else yup_to_zup(nrm),
                                    "uvs": uv, "tris": idx.astype(np.int32), "material": p.get("material")})
                continue
            if len(pos) != 4:
                raise ValueError(f"{path}: instanced leaf mesh with {len(pos)} vertices (expected a 4-vertex card)")
            T = g.accessor(inst["TRANSLATION"]).astype(np.float32)
            n = len(T)
            Q = g.accessor(inst["ROTATION"]).astype(np.float32) if "ROTATION" in inst else np.tile([0, 0, 0, 1], (n, 1)).astype(np.float32)
            S = g.accessor(inst["SCALE"]).astype(np.float32) if "SCALE" in inst else np.ones((n, 3), np.float32)
            C = g.accessor(inst["_COLOR_0"]).astype(np.float32)[:, :3] if "_COLOR_0" in inst else np.ones((n, 3), np.float32)
            if bow:
                cp, cuv, ct = bowed_card(pos, uv)
            else:
                cp, cuv, ct = pos.astype(np.float32), uv.astype(np.float32), idx.astype(np.int32)
            k = len(cp)
            # per instance: scale, rotate, translate the card vertices (glTF y-up), then to z-up
            v = cp[None, :, :] * S[:, None, :]
            v = quat_rotate(np.repeat(Q, k, 0), v.reshape(-1, 3)).reshape(n, k, 3) + T[:, None, :]
            verts = yup_to_zup(v.reshape(-1, 3))
            tris = (ct[None, :, :] + k * np.arange(n)[:, None, None]).reshape(-1, 3)
            out["leaves"].append({"verts": verts.astype(np.float32), "uvs": np.tile(cuv, (n, 1)),
                                  "tris": tris.astype(np.int32), "tint": np.repeat(C, k, 0),
                                  "material": p.get("material"), "cards": n})
    return out
