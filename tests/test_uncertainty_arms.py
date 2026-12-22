# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Arms G and M of `arborama uncertainty`, the study's quantities and the spread gate
(docs/calibration/PREREGISTRATION.md, sections 3 and 5)."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

import jsonschema
import numpy as np
import pytest

from arborama import quantities as Q
from arborama import resample, uncertainty

ROOT = Path(__file__).resolve().parents[1]


def _schema(name):
    return json.loads((ROOT / "schemas" / name).read_text())


def _work(scene):
    """The arrays an arm M worker loads (uncertainty._init_worker)."""
    return resample.work_arrays(scene.path("work", "x").parent)


def _crowns(scene):
    return json.loads(scene.path("work", "crowns.json").read_text())["crowns"]


def _params(scene):
    b = scene.build
    return {"min_tree_height_m": b["min_tree_height_m"], "min_crown_area_m2": b["min_crown_area_m2"],
            "crown_merge_drop_m": 0.0, "stem_rule": "top"}


class OnceEach:
    """A 'draw' that takes every unit exactly once: the full data."""
    def integers(self, lo, hi, n):
        return np.arange(n)


# ------------------------------------------------------------------ pulses and the buffer

def test_pulses_keep_their_returns_together_and_missing_times_stand_alone():
    ids, missing = resample.pulse_ids([5.0, 5.0, 7.5, np.nan, 0.0, 7.5, 9.0])
    assert ids[0] == ids[1] and ids[2] == ids[5] and len({ids[0], ids[2], ids[6]}) == 3
    assert missing == 2 and ids[3] != ids[4] and ids[3] not in ids[[0, 2, 6]] and ids[4] not in ids[[0, 2, 6]]


def test_ring_distance_is_zero_inside_and_euclidean_outside():
    sq = np.array([[0, 0], [4, 0], [4, 4], [0, 4]], float)
    d = resample.ring_distance([2, 7, 2, 7], [2, 2, -3, 8], sq)
    assert d[0] == 0 and abs(d[1] - 3) < 1e-9 and abs(d[2] - 3) < 1e-9 and abs(d[3] - 5) < 1e-9


def test_surfaces_stage_keeps_gps_time_and_strip_and_crowns_their_seed(synthetic_scene):
    W = _work(synthetic_scene)
    assert len(W["veg_gps"]) == len(W["veg_xyz"]) == len(W["veg_psid"])
    ids, missing = resample.pulse_ids(W["veg_gps"])
    assert missing == 0 and ids.max() + 1 < len(ids)           # the synthetic tree returns come in pairs
    assert set(np.unique(W["veg_psid"])) == {1, 2, 3}
    for c in _crowns(synthetic_scene):
        assert c["seed"] == [c["x"], c["y"]]                    # stem_rule top: the stem stands at the seed


# ------------------------------------------------------------------ arm M crowns

def test_the_full_data_draw_gives_back_the_scene_crown(synthetic_scene):
    W = _work(synthetic_scene)
    for c in _crowns(synthetic_scene):
        ctx = resample.context(c, W, _params(synthetic_scene))
        e, P, info = resample.member_crown(ctx, OnceEach())
        assert info["seed_offset_m"] == 0 and e["x"] == c["x"] and e["y"] == c["y"] and e["z"] == c["z"]
        assert e["height"] == c["height"] and e["crown_radius"] == c["crown_radius"]
        assert e["returns"] == c["returns"] == len(P)


def test_members_resample_reproducibly_and_differ_from_each_other(synthetic_scene):
    W = _work(synthetic_scene)
    c = _crowns(synthetic_scene)[0]
    ctx = resample.context(c, W, _params(synthetic_scene))

    def draw(k, seed=0):
        return resample.member_crown(ctx, np.random.default_rng(uncertainty.member_seed(seed, c["key"], k, 1)))

    a, b, other = draw(3), draw(3), draw(4)
    assert np.array_equal(a[1], b[1]) and a[0] == b[0]
    assert len(a[1]) != len(other[1]) or not np.array_equal(a[1], other[1])
    # a bootstrap draw repeats some pulses and leaves out others
    assert a[2]["units_drawn"] == ctx.n_units and 0 < a[2]["returns"]
    assert len(np.unique(a[1], axis=0)) < len(a[1])


