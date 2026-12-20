# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Minimal binary glTF 2.0 (.glb) writer.

Local frame (x east, y north, z up) is written as glTF y-up: (x, z, -y).
Foliage cards use EXT_mesh_gpu_instancing (one node per card variant, with
per-instance TRANSLATION / ROTATION / SCALE). The extension is listed as used,
not required.
"""
from __future__ import annotations

import io
import json
import struct

import numpy as np
from PIL import Image

FLOAT, UINT32 = 5126, 5125
ARRAY_BUFFER, ELEMENT_ARRAY_BUFFER = 34962, 34963


def to_gltf(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    return np.c_[v[:, 0], v[:, 2], -v[:, 1]].astype(np.float32)


def quat_from_matrix(R: np.ndarray) -> np.ndarray:
    """Rotation matrices (N,3,3) -> quaternions (N,4) as x,y,z,w."""
    m = R
    t = m[:, 0, 0] + m[:, 1, 1] + m[:, 2, 2]
    q = np.zeros((len(m), 4))
    c0 = t > 0
    s = np.sqrt(np.maximum(t[c0] + 1.0, 1e-12)) * 2
    q[c0, 3] = 0.25 * s
    q[c0, 0] = (m[c0, 2, 1] - m[c0, 1, 2]) / s
    q[c0, 1] = (m[c0, 0, 2] - m[c0, 2, 0]) / s
    q[c0, 2] = (m[c0, 1, 0] - m[c0, 0, 1]) / s
    r = ~c0
    i0 = r & (m[:, 0, 0] > m[:, 1, 1]) & (m[:, 0, 0] > m[:, 2, 2])
    i1 = r & ~i0 & (m[:, 1, 1] > m[:, 2, 2])
    i2 = r & ~i0 & ~i1
    s = np.sqrt(np.maximum(1.0 + m[i0, 0, 0] - m[i0, 1, 1] - m[i0, 2, 2], 1e-12)) * 2
    q[i0] = np.c_[0.25 * s, (m[i0, 0, 1] + m[i0, 1, 0]) / s, (m[i0, 0, 2] + m[i0, 2, 0]) / s, (m[i0, 2, 1] - m[i0, 1, 2]) / s]
    s = np.sqrt(np.maximum(1.0 + m[i1, 1, 1] - m[i1, 0, 0] - m[i1, 2, 2], 1e-12)) * 2
    q[i1] = np.c_[(m[i1, 0, 1] + m[i1, 1, 0]) / s, 0.25 * s, (m[i1, 1, 2] + m[i1, 2, 1]) / s, (m[i1, 0, 2] - m[i1, 2, 0]) / s]
    s = np.sqrt(np.maximum(1.0 + m[i2, 2, 2] - m[i2, 0, 0] - m[i2, 1, 1], 1e-12)) * 2
    q[i2] = np.c_[(m[i2, 0, 2] + m[i2, 2, 0]) / s, (m[i2, 1, 2] + m[i2, 2, 1]) / s, 0.25 * s, (m[i2, 1, 0] - m[i2, 0, 1]) / s]
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    return q.astype(np.float32)


def card_rotations(normal_local: np.ndarray, roll: np.ndarray) -> np.ndarray:
    """Quaternions turning a quad in the glTF XY plane (normal +Z) to face `normal`."""
    n = to_gltf(normal_local).astype(np.float64)
    n /= np.linalg.norm(n, axis=1, keepdims=True)
    up = np.array([0, 1.0, 0])
    hint = np.where(np.abs(n[:, 1:2]) > 0.95, np.array([1.0, 0, 0]), up)
    x = np.cross(hint, n)
    x /= np.linalg.norm(x, axis=1, keepdims=True)
    y = np.cross(n, x)
    c, s = np.cos(roll)[:, None], np.sin(roll)[:, None]
    xr = c * x + s * y
    yr = -s * x + c * y
    R = np.stack([xr, yr, n], axis=2)       # columns
    return quat_from_matrix(R)


def tangents(pos, nrm, uv, faces) -> np.ndarray:
    """Per-vertex tangents (N, 4: xyz and handedness w = +-1) for normal mapping, from each triangle's UV
    gradients summed per vertex and made orthogonal to the normal (Lengyel's method). Vertices with no usable UV
    gradient get any unit vector orthogonal to the normal."""
    P = np.asarray(pos, np.float64)
    N = np.asarray(nrm, np.float64)
    U = np.asarray(uv, np.float64)
    F = np.asarray(faces, np.int64).reshape(-1, 3)
    p0, p1, p2 = P[F[:, 0]], P[F[:, 1]], P[F[:, 2]]
    w0, w1, w2 = U[F[:, 0]], U[F[:, 1]], U[F[:, 2]]
    e1, e2 = p1 - p0, p2 - p0
    d1, d2 = w1 - w0, w2 - w0
    det = d1[:, 0] * d2[:, 1] - d2[:, 0] * d1[:, 1]
    r = np.where(np.abs(det) > 1e-12, 1.0 / np.where(det == 0, 1, det), 0.0)[:, None]
    sdir = (e1 * d2[:, 1:2] - e2 * d1[:, 1:2]) * r
    tdir = (e2 * d1[:, 0:1] - e1 * d2[:, 0:1]) * r
    T = np.zeros_like(P)
    B = np.zeros_like(P)
    for k in range(3):
        np.add.at(T, F[:, k], sdir)
        np.add.at(B, F[:, k], tdir)
    T = T - N * (N * T).sum(1, keepdims=True)
    ln = np.linalg.norm(T, axis=1)
    bad = ln < 1e-9
    if bad.any():                       # any unit vector orthogonal to the normal
        a = np.where(np.abs(N[bad, 0:1]) < 0.9, [[1.0, 0, 0]], [[0, 1.0, 0]])
        t = a - N[bad] * (N[bad] * a).sum(1, keepdims=True)
        T[bad] = t
        ln[bad] = np.linalg.norm(t, axis=1)
    T /= np.maximum(ln, 1e-12)[:, None]
    w = np.where((np.cross(N, T) * B).sum(1) < 0, -1.0, 1.0)
    return np.c_[T, w].astype(np.float32)


class GLB:
    def __init__(self):
        self.j = {"asset": {"version": "2.0", "generator": "arborama"}, "scene": 0, "scenes": [{"nodes": []}],
                  "nodes": [], "meshes": [], "materials": [], "accessors": [], "bufferViews": [],
                  "buffers": [], "images": [], "textures": [], "samplers": []}
        self.bin = bytearray()

    def _view(self, data: bytes, target: int | None = None) -> int:
        while len(self.bin) % 4:
            self.bin.append(0)
        bv = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            bv["target"] = target
        self.bin.extend(data)
        self.j["bufferViews"].append(bv)
        return len(self.j["bufferViews"]) - 1

    def accessor(self, arr: np.ndarray, kind: str, target: int | None = ARRAY_BUFFER, minmax: bool = False) -> int:
        arr = np.ascontiguousarray(arr)
        ct = UINT32 if arr.dtype == np.uint32 else FLOAT
        if ct == FLOAT:
            arr = arr.astype(np.float32)
        bv = self._view(arr.tobytes(), target)
        acc = {"bufferView": bv, "componentType": ct, "count": int(len(arr)), "type": kind}
        if minmax:
            a2 = arr.reshape(len(arr), -1)
            acc["min"] = [float(x) for x in a2.min(0)]
            acc["max"] = [float(x) for x in a2.max(0)]
        self.j["accessors"].append(acc)
        return len(self.j["accessors"]) - 1

    def image(self, rgba: np.ndarray, name: str, wrap_repeat: bool = True, mirror: bool = False) -> int:
        buf = io.BytesIO()
        mode = "RGBA" if rgba.shape[-1] == 4 else "RGB"
        Image.fromarray(rgba, mode).save(buf, "PNG", optimize=True)
        bv = self._view(buf.getvalue())
        self.j["images"].append({"bufferView": bv, "mimeType": "image/png", "name": name})
        wrap = 33648 if mirror else (10497 if wrap_repeat else 33071)
        self.j["samplers"].append({"magFilter": 9729, "minFilter": 9987, "wrapS": wrap, "wrapT": wrap})
        self.j["textures"].append({"source": len(self.j["images"]) - 1, "sampler": len(self.j["samplers"]) - 1})
        return len(self.j["textures"]) - 1

    def image_bytes(self, data: bytes, name: str, mime: str = "image/jpeg", clamp: bool = True) -> int:
        """An already-encoded image (JPEG or PNG) as a texture."""
        bv = self._view(data)
        self.j["images"].append({"bufferView": bv, "mimeType": mime, "name": name})
        wrap = 33071 if clamp else 10497
        self.j["samplers"].append({"magFilter": 9729, "minFilter": 9987, "wrapS": wrap, "wrapT": wrap})
        self.j["textures"].append({"source": len(self.j["images"]) - 1, "sampler": len(self.j["samplers"]) - 1})
        return len(self.j["textures"]) - 1

    def image_uri(self, uri: str, name: str, mime: str = "image/png", wrap_repeat: bool = True,
                  mirror: bool = False) -> int:
        """A texture from an external file (a relative URI), shared between models."""
        self.j["images"].append({"uri": uri, "mimeType": mime, "name": name})
        wrap = 33648 if mirror else (10497 if wrap_repeat else 33071)
        self.j["samplers"].append({"magFilter": 9729, "minFilter": 9987, "wrapS": wrap, "wrapT": wrap})
        self.j["textures"].append({"source": len(self.j["images"]) - 1, "sampler": len(self.j["samplers"]) - 1,
                                   "name": name})
        return len(self.j["textures"]) - 1

    def material(self, name: str, tex: int | None, alpha_cutoff: float | None = None, double: bool = False,
                 rough: float = 0.9, colour=(1, 1, 1, 1), normal_tex: int | None = None,
                 normal_scale: float = 1.0) -> int:
        pbr = {"baseColorFactor": [float(c) for c in colour], "metallicFactor": 0.0, "roughnessFactor": rough}
        if tex is not None:
            pbr["baseColorTexture"] = {"index": tex}
        m = {"name": name, "pbrMetallicRoughness": pbr, "doubleSided": double}
        if normal_tex is not None:
            m["normalTexture"] = {"index": normal_tex, "scale": normal_scale}
        if alpha_cutoff is not None:
            m["alphaMode"] = "MASK"
            m["alphaCutoff"] = alpha_cutoff
        self.j["materials"].append(m)
        return len(self.j["materials"]) - 1

    def mesh(self, name: str, pos, nrm, uv, faces, mat: int, colors=None) -> int:
        """A mesh; a material with a normal map gets per-vertex tangents (glTF asks for them)."""
        attrs = {"POSITION": self.accessor(pos, "VEC3", minmax=True), "NORMAL": self.accessor(nrm, "VEC3")}
        if uv is not None:
            attrs["TEXCOORD_0"] = self.accessor(uv, "VEC2")
            if "normalTexture" in self.j["materials"][mat]:
                attrs["TANGENT"] = self.accessor(tangents(pos, nrm, uv, faces), "VEC4")
        if colors is not None:
            attrs["COLOR_0"] = self.accessor(np.asarray(colors, np.float32), "VEC3")
        ind = self.accessor(np.asarray(faces, np.uint32).ravel(), "SCALAR", ELEMENT_ARRAY_BUFFER)
        self.j["meshes"].append({"name": name, "primitives": [{"attributes": attrs, "indices": ind, "material": mat}]})
        return len(self.j["meshes"]) - 1

    def node(self, name: str, mesh: int | None = None, children=None, instancing: dict | None = None) -> int:
        n = {"name": name}
        if mesh is not None:
            n["mesh"] = mesh
        if children:
            n["children"] = children
        if instancing:
            attrs = {k: self.accessor(v, t, target=None) for k, (v, t) in instancing.items()}
            n["extensions"] = {"EXT_mesh_gpu_instancing": {"attributes": attrs}}
            self.j.setdefault("extensionsUsed", [])
            if "EXT_mesh_gpu_instancing" not in self.j["extensionsUsed"]:
                self.j["extensionsUsed"].append("EXT_mesh_gpu_instancing")
        self.j["nodes"].append(n)
        return len(self.j["nodes"]) - 1

    def save(self, path: str, root_nodes: list[int], extras: dict | None = None):
        self.j["scenes"][0]["nodes"] = root_nodes
        if extras:
            self.j["asset"]["extras"] = extras
        self.j["buffers"] = [{"byteLength": len(self.bin)}]
        for k in ["images", "textures", "samplers", "materials"]:
            if not self.j[k]:
                del self.j[k]
        js = json.dumps(self.j, separators=(",", ":")).encode()
        js += b" " * ((4 - len(js) % 4) % 4)
        while len(self.bin) % 4:
            self.bin.append(0)
        total = 12 + 8 + len(js) + 8 + len(self.bin)
        with open(path, "wb") as f:
            f.write(struct.pack("<III", 0x46546C67, 2, total))
            f.write(struct.pack("<II", len(js), 0x4E4F534A))
            f.write(js)
            f.write(struct.pack("<II", len(self.bin), 0x004E4942))
            f.write(self.bin)
        return total


def card_quad(u0: float, v0: float, u1: float, v1: float):
    """Unit quad in the glTF XY plane, base at the centre, normal +Z; UVs into an atlas cell."""
    pos = np.array([[-0.5, -0.5, 0], [0.5, -0.5, 0], [0.5, 0.5, 0], [-0.5, 0.5, 0]], np.float32)
    nrm = np.tile(np.array([[0, 0, 1.0]], np.float32), (4, 1))
    uv = np.array([[u0, v1], [u1, v1], [u1, v0], [u0, v0]], np.float32)
    faces = np.array([[0, 1, 2], [0, 2, 3]], np.uint32)
    return pos, nrm, uv, faces


def write_glb(path, tid, wm, bark, tile_m, cards, atlas, grid, extras=None, extra_meshes=(), bark_normal=None,
              seed: int = 0, shared: dict | None = None, tint=None):
    """One tree as a GLB: wood (bark tiles by mirroring, normal map) and leaf cards instanced per atlas tile and
    shade level with EXT_mesh_gpu_instancing (three materials darkened by baseColorFactor, so every viewer shows
    the shading), per-card colour jitter in _COLOR_0 (three.js reads it; other viewers ignore it)."""
    from .foliage import SHADE_FACTORS
    g = GLB()
    shared = shared or {}
    if shared.get("bark"):
        btex = g.image_uri(shared["bark"], shared["bark"].rsplit("/", 1)[-1][:-4], mirror=True)
    else:
        btex = g.image(bark, "bark", mirror=True)
    if shared.get("bark_normal"):
        ntex = g.image_uri(shared["bark_normal"], shared["bark_normal"].rsplit("/", 1)[-1][:-4], mirror=True)
    else:
        ntex = g.image(bark_normal, "bark_normal", mirror=True) if bark_normal is not None else None
    bmat = g.material("bark", btex, rough=0.95, normal_tex=ntex)
    wmesh = g.mesh("wood", to_gltf(wm.positions), to_gltf(wm.normals), wm.uvs, wm.faces, bmat)
    children = [g.node("wood", wmesh)]
    if cards is not None and len(cards.pos):
        rng = np.random.default_rng(seed)
        if shared.get("atlas"):
            ftex = g.image_uri(shared["atlas"], shared["atlas"].rsplit("/", 1)[-1][:-4], wrap_repeat=False)
        else:
            ftex = g.image(atlas, "foliage_atlas", wrap_repeat=False)
        shade = cards.shade if cards.shade is not None else np.full(len(cards.pos), 2)
        mats = [g.material(f"foliage_shade{lv}", ftex, alpha_cutoff=0.45, double=True, rough=0.75,
                           colour=(f, f, f, 1.0)) for lv, f in enumerate(SHADE_FACTORS)]
        nx, ny = grid
        quats = card_rotations(cards.normal, cards.roll)
        T = to_gltf(cards.pos)
        # per-card colour jitter: value +-6%, a little shift between green and yellow
        jit = np.clip(1 + rng.normal(0, 0.06, (len(T), 1)) + rng.normal(0, 0.03, (len(T), 3)) * [1, 0.5, 1], 0.75, 1.2)
        if tint is not None:
            jit = jit * np.asarray(tint, float)[None, :]
        tile_px = atlas.shape[1] // nx
        for k in range(nx * ny):
            y, x = divmod(k, nx)
            pad = 0.5 / tile_px
            q = card_quad(x / nx + pad, y / ny + pad, (x + 1) / nx - pad, (y + 1) / ny - pad)
            for lv in range(3):
                sel = (cards.variant == k) & (shade == lv)
                if not sel.any():
                    continue
                m = g.mesh(f"leaf_card_{k}_s{lv}", *q, mats[lv])
                Sc = np.repeat(cards.scale[sel, None], 3, axis=1).astype(np.float32)
                children.append(g.node(f"leaf_cards_{k}_s{lv}", m, instancing={
                    "TRANSLATION": (T[sel], "VEC3"), "ROTATION": (quats[sel], "VEC4"), "SCALE": (Sc, "VEC3"),
                    "_COLOR_0": (jit[sel].astype(np.float32), "VEC3")}))
    for item in extra_meshes:
        name, mm, rgba = item[:3]
        opts = item[3] if len(item) > 3 else {}
        tex = g.image(rgba, name, wrap_repeat=opts.get("repeat", False), mirror=opts.get("mirror", False))
        ntex = (g.image(opts["normal"], name + "_normal", mirror=opts.get("mirror", False))
                if opts.get("normal") is not None else None)
        mat = g.material(name, tex, alpha_cutoff=opts.get("alpha_cutoff", 0.45), double=opts.get("double", True),
                         rough=opts.get("rough", 0.8), normal_tex=ntex)
        me = g.mesh(name, to_gltf(mm.positions), to_gltf(mm.normals), mm.uvs, mm.faces, mat)
        children.append(g.node(name, me))
    root = g.node(f"tree_{tid}", children=children)
    return g.save(path, [root], extras=extras)
