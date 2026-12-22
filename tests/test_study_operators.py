# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The study's truth and model operators (section 3) on shapes whose answers are known, the refusal check, and one
cell scored from end to end on the synthetic scene."""
from __future__ import annotations

import copy
import hashlib
import json
import math

import numpy as np
import pytest

from calib_study import operators as op
from calib_study import runrecord, table

RNG = np.random.default_rng


def _post(h=10.0, r=0.2, n=20):
    z = np.linspace(0, h, n + 1)
    p = np.c_[np.zeros((n + 1, 2)), z]
    return p[:-1], p[1:], np.full(n, r)


# ------------------------------------------------------------------ sampling and the envelope

def test_samples_follow_the_area():
    P = op.sample_cylinders(*_post(), RNG(0))
    assert len(P) == pytest.approx(400 * 2 * math.pi * 0.2 * 10, abs=20)
    assert np.hypot(P[:, 0], P[:, 1]) == pytest.approx(0.2) and P[:, 2].mean() == pytest.approx(5, abs=0.15)
    V, F = np.array([[0, 0, 1], [4, 0, 1], [0, 2, 1.0]]), np.array([[0, 1, 2]])
    T = op.sample_triangles(V, F, RNG(0))
    assert len(T) == pytest.approx(1600, abs=2) and T.mean(0) == pytest.approx([4 / 3, 2 / 3, 1], abs=0.08)
    assert (T[:, 0] / 4 + T[:, 1] / 2 <= 1 + 1e-9).all()


def test_truth_cells_of_a_drum_off_the_stem():
    # a drum of radius 3 m whose axis is 1 m east of the stem: 4 m out to the east, 2 m to the west
    a = np.linspace(0, 2 * math.pi, 7201)[:-1]
    z = np.tile(np.linspace(2.05, 4.95, 30), 240)
    P = np.c_[1 + 3 * np.cos(a), 3 * np.sin(a), z]
    c = op.truth_cells(P, (0, 0), 0.0)
    assert not c["counted"][:2].any() and c["counted"][2:5].all() and c["n"].sum() == 7200
    assert c["r"][3, 3:5] == pytest.approx([3.95, 3.95], abs=0.06)          # sectors either side of east
    assert c["r"][3, 11:13] == pytest.approx([2.07, 2.07], abs=0.06)        # and of west
    # nine samples do not make a counted cell, ten do
    for n, want in ((9, False), (10, True)):
        assert op.truth_cells(np.tile([[0.1, 1.0, 0.5]], (n, 1)), (0, 0), 0.0)["counted"][0, 0] == want


def _env(cls, cb=2.0, dz=1.0, base=(0, 0, 0)):
    return {"crown_base_m": cb, "top_m": cb + dz * len(cls), "band_m": dz, "bands": len(cls), "sectors": 16,
            "centres_m": [[0, 0]] * len(cls), "class": cls, "stem_xy_m": list(base[:2]), "ground_z_m": base[2]}


def test_model_cells_votes_and_classes():
    env = _env(["m" * 16, "p" * 16], base=(5, 5, 1))
    P = np.array([[5, 6, 3.5], [5, 6.5, 3.6], [5, 7, 4.5], [5, 5.2, 1.5], [5, 9, 9.0]])    # heights 2.5 2.6 3.5 .5 8
    cl = op.band_sector_class(P, env)
    assert cl.tolist() == [2, 2, 0, -1, -1]
    r, n, v = op.model_cells(P, cl, (5, 5), 1.0, 5)
    assert n[:, 0].tolist() == [1, 0, 2, 1, 0] and r[0, 0] == pytest.approx(0.2) and r[4].max() == 0
    assert r[2, 0] == pytest.approx(1 + 0.95 * 0.5)
    assert v[2, 0].tolist() == [0, 0, 2] and v[3, 0].tolist() == [1, 0, 0] and v[0].sum() == 0
    assert op.cell_class(np.array([1, 1, 1]), [], 0, 0, 0) == "p" and op.cell_class(np.array([0, 2, 2]), [], 0, 0, 0) == "b"
    none = np.zeros(3, int)
    assert op.cell_class(none, [env, env], 2, 0, 1.0) == "m" and op.cell_class(none, [env], 0, 0, 1.0) == "o"
    assert op.cell_class(none, [env, _env(["b" * 16] * 2, base=(5, 5, 1))], 2, 0, 1.0) == "b"


def test_the_model_operator_agrees_with_arborama_s_own(synthetic_scene, tmp_path):
    """A member's cells rebuilt from its exported surfaces match the ones Arborama wrote about the same stem."""
    from arborama import uncertainty
    from arborama.trees import allometry, procedural
    from arborama import library
    rng = RNG(1)
    a, d = rng.uniform(0, 2 * np.pi, 400), 3 * np.sqrt(rng.random(400))
    P = np.c_[7 + d * np.sin(a), 8 + d * np.cos(a), 1.5 + rng.uniform(3, 10, 400)]
    lib = library.load()
    e = {"key": "t", "x": 7.0, "y": 8.0, "z": 1.5, "form": "broadleaf", "height": 10.0, "crown_radius": 3.0}
    e["atlas"] = library.atlas_for(lib, None, "broadleaf", "t")
    m = uncertainty.member(e, P, allometry.params("global"), None, None, lib, 0, RNG(0), ref=e, sample_rng=RNG(2),
                           opts={"dbh_height_m": 1.3, "trunk_height_m": 1.3, "lat_deg": 51.8, "convergence_deg": 0,
                                 "seed": 0, "surfaces_dir": str(tmp_path)})
    s = dict(np.load(tmp_path / "m00.npz"))
    assert procedural.ENVELOPE_CLASSES == ("profile", "blended", "measured")
    for name, leaf_on in (("leaf_on", True), ("wood", False)):
        want = m["envelope_cells"][name]
        Q, cl = op.model_samples(s, m["envelope"], RNG(3), leaf_on)
        r, n, v = op.model_cells(Q, cl, (7, 8), 1.5, want["bands"])
        w = np.array(want["n"])
        big = w >= 100
        wr = np.array([[x or 0 for x in row] for row in want["r_m"]])
        assert big.sum() > 5 and n.sum() == pytest.approx(w.sum(), rel=0.02)
        assert np.abs(r - wr)[big].max() < 0.35 and np.median(np.abs(r - wr)[big]) < 0.04
        mine = np.array([[op.cell_class(v[i, j], [m["envelope"]], i, j, 1.5) for j in range(16)] for i in range(len(v))])
        assert (mine == np.array([list(x) for x in want["class"]]))[big].mean() > 0.95


