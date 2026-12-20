# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The scored quantities are the estimators of docs/calibration/PREREGISTRATION.md, sections 3 and 5, exactly: the
geometry's physical limits (procedural.GEOMETRY_LIMITS) shape the built model only, and the evidence records them.
The stem diameter draw has no truncation. The skip key carries the source hash and every work file a member reads."""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from arborama import uncertainty

OPTS = {"dbh_height_m": 1.4, "trunk_height_m": 1.3, "lat_deg": -41.3, "convergence_deg": 1.2, "seed": 0}


def _lib_entry(entry):
    from arborama import library
    lib = library.load()
    return {**entry, "atlas": library.atlas_for(lib, None, entry["form"], entry["key"])}, lib


def _member(entry, P, rng=None, allom=None):
    from arborama.trees import allometry
    e, lib = _lib_entry(entry)
    return uncertainty.member(e, P, allom or allometry.params("global"), None, None, lib, 0,
                              rng or np.random.default_rng(0), opts=OPTS, ref=e,
                              sample_rng=np.random.default_rng(1))


def _ring(rng, n, r, z):
    a = rng.uniform(0, 2 * np.pi, n)
    return np.c_[r * np.sin(a), r * np.cos(a), z]


def test_crown_base_in_a_dense_top_layer_is_the_5th_percentile_not_the_limit():
    """Section 3: "5th percentile height of returns above 1 m". 200 returns between 17 and 20 m: the percentile is
    above 0.8 of the height, where the geometry stops, and the scored value is the percentile."""
    from arborama.trees import allometry, procedural
    rng = np.random.default_rng(11)
    P = _ring(rng, 200, rng.uniform(0.5, 3.0, 200), rng.uniform(17, 20, 200))
    entry = {"key": "dense", "x": 0.0, "y": 0.0, "z": 0.0, "form": "broadleaf", "height": 20.0, "crown_radius": 3.0}
    spec = procedural.make_spec(entry, P, None, allometry.params("global"))
    p5 = float(np.percentile(P[P[:, 2] > 1.0, 2], 5))
    H = float(np.percentile(P[P[:, 2] > 0.5, 2], 99))
    assert p5 > 0.8 * H                                           # the case: the limit applies
    assert spec.estimates["crown_base"] == p5 and spec.basis["crown_base"]["value"] == round(p5, 2)
    assert spec.basis["crown_base"]["status"] == "estimated"
    assert spec.crown_base == pytest.approx(0.8 * H)               # the geometry is built at the limit ...
    assert spec.basis["crown_base"]["built_value"] == round(0.8 * H, 3)
    assert "0.8 of the built height" in spec.basis["crown_base"]["built_limit"]   # ... and the evidence says why
    r = _member(entry, P)
    assert r["scored"]["crown_base_m"] == round(p5, 6) and r["scored"]["height_m"] == round(H, 6)
    assert r["geometry_limits"] == {"crown_base_m": round(0.8 * H, 3)}


def test_small_tree_height_and_radius_are_scored_as_estimated():
    """Section 3: height the 99th percentile of the usable returns (1.74 m here), crown radius, with no outline,
    the 95th percentile radius of the returns (0.34 m). The geometry needs 2 m and 0.6 m; the scores do not."""
    from arborama.trees import allometry, procedural
    rng = np.random.default_rng(12)
    z = np.r_[np.linspace(0.6, 1.74, 40), np.full(10, 1.74)]
    d = np.r_[np.linspace(0.05, 0.34, 40), np.full(10, 0.34)]
    P = _ring(rng, 50, d, z)
    entry = {"key": "small", "x": 0.0, "y": 0.0, "z": 0.0, "form": "broadleaf", "height": None, "crown_radius": None}
    spec = procedural.make_spec(entry, P, None, allometry.params("global"))
    assert float(np.percentile(z[z > 0.5], 99)) == 1.74 and float(np.percentile(d, 95)) == pytest.approx(0.34)
    assert spec.estimates["height"] == 1.74 and spec.basis["height"]["value"] == 1.74
    assert spec.estimates["crown_radius"] == pytest.approx(0.34) and spec.basis["crown_radius"]["value"] == 0.34
    assert spec.height == 2.0 and spec.crown_radius == 0.6                 # built at the geometry's limits
    assert spec.basis["height"]["built_value"] == 2.0 and "at least 2 m" in spec.basis["height"]["built_limit"]
    assert spec.basis["crown_radius"]["built_value"] == 0.6
    assert "at least 0.6 m" in spec.basis["crown_radius"]["built_limit"]
    # DBH follows from the estimated height and crown diameter (section 5), not the built ones
    g = allometry.params("global")
    assert spec.estimates["dbh"] == pytest.approx(allometry.dbh_cm(g, "broadleaf", 1.74, 2 * spec.estimates[
        "crown_radius"]) / 100)
    r = _member(entry, P)
    assert r["scored"]["height_m"] == 1.74 and r["scored"]["crown_radius_m"] == round(spec.estimates["crown_radius"], 6)
    assert r["geometry_limits"]["height_m"] == 2.0 and r["geometry_limits"]["crown_radius_m"] == 0.6


def test_built_limits_reach_the_written_evidence(tmp_path):
    from arborama.trees import allometry, procedural
    rng = np.random.default_rng(12)
    z = np.r_[np.linspace(0.6, 1.74, 40), np.full(10, 1.74)]
    P = _ring(rng, 50, np.r_[np.linspace(0.05, 0.34, 40), np.full(10, 0.34)], z)
    entry, _ = _lib_entry({"key": "small", "x": 0.0, "y": 0.0, "z": 0.0, "form": "broadleaf"})
    spec = procedural.make_spec(entry, P, None, allometry.params("global"))
    procedural.build_tree(spec, str(tmp_path), log=lambda *a: None, render_debug=False)
    ev = json.loads((tmp_path / "evidence.json").read_text())
    assert ev["parts"]["height"]["value"] == 1.74 and ev["parts"]["height"]["built_value"] == 2.0
    assert ev["parts"]["height"]["built_limit"]


def test_dbh_draws_are_not_truncated():
    """Section 5: the residual is s = 0.45 in log units, with no truncation. At an 8 cm estimate about 15% of draws
    fall below 5 cm; none is held there."""
    rng = np.random.default_rng(5)
    v = np.array([uncertainty.draw_dbh(0.08, 0.45, rng) for _ in range(20000)])
    below = float((v < 0.05).mean())
    expect = 0.5 * (1 + math.erf(math.log(0.05 / 0.08) / 0.45 / math.sqrt(2)))
    assert abs(below - expect) < 0.01 and expect > 0.14
    assert not np.any(v == 0.05) and v.min() < 0.03
    lr = np.log(v / 0.08)
    assert abs(lr.mean()) < 0.01 and abs(lr.std() - 0.45) < 0.01


def test_a_member_drawn_below_5_cm_is_built_and_scored_at_its_draw(synthetic_scene, monkeypatch):
    """An 8 cm allometric estimate and a draw of exp(ln 0.5): the member's stem is 4 cm at the measuring height
    (here the build's 1.4 m, so the pipe model's rule reads it back), not 5 cm."""
    from arborama.trees import allometry
    w = synthetic_scene.path("work", "x").parent
    c = json.loads((w / "crowns.json").read_text())["crowns"][0]
    xyz, st = np.load(w / "crown_xyz.npy"), np.load(w / "crown_starts.npy")
    P = np.asarray(xyz[st[c["id"]]:st[c["id"] + 1]], float)
    monkeypatch.setattr(allometry, "dbh_cm", lambda *a, **kw: 8.0)

    class Rng:
        def normal(self, mu, sd):
            return math.log(0.5)

        def uniform(self, a, b):
            return (a + b) / 2

    r = _member(c, P, rng=Rng())
    assert r["scored"]["dbh_cm"] == pytest.approx(4.0, rel=0.02)
    assert r["dbh_cm"] == pytest.approx(4.0, abs=0.06)
    assert "dbh_clamped" not in r


def test_run_record_carries_the_source_hash(monkeypatch):
    run = {"arm": "G", "members": 2, "seed": 0, "inputs": {}}
    a = uncertainty.run_record(run)
    from arborama import __version__
    assert a["arborama"].startswith(f"{__version__}+src.") and len(a["arborama"].split("+src.")[1]) == 16
    assert uncertainty.source_hash() == uncertainty.source_hash()
    monkeypatch.setattr(uncertainty, "_SRC_HASH", "0" * 64)
    assert uncertainty.run_record(run) != a                 # other code, same version: not current


@pytest.mark.parametrize("multi", [False, True])
def test_small_fork_diameter_survives_twig_floor(multi):
    from arborama import quantities
    from arborama.trees import procedural
    pos = np.array([[0, 0, 0], [0, 0, 1], [0.3, 0, 2], [-0.3, 0, 2]])
    parent = np.array([-1, 0, 1, 1])
    r, _ = procedural.pipe_radii(pos, parent, 0.005, multi)
    assert quantities.stem_at(pos, parent, r, 1.4, multi)[1] == pytest.approx(0.005)
    assert (r[1:] <= r[parent[1:]]).all()


def test_exact_zero_spread_and_28_member_boundary():
    cell = {"bands": 1, "r_m": [[0.27] * 16], "n": [[11] * 16]}
    rows = [{"scored": dict.fromkeys(uncertainty.SCORED, 0.1) | {"trunk_xy_m": [0, 0]},
             "envelope_cells": {"leaf_on": cell, "wood": cell}} for _ in range(32)]
    assert set(uncertainty.spreads(rows[:29]).values()) == {0.0}
    for i, row in enumerate(rows):
        row["scored"]["wood_volume_5cm_m3"] = 0 if i < 5 else i
    def check():
        stats = uncertainty.member_counts(uncertainty.summarise(rows), len(rows), 32)
        gate = uncertainty.spread_gate([{"key": "a", "spread": uncertainty.spreads(rows), **stats}])
        return gate["quantities"]["wood_volume_5cm_m3"]
    assert check()["insufficient_members"] == ["a"] and not check()["scored"]
    rows[4]["scored"]["wood_volume_5cm_m3"] = 1.0
    assert check()["scored"]
    assert not any(uncertainty.member_counts({}, 0, 32)["eligible"].values())