def test_a_member_with_no_crown_near_the_seed_fails(synthetic_scene, monkeypatch):
    W = _work(synthetic_scene)
    c = dict(_crowns(synthetic_scene)[0])
    c["seed"] = [c["seed"][0] + 7.0, c["seed"][1]]              # 7 m from any crown top
    ctx = resample.context(c, W, _params(synthetic_scene))
    e, P, info = resample.member_crown(ctx, OnceEach())
    assert e is None and "within 5 m" in info["failed"]


def test_strip_variant_needs_three_strips(synthetic_scene, monkeypatch):
    W = _work(synthetic_scene)
    c = _crowns(synthetic_scene)[0]
    ctx = resample.context(c, W, _params(synthetic_scene), unit="strip")
    assert ctx.eligible and ctx.info["strips_over_tree"] == 3 and ctx.n_units == 3
    monkeypatch.setattr(resample, "MIN_STRIPS", 4)
    ctx = resample.context(c, W, _params(synthetic_scene), unit="strip")
    e, P, info = resample.member_crown(ctx, OnceEach())
    assert e is None and "3 or more" not in info["failed"] and "4 or more" in info["failed"]


# ------------------------------------------------------------------ quantities

def test_stem_at_reads_the_build_dbh_at_1_4_m(synthetic_scene):
    from arborama import build, library
    from arborama.trees import allometry, procedural
    c = _crowns(synthetic_scene)[0]
    xyz = np.load(synthetic_scene.path("work", "crown_xyz.npy"))
    st = np.load(synthetic_scene.path("work", "crown_starts.npy"))
    P = xyz[st[c["id"]]:st[c["id"] + 1]].astype(float)
    lib = library.load()
    c = {**c, "atlas": library.atlas_for(lib, None, c["form"], c["key"])}
    spec = procedural.make_spec(c, P, None, allometry.params("global"), sources=build.scene_sources(synthetic_scene),
                                outline_world=np.asarray(c["outline"]))
    parts = {}
    procedural.build_tree(spec, str(synthetic_scene.path("out", "test_stem", "x").parent), log=lambda *a: None,
                          render_debug=False, parts=parts)
    sk, r = parts["skeleton"], parts["radii"]
    xy14, d14 = Q.stem_at(sk.pos, sk.parent, r, 1.4)
    xy13, d13 = Q.stem_at(sk.pos, sk.parent, r, 1.3)
    assert abs(d14 - spec.dbh) / spec.dbh < 0.02
    assert d13 >= d14 * 0.999                     # the stem tapers upwards
    assert np.hypot(*xy13) < 0.5                  # near the stem base, which is the frame's origin
    assert Q.stem_at(sk.pos, sk.parent, r, sk.pos[0, 2])[0].tolist() == sk.pos[0, :2].tolist()
    assert np.hypot(*(Q.stem_at(sk.pos, sk.parent, r, 0.0)[0] - sk.pos[0, :2])) < 0.05   # the stem base
    v5 = Q.wood_volume_over(sk.pos, sk.parent, r, 0.05)
    assert 0 < v5 < Q.wood_volume_over(sk.pos, sk.parent, r, 0.0)


def test_sun_directions_cover_the_solstice_above_10_degrees():
    south = Q.sun_directions(-41.3)
    els = [math.degrees(math.asin(d[2])) for d in south]
    assert min(els) >= 10 and abs(max(els) - (90 - 41.3 + 23.44)) < 0.1
    assert 25 <= len(south) <= 30                 # about 13 h above 10 degrees on 21 December at 41 S
    noon = max(south, key=lambda d: d[2])
    assert noon[1] > 0                            # the sun is to the north at noon in the south
    north = Q.sun_directions(52.0)
    assert max(north, key=lambda d: d[2])[1] < 0 and len(north) > len(Q.sun_directions(30.0))
    # a grid convergence turns the bearing
    a = Q.sun_directions(-41.3, 0.0)[0]
    b = Q.sun_directions(-41.3, 10.0)[0]
    assert abs(math.degrees(math.atan2(b[0], b[1]) - math.atan2(a[0], a[1])) - 10) < 1e-6


def test_shadow_of_an_upright_pole():
    from arborama.trees.foliage import Cards
    none = Cards(np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0), np.zeros(0), np.zeros(0, int))
    pos = np.array([[0, 0, 0], [0, 0, 10.0]])
    el = math.radians(45)
    d = np.array([0.0, math.cos(el), math.sin(el)])
    m, _ = Q.shadow_mask(none, 0.5, pos, np.array([-1, 0]), np.array([0.5, 0.5]), d)
    area = m.sum() * 0.25 ** 2
    # 1 m wide and 10 m long (sun 45 degrees up), round ends: + pi r (r / sin el)
    expect = 1.0 * 10 + math.pi * 0.5 * 0.5 / math.sin(el)
    assert abs(area - expect) / expect < 0.08
    # a twig far thinner than a cell shades about its true area, not a cell per sample
    m, _ = Q.shadow_mask(none, 0.5, pos, np.array([-1, 0]), np.array([0.01, 0.01]), d)
    assert m.sum() * 0.0625 < 0.6