# ------------------------------------------------------------------ crown base, stem fit

def test_crown_base_after_stem_removal():
    stem = _post(10, 0.2)
    wood = op.sample_cylinders(*stem, RNG(0))
    assert op.crown_base(wood, stem, 0.0) is None                            # the stem alone leaves nothing
    leaves = np.c_[np.full(1000, 2.0), np.zeros(1000), np.linspace(5, 9, 1000)]
    low = np.c_[np.full(500, 2.0), np.zeros(500), np.linspace(0, 1, 500)]    # under 1 m: left out
    P = np.vstack([wood, leaves, low])
    assert op.crown_base(P, stem, 0.0) == pytest.approx(5.2, abs=0.01)
    assert op.crown_base(P + [0, 0, 7], tuple(a + [0, 0, 7] for a in stem[:2]) + stem[2:], 7.0) == pytest.approx(5.2, abs=0.01)
    # the margin: 0.10 m beyond the bark
    ring = np.array([[0.29, 0, 3.0], [0.31, 0, 4.0]])
    assert op.crown_base(ring, stem, 0.0) == pytest.approx(4.0)


def test_a_leaning_stem_is_removed_whole():
    u = np.array([math.sin(math.radians(60)), 0, math.cos(math.radians(60))])
    t = np.linspace(0, 12, 25)[:, None]
    stem = ((t * u)[:-1], (t * u)[1:], np.full(24, 0.4))
    assert op.crown_base(op.sample_cylinders(*stem, RNG(0)), stem, 0.0) is None


