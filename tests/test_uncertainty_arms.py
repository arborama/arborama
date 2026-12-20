# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Arms G and M of `arborama uncertainty`, the study's quantities and the spread gate
(docs/calibration/PREREGISTRATION.md, sections 3 and 5)."""
from __future__ import annotations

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
    w = scene.path("work", "x").parent
    return {"veg_xyz": np.load(w / "veg_xyz.npy"), "veg_hag": np.load(w / "veg_attr.npy")[:, 0],
            "veg_gps": np.load(w / "veg_gps.npy"), "veg_psid": np.load(w / "veg_psid.npy"),
            "crown_labels": np.load(w / "crown_labels.npy"), "dem": np.load(w / "dem.npy"),
            "grid": json.loads((w / "grid.json").read_text())}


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


def test_strip_variant_needs_three_strips_and_given_segments_skip_segmentation(synthetic_scene, monkeypatch):
    W = _work(synthetic_scene)
    c = _crowns(synthetic_scene)[0]
    ctx = resample.context(c, W, _params(synthetic_scene), unit="strip")
    assert ctx.eligible and ctx.info["strips_over_tree"] == 3 and ctx.n_units == 3
    monkeypatch.setattr(resample, "MIN_STRIPS", 4)
    ctx = resample.context(c, W, _params(synthetic_scene), unit="strip")
    e, P, info = resample.member_crown(ctx, OnceEach())
    assert e is None and "3 or more" not in info["failed"] and "4 or more" in info["failed"]
    g = resample.context(c, W, _params(synthetic_scene), segments="given")
    assert g.info["returns"] == g.info["own_returns"] == c["returns"]
    e, P, info = resample.member_crown(g, OnceEach())
    assert len(P) == c["returns"] and info["crowns_in_buffer"] == 1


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
    uncertainty.ensemble(synthetic_scene, members=4, workers=2, arm="M", log=lines.append)
    assert lines[0].endswith("0 trees x 4 members")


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
    for opt in ("--arm", "--seed", "--dbh-height-m", "--trunk-height-m", "--unit", "--segments", "--surfaces"):
        assert opt in h
    with pytest.raises(SystemExit) as e:
        cli.main(["uncertainty", str(synthetic_scene.root), "--arm", "X"])
    assert e.value.code == 2