def test_envelope_classes_follow_the_returns():
    from arborama.trees import procedural
    rng = np.random.default_rng(1)
    # a dense crown from 4 to 12 m, nothing between 12 and 14 m except a few returns on one side
    n = 20000
    z = rng.uniform(4, 12, n)
    a = rng.uniform(0, 2 * np.pi, n)
    rr = 3 * np.sqrt(rng.uniform(0.5, 1, n))
    P = np.c_[rr * np.sin(a), rr * np.cos(a), z]
    few = np.c_[np.full(8, 0.5), np.full(8, 0.5), rng.uniform(12.5, 13.5, 8)]
    env = procedural.Envelope(np.vstack([P, few]), 14.0, 4.0, 4.0, "broadleaf", 3.0)
    top = [k for k in range(env.nb) if env.cb + (k + 0.5) * env.dz > 12.3]
    low = [k for k in range(env.nb) if env.cb + (k + 1) * env.dz < 11.5]
    assert all(set(env.info()["class"][k]) == {"m"} for k in low)
    assert all(set(env.info()["class"][k]) == {"p"} for k in top)
    b = np.radians([11.25, 191.25, 11.25])                  # mid-sector bearings
    k, s, span = env.cell_of(np.c_[3 * np.sin(b), 3 * np.cos(b), [6.0, 6.0, 2.0]])
    assert span.tolist() == [True, True, False] and s[0] == 0 and s[1] == 8


def test_envelope_cells_operator():
    # samples on two circles about (10, 20): radius 2 in band 0, radius 3 in band 2, ground at z = 5
    a = np.linspace(0, 2 * np.pi, 1600, endpoint=False) + np.pi / 1600     # 100 a sector, none on an edge
    ring = lambda r, z: np.c_[10 + r * np.sin(a), 20 + r * np.cos(a), np.full(len(a), z)]  # noqa: E731
    S = np.vstack([ring(2, 5.5), ring(3, 7.5), ring(1, 4.0)])        # the last ring is below the ground
    cls = np.r_[np.full(1600, 2), np.where(np.arange(1600) % 2, 0, 1), np.full(1600, 2)]
    c = Q.envelope_cells(S, cls, (10, 20), 5.0)
    assert c["bands"] == 3 and c["n"][1] == [0] * 16 and sum(c["n"][0]) == 1600
    assert all(abs(v - 2) < 1e-9 for v in c["r_m"][0]) and all(abs(v - 3) < 1e-9 for v in c["r_m"][2])
    assert c["class"][0] == "m" * 16 and c["class"][1] == "." * 16
    assert c["class"][2] == "p" * 16              # equal votes for profile and blended: the less measured
    info = {"crown_base_m": 2.0, "top_m": 9.0, "band_m": 1.0, "bands": 7, "sectors": 16,
            "class": ["p" * 16, "b" * 16] + ["m" * 16] * 5}
    assert Q.empty_cell_class(info, 0, 3, 5.0, 5.0) == "o"           # mid-height 0.5 m: below the crown
    assert Q.empty_cell_class(info, 2, 3, 5.0, 5.0) == "p"
    assert Q.empty_cell_class(info, 2, 3, 5.0, 4.0) == "b"           # the model's ground is 1 m lower
    assert Q.empty_cell_class(info, 9, 3, 5.0, 5.0) == "o"


def test_voxel_thin_keeps_the_point_nearest_each_voxel_centre():
    P = np.array([[0.01, 0.01, 0.01], [0.026, 0.024, 0.025], [0.04, 0.04, 0.04], [0.06, 0.0, 0.0], [0.074, 0.02, 0.03]])
    keep = sorted(Q.voxel_thin(P, 0.05).tolist())
    assert keep == [1, 4]


# ------------------------------------------------------------------ the spread gate

