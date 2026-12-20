# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""End to end on the synthetic scene: every stage runs offline and the outputs carry evidence labels."""
import json

import numpy as np

LABELS = {"measured", "estimated", "guessed"}


def test_manifest(synthetic_scene):
    m = json.loads(synthetic_scene.path("out", "manifest.json").read_text())
    assert m["schema"] == "arborama.scene-manifest/1"
    assert len(m["trees"]) == 3, [t["height"] for t in m["trees"]]
    hs = sorted(t["height"] for t in m["trees"])
    assert abs(hs[-1] - 18) < 1.5 and abs(hs[0] - 9) < 1.5
    assert m["buildings"]["buildings"] == 1
    assert {s["role"] for s in m["sources"]} == {"lidar", "ortho"}
    assert all(s["attribution"] and s["licence"] for s in m["sources"])
    assert "not a tree inventory" in m["not_an_inventory"]


def test_every_part_labelled(synthetic_scene):
    m = json.loads(synthetic_scene.path("out", "manifest.json").read_text())
    for t in m["trees"]:
        ev = dict(t["evidence"])
        assert ev.pop("how_we_know")
        assert set(ev.values()) <= LABELS, ev
        assert ev["position"] == "estimated" and ev["height"] == "measured" and ev["branching"] == "guessed"
    assert m["terrain"]["evidence"]["shape"] in LABELS
    assert m["buildings"]["evidence"]["walls"] == "guessed"


def test_tree_models(synthetic_scene):
    out = synthetic_scene.path("out", "x").parent
    for d in (out / "trees").iterdir():
        st = json.loads((d / "stats.json").read_text())
        assert (d / "lod0.glb").stat().st_size > (d / "lod1.glb").stat().st_size
        assert abs(st["checks"]["height_error_m"]["value"]) < 1.5
        ev = json.loads((d / "evidence.json").read_text())
        assert ev["schema"] == "arborama.tree-evidence/1"
        assert all(p["status"] in LABELS for p in ev["parts"].values())
    assert list((out / "textures").glob("leaves_*.png")), "shared leaf texture missing"


def test_cone_reads_as_conifer(synthetic_scene):
    c = json.loads(synthetic_scene.path("work", "crowns.json").read_text())["crowns"]
    tall = max(c, key=lambda t: t["height"])
    assert tall["form"] == "conifer" and tall["form_basis"]["status"] == "guessed"


def test_credits(synthetic_scene):
    from arborama import outputs
    text = outputs.credits_text(synthetic_scene)
    assert "Synthetic test data made by the Arborama tests" in text and "Not a tree inventory" in text


def test_resumable(synthetic_scene, capsys):
    from arborama import cli
    cli.main(["build", str(synthetic_scene.root), "--stage", "surfaces,crowns"])
    assert "up to date" in capsys.readouterr().out


def test_viewer_folder(synthetic_scene):
    from arborama import viewer
    d = viewer.build_folder(synthetic_scene, log=lambda *a: None)
    assert (d / "index.html").exists() and (d / "data" / "manifest.json").exists()
    m = json.loads((d / "data" / "manifest.json").read_text())
    for t in m["trees"]:
        assert (d / "data" / t["model"]).exists()
    assert (d / "LICENSE").is_file() and (d / "NOTICE").is_file()


def test_glb_readable_by_blender_side(synthetic_scene):
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "blender" / "arborama_blender" / "glb_io.py"
    spec = importlib.util.spec_from_file_location("glb_io", p)
    g = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(g)
    d = next((synthetic_scene.path("out", "trees", "x").parent).iterdir())
    t = g.read_tree(d / "lod0.glb")
    assert t["wood"] and t["leaves"] and t["extras"]["evidence"]["branching"] == "guessed"
    assert all(len(im[0]) > 100 for im in t["images"])           # shared texture files resolve
    assert np.isfinite(t["wood"][0]["verts"]).all()


def test_schemas(synthetic_scene):
    import jsonschema
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "schemas"
    m = json.loads(synthetic_scene.path("out", "manifest.json").read_text())
    jsonschema.validate(m, json.loads((root / "scene-manifest-1.schema.json").read_text()))
    ts = json.loads((root / "tree-evidence-1.schema.json").read_text())
    for d in synthetic_scene.path("out", "trees", "x").parent.iterdir():
        jsonschema.validate(json.loads((d / "evidence.json").read_text()), ts)


def test_uncertainty(synthetic_scene):
    from arborama import uncertainty
    out = uncertainty.ensemble(synthetic_scene, members=3, workers=2, log=lambda *a: None)
    docs = [json.loads(f.read_text()) for f in out.glob("t*.json")]
    assert len(docs) == 3
    for d in docs:
        assert len(d["members"]) == 3 and not any("error" in m for m in d["members"])
        s = d["summary"]
        assert s["leaf_area_m2"]["mean"] > 0 and s["shade_m2_el45"]["mean"] > s["shade_m2_el70"]["mean"] * 0.8
        assert s["dbh_cm"]["sd"] > 0          # the allometry spread is drawn
    assert (out / "summary.csv").exists()
