# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Make GLB files smaller without changing what they draw (beyond quantisation error).

  * positions of every non-instanced mesh: normalised int16 under the node's translation and scale
    (KHR_mesh_quantization; error below 1/65,000 of the mesh's extent: 0.3 mm on a 20 m tree)
  * normals: normalised int8; tangents stay float (turned to match the node's scale); texture coordinates stay
    float (bark tiles repeat past 1)
  * indices: uint16 when the mesh has fewer than 65,536 vertices
  * instanced leaf cards (EXT_mesh_gpu_instancing): ROTATION as normalised int16; TRANSLATION and SCALE stay float
    (the extension requires it), the per-card colour stays float (it goes above 1)
  * buffer views are rebuilt with no gaps; images are kept byte for byte
KHR_mesh_quantization is read by three.js, CesiumJS, Blender's glTF importer and Arborama's own Blender reader.
"""
from __future__ import annotations

import json
import os
import struct

import numpy as np

COMP = {5126: np.float32, 5125: np.uint32, 5123: np.uint16, 5122: np.int16, 5121: np.uint8, 5120: np.int8}
CODE = {np.dtype(v): k for k, v in COMP.items()}
NCOMP = {"SCALAR": 1, "VEC2": 2, "VEC3": 3, "VEC4": 4, "MAT4": 16}


def _read(path):
    b = open(path, "rb").read()
    if b[:4] != b"glTF":
        raise ValueError(f"{path}: not a GLB")
    n = struct.unpack("<I", b[12:16])[0]
    doc = json.loads(b[20:20 + n])
    off, binc = 20 + n, b""
    while off < len(b):
        ln, kind = struct.unpack("<II", b[off:off + 8])
        if kind == 0x004E4942:
            binc = b[off + 8:off + 8 + ln]
        off += 8 + ln
    return doc, binc


def _accessor(doc, binc, i):
    a = doc["accessors"][i]
    v = doc["bufferViews"][a["bufferView"]]
    dt = np.dtype(COMP[a["componentType"]])
    k = NCOMP[a["type"]]
    start = v.get("byteOffset", 0) + a.get("byteOffset", 0)
    stride = v.get("byteStride", 0)
    if stride and stride != dt.itemsize * k:
        raw = np.frombuffer(binc, np.uint8, count=stride * (a["count"] - 1) + dt.itemsize * k, offset=start)
        arr = np.lib.stride_tricks.as_strided(raw, (a["count"], dt.itemsize * k), (stride, 1)).copy()
        arr = arr.view(dt).reshape(a["count"], k)
    else:
        arr = np.frombuffer(binc, dt, count=a["count"] * k, offset=start).reshape(a["count"], k)
    if a.get("normalized"):
        arr = np.maximum(arr.astype(np.float32) / np.iinfo(dt).max, -1.0)
    return arr


class _Out:
    def __init__(self):
        self.bin = bytearray()
        self.views = []
        self.accessors = []

    def view(self, data: bytes, target=None, stride=None) -> int:
        while len(self.bin) % 4:
            self.bin.append(0)
        v = {"buffer": 0, "byteOffset": len(self.bin), "byteLength": len(data)}
        if target:
            v["target"] = target
        if stride:
            v["byteStride"] = stride
        self.bin.extend(data)
        self.views.append(v)
        return len(self.views) - 1

    def accessor(self, arr: np.ndarray, kind: str, target=None, normalized=False, minmax=False) -> int:
        arr = np.ascontiguousarray(arr)
        k = NCOMP[kind]
        arr = arr.reshape(len(arr), k)
        size = arr.dtype.itemsize * k
        stride = None
        data = arr
        if target == 34962 and size % 4:            # vertex attributes: elements aligned to 4 bytes
            pad = (4 - size % 4) // arr.dtype.itemsize
            data = np.concatenate([arr, np.zeros((len(arr), pad), arr.dtype)], 1)
            stride = data.dtype.itemsize * data.shape[1]
        acc = {"bufferView": self.view(np.ascontiguousarray(data).tobytes(), target, stride),
               "componentType": CODE[arr.dtype], "count": int(len(arr)), "type": kind}
        if normalized:
            acc["normalized"] = True
        if minmax:
            acc["min"] = [float(x) for x in arr.min(0)]
            acc["max"] = [float(x) for x in arr.max(0)]
        self.accessors.append(acc)
        return len(self.accessors) - 1


def pack(src: str, dst: str | None = None) -> dict:
    """Rewrite one GLB quantised; returns {before, after} bytes. dst defaults to src (atomic replace)."""
    doc, binc = _read(src)
    if "KHR_mesh_quantization" in doc.get("extensionsUsed", []):
        n = os.path.getsize(src)
        return {"before": n, "after": n, "skipped": "already packed"}
    out = _Out()
    remap_img = {}
    for i, im in enumerate(doc.get("images", [])):
        if "bufferView" in im:
            v = doc["bufferViews"][im["bufferView"]]
            o = v.get("byteOffset", 0)
            remap_img[i] = out.view(binc[o:o + v["byteLength"]])
            im["bufferView"] = remap_img[i]
    node_of_mesh = {}
    for ni, node in enumerate(doc.get("nodes", [])):
        if "mesh" in node:
            node_of_mesh.setdefault(node["mesh"], []).append(ni)
    for mi, mesh in enumerate(doc.get("meshes", [])):
        nodes = node_of_mesh.get(mi, [])
        instanced = any("EXT_mesh_gpu_instancing" in doc["nodes"][n].get("extensions", {}) for n in nodes)
        quant = (not instanced and len(nodes) == 1 and not any(k in doc["nodes"][nodes[0]]
                                                                for k in ("matrix", "rotation", "scale", "translation")))
        if quant:
            P = np.vstack([_accessor(doc, binc, p["attributes"]["POSITION"]) for p in mesh["primitives"]]).astype(np.float64)
            lo, hi = P.min(0), P.max(0)
            c = (lo + hi) / 2
            h = np.maximum((hi - lo) / 2, 1e-6)
            doc["nodes"][nodes[0]]["translation"] = [float(x) for x in c]
            doc["nodes"][nodes[0]]["scale"] = [float(x) for x in h]
        for p in mesh["primitives"]:
            at = p["attributes"]
            newat = {}
            for name, ai in at.items():
                arr = _accessor(doc, binc, ai)
                kind = doc["accessors"][ai]["type"]
                if quant and name == "POSITION":
                    q = np.round((arr.astype(np.float64) - c) / h * 32767).clip(-32767, 32767).astype(np.int16)
                    newat[name] = out.accessor(q, "VEC3", 34962, normalized=True, minmax=True)
                elif quant and name == "NORMAL":
                    nrm = arr.astype(np.float64) * h        # the node's scale squashes normals: pre-stretch them
                    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-12)
                    newat[name] = out.accessor(np.round(nrm * 127).astype(np.int8), "VEC3", 34962, normalized=True)
                elif quant and name == "TANGENT":
                    t = arr.astype(np.float64)
                    tx = t[:, :3] / h                       # directions scale with the node: pre-shrink them
                    tx /= np.maximum(np.linalg.norm(tx, axis=1, keepdims=True), 1e-12)
                    newat[name] = out.accessor(np.c_[tx, np.sign(t[:, 3:4]) + (t[:, 3:4] == 0)].astype(np.float32),
                                               "VEC4", 34962)
                elif name == "POSITION":
                    newat[name] = out.accessor(arr.astype(np.float32), kind, 34962, minmax=True)
                elif name.startswith("COLOR") and doc["accessors"][ai].get("normalized"):
                    newat[name] = out.accessor(_accessor_raw(doc, binc, ai), kind, 34962, normalized=True)
                else:
                    newat[name] = out.accessor(arr.astype(np.float32), kind, 34962)
            p["attributes"] = newat
            if "indices" in p:
                idx = _accessor(doc, binc, p["indices"]).ravel()
                nv = len(_accessor(doc, binc, at["POSITION"]))
                idx = idx.astype(np.uint16 if nv < 65536 else np.uint32)
                p["indices"] = out.accessor(idx, "SCALAR", 34963)
    for node in doc.get("nodes", []):
        inst = node.get("extensions", {}).get("EXT_mesh_gpu_instancing", {}).get("attributes")
        if not inst:
            continue
        new = {}
        for name, ai in inst.items():
            arr = _accessor(doc, binc, ai)
            if name == "ROTATION":
                q = arr.astype(np.float64)
                q /= np.maximum(np.linalg.norm(q, axis=1, keepdims=True), 1e-12)
                new[name] = out.accessor(np.round(q * 32767).astype(np.int16), "VEC4", normalized=True)
            else:
                new[name] = out.accessor(arr.astype(np.float32), doc["accessors"][ai]["type"])
        node["extensions"]["EXT_mesh_gpu_instancing"]["attributes"] = new
    doc["accessors"] = out.accessors
    doc["bufferViews"] = out.views
    doc["buffers"] = [{"byteLength": len(out.bin)}]
    for key in ("extensionsUsed", "extensionsRequired"):
        doc.setdefault(key, [])
        if "KHR_mesh_quantization" not in doc[key]:
            doc[key].append("KHR_mesh_quantization")
    js = json.dumps(doc, separators=(",", ":")).encode()
    js += b" " * ((4 - len(js) % 4) % 4)
    while len(out.bin) % 4:
        out.bin.append(0)
    total = 12 + 8 + len(js) + 8 + len(out.bin)
    dst = dst or src
    tmp = f"{dst}.{os.getpid()}.partial"
    with open(tmp, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A))
        f.write(js)
        f.write(struct.pack("<II", len(out.bin), 0x004E4942))
        f.write(out.bin)
    before = os.path.getsize(src)
    os.replace(tmp, dst)
    return {"before": before, "after": total}


def _accessor_raw(doc, binc, i):
    a = dict(doc["accessors"][i])
    a.pop("normalized", None)
    d2 = dict(doc)
    d2["accessors"] = list(doc["accessors"])
    d2["accessors"][i] = a
    return _accessor(d2, binc, i)