def test_spread_gate_on_the_synthetic_scene(synthetic_scene):
    """PREREGISTRATION.md, section 5: every arm M quantity has a member spread above zero on every tree. Arm G holds
    height, crown base and crown radius fixed, so they are zero-width there."""
    ts, gs = _schema("tree-uncertainty-2.schema.json"), _schema("uncertainty-spread-gate-1.schema.json")
    gates, docs = {}, {}
    for arm in ("G", "M"):
        out = uncertainty.ensemble(synthetic_scene, members=4, workers=2, arm=arm, log=lambda *a: None)
        gates[arm] = json.loads((out / "spread_gate.json").read_text())
        jsonschema.validate(gates[arm], gs)
        docs[arm] = {d["key"]: d for d in (json.loads(f.read_text()) for f in out.glob("t*.json"))}
        assert len(docs[arm]) == 3
        for d in docs[arm].values():
            jsonschema.validate(d, ts)
            assert d["members_built"] == 4 and d["run"]["arm"] == arm
    m = gates["M"]["quantities"]
    assert len(m) == 9 and all(q["scored"] for q in m.values()), {k: q["spread"] for k, q in m.items()}
    g = gates["G"]["quantities"]
    for q in ("height_m", "crown_base_m", "crown_radius_m"):
        assert not g[q]["scored"] and all(v == 0 for v in g[q]["spread"].values())
    for q in ("dbh_cm", "wood_volume_5cm_m3", "shadow_day_m2h", "envelope_leaf_on", "envelope_wood"):
        assert g[q]["scored"]
    for key, d in docs["M"].items():
        # both arms draw the same guessed parts for the same member
        assert [x["growth_key"] for x in d["members"]] == [x["growth_key"] for x in docs["G"][key]["members"]]
        assert d["resample"]["unit"] == "pulse" and d["resample"]["returns_without_gps_time"] == 0
        x = d["members"][0]
        assert x["labels"]["height_m"] == "measured" and x["labels"]["dbh_cm"] == "estimated"
        assert len(x["envelope"]["class"]) == x["envelope"]["bands"]
        assert x["envelope_cells"]["leaf_on"]["samples"] > x["envelope_cells"]["wood"]["samples"] > 0
        assert set("".join(x["envelope_cells"]["leaf_on"]["class"])) <= set("pbm.")


def test_a_second_run_with_the_same_settings_rebuilds_nothing(synthetic_scene):
    lines = []
    uncertainty.ensemble(synthetic_scene, members=4, workers=2, arm="M", log=lambda *a: None)
    uncertainty.ensemble(synthetic_scene, members=4, workers=2, arm="M", log=lines.append)
    assert lines[0].endswith("0 trees x 4 members")
    out = uncertainty.ensemble(synthetic_scene, members=4, arm="M", limit=1, log=lines.append)
    assert lines[-1].endswith("0 trees x 4 members")
    assert len(json.loads((out / "spread_gate.json").read_text())["trees"]) == 1
    assert len((out / "summary.csv").read_text().splitlines()) == 2


def test_member_outputs_are_reproducible(synthetic_scene):
    from arborama import build, library
    from arborama.trees import allometry
    c = _crowns(synthetic_scene)[2]
    lib = library.load()
    c = {**c, "atlas": library.atlas_for(lib, None, c["form"], c["key"])}
    xyz = np.load(synthetic_scene.path("work", "crown_xyz.npy"))
    st = np.load(synthetic_scene.path("work", "crown_starts.npy"))
    P = xyz[st[c["id"]]:st[c["id"] + 1]].astype(float)
    opts = {"dbh_height_m": 1.3, "trunk_height_m": 1.3, "lat_deg": -41.3, "convergence_deg": 1.2, "seed": 7}

    def one(k):
        return uncertainty.member(c, P, allometry.params("global"), build.scene_sources(synthetic_scene), None, lib,
                                  k, np.random.default_rng(uncertainty.member_seed(7, c["key"], k, 0)), opts=opts,
                                  sample_rng=np.random.default_rng(uncertainty.member_seed(7, c["key"], k, 2)))

    a, b = one(1), one(1)
    assert a == b and a["growth_key"] == f"{c['key']}~s7~1"
    assert one(2)["scored"] != a["scored"]


def test_arm_m_asks_for_a_rebuild_on_an_older_scene(synthetic_scene):
    w = synthetic_scene.path("work", "x").parent
    (w / "veg_gps.npy").rename(w / "veg_gps.npy.aside")
    try:
        with pytest.raises(RuntimeError, match="--stage surfaces,crowns --force"):
            uncertainty.ensemble(synthetic_scene, members=2, arm="M", log=lambda *a: None)
    finally:
        (w / "veg_gps.npy.aside").rename(w / "veg_gps.npy")
    with pytest.raises(ValueError, match="arm M only"):
        uncertainty.ensemble(synthetic_scene, members=2, arm="G", unit="strip", log=lambda *a: None)


