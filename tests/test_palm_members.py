# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Palms and cabbage trees: the stem is built and scored at the estimated or drawn diameter, and `arborama
uncertainty` members work for them. The source hash covers the package's code and nothing else."""
from __future__ import annotations

import json
import math
import shutil
from pathlib import Path

import numpy as np
import pytest

from arborama import quantities, uncertainty

OPTS = {"dbh_height_m": 1.4, "trunk_height_m": 1.3, "lat_deg": -41.3, "convergence_deg": 1.2, "seed": 0}
KINDS = {"phoenix": {"form": "broadleaf", "genus": "Phoenix"}, "palm": {"form": "palm"},
         "cordyline": {"form": "broadleaf", "genus": "Cordyline"}}


def _entry(kind):
    from arborama import library
    lib = library.load()
    e = {"key": f"t-{kind}", "x": 0.0, "y": 0.0, "z": 0.0, "height": 9.0, "crown_radius": 2.5, **KINDS[kind]}
    return {**e, "atlas": library.atlas_for(lib, None, e["form"], e["key"])}, lib


def _returns(seed=3, n=300):
    rng = np.random.default_rng(seed)
    a, d = rng.uniform(0, 2 * np.pi, n), 2.5 * np.sqrt(rng.random(n))
    return np.c_[d * np.sin(a), d * np.cos(a), rng.uniform(5.5, 9.0, n)]


def _spec(kind, dbh=None, **entry):
    from arborama.trees import allometry, procedural
    e, _ = _entry(kind)
    spec = procedural.make_spec({**e, **entry}, _returns(), None, allometry.params("global"))
    if dbh is not None:
        spec.dbh = dbh
    return spec


@pytest.mark.parametrize("kind", KINDS)
@pytest.mark.parametrize("dbh", [0.05, 0.40, 0.90])
def test_the_stem_is_built_at_the_drawn_diameter(kind, dbh, tmp_path):
    from arborama.trees import procedural
    parts = {}
    st = procedural.build_tree(_spec(kind, dbh), str(tmp_path), log=lambda *a: None, render_debug=False, parts=parts)
    sk = parts["skeleton"]
    _, d = quantities.stem_at(sk.pos, sk.parent, parts["radii"], 1.4)
    assert d == pytest.approx(dbh, rel=1e-9)
    assert st["dbh_model_cm"] == pytest.approx(100 * dbh, abs=0.051)
    ev = json.loads((tmp_path / "evidence.json").read_text())["parts"]["dbh"]
    assert ev["status"] == "estimated" and "built_value" not in ev


def test_a_palm_built_from_the_lidar_alone_takes_the_allometric_diameter(tmp_path):
    from arborama.trees import procedural
    spec = _spec("phoenix")
    st = procedural.build_tree(spec, str(tmp_path), log=lambda *a: None, render_debug=False)
    ev = json.loads((tmp_path / "evidence.json").read_text())["parts"]["dbh"]
    assert st["dbh_model_cm"] == pytest.approx(100 * spec.estimates["dbh"], abs=0.051)
    assert ev["value"] == pytest.approx(spec.estimates["dbh"], abs=6e-4)
    assert "palm stems do not follow" in ev["basis"] and ev["template_value"] == 0.84


def test_a_clump_records_the_diameter_its_stems_are_built_at(tmp_path):
    from arborama.trees import procedural
    spec = _spec("palm", 0.30)
    spec.stems = 4
    st = procedural.build_tree(spec, str(tmp_path), log=lambda *a: None, render_debug=False)
    ev = json.loads((tmp_path / "evidence.json").read_text())["parts"]["dbh"]
    assert ev["built_value"] == pytest.approx(0.30 * 1.15 / 2, abs=6e-4) and ev["built_limit"]
    assert st["dbh_model_cm"] == pytest.approx(30 * 1.15 / 2, abs=0.051)


@pytest.mark.parametrize("kind", KINDS)
def test_members_build_and_carry_the_scored_quantities(kind, tmp_path):
    from arborama.trees import allometry
    e, lib = _entry(kind)
    allom = allometry.params("global")
    est = _spec(kind).estimates["dbh"]
    rows = []
    for k in range(3):
        rows.append(uncertainty.member(e, _returns(), allom, None, None, lib, k, np.random.default_rng(k),
                                       opts={**OPTS, "surfaces_dir": str(tmp_path)}, ref=e,
                                       sample_rng=np.random.default_rng(100 + k)))
        draw = est * math.exp(np.random.default_rng(k).normal(0, 0.45))
        assert rows[-1]["scored"]["dbh_cm"] == pytest.approx(100 * draw, rel=1e-6)
    r = rows[0]
    assert r["leaf_area_m2"] > 1 and r["scored"]["shadow_day_m2h"] > 0 and r["scored"]["wood_volume_5cm_m3"] > 0
    assert set("".join(r["envelope"]["class"])) == {"p"}            # a template crown: nothing measured or blended
    assert r["envelope_cells"]["wood"]["samples"] > 0
    assert r["envelope_cells"]["leaf_on"]["samples"] > r["envelope_cells"]["wood"]["samples"]
    s = np.load(tmp_path / "m00.npz")
    assert len(s["card_pos"]) and len(s["wood_r"])
    summ = uncertainty.summarise(rows)
    assert summ["scored"]["dbh_cm"]["n"] == 3 and all(v is not None for v in uncertainty.spreads(rows).values())


def test_palm_fronds_are_leaves_not_wood(tmp_path):
    from arborama.trees import procedural
    parts = {}
    procedural.build_tree(_spec("phoenix", 0.40), str(tmp_path), log=lambda *a: None, render_debug=False, parts=parts)
    r = parts["radii"]
    assert np.allclose(r, 0.20) and parts["skeleton"].parent[0] == -1
    v = quantities.wood_volume_over(parts["skeleton"].pos, parts["skeleton"].parent, r, 0.0)
    top = parts["skeleton"].pos[:, 2].max()
    assert math.pi * 0.04 * top <= v < math.pi * 0.04 * (top + 0.12) * 1.02


def test_mesh_cards_keep_the_mesh_area():
    from arborama.trees.mesh import Mesh
    from arborama.trees.procedural import _mesh_cards
    P = np.array([[0, 0, 0], [2, 0, 0], [0, 3, 0], [2, 3, 0], [0, 0, 1]], np.float32)
    F = np.array([[0, 1, 2], [1, 3, 2], [0, 0, 4]], np.uint32)          # two of 3 m2 and one of no area
    c = _mesh_cards(Mesh(P, P, P[:, :2], F))
    assert len(c.pos) == 2 and (c.scale ** 2).sum() == pytest.approx(6.0)
    assert np.allclose(np.abs(c.normal), [[0, 0, 1], [0, 0, 1]])


def test_the_source_hash_reads_the_code_and_nothing_else(tmp_path, monkeypatch):
    src = Path(uncertainty.__file__).resolve().parent
    assert not [p for p in src.rglob("*") if p.is_file() and p.suffix not in (".py", ".pyc", ".pyo")
                and not p.name.startswith(".")], "a new kind of package file: decide whether source_hash must read it"
    copy = tmp_path / "arborama"
    shutil.copytree(src, copy, ignore=shutil.ignore_patterns("__pycache__", ".*"))

    def digest():
        monkeypatch.setattr(uncertainty, "_SRC_HASH", None)
        return uncertainty.source_hash()

    here = digest()
    monkeypatch.setattr(uncertainty, "__file__", str(copy / "uncertainty.py"))
    assert digest() == here
    (copy / ".DS_Store").write_bytes(b"x")
    (copy / "trees" / "._palm.py").write_bytes(b"x")
    (copy / "build.py.orig").write_text("x")
    (copy / "__pycache__").mkdir()
    (copy / "__pycache__" / "build.cpython-312.pyc").write_bytes(b"x")
    assert digest() == here
    with open(copy / "trees" / "palm.py", "a") as fh:
        fh.write("# changed\n")
    assert digest() != here
    monkeypatch.undo()