def test_the_stem_s_radius_is_the_one_at_the_sample_s_height():
    # 0.4 m thick below 2 m, 0.2 m above: 0.35 m out is inside the margin below the step and outside it above
    stem = (np.array([[0, 0, 0], [0, 0, 2.0]]), np.array([[0, 0, 2], [0, 0, 6.0]]), np.array([0.4, 0.2]))
    d, r = op.axis_distance([[0.35, 0, 1.9], [0.35, 0, 2.05]], *stem)
    assert d == pytest.approx([0.35, 0.35]) and r.tolist() == [0.4, 0.2]
    # a thin stem leaning away from a thick one: bark below the kink is still the thick stem's
    kink = (np.array([[0, 0, 0], [0, 0, 2.0]]), np.array([[0, 0, 2], [2, 0, 4.0]]), np.array([0.3, 0.1]))
    d, r = op.axis_distance([[0.3, 0, 1.9]], *kink)
    assert r[0] == 0.3 and d[0] < 0.3


def test_circles_and_the_weiser_stem():
    a = np.linspace(0, 2 * math.pi, 60)
    c, r, rms = op.fit_circle(np.c_[3 + 0.25 * np.cos(a), -1 + 0.25 * np.sin(a)])
    assert c == pytest.approx([3, -1]) and r == pytest.approx(0.25) and rms < 1e-9
    a = np.linspace(0, math.pi / 2, 30)                                      # one side only, as a scanner may see it
    assert op.fit_circle(np.c_[0.25 * np.cos(a), 0.25 * np.sin(a)])[1] == pytest.approx(0.25)
    assert op.fit_circle(np.c_[np.arange(12.0), np.zeros(12)]) is None
    # a stem leaning 10 degrees, clean to 6 m, then a crown
    g = RNG(0)
    lean = math.tan(math.radians(10))
    z = g.uniform(0, 6, 9000)
    a = g.uniform(0, 2 * math.pi, 9000)
    stem = np.c_[lean * z + 0.2 * np.cos(a), 0.2 * np.sin(a), z]
    crown = np.c_[lean * 8 + g.uniform(-3, 3, (6000, 2)), g.uniform(6, 12, 6000)]
    (p0, p1, r), n = op.stem_from_cloud(op.thin(np.vstack([stem, crown])), (0.25, 0), 0.0)
    assert n == 9 and r == pytest.approx(0.2, abs=0.03)                      # slices from 1.3 to 5.8 m
    assert p1[n - 1, 0] == pytest.approx(lean * 5.55, abs=0.03)
    assert p1[-1, 0] == p1[-2, 0] and p1[-1, 2] > 12                         # straight up above the last slice
    assert op.stem_from_cloud(crown, (0, 0), 0.0)[0] is None
    (p0, p1, r), n = op.stem_from_cloud(crown, (2, 3), 0.0, dbh_m=0.5)       # no slice: straight up, the TLS DBH
    assert n == 0 and r.tolist() == [0.25] and p0.tolist() == [[2, 3, 0]] and p1[0, 2] > 12


# ------------------------------------------------------------------ other truths

def test_simple_truths():
    g = np.stack(np.meshgrid(np.arange(0.05, 4, 0.1), np.arange(0.05, 3, 0.1)), -1).reshape(-1, 2)
    assert op.equal_area_radius(np.c_[g, g[:, 0]]) == pytest.approx(math.sqrt(12 / math.pi))
    p0, p1, r = _post(10, 0.2)
    assert op.top_height(p0, p1, r) == pytest.approx(10)
    side = (np.array([[0, 0, 5.0]]), np.array([[3.0, 0, 5]]), np.array([0.3]))
    assert op.top_height(*side) == pytest.approx(5.3) and op.top_height(*side, np.array([[0, 0, 6.0]]), 1.0) == 5
    assert op.wood_volume([[0, 0, 0], [0, 0, 1]], [[0, 0, 1], [0, 0, 3]], [0.025, 0.0249]) == pytest.approx(
        math.pi * 0.025 ** 2)
    xy, d = op.stem_at((np.array([[0, 0, 0], [0, 0, 1.0]]), np.array([[0, 0, 1], [1.0, 0, 2]]), np.array([0.3, 0.2])), 1.3)
    assert xy == pytest.approx([0.3, 0]) and d == pytest.approx(0.4)
    assert op.stem_at(_post(1.0), 1.3) is None
    gap = (np.array([[0, 0, 0], [0, 0, 1.31]]), np.array([[0, 0, 1.28], [0, 0, 3]]), np.array([0.3, 0.2]))
    assert op.stem_at(gap, 1.3)[1] == pytest.approx(0.4)                     # 2 cm short: the nearer end's