def test_cli_offers_both_arms(synthetic_scene, capsys):
    from arborama import cli
    with pytest.raises(SystemExit):
        cli.main(["uncertainty", str(synthetic_scene.root), "--help"])
    h = capsys.readouterr().out
    for opt in ("--arm", "--seed", "--dbh-height-m", "--trunk-height-m", "--unit", "--segments", "--given",
                "--surfaces"):
        assert opt in h
    with pytest.raises(SystemExit) as e:
        cli.main(["uncertainty", str(synthetic_scene.root), "--arm", "X"])
    assert e.value.code == 2


# ------------------------------------------------------------------ fixes before the 0.2.0 tag

def test_every_return_in_the_box_is_kept_and_ground_only_pulses_are_drawn(synthetic_scene):
    """Section 5: "Every pulse within 10 m of the tree's crown outline ... is resampled". Pulses that reached only
    the ground are drawn too, so the number of vegetation returns a member holds is random."""
    import laspy
    W = _work(synthetic_scene)
    las = laspy.read(next(Path(synthetic_scene.lidar["path"]).glob("*.laz")))
    g = W["grid"]
    bx = g["box"]
    n_box = int(((las.x >= bx[0]) & (las.x <= bx[2]) & (las.y >= bx[1]) & (las.y <= bx[3])).sum())
    assert len(W["veg_xyz"]) + len(W["other_xyz"]) == n_box
    assert set(np.unique(W["other_cls"]).tolist()) >= {2, 6}
    c = _crowns(synthetic_scene)[0]
    ctx = resample.context(c, W, _params(synthetic_scene))
    assert ctx.info["vegetation_returns"] < ctx.info["returns"]
    assert ctx.info["units_with_vegetation"] < ctx.info["units"]
    counts = set()
    for k in range(4):
        e, P, info = resample.member_crown(ctx, np.random.default_rng(uncertainty.member_seed(0, c["key"], k, 1)))
        assert info["returns_drawn"] > info["vegetation_returns_drawn"]
        counts.add(info["vegetation_returns_drawn"])
    assert len(counts) > 1


def _segment_points(scene, c, low=3):
    """A given segment made from the scene: the vegetation returns inside crown c's outline (world coordinates,
    with GPS time, strip and class), the ground returns there (class 2), and `low` extra returns 0.5 m above the
    ground, which an own-segments build would drop (below 1 m) and which would not reach the 2 m canopy floor."""
    from arborama.trees.procedural import points_in_ring
    W = _work(scene)
    o = np.asarray(W["grid"]["origin"], float)
    ring = np.asarray(c["outline"], float)
    V = np.asarray(W["veg_xyz"], float)
    iv = points_in_ring(V[:, 0], V[:, 1], ring)
    Oth = np.asarray(W["other_xyz"], float)
    io = points_in_ring(Oth[:, 0], Oth[:, 1], ring) & (np.asarray(W["other_cls"]) == 2)
    attr = np.load(scene.path("work", "veg_attr.npy"))
    sx, sy = c["x"] + 0.7, c["y"] - 0.4
    gz = resample._scene_ground(W["grid"], W["dem"])(np.full(low, sx), np.full(low, sy))
    L = np.c_[np.full(low, sx), np.full(low, sy), gz + 0.5]
    xyz = np.vstack([V[iv], Oth[io], L]) + o
    gps = np.r_[W["veg_gps"][iv], W["other_gps"][io], 9.0e8 + np.arange(low)]
    psid = np.r_[W["veg_psid"][iv], W["other_psid"][io], np.ones(low, int)]
    cls = np.r_[attr[iv, 1].astype(int), np.full(int(io.sum()), 2), np.ones(low, int)]
    return {"xyz": xyz, "gps": gps, "psid": psid, "cls": cls}, int(iv.sum()), int(io.sum())


