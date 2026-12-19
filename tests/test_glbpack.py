# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
import json

import numpy as np


def test_pack_round_trip(tmp_path):
    from arborama.trees import gltf, glbpack
    rng = np.random.default_rng(0)
    V = (rng.random((500, 3)) * [4, 9, 3] + [1, 2, 0]).astype(np.float32)
    N = rng.normal(size=(500, 3)).astype(np.float32)
    N /= np.linalg.norm(N, axis=1, keepdims=True)
    F = rng.integers(0, 500, (800, 3)).astype(np.uint32)
    g = gltf.GLB()
    m = g.material("m", None)
    me = g.mesh("w", gltf.to_gltf(V), gltf.to_gltf(N), rng.random((500, 2)).astype(np.float32) * 3, F, m)
    q = rng.normal(size=(50, 4))
    q /= np.linalg.norm(q, axis=1, keepdims=True)
    card = g.mesh("c", *gltf.card_quad(0, 0, 1, 1), m)
    g.save(str(tmp_path / "a.glb"), [g.node("w", me), g.node("c", card, instancing={
        "TRANSLATION": (rng.random((50, 3)).astype(np.float32), "VEC3"),
        "ROTATION": (q.astype(np.float32), "VEC4"), "SCALE": (np.ones((50, 3), np.float32), "VEC3")})])
    r = glbpack.pack(str(tmp_path / "a.glb"), str(tmp_path / "b.glb"))
    assert r["after"] < r["before"]
    da, ba = glbpack._read(str(tmp_path / "a.glb"))
    db, bb = glbpack._read(str(tmp_path / "b.glb"))
    assert "KHR_mesh_quantization" in db["extensionsRequired"]
    node = db["nodes"][0]
    pa = glbpack._accessor(da, ba, da["meshes"][0]["primitives"][0]["attributes"]["POSITION"])
    pb = glbpack._accessor(db, bb, db["meshes"][0]["primitives"][0]["attributes"]["POSITION"]) * node["scale"] + node["translation"]
    assert np.abs(pa - pb).max() < 1e-3
    ia = glbpack._accessor(da, ba, da["meshes"][0]["primitives"][0]["indices"]).ravel()
    ib = glbpack._accessor(db, bb, db["meshes"][0]["primitives"][0]["indices"]).ravel()
    assert (ia == ib).all() and db["accessors"][db["meshes"][0]["primitives"][0]["indices"]]["componentType"] == 5123
    rot = glbpack._accessor(db, bb, db["nodes"][1]["extensions"]["EXT_mesh_gpu_instancing"]["attributes"]["ROTATION"])
    assert np.abs(rot - q).max() < 1e-4
    assert glbpack.pack(str(tmp_path / "b.glb"))["skipped"] == "already packed"
    json.dumps(db)