def test_shadow_truth_of_a_flat_plate():
    """A horizontal plate casts its own area at any sun height: 6 m2 a sun position, half an hour each."""
    from arborama import quantities as Q
    V, F = np.array([[0, 0, 5], [3, 0, 5], [3, 2, 5], [0, 2, 5.0]]), np.array([[0, 1, 2], [0, 2, 3]])
    twig = (np.array([[1, 1, 5.0]]), np.array([[1, 1, 5.001]]), np.array([1e-3]))
    n = len(Q.sun_directions(51.8))
    assert op.shadow_day(*twig, V, F, 51.8) == pytest.approx(6 * 0.5 * n, rel=0.02)
    assert op.shadow_day(*(a + [0, 0, 9] if a.ndim == 2 else a for a in twig), V + [0, 0, 9], F, 51.8,
                         ground_z=9.0) == pytest.approx(6 * 0.5 * n, rel=0.02)
    # many leaves far smaller than a cell: the area is that of the leaves, not of the cells they touch
    g = RNG(0)
    c = np.c_[g.uniform(0, 40, (4000, 2)), g.uniform(3, 9, 4000)]
    V = (c[:, None] + [[0, 0, 0], [0.1, 0, 0], [0, 0.1, 0]]).reshape(-1, 3)
    got = op.shadow_day(*twig, V, np.arange(12000).reshape(-1, 3), 51.8)
    assert got == pytest.approx(1600 * (1 - math.exp(-4000 * 0.005 / 1600)) * 0.5 * n, rel=0.04)


# ------------------------------------------------------------------ the refusal check and one cell

CROWNS = {"min_tree_height_m": 3.0, "min_crown_area_m2": 4.0, "crown_merge_drop_m": 0.0, "stem_rule": "top"}
EXPECT = {"version": "0.2.0", "crown_params": CROWNS, "source_hash": "0123456789abcdef", "arm": "G", "seed": 20261220, "dbh_height_m": 1.3,
          "trunk_height_m": 1.3, "unit": "pulse", "segments": "own", "library": "lib-1", "inputs": {"grid.json": "a"}}


def _row(k, key="t0", **scored):
    s = {"height_m": 10.0, "crown_base_m": 3.0, "crown_radius_m": 4.0, "dbh_cm": 30.0, "wood_volume_5cm_m3": 1.0,
         "shadow_day_m2h": 100.0, "trunk_xy_m": [0.0, 0.0], **scored}
    return {"member": k, "growth_key": f"{key}~s20261220~{k}", "scored": s, "labels": dict.fromkeys(s, "estimated"),
            "envelope": _env(["m" * 16]), "surfaces_file": {"name": f"m{k:02d}.npz", "sha256": "0" * 64}}


def _doc(rows=None, key="t0"):
    rows = rows if rows is not None else [_row(k, key) for k in range(32)]
    return {"schema": runrecord.SCHEMA, "arm": "G", "key": key, "members": rows, "members_built": len(rows), "members_failed": 0,
            "run": {"arm": "G", "members": 32, "seed": 20261220, "dbh_height_m": 1.3, "trunk_height_m": 1.3,
                    "unit": "pulse", "segments": "own", "surfaces": True, "crown_params": dict(CROWNS),
                    "crown_base_rule": "p5", "allometry": "global", "library": "lib-1", "inputs": {"grid.json": "a"},
                    "arborama": "0.2.0+src.0123456789abcdef"}}