def test_given_segment_of_points_takes_every_tree_return_and_skips_segmentation(synthetic_scene, tmp_path):
    """Sections 5, 7.2 and 7.3: a given segment is resampled by its own pulses, and the member's tree is the whole
    drawn segment: no 1 m return floor, no 2 m canopy floor and no 5 m seed rule."""
    c = _crowns(synthetic_scene)[0]
    seg, n_veg, n_ground = _segment_points(synthetic_scene, c)
    np.savez(tmp_path / "tree_a.npz", **seg)
    W = _work(synthetic_scene)
    S = resample.load_given(tmp_path / "tree_a.npz", W)
    assert S.source["form"] == "points" and S.source["ground_returns"] == n_ground > 0
    assert int((~S.ground_ret).sum()) == n_veg + 3
    e, P = resample.given_entry(S, W["grid"], _params(synthetic_scene))
    assert len(P) == n_veg + 3 and e["key"] == "tree_a" and e["given_segment"]["sha256"]
    # the low returns are the tree's, and their cell is crown although it is under 2 m
    hag = P[:, 2] - S.ground(P[:, 0], P[:, 1])
    assert (np.abs(hag - 0.5) < 0.02).sum() == 3            # the provider ground, a little off the DEM
    assert abs(e["height"] - c["height"]) < 0.3 and e["crown_area_m2"] > 0.5 * c["crown_area_m2"]
    # a member far from any seed still builds: the 5 m rule is not applied to given segments
    far = {**e, "seed": [e["seed"][0] + 50, e["seed"][1]], "x": e["x"] + 50}
    ctx = resample.given_context(S, far, W["grid"], _params(synthetic_scene))
    assert ctx.n_units < len(S.xyz)                        # pulses, not returns: tree returns come in pairs
    m, Pm, info = resample.member_crown(ctx, np.random.default_rng(5))
    assert m is not None and "failed" not in info and info["returns"] == len(Pm)
    assert info["returns_drawn"] > info["returns"]         # the segment's ground pulses are drawn too
    assert abs(m["x"] - e["x"]) < 5 and m["key"] == "tree_a"
    # only a draw with no tree return fails
    ground_only = {"xyz": seg["xyz"][seg["cls"] == 2], "cls": seg["cls"][seg["cls"] == 2],
                   "gps": seg["gps"][seg["cls"] == 2]}
    np.savez(tmp_path / "bare.npz", **ground_only)
    with pytest.raises(ValueError, match="no return"):
        resample.given_entry(resample.load_given(tmp_path / "bare.npz", W), W["grid"], _params(synthetic_scene))


def test_given_segment_as_a_mask_takes_every_scene_return_inside_it(synthetic_scene, tmp_path):
    from arborama.trees.procedural import points_in_ring
    c = _crowns(synthetic_scene)[1]
    W = _work(synthetic_scene)
    o = np.asarray(W["grid"]["origin"], float)
    ring = np.asarray(c["outline"], float) + o[:2]
    np.savez(tmp_path / "ring.npz", ring=ring)
    S = resample.load_given(tmp_path / "ring.npz", W)
    V, Oth = np.asarray(W["veg_xyz"], float), np.asarray(W["other_xyz"], float)
    nv = int(points_in_ring(V[:, 0] + o[0], V[:, 1] + o[1], ring).sum())
    io = points_in_ring(Oth[:, 0] + o[0], Oth[:, 1] + o[1], ring)
    assert len(S.xyz) == nv + int(io.sum()) and int(S.ground_ret.sum()) == int((np.asarray(W["other_cls"])[io] == 2).sum())
    assert S.source["form"] == "mask (polygon)"
    # the same mask as a 0.25 m raster
    cell = 0.25
    x0, y0 = np.floor(ring.min(0) / cell) * cell - cell
    nx, ny = (np.ceil((ring.max(0) - [x0, y0]) / cell) + 2).astype(int)
    yy, xx = np.mgrid[0:ny, 0:nx]
    M = points_in_ring(x0 + (xx.ravel() + 0.5) * cell, y0 + (yy.ravel() + 0.5) * cell, ring).reshape(ny, nx)
    np.savez(tmp_path / "raster.npz", mask=M, mask_origin=[x0, y0], mask_cell=cell)
    R = resample.load_given(tmp_path / "raster.npz", W)
    assert R.source["form"].startswith("mask (raster") and abs(len(R.xyz) - len(S.xyz)) < 0.1 * len(S.xyz)
    e, P = resample.given_entry(S, W["grid"], _params(synthetic_scene))
    assert len(P) == int((~S.ground_ret).sum()) and e["given_segment"]["form"] == "mask (polygon)"