def test_the_refusal_check():
    assert runrecord.problems(_doc(), EXPECT, "t0") == []
    for path, bad in ((("run", "arborama"), "0.2.0"), (("run", "arborama"), "0.2.0.dev0+src.0123456789abcdef"),
                      (("run", "arborama"), "0.2.0+src.0123456789abcdee"), (("run", "crown_base_rule"), "lowest"),
                      (("run", "allometry"), "usda_utd_urban"), (("run", "crown_params"), {**CROWNS, "stem_rule": "centroid"}),
                      (("run", "crown_params"), {**CROWNS, "min_tree_height_m": 30}), (("run", "crown_params"), []),
                      (("run", "inputs"), ["a"]), (("key",), "t1"), (("members",), None), (("members",), ["x"] * 32),
                      (("run", "crown_params"), None), (("run", "members"), 31), (("run", "seed"), 0),
                      (("run", "dbh_height_m"), 1.4), (("run", "trunk_height_m"), 0.0), (("run", "surfaces"), False),
                      (("run", "surfaces"), 1), (("run", "unit"), "strip"), (("run", "segments"), "given"),
                      (("run", "inputs"), {"grid.json": "b"}), (("run", "library"), None), (("run", "arm"), "M"),
                      (("arm",), "M"), (("schema",), "arborama.tree-uncertainty/1"), (("run",), None),
                      (("members_built",), 31), (("members",), [_row(0)] * 32), (("members",), [_row(k) for k in range(28)])):
        d = _doc()
        at = d
        for k in path[:-1]:
            at = at[k]
        at[path[-1]] = bad
        assert runrecord.problems(d, EXPECT, "t0"), path
    for k in EXPECT:                                         # a value the caller leaves out is a refusal
        assert runrecord.problems(_doc(), {x: v for x, v in EXPECT.items() if x != k}, "t0")
    assert runrecord.problems(_doc(), EXPECT)
    assert runrecord.problems(_doc(), {**EXPECT, "version": "0.2.0.dev0"}, "t0")
    centroid = _doc()
    centroid["run"]["crown_params"]["stem_rule"] = "centroid"           # not even when the caller expects it
    assert runrecord.problems(centroid, {**EXPECT, "crown_params": centroid["run"]["crown_params"]}, "t0")
    g = _doc()
    g["run"]["segments"], g["given_segment"] = "given", {"sha256": "x"}
    assert not runrecord.problems(g, {**EXPECT, "segments": "given", "given_sha256": "x"}, "t0")
    assert runrecord.problems(g, {**EXPECT, "segments": "given", "given_sha256": "y"}, "t0")
    bad = _doc()
    bad["run"]["seed"] = 1
    with pytest.raises(runrecord.Refused, match="1 of 2 files refused(.|\n)*b: seed is 1"):
        runrecord.check_cell({"a": _doc(), "b": bad}, EXPECT, {"a": "t0", "b": "t0"})
    with pytest.raises(runrecord.Refused):
        runrecord.check_cell({}, EXPECT, {})


def test_a_member_must_be_whole_and_the_tree_s_own():
    def one(r):
        return runrecord.problems(_doc([r] + [_row(k) for k in range(1, 32)]), EXPECT, "t0")

    assert one(_row(0)) == []
    for bad in ({"height_m": math.nan}, {"height_m": None}, {"height_m": "30"}, {"height_m": True}, {"dbh_cm": math.inf},
                {"trunk_xy_m": [0.0, math.nan]}, {"trunk_xy_m": [0.0]}, {"trunk_xy_m": 1.0}, {"height_m": -5.0}, {"height_m": 1e9}, {"height_m": 10 ** 400},
                {"crown_radius_m": -1.0}):
        assert one(_row(0, **bad)), bad
    for k, v in (("scored", None), ("scored", {}), ("labels", {}), ("envelope", None), ("envelope", {}), ("envelope", {**_env(["m" * 16]), "bands": 10 ** 400}),
                 ("envelope", {**_env(["m" * 16]), "crown_base_m": 9.0}), ("envelope", {**_env(["m" * 16]), "class": ["x" * 16]}),
                 ("envelope", {**_env(["m" * 16]), "centres_m": [[math.nan, 0]]}), ("resample", {}), ("surfaces_file", None),
                 ("surfaces_file", {"name": "m01.npz", "sha256": "0" * 64}), ("growth_key", "t1~s20261220~0"),
                 ("growth_key", "t0~s20261220~5"), ("growth_key", "t0~0"), ("member", None), ("member", "0"),
                 ("member", False), ("member", 0.0)):
        assert one({**_row(0), k: v}), (k, v)
    # a member that failed to build is no reason to refuse, if it is counted
    d = _doc([{"member": 0, "failed": "no crown"}] + [_row(k) for k in range(1, 32)])
    d["members_built"], d["members_failed"] = 31, 1
    assert runrecord.problems(d, EXPECT, "t0") == []