def test_given_segments_run_in_both_arms(synthetic_scene, tmp_path):
    c = _crowns(synthetic_scene)[2]
    seg, _, _ = _segment_points(synthetic_scene, c)
    d = tmp_path / "given"
    d.mkdir()
    np.savez(d / "seg_c.npz", **seg)
    ts = _schema("tree-uncertainty-2.schema.json")
    with pytest.raises(ValueError, match="--given"):
        uncertainty.ensemble(synthetic_scene, members=2, arm="M", segments="given", log=lambda *a: None)
    for arm in ("G", "M"):
        out = uncertainty.ensemble(synthetic_scene, members=3, workers=1, arm=arm, segments="given", given=str(d),
                                   log=lambda *a: None)
        doc = json.loads((out / "seg_c.json").read_text())
        jsonschema.validate(doc, ts)
        assert out.name == "given" and doc["members_built"] == 3 and doc["run"]["segments"] == "given"
        assert doc["given_segment"]["form"] == "points" and "given_segments" in doc["run"]["inputs"]
        assert str(d) not in json.dumps(doc)                 # no local path in the output
        if arm == "M":
            assert doc["resample"]["segment"]["file"] == "seg_c.npz"
            assert len({m["resample"]["returns"] for m in doc["members"]}) > 1


def test_height_and_crown_base_labels_follow_section_3():
    """Section 3: height "measured (guessed if fewer than 20 usable returns)"; crown base the "5th percentile height
    of returns above 1 m; growth-form default if fewer than 40 returns", "estimated, or guessed when returns are
    sparse"; crown radius the outline, "else the 95th percentile radius of returns"."""
    from arborama.trees import allometry, procedural
    allom = allometry.params("global")
    rng = np.random.default_rng(3)

    def spec(P, **kw):
        e = {"key": "lab", "x": 0.0, "y": 0.0, "z": 0.0, "form": "broadleaf", "height": 9.0, **kw}
        return procedural.make_spec(e, P, None, allom)

    few = np.c_[rng.normal(0, 1, (15, 2)), rng.uniform(3, 9, 15)]
    s = spec(few)
    assert s.basis["height"]["status"] == "guessed" and s.height == 9.0
    assert s.basis["crown_base"]["status"] == "guessed"            # 15 returns: fewer than 40
    many = np.c_[rng.normal(0, 1, (25, 2)), rng.uniform(3, 9, 25)]
    assert spec(many).basis["height"]["status"] == "measured"
    # 45 returns, only 5 above 1 m: the percentile of those 5, estimated (not the default)
    low = np.c_[rng.normal(0, 1, (45, 2)), np.r_[rng.uniform(0.6, 0.9, 40), [2.0, 2.5, 3.0, 3.5, 4.0]]]
    s = spec(low)
    assert s.basis["crown_base"]["status"] == "estimated"
    assert abs(s.basis["crown_base"]["value"] - round(float(np.percentile([2.0, 2.5, 3.0, 3.5, 4.0], 5)), 2)) < 1e-9
    # 39 returns: the growth-form default, guessed
    assert spec(low[:39]).basis["crown_base"]["status"] == "guessed"
    # no outline and few returns: the 95th percentile radius of the returns, measured
    s = spec(few, height=None, crown_radius=None)
    assert s.basis["crown_radius"]["status"] == "measured"
    assert spec(np.zeros((0, 3)), crown_radius=None).basis["crown_radius"]["status"] == "guessed"


def test_arm_g_holds_the_guessed_trunk_lean():
    """Section 5: arm G holds trunk position fixed. A crown centred over its stem gets a guessed lean; it is drawn
    from the tree's own key, so every member of the tree (growth keys t~k) leans the same way."""
    from arborama.trees import allometry, procedural
    allom = allometry.params("global")
    rng = np.random.default_rng(4)
    a = rng.uniform(0, 2 * np.pi, 400)
    P = np.c_[2 * np.sin(a), 2 * np.cos(a), rng.uniform(3, 10, 400)]        # centred: the lean is guessed

    def lean(k, tree_key="tlean"):
        e = {"key": uncertainty.growth_key("tlean", k), "tree_key": tree_key, "x": 0.0, "y": 0.0, "z": 0.0,
             "form": "broadleaf", "height": 10.0, "crown_radius": 2.0}
        s = procedural.make_spec(e, P, None, allom)
        assert s.basis["trunk_lean"]["status"] == "guessed"
        return s.trunk_lean_deg, s.lean_bearing_deg, s.seed

    l1, l2 = lean(1), lean(2)
    assert l1[:2] == l2[:2] and l1[2] != l2[2]                 # same lean, different growth seed
    assert lean(1, None)[:2] != lean(2, None)[:2]              # without the tree's key it would be redrawn
    # a normal build (no tree_key) draws exactly as before
    e = {"key": "tlean", "x": 0.0, "y": 0.0, "z": 0.0, "form": "broadleaf", "height": 10.0, "crown_radius": 2.0}
    assert procedural.make_spec(e, P, None, allom).trunk_lean_deg == \
        procedural.make_spec({**e, "tree_key": "tlean"}, P, None, allom).trunk_lean_deg


def test_log_scale_bands_drop_members_of_zero_or_less():
    """Section 6: DBH, wood volume and shadow area are on the log scale; "a member value of 0 or less counts as a
    failed member"."""
    rows = []
    for k, v in enumerate([0.0, 1.0, 2.0, 3.0, 4.0, -1.0]):
        rows.append({"member": k, "scored": {"height_m": 10.0 + k, "crown_base_m": 2.0, "crown_radius_m": 0.0,
                                             "trunk_xy_m": [0.0, 0.0], "dbh_cm": v, "wood_volume_5cm_m3": v,
                                             "shadow_day_m2h": 5.0}})
    s = uncertainty.summarise(rows)["scored"]
    for q in ("dbh_cm", "wood_volume_5cm_m3"):
        assert s[q]["n"] == 4 and s[q]["failed_members"] == 2 and s[q]["bands"]["90"][0] >= 1.0
    assert s["shadow_day_m2h"]["n"] == 6 and "failed_members" not in s["shadow_day_m2h"]
    assert s["crown_radius_m"]["n"] == 6 and s["height_m"]["n"] == 6       # not log scales: nothing dropped
    none = uncertainty.summarise([{**r, "scored": {**r["scored"], "dbh_cm": 0.0}} for r in rows])["scored"]
    assert none["dbh_cm"] == {"n": 0, "failed_members": 6}


def test_stage_keys_carry_the_float64_fixes(synthetic_scene):
    """Scenes built with 0.1 assigned crowns and roof colours in float32; the stage keys change with the fix, so
    such scenes rebuild those stages."""
    st = synthetic_scene.path("status", "x").parent
    assert json.loads((st / "crowns.json").read_text())["params"]["world_xy"] == 2
    assert json.loads((st / "buildings.json").read_text())["params"]["colour_xy"] == 2


def test_the_crown_radius_is_that_of_the_outline_s_area(synthetic_scene):
    """Section 3: "circle of equal area". Rounding it to 1 cm broke exact ties with a truth measured on a raster."""
    for c in _crowns(synthetic_scene):
        assert c["crown_radius"] == pytest.approx(math.sqrt(c["crown_area_m2"] / math.pi), abs=1e-6)


def test_surfaces_and_scene_inputs_are_part_of_the_skip_key(synthetic_scene):
    """A tree already written is skipped only when everything that changes its output is the same: adding
    --surfaces must run it again and write the surfaces."""
    c = max(_crowns(synthetic_scene), key=lambda c: c["height"])
    sdir = uncertainty.out_dir(synthetic_scene, "G") / "surfaces" / c["key"]
    lines = []
    uncertainty.ensemble(synthetic_scene, members=2, workers=1, arm="G", limit=1, log=lines.append)
    uncertainty.ensemble(synthetic_scene, members=2, workers=1, arm="G", limit=1, log=lines.append)
    assert lines[-1].endswith("0 trees x 2 members")
    assert not sdir.exists() or not list(sdir.glob("*.npz"))
    uncertainty.ensemble(synthetic_scene, members=2, workers=1, arm="G", limit=1, surfaces=True, log=lines.append)
    assert lines[-1].endswith("1 trees x 2 members")
    assert sorted(p.name for p in sdir.glob("*.npz")) == ["m00.npz", "m01.npz"]
    doc = json.loads((uncertainty.out_dir(synthetic_scene, "G") / f"{c['key']}.json").read_text())
    for m in doc["members"]:                    # each member names its own file, by content
        f = sdir / m["surfaces_file"]["name"]
        assert m["surfaces_file"]["sha256"] == hashlib.sha256(f.read_bytes()).hexdigest()
    assert doc["run"]["surfaces"] is True and doc["run"]["crown_params"]["stem_rule"] == "top"
    assert {"crowns.json", "crown_xyz.npy", "dem.npy", "veg_attr.npy"} <= set(doc["run"]["inputs"])
    assert doc["run"]["arborama"] == uncertainty.run_record({})["arborama"]
    (sdir / "m00.npz").unlink()
    uncertainty.ensemble(synthetic_scene, members=2, workers=1, arm="G", limit=1, surfaces=True, log=lines.append)
    assert lines[-1].endswith("1 trees x 2 members") and (sdir / "m00.npz").is_file()