def test_surfaces_are_the_members_own(tmp_path):
    f = tmp_path / "m00.npz"
    np.savez(f, wood_r=np.ones(3))
    m = {"member": 0, "surfaces_file": {"name": f.name, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}}
    assert runrecord.read_surfaces(f, m)["wood_r"].tolist() == [1, 1, 1]
    np.savez(f, wood_r=np.zeros(3))
    with pytest.raises(runrecord.Refused, match="m00.npz"):
        runrecord.read_surfaces(f, m)
    with pytest.raises(runrecord.Refused, match="no surfaces file"):
        runrecord.read_surfaces(tmp_path / "m01.npz", m)


def test_arm_m_takes_only_members_that_drew_their_returns():
    d, e = _doc(), {**EXPECT, "arm": "M"}
    d["arm"] = d["run"]["arm"] = "M"
    assert "not one of arm M" in runrecord.problems(d, e, "t0")[0]
    for r in d["members"]:
        r["resample"] = {"units": 1}
    assert runrecord.problems(d, e, "t0") == []
    d["run"]["inputs"] = {}                                     # nothing recorded and nothing expected is no agreement
    assert "not told inputs" in runrecord.problems(d, {**e, "inputs": {}}, "t0")[0]


def _cell(n_trees=6, seed=0):
    g = RNG(seed)
    files, truths = {}, {}
    for t in range(n_trees):
        rows = [_row(k, f"t{t}", height_m=10 + t + g.normal(), crown_base_m=3 + g.normal(), crown_radius_m=4.0,
                     dbh_cm=30 * math.exp(g.normal(0, 0.45)), wood_volume_5cm_m3=0.0 if k < 5 else 1.0 + k,
                     shadow_day_m2h=100.0 + k, trunk_xy_m=g.normal(size=2).tolist()) for k in range(32)]
        files[f"t{t}"] = _doc(rows, f"t{t}")
        truths[f"t{t}"] = {"height_m": 10.0 + t, "crown_base_m": 50.0, "crown_radius_m": 4.0, "dbh_cm": 30.0,
                           "wood_volume_5cm_m3": 10.0, "shadow_day_m2h": 116.0, "trunk_xy_m": [0.1, 0.0],
                           "ground_z_m": 0.0, "cells": None, "key": f"t{t}", "group": "Wytham" if t % 2 else "TreeML"}
    return files, truths


def test_a_cell_from_end_to_end():
    files, truths = _cell()
    res, cases = table.score_cell(files, truths, EXPECT, n_boot=50)
    assert res["height_m"]["coverage"]["90"]["coverage"] == 1 and res["crown_base_m"]["coverage"]["90"]["coverage"] == 0
    assert res["crown_radius_m"]["point_error"]["mae"] == 0
    # 27 of 32 members carry a wood volume: under 28, so no tree is scored for it, and it is scored for the rest
    assert res["wood_volume_5cm_m3"]["n"] == 0 and res["wood_volume_5cm_m3"]["not_scored"] == {"fewer than 28 members": 6}
    assert res["shadow_day_m2h"]["n"] == 6 and res["envelope"]["not_scored"] == {"no truth": 6}
    assert res["height_m"]["verdict"] == "insufficient data" and set(res["height_m"]["by_source"]) == {"TreeML", "Wytham"}
    json.dumps(res)
    assert "shadow_day_m2h" not in table.score_cell(files, truths, EXPECT, leaf_on=False, n_boot=20)[0]
    again, _ = table.score_cell(dict(reversed(files.items())), truths, EXPECT, n_boot=50)
    assert json.dumps(again, sort_keys=True) == json.dumps(res, sort_keys=True)      # the order of the files is nothing
    r, _ = table.score_cell(files, truths, EXPECT, sigma={"height_m": (0.7, "normal")}, n_boot=20)
    assert r["height_m"]["raw_coverage90"]["coverage"] == 1 and cases["height_m"][0].info["members"] == 32
    with pytest.raises(runrecord.Refused, match="no truth"):
        table.score_cell(files, {}, EXPECT)
    bad = copy.deepcopy(files)
    bad["t3"]["run"]["allometry"] = "usda_utd_urban"
    with pytest.raises(runrecord.Refused):
        table.score_cell(bad, truths, EXPECT)


def test_lost_trees_replicates_and_labels():
    files, truths = _cell()
    del files["t5"]
    r, cases = table.score_cell(files, truths, EXPECT, n_boot=20)
    assert r["height_m"]["n"] == 5 and r["height_m"]["not_scored"] == {"no output file": 1}
    assert table.with_lost_trees([1, 1, 1], lost=1)["coverage"] == 0.75
    assert table.with_lost_trees([1, 1, 0], list("aab"), ["b"])["groups"] == 2
    assert table.with_lost_trees([1, 1], lost=1, n_ind=10, each=5)["n_ind"] == 15
    with pytest.raises(ValueError):
        table.with_lost_trees([1, 1], list("ab"), lost=1)
    t = r["trunk_xy_m"]
    assert t["bias_spread"]["ratio"] == pytest.approx(t["bias_spread"]["bias"] / t["bias_spread"]["spread"])
    assert t["point_error"]["rmse"] >= t["point_error"]["mae"]
    # five replicates: t0 found in all, t1 in three, t2 in two
    H = {c.id: c for c in cases["height_m"]}
    reps = [{t: H[t] for t, n in (("t0", 5), ("t1", 3), ("t2", 2)) if k < n} for k in range(5)]
    got, found, few = table.join_replicates(reps)
    assert [(c.id, len(c.truth), c.info["replicates"]) for c in got] == [("t0", 5, 5), ("t1", 3, 3)]
    assert found == {"t0": 5, "t1": 3, "t2": 2} and few == ["t2"]
    # all covered where found: (5 + 3 + 2 + 0) / 20
    s = table.replicates_as_misses(reps, {"t0": "a", "t1": "a", "t2": "b", "t9": "b"}, "height_m")
    assert s["coverage"] == pytest.approx(0.5) and s["n_ind"] == 20 and s["groups"] == 2
    assert table.replicates_as_misses(reps, {"t0": "a", "t2": "b"}, "height_m", {"t0": 40, "t2": 100})["n_ind"] == 700
    a, b = (table.score_cell(files, truths, EXPECT, sigma={"height_m": (0.5, "normal")}, n_boot=5, replicate=k,
                             quantities=["height_m"])[1]["height_m"][0].members[0] for k in (0, 1))
    assert (a != b).all()
    assert table.score_cases(got, "height_m", False, 10)["indicators"] == 8
    # truth-error draws differ between replicates and arms
    x = [table.scalar_case("t0", {**files["t0"], "arm": a}, truths["t0"], "height_m", 0.5, replicate=k)[0].members[0][0]
         for a, k in (("G", 0), ("G", 1), ("M", 0), ("G", 0))]
    assert len(set(x)) == 3 and x[0] == x[3]
    # a label's interval carries the plots, like the main one
    c = [table.Case(str(i), H["t0"].members, [10.0 if i // 20 % 2 else 99.0], str(i // 20), {"label": "estimated"})
         for i in range(120)]
    s = table.score_cases(c, "height_m", True, 10)
    assert s["by_label"]["estimated"] == s["coverage"]["90"] and s["coverage"]["90"]["deff"] == pytest.approx(20)
    assert [len(a) for a in table.axis_cases(cases["trunk_xy_m"])] == [5, 5]


def test_truth_error_sizes():
    from calib_study import sigma
    # differences 1, -1, 3: mean 1, variance (0 + 4 + 4) / 2 = 4, so 2 / sqrt(2)
    assert sigma.paired([2, 1, 5], [1, 2, 2]) == pytest.approx(math.sqrt(2))
    assert sigma.paired([math.e, 1, 9], [1, 1, np.nan], "log") == pytest.approx(math.sqrt(0.5) / math.sqrt(2))
    # plots a (offsets 1, 3) and b (10, 10): residuals -1, 1, 0, 0; 2 / (4 - 2) = 1, over sqrt(2)
    assert sigma.paired_position([[1, 0], [3, 0], [10, 0], [10, 0]], np.zeros((4, 2)), list("aabb")) == pytest.approx(
        (math.sqrt(0.5), 0))
    # variances 1 and 4 about their own means: sqrt(2.5)
    assert sigma.pooled_within([[1, 2, 3], [10, 12, 14]]) == pytest.approx(math.sqrt(2.5))
    assert sigma.pooled_within([[1, math.e, 0], [5, 0, 0]], "log") == pytest.approx(math.sqrt(0.5))
    assert np.isfinite(sigma.paired_position([[1, 0], [3, 0], [10, np.nan], [10, 0], [9, 0]], np.zeros((5, 2)), list("aabbb"))).all()


def test_the_envelope_in_a_cell(tmp_path):
    """Members that are drums of radius 3 +- 0.1 m, and a truth drum of 3 m (every cell covered) or 4 m (none)."""
    files, _ = _cell(1)
    doc = files["t0"]
    a = np.linspace(0, 2 * math.pi, 41)[:-1]
    ring = np.stack([np.cos(a), np.sin(a)], 1)
    for k, m in enumerate(doc["members"]):
        m["envelope"] = _env(["m" * 16, "b" * 16, "p" * 16])

        p = np.c_[(3 + (k - 15.5) / 155) * ring, np.zeros(40)]
        f = tmp_path / f"m{k:02d}.npz"
        np.savez(f, wood_p0=p + [0, 0, 2.001], wood_p1=p + [0, 0, 4.999], wood_r=np.full(40, 0.01))
        m["surfaces_file"]["sha256"] = hashlib.sha256(f.read_bytes()).hexdigest()

    for R, want in ((3.01, 1.0), (4.0, 0.0)):
        P = np.c_[np.repeat(R * ring, 300, 0), np.tile(np.linspace(2.01, 4.99, 300), 40)]
        truth = {"height_m": 5.0, "trunk_xy_m": [0, 0], "ground_z_m": 0.0, "cells": op.truth_cells(P, (0, 0), 0.0), "key": "t0"}
        res, cases = table.score_cell(files, {"t0": truth}, EXPECT, lambda t: tmp_path, leaf_on=False, n_boot=20)
        e = res["envelope"]
        assert e["n"] == 1 and e["indicators"] == 48 and e["coverage"]["90"]["coverage"] == want
        assert {k: v["cells"] for k, v in e["by_class"].items()} == {"measured": 16, "blended": 16, "profile": 16}
        assert e["pooled_cells"]["median_abs_error_m"] == pytest.approx(R - 3, abs=0.02)
        assert e["empty_model_cells"]["n"] == 0 and set(e["by_height_decile"]) == {6, 8, 10}


def test_virtual_truth_of_a_simple_tree():
    p0, p1, r = _post(10, 0.2, 20)
    q = {"start": np.vstack([p0, [[0, 0, 6]]]), "axis": np.vstack([p1 - p0, [[1, 0, 0]]]),
         "length": np.r_[np.full(20, 0.5), 2.0], "radius": np.r_[r, 0.03], "BranchOrder": np.r_[np.zeros(20, int), 1]}
    V = np.array([[2, 0, 8], [2.1, 0, 8], [2, 0.1, 8.0]])
    t = table.virtual_truth(q, (V, [[0, 1, 2]]), 51.8, shift=(100, 200, 3), source="Wytham", name="x")
    assert t["height_m"] == pytest.approx(10) and t["dbh_cm"] == pytest.approx(40) and t["ground_z_m"] == 3
    assert t["trunk_xy_m"] == pytest.approx([100, 200])
    assert t["wood_volume_5cm_m3"] == pytest.approx(math.pi * (0.04 * 10 + 0.0009 * 2))
    assert t["crown_base_m"] == pytest.approx(5.98, abs=0.02)                # only the branch is left, at 6 m
    assert t["shadow_day_m2h"] > 0 and table.virtual_truth(q, None, name="x")["shadow_day_m2h"] is None
