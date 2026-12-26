# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Given segments, the strip variant and the paired comparison (sections 5, 7.2 and 7.3). Expected values are worked out by hand."""
from __future__ import annotations

import json
import math
import pickle
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "study"), str(ROOT / "study" / "truth")]
import scenes  # noqa: E402
import segments  # noqa: E402
import track  # noqa: E402
from calib_study.recalibrate import Case  # noqa: E402


def test_the_mask_is_the_cells_with_a_point_and_half_a_metre_round_them():
    m, at = segments.mask([[10.1, 20.1]])                    # the cell 10.00-10.25, 20.00-20.25
    assert at.tolist() == [9.5, 19.5] and m.shape == (5, 5)
    # centres up to 0.5 m away: two cells along an axis, one along a diagonal
    assert m.astype(int).tolist() == [[0, 0, 1, 0, 0], [0, 1, 1, 1, 0], [1, 1, 1, 1, 1], [0, 1, 1, 1, 0], [0, 0, 1, 0, 0]]
    m, at = segments.mask([[0.1, 0.1], [1.1, 0.1]])          # row 0 is the south, columns run east
    assert m.shape == (5, 9) and m[2].all() and not m[0, 4]


def test_a_simulated_mask_is_turned_into_the_models_axes(tmp_path, monkeypatch):
    """The project's x axis points 90 degrees from grid east (north). A point 3 m north of the stem is then 3 m along x."""
    from virtual import SCENE
    monkeypatch.setattr(segments, "turn", lambda m, s: math.pi / 2)
    np.savez(tmp_path / "t.npz", xyz=np.float32([[0, 3.0, 5]]), origin=np.array([100.0, 200, 500]))
    segments.munich_tree(({"id": "t", "draw": "confirmatory", "x": "100", "y": "200"}, None, tmp_path / "t.npz", np.array([1.0, 0]), tmp_path))
    e, n, _ = SCENE["TreeML"]
    for side, x, y in (("simulated", e + 3, n), ("flown", 101, 203)):
        with np.load(tmp_path / side / "t.npz") as z:
            c = z["mask_origin"] + (np.array(z["mask"].shape[::-1]) / 2) * z["mask_cell"]
        assert np.abs(c - [x, y]).max() <= 0.126


def test_a_segment_is_the_same_returns_in_the_thinned_cloud():
    d = [("x", "i8"), ("y", "i8"), ("z", "i8"), ("t", "f8")]
    cloud = np.array([(1, 2, 3, 0.5), (1, 2, 3, 0.6), (4, 5, 6, 0.7)], d)
    assert segments.segment(cloud, np.array([(1, 2, 3, 0.5), (9, 9, 9, 0.9), (4, 5, 6, 0.7)], d)).tolist() == [True, False, True]


def _cell(tmp_path, **k):
    s = {"folder": k.pop("folder", "a"), "bbox": [0, 0, 1, 1], "truth": "t.json", **k.pop("scene", {})}
    (tmp_path / "t.json").write_text(json.dumps({"stems": [], "trees": {}}))
    c = {"name": "c", "role": "r", "arm": "M", "leaf_on": True, "real": True, "crs": "EPSG:1", "trunk_height_m": 0, "dbh_height_m": 1.3, "scenes": [s], **k}
    (tmp_path / "c.json").write_text(json.dumps(c))
    return track.load(tmp_path / "c.json")


def test_a_variant_needs_scenes_made_for_it(tmp_path):
    c = _cell(tmp_path)
    assert (c["segments"], c["unit"]) == ("own", "pulse") and track.places(c, c["scenes"][0])[0].name == "matches.json"
    c = _cell(tmp_path, segments="given", scene={"given": "g"})
    m, k, out = track.places(c, c["scenes"][0])
    assert (m.name, k.name, out.parts[-3:]) == ("matches_given.json", "keys_given.txt", ("uncertainty", "M", "given"))
    assert _cell(tmp_path, unit="strip", folder="strip/a")["unit"] == "strip"
    for bad in ({"segments": "given"}, {"scene": {"given": "g"}}, {"unit": "strip"}, {"folder": "strip/a"}, {"unit": "strip", "folder": "strip/a", "arm": "G"},
                {"segments": "theirs"}):
        with pytest.raises(SystemExit):
            _cell(tmp_path, **bad)


def _case(i, group, covered):
    x = np.linspace(9, 11, 32)
    return Case(i, [x], [10.01 if covered else 20.0], group, {"label": "measured", "members": 32})


def _side(name, real, covered: dict, lost=(), segments="given", drawn=23):
    K = {"height_m": [_case(i, f"p{int(i[1:]) % 5}", c) for i, c in covered.items()]}
    Q = {"height_m": {"n": len(covered), "zero_width_trees": 0, "lost": list(lost)}}
    role = ("Munich" if real else "Bavaria-like W") + (" given" if segments == "given" else "")
    return {"name": name, "role": role, "real": real, "arm": "M", "segments": segments, "quantities": Q, "groups": {f"t{i}": f"p{i % 5}" for i in range(drawn)}}, K


def test_pairs():
    ids = [f"t{i}" for i in range(20)]
    # 23 trees were simulated. Flown: 20 scored, half covered; t20 and t22 lost; t30 was never simulated. Simulated: t19 and t22 lost
    F, KF = _side("flown", True, {**{i: int(i[1:]) < 10 for i in ids}, "t30": True}, ["t20", "t22"], drawn=40)
    S, KS = _side("simulated", False, {i: True for i in [*ids[:19], "t20", "t21"]}, ["t19", "t22"])
    F["quantities"]["height_m"]["raw_coverage90_by_tree"] = {i: 0.0 for i in ids}
    d = track.paired(F, KF, S, KS)
    r = d["quantities"]["height_m"]
    assert [r[k] for k in ("pairs", "projects", "lost_on_the_flown_side_only", "lost_on_the_simulated_side_only", "lost_on_both_sides", "no_flown_truth")] == [
        19, 5, 1, 1, 1, 1]
    g = r["gap"]["90"]
    assert g["flown"] == pytest.approx(10 / 19) and g["simulated"] == 1 and g["difference"] == pytest.approx(-9 / 19) and g["hi"] < 0
    assert r["flown_losses_as_misses"]["difference"] == pytest.approx(-10 / 20) and r["without_truth_error"]["difference"] == -1 and d["H4"] is True
    d = track.paired(*_side("flown", True, {i: True for i in ids}), *_side("simulated", False, {i: True for i in ids}))
    assert d["quantities"]["height_m"]["gap"]["90"]["difference"] == 0 and d["H4"] is False


def test_h4_rests_on_the_90_bands_of_the_pairs_and_on_projects():
    # all truths lie between the 80% and the 90% band on the flown side: the 80% gap is -1, the 90% gap 0
    ids = {f"t{i}": True for i in range(20)}
    F, KF = _side("flown", True, ids, ["t20", "t21", "t22"])
    S, KS = _side("simulated", False, {**ids, "t20": True, "t21": True, "t22": True})
    for k in KF["height_m"]:
        k.truth[0] = float(np.percentile(k.members[0], 93, method="weibull"))
    d = track.paired(F, KF, S, KS)
    r = d["quantities"]["height_m"]
    assert r["gap"]["80"]["difference"] == -1 and r["gap"]["90"]["difference"] == 0 and d["H4"] is False
    assert r["flown_losses_as_misses"]["hi"] <= 0 and d["H4_with_flown_losses_as_misses"] == (r["flown_losses_as_misses"]["hi"] < 0)
    # the misses all in project 0: whole projects are drawn, so the interval is that of 5 values, one of them -1
    F, KF = _side("flown", True, {i: int(i[1:]) % 5 != 0 for i in ids})
    g = track.paired(F, KF, S, KS)["quantities"]["height_m"]["gap"]["90"]
    assert g["difference"] == pytest.approx(-0.2) and g["lo"] <= -0.6 and g["hi"] == 0


def test_each_band_level_uses_its_own_bands():
    ids = {f"t{i}": True for i in range(10)}
    F, KF = _side("flown", True, ids)
    S, KS = _side("simulated", False, ids)
    for k in KS["height_m"]:                                          # between the 50% and the 80% band
        k.truth[0] = float(np.percentile(k.members[0], 80, method="weibull"))
    g = track.paired(F, KF, S, KS)["quantities"]["height_m"]["gap"]
    assert [g[v]["simulated"] for v in ("50", "80", "90")] == [0, 1, 1] and [g[v]["difference"] for v in ("50", "80", "90")] == [1, 0, 0]


def test_the_gate_is_used_unless_told_otherwise(tmp_path):
    ids = {f"t{i}": True for i in range(20)}
    for d, K in (_side("flown", True, {i: int(i[1:]) < 10 for i in ids}), _side("simulated", False, ids)):
        d["quantities"]["height_m"]["zero_width_trees"] = 1
        (tmp_path / f"{d['name']}.json").write_text(json.dumps(d))
        (tmp_path / f"{d['name']}.cases").write_bytes(pickle.dumps(K))
    track.main(["pair", str(tmp_path / "flown"), str(tmp_path / "simulated"), str(tmp_path / "out.json")])
    d = json.loads((tmp_path / "out.json").read_text())
    assert d["H4"] is True and not d["quantities_left_out"]


def test_the_gap_without_truth_error_is_that_of_the_90_bands(monkeypatch):
    """score() keeps each tree's raw 90% coverage: a truth between the 80% and the 90% band counts."""
    from calib_study import table
    k = _case("a", "g", True)
    k.truth[0] = float(np.percentile(k.members[0], 93, method="weibull"))
    doc = {"stems": [{"id": "a", "x": 0, "y": 0, "scored": True}], "trees": {"a": {"height_m": 10.0, "group": "g"}}}
    c = {"name": "c", "role": "r", "arm": "M", "leaf_on": True, "real": True, "sigma": {"height_m": [0.2, "normal"]}, "scenes": [{"folder": "a", "replicate": 0, "doc": doc}]}
    monkeypatch.setattr(track, "scene_files", lambda c, s: ({"a": {}}, {"a": {}}, {"a": None}, {"matched": {"a": {}}, "unmatched": [], "report": {}}))
    monkeypatch.setattr(track, "expected", lambda *a: None)
    monkeypatch.setattr(table, "score_cell", lambda *a, quantities=(), **kw: ({}, {q: [k] if q == "height_m" else [] for q in quantities}))
    d, _ = track.score(c, 10)
    assert d["quantities"]["height_m"]["raw_coverage90_by_tree"] == {"a": 1.0} and d["quantities"]["height_m"]["segments"] == "own"


def _scored(role, value, arm="M"):
    from calib_study.coverage import interval
    y = [1.0] * round(100 * value) + [0.0] * round(100 * (1 - value))
    q = {"n": 100, "verdict": "x", "zero_width_trees": 0, "coverage": {v: interval(y) for v in ("50", "80", "90")}}
    return {"name": role, "role": role, "arm": arm, "quantities": {"height_m": q, "wood_volume_5cm_m3": q}, "crown_radius_m": {}}


def test_h4s_second_look_at_weiser_is_reported():
    D = {(r, "M"): _scored(r, v) for r, v in (("virtual F1", 0.9), ("Weiser given", 0.5))}
    o = track.tests(D, {}, None, {"M": ["height_m", "wood_volume_5cm_m3"]})["M"]
    h = o["H4_secondary_weiser_given"]
    assert set(h) == {"height_m"} and h["height_m"][0] == pytest.approx(0.4) and h["height_m"][1] > 0
    assert "H4_secondary_weiser_given" not in track.tests({k: v for k, v in D.items() if k[0] == "virtual F1"}, {}, None, {"M": ["height_m"]})["M"]


def test_pooling_the_sources_keeps_both_ones_trees(tmp_path):
    from calib_study import table
    for s, i in (("Wytham", "w"), ("TreeML", "t")):
        K = {"height_m": [_case(i + "1", s, True)]}
        q = {**table.score_cases(K["height_m"], "height_m", False, 5), "zero_width_trees": 0, "lost_trees": 1, "lost": [i + "2"], "segments": "own"}
        d = {"name": s, "role": "virtual F1 strip", "arm": "M", "scored_trees_in_the_truth": 2, "matching": {}, "trees_without_a_crown": {}, "crown_radius_m": {},
             "groups": {i + "1": s, i + "2": s}, "replicates_with_too_few_strips": {i + "3": [0]}, "left_out_for_too_few_strips": [i + "3"], "quantities": {"height_m": q}}
        (tmp_path / f"c_{s}.json").write_text(json.dumps(d, default=float))
        (tmp_path / f"c_{s}.cases").write_bytes(pickle.dumps(K))
    scenes.join_sources(tmp_path, "c")
    d = json.loads((tmp_path / "c.json").read_text())
    assert set(d["groups"]) == {"w1", "w2", "t1", "t2"} and d["quantities"]["height_m"]["lost"] == ["t2", "w2"] and d["quantities"]["height_m"]["n"] == 2
    assert d["left_out_for_too_few_strips"] == ["t3", "w3"] and set(d["replicates_with_too_few_strips"]) == {"w3", "t3"}


def test_the_spread_gate_says_what_is_compared_and_nothing_leaves_in_silence():
    ids = {f"t{i}": True for i in range(20)}
    for side in (0, 1):
        A, B = _side("flown", True, ids), _side("simulated", False, ids)
        (A, B)[side][0]["quantities"]["height_m"]["zero_width_trees"] = 1
        d = track.paired(*A, *B)
        assert d["H4"] is None and "1 " + ("flown", "simulated")[side] in d["quantities_left_out"]["height_m"]
        d = track.paired(*A, *B, ["height_m"])                                   # one tree without width does not undo the gate
        assert d["quantities"]["height_m"]["pairs"] == 20 and not d["quantities_left_out"]
        assert track.paired(*A, *B, ["dbh_cm"])["quantities_left_out"] == {"height_m": "the spread gate"}
    g = json.loads((ROOT / "study" / "gate.json").read_text())                       # A0, "Spread gate"
    from calib_study import table
    assert set(g["M"]) == set(table.QUANTITIES) and set(g["G"]) == {"dbh_cm", "wood_volume_5cm_m3", "shadow_day_m2h", "envelope"}


def test_the_pair_wants_the_flown_side_first(tmp_path):
    ids = {f"t{i}": True for i in range(10)}
    for d, K in (_side("flown", True, ids), _side("simulated", False, ids), _side("own", False, ids, segments="own")):
        (tmp_path / f"{d['name']}.json").write_text(json.dumps(d))
        (tmp_path / f"{d['name']}.cases").write_bytes(pickle.dumps(K))
    track.main(["pair", str(tmp_path / "flown"), str(tmp_path / "simulated"), str(tmp_path / "out.json")])
    assert json.loads((tmp_path / "out.json").read_text())["H4"] is False
    other = json.loads((tmp_path / "simulated.json").read_text())
    for n, k in (("f1", {"role": "virtual F1"}), ("g", {"arm": "G"})):
        (tmp_path / f"{n}.json").write_text(json.dumps({**other, **k}))
        (tmp_path / f"{n}.cases").write_bytes(b"\x80\x04N.")
    for a, b in (("simulated", "flown"), ("flown", "own"), ("flown", "f1"), ("flown", "g")):
        with pytest.raises(SystemExit, match="flown Munich cell"):
            track.main(["pair", str(tmp_path / a), str(tmp_path / b), str(tmp_path / "x.json")])
    other.pop("groups")
    (tmp_path / "simulated.json").write_text(json.dumps(other))
    with pytest.raises(SystemExit, match="older version"):
        track.main(["pair", str(tmp_path / "flown"), str(tmp_path / "simulated"), str(tmp_path / "x.json")])


def _weiser(end, segments, value):
    q = {"n": 1, "verdict": value, "zero_width_trees": 0, "segments": segments}
    return {"name": "w" + end, "role": "Weiser" + end.replace("_", " "), "arm": "M", "leaf_on": True, "real": True, "segments": segments,
            "quantities": {"trunk_xy_m": dict(q), "height_m": dict(q)}}


def test_the_weiser_trunk_position_comes_from_the_given_segments(tmp_path, monkeypatch):
    monkeypatch.setattr(track, "cell_table", lambda d, gate=None: [{"verdict": d["quantities"]["trunk_xy_m"]["verdict"]}])
    for end, seg, v in (("", "own", "A"), ("_given", "given", "B")):
        (tmp_path / f"w{end}.json").write_text(json.dumps(_weiser(end, seg, v)))
        (tmp_path / f"w{end}.cases").write_bytes(pickle.dumps({"trunk_xy_m": [v], "height_m": [v]}))
    (tmp_path / "x").mkdir()
    for e in (".json", ".cases"):
        (tmp_path / "x" / f"w{e}").write_bytes((tmp_path / f"w{e}").read_bytes())
    with pytest.raises(SystemExit, match="given-trunk first"):                  # the tables refuse the cell before that
        track.main(["tables", str(tmp_path / "x")])
    scenes.given_trunk(tmp_path, "w")
    d, K = json.loads((tmp_path / "w.json").read_text()), pickle.loads((tmp_path / "w.cases").read_bytes())
    assert d["quantities"]["trunk_xy_m"]["verdict"] == "B" and d["quantities"]["height_m"]["verdict"] == "A"
    assert d["secondary"]["trunk_xy_m on Arborama's own crowns"]["verdict"] == "A" and K == {"trunk_xy_m": ["B"], "height_m": ["A"]}
    d = _weiser("_given", "given", "C")                                         # the given cell is scored again
    (tmp_path / "w_given.json").write_text(json.dumps(d))
    (tmp_path / "w_given.cases").write_bytes(pickle.dumps({"trunk_xy_m": ["C"]}))
    monkeypatch.setattr(track, "tests", lambda *a: {})
    with pytest.raises(SystemExit, match="given-trunk again"):
        track.main(["tables", str(tmp_path)])
    scenes.given_trunk(tmp_path, "w")
    track.main(["tables", str(tmp_path)])
    d = json.loads((tmp_path / "w.json").read_text())
    assert d["quantities"]["trunk_xy_m"]["verdict"] == "C" and d["secondary"]["trunk_xy_m on Arborama's own crowns"]["verdict"] == "A"
    for k, v in (("arm", "G"), ("role", "Weiser LINZ-low given")):                # another cell's segments
        g = json.loads((tmp_path / "w_given.json").read_text())
        (tmp_path / "x" / "w_given.json").write_text(json.dumps({**g, k: v}))
        (tmp_path / "x" / "w_given.cases").write_bytes((tmp_path / "w_given.cases").read_bytes())
        with pytest.raises(SystemExit, match="not a cell and its given"):
            scenes.given_trunk(tmp_path / "x", "w")
    (tmp_path / "x" / "w_given.json").unlink(), (tmp_path / "x" / "w_given.cases").unlink()
    d["role"] = "Weiser LINZ-low"                                               # the other densities keep to the rule too
    d["quantities"]["trunk_xy_m"]["segments"] = "own"
    (tmp_path / "x" / "w.json").write_text(json.dumps(d))
    with pytest.raises(SystemExit, match="LINZ-low: trunk"):
        track.main(["tables", str(tmp_path / "x")])


def _strips(monkeypatch, strips: dict, reps: int):
    """strips: tree -> its strips in each replicate, None where it has no crown. Returns the scored cell and what was scored."""
    from calib_study import table
    trees = {k: {"height_m": 10.0, "group": "g"} for k in strips}
    doc = {"stems": [{"id": k, "x": 0, "y": 0, "scored": True} for k in trees], "trees": trees}
    c = {"name": "c", "role": "r", "arm": "M", "leaf_on": True, "real": False, "unit": "strip", "segments": "own",
         "scenes": [{"folder": f"strip/{r}", "replicate": r, "doc": doc} for r in range(reps)]}

    def files(c, s):
        f = {k: {"resample": {"strips_over_tree": v[s["replicate"]]}} for k, v in strips.items() if v[s["replicate"]] is not None}
        return f, {k: trees[k] for k in f}, {k: None for k in f}, {"matched": {k: {} for k in f}, "unmatched": sorted(set(strips) - set(f)), "report": {}}

    monkeypatch.setattr(track, "scene_files", files)
    monkeypatch.setattr(track, "expected", lambda *a: None)
    seen = []
    monkeypatch.setattr(table, "score_cell", lambda files, truths, *a, quantities=(), **k: seen.append(sorted(files)) or (
        {}, {q: [_case(i, "g", True) for i in files] if q == "height_m" else [] for q in quantities}))
    return track.score(c, 10)[0], seen


def test_trees_under_two_strips_are_left_out_of_the_strip_variant(monkeypatch):
    d, seen = _strips(monkeypatch, {"a": [3], "b": [2], "c": [None]}, 1)
    assert seen == [["a"]] and d["left_out_for_too_few_strips"] == ["b"] and d["scored_trees_in_the_truth"] == 2
    assert d["quantities"]["height_m"]["lost"] == ["c"]


def test_strips_that_differ_between_replicates(monkeypatch):
    # a: three good ones, scored. b: two good ones and three with too few strips, left out. c: two good ones, never found again: lost
    # d: one good one, one with too few and three without a crown: lost for want of crowns, not of strips. e: two good ones, one with too few:
    # with a third strip there it would have been scored, so it is left out
    d, _ = _strips(monkeypatch, {"a": [3, 4, 3, 2, 2], "b": [3, 3, 2, 2, 2], "c": [3, 3, None, None, None], "d": [3, 2, None, None, None], "e": [3, 3, 2, None, None]}, 5)
    q = d["quantities"]["height_m"]
    assert q["n"] == 1 and d["left_out_for_too_few_strips"] == ["b", "e"] and q["lost"] == ["c", "d"] and q["trees_in_too_few_replicates"] == ["c", "d"]
    assert q["with_lost_trees_as_misses"]["coverage"] == pytest.approx(1 / 3)


# ------------------------------------------------------------------ the files the cells are made of

def _las(path, xyz, t, cls, strip):
    import laspy
    h = laspy.LasHeader(point_format=6, version="1.4")
    h.scales, h.offsets = [0.001] * 3, [0, 0, 0]
    a = laspy.LasData(h)
    a.x, a.y, a.z = np.array(xyz, float).T
    a.gps_time, a.classification, a.point_source_id = np.array(t, float), np.array(cls, np.uint8), np.array(strip, np.uint16)
    path.parent.mkdir(parents=True, exist_ok=True)
    a.write(path)


def test_a_weiser_segment(tmp_path):
    d = tmp_path / "w" / "BR01" / "single_trees"
    for n in ("T1", "T2"):
        _las(d / n / f"{n}_ALS-on.laz", [[1, 1, 5], [1, 1, 0], [2, 2, 6]], [10, 11, 12], [1, 1, 1], [1, 1, 2])
    (d / "T1" / "T1_TLS-on.laz").write_bytes(b"")                                      # T2 has no ground scan: it is not scored
    # the thinned cloud has lost the third return, and holds another pulse at the place of the first
    xyz = [[1, 1, 5], [1, 1, 5], [1, 1, 0], [10.5, 1, 0.1], [12, 1, 0.2], [3, 3, 7]]
    _las(tmp_path / "g" / "LINZ-low" / "BR01_r2.laz", xyz, [10, 99, 11, 13, 14, 15], [1, 1, 2, 2, 2, 1], [1, 3, 4, 1, 1, 1])
    r, = segments.weiser(tmp_path / "w", tmp_path / "g", tmp_path / "o", 1)
    assert (r["id"], r["returns"], r["ground_returns"], r["ground_near"], r["strips"]) == ("T1", 2, 1, 1, 2)
    with np.load(tmp_path / "o" / "LINZ-low" / "BR01_r2" / "T1.npz") as z:
        assert z["gps"].tolist() == [10, 11] and z["cls"].tolist() == [1, 2] and z["psid"].tolist() == [1, 4]
        assert z["xyz"].tolist() == [[1, 1, 5], [1, 1, 0]] and z["ground_xyz"].tolist() == [[10.5, 1, 0.1]]       # 12 m is more than 10 m away


def test_the_munich_masks_want_the_offset_of_the_house_fronts(tmp_path, monkeypatch):
    (tmp_path / "munich").mkdir()
    g = {"complete": True, "passes": True, "buildings": {"offset_m": [0.5, 0]}, "stems": {"offset_m": [9, 9]}}
    (tmp_path / "munich" / "munich_truth.csv").write_text("id,project,draw,x,y\nt,p,confirmatory,1,2\nu,p,,1,2\n")
    import treeml_clouds
    monkeypatch.setattr(treeml_clouds, "matrices", lambda p: {"p": "matrix"})
    monkeypatch.setattr(segments, "munich_tree", lambda j: (j[0]["id"], j[1], j[3].tolist()))

    class Here:
        def __init__(self, n): pass
        def __enter__(self): return self
        def __exit__(self, *a): pass
        def map(self, f, jobs, chunksize=1): return map(f, jobs)

    monkeypatch.setattr(segments, "ProcessPoolExecutor", Here)
    (tmp_path / "munich" / "g1.json").write_text(json.dumps(g))
    assert segments.munich(tmp_path, "z", "c", tmp_path, 1) == [("t", "matrix", [0.5, 0])]
    (tmp_path / "munich" / "g1.json").write_text(json.dumps({**g, "passes": False}))
    with pytest.raises(SystemExit, match="G1"):
        segments.munich(tmp_path, "z", "c", tmp_path, 1)


def test_the_turn_is_from_grid_east_to_the_projects_x_axis(monkeypatch):
    import treeml_clouds
    a = math.radians(30)
    monkeypatch.setattr(treeml_clouds, "to_grid", lambda p, m: np.c_[100 + p[:, 0] * math.cos(a), 200 + p[:, 0] * math.sin(a), p[:, 2]])
    assert math.degrees(segments.turn(None, np.array([90.0, 200]))) == pytest.approx(30)
    with pytest.raises(ValueError, match="origin"):
        segments.turn(None, np.array([9000.0, 200]))


@pytest.fixture
def tables(tmp_path):
    import csv
    T = tmp_path / "t"
    for d in ("munich", "weiser", "virtual"):
        (T / d).mkdir(parents=True)

    def table(name, rows):
        with open(T / name, "w", newline="") as f:
            w = csv.DictWriter(f, list(rows[0]))
            w.writeheader()
            w.writerows(rows)

    m = {"project": "p", "x": 691100, "y": 5335100, "base_z": 500, "als_ground_z": 500, "height_m": 9, "crown_base_m": 3, "dbh_cm": 20, "dbh_scored": 1, "wood_volume_5cm_m3": 1}
    table("munich/munich_truth.csv", [{**m, "id": "t1", "scored": 1, "draw": "confirmatory"}, {**m, "id": "t2", "scored": 1, "draw": ""},
                                      {**m, "id": "t3", "scored": 0, "draw": "confirmatory"}, {**m, "id": "t4", "scored": 1, "draw": "", "project": "q"}])
    (T / "munich/munich_cells.json").write_text("{}")
    (T / "munich/g1.json").write_text(json.dumps({"complete": True, "passes": True, "buildings": {"offset_m": [1, 2]}}))
    w = {"id": "w1", "plot": "BR01", "x": 1, "y": 2, "tls_top_above_ground": 9, "crown_base_m": 3, "crown_radius_m": 2, "dbh_tls_cm": 20, "ground_z": 0}
    table("weiser/weiser_truth.csv", [w])
    table("weiser/weiser_stems.csv", [{"id": i, "plot": "BR01", "x": 1, "y": 2} for i in ("w1", "w2")])
    (T / "weiser/weiser_cells.json").write_text(json.dumps({"w1": None}))
    v = {"group": "development", "problem": "", "height_wood_m": 9, "crown_base_wood_m": 3, "crown_radius_wood_m": 2, "height_m": 9, "crown_base_m": 3, "crown_radius_m": 2,
         "dbh_cm": 20, "wood_volume_5cm_m3": 1, "shadow_day_m2h": 5, "stem_x_from_foot_m": 0, "stem_y_from_foot_m": 0}
    for tag in ("wood", "leaf_on"):
        table(f"virtual/virtual_truth_{tag}.csv", [{**v, "id": "v1", "source": "Wytham"}, {**v, "id": "v2", "source": "TreeML"}])
        (T / f"virtual/virtual_cells_{tag}.json").write_text(json.dumps({"v1": None, "v2": None}))
    e = {"height_m": {"sigma": 0.2}}
    (T / "truth_errors.json").write_text(json.dumps({"Weiser": e, "Munich": e}))
    return T


def _made(monkeypatch, tmp_path, *args):
    monkeypatch.setattr(sys, "argv", ["scenes.py", *map(str, args)])
    before = set((tmp_path / "r").glob("*.json"))
    scenes.main()
    return {p.stem: track.load(p) for p in sorted(set((tmp_path / "r").glob("*.json")) - before)}


def test_the_munich_pairs_are_the_drawn_trees_on_their_flown_masks(tables, tmp_path, monkeypatch):
    c, = _made(monkeypatch, tmp_path, "munich", tables, tmp_path, tmp_path / "r", "M", "--given", tmp_path / "s").values()
    s, = c["scenes"]                                                                       # project q has no drawn tree
    assert (c["name"], c["role"], c["segments"]) == ("munich_M_given", "Munich given", "given") and set(s["doc"]["trees"]) == {"t1"}
    assert s["given"] == str((tmp_path / "s" / "flown").resolve()) and s["folder"] == "munich/p"
    c, = _made(monkeypatch, tmp_path, "munich", tables, tmp_path, tmp_path / "r", "M").values()
    assert c["segments"] == "own" and [set(s["doc"]["trees"]) for s in c["scenes"]] == [{"t1", "t2"}, {"t4"}] and len(c["scenes"][0]["doc"]["stems"]) == 3
    assert s["bbox"] == c["scenes"][0]["bbox"]                                             # the two cells share one build of the scene


def test_the_weiser_cells(tables, tmp_path, monkeypatch):
    monkeypatch.setattr(scenes, "has_ground", lambda p: None)
    (tmp_path / "LINZ-mid").mkdir()
    for r in range(5):
        (tmp_path / "LINZ-mid" / f"BR01_r{r}.laz").write_bytes(b"")
    for kind, end, words in (("--given", "_given", " given"), ("--strip", "_strip", " strip")):
        extra = [tmp_path / "s"] if kind == "--given" else []
        c, = _made(monkeypatch, tmp_path, "weiser", tables, tmp_path, tmp_path / "r", "LINZ-mid", "M", kind, *extra).values()
        assert c["name"] == "weiser_LINZ-mid_M" + end and c["role"] == "Weiser" + words and [s["replicate"] for s in c["scenes"]] == [0, 1, 2, 3, 4]
        assert [s["folder"] for s in c["scenes"]] == [("strip/" if extra == [] else "") + f"weiser/LINZ-mid/BR01_r{r}" for r in range(5)]
        if extra:
            assert [s["given"] for s in c["scenes"]] == [str((tmp_path / "s" / "LINZ-mid" / f"BR01_r{r}").resolve()) for r in range(5)]
    c, = _made(monkeypatch, tmp_path, "weiser", tables, tmp_path, tmp_path / "r", "LINZ-mid", "M").values()
    assert (c["role"], c["segments"], c["unit"]) == ("Weiser", "own", "pulse")
    with pytest.raises(SystemExit, match="arm M"):
        _made(monkeypatch, tmp_path, "weiser", tables, tmp_path, tmp_path / "r", "LINZ-mid", "G", "--strip")


def test_the_virtual_variants(tables, tmp_path, monkeypatch):
    for f in ("Bavaria-like/W/v2", "LINZ-mid/F1/v1", "LINZ-mid/F1/v2"):
        (tmp_path / "r" / f / "raw/lidar").mkdir(parents=True)
        (tmp_path / "r" / f / "raw/lidar/scan.las").write_bytes(b"cloud")
        (tmp_path / "r" / f / "audit.json").write_text("{}")
    c, = _made(monkeypatch, tmp_path, "virtual", tables, tmp_path / "r", "Bavaria-like", "W", "M", "--given", tmp_path / "s").values()
    assert (c["name"], c["role"]) == ("Bavaria-like_W_M_given_TreeML_development", "Bavaria-like W given")
    assert c["scenes"][0]["given"] == str((tmp_path / "s" / "simulated").resolve())
    C = _made(monkeypatch, tmp_path, "virtual", tables, tmp_path / "r", "LINZ-mid", "F1", "M", "--strip")
    assert set(C) == {f"LINZ-mid_F1_M_strip_{s}_development" for s in ("Wytham", "TreeML")}            # as `join` looks for them
    s = C["LINZ-mid_F1_M_strip_Wytham_development"]["scenes"][0]
    assert s["folder"] == "strip/LINZ-mid/F1/v1" and (s["dir"] / "raw/lidar/scan.las").read_bytes() == b"cloud" and (s["dir"] / "audit.json").is_file()
    with pytest.raises(SystemExit, match="Bavaria-like"):
        _made(monkeypatch, tmp_path, "virtual", tables, tmp_path / "r", "LINZ-mid", "F1", "M", "--given", tmp_path / "s")


def test_given_segments_are_read_copied_and_watched(tmp_path, monkeypatch):
    from arborama import resample
    src, d = tmp_path / "s", tmp_path / "scene"
    src.mkdir(), (d / "given").mkdir(parents=True)
    for t in "ab":
        np.savez(src / f"{t}.npz", xyz=np.zeros((1, 3)))
    (d / "given" / "a.npz").write_bytes(b"an older one"), (d / "given" / "old.npz").write_bytes(b"x")
    monkeypatch.setattr(resample, "work_arrays", lambda w: {"grid": None})
    monkeypatch.setattr(resample, "load_given", lambda f, W: np.load(f) and f.stem)

    def entry(seg, grid, params):
        if seg == "b":
            raise ValueError("given segment b.npz: no returns")

    monkeypatch.setattr(resample, "given_entry", entry)

    class Scene:
        build = {}

    c = {"root": tmp_path, "arm": "M", "segments": "given", "unit": "pulse"}
    s = {"folder": "scene", "dir": d, "given": "s", "doc": {"trees": {"a": {"height_m": 1}, "b": {"height_m": 1}}}}
    m = track.given(c, s, Scene)
    assert set(m["matched"]) == {"a"} and m["unmatched"] == ["b"] and [p.name for p in (d / "given").iterdir()] == ["a.npz"]
    assert (d / "given" / "a.npz").read_bytes() == (src / "a.npz").read_bytes() and set(m["segments"]) == {"a", "b"}
    (d / "matches_given.json").write_text(json.dumps({**m, "origin": [0, 0, 0], "matched": {}}))
    track.scene_files(c, s)
    np.savez(src / "b.npz", xyz=np.ones((2, 3)))                                            # one that held no tree changes
    with pytest.raises(SystemExit, match="segment of b changed"):
        track.scene_files(c, s)
    (src / "b.npz").write_bytes(b"garbage")                                                 # a damaged file is not a lost tree
    with pytest.raises(Exception, match="pickle|zip|magic"):
        track.given(c, s, Scene)


def test_the_build_and_the_check_are_told_the_variant(tmp_path, monkeypatch):
    from arborama import config, uncertainty
    got = {}
    monkeypatch.setattr(config, "load", lambda d: "scene")
    monkeypatch.setattr(uncertainty, "ensemble", lambda s, **k: got.update(k))
    s = {"dir": tmp_path}
    (tmp_path / "keys.txt").write_text("a\n"), (tmp_path / "keys_given.txt").write_text("a\n")
    base = {"arm": "M", "dbh_height_m": 1.3, "trunk_height_m": 0.0}
    r = {"arborama": "0.2.0+src.0123456789abcdef", "library": "1", "crown_params": {"stem_rule": "top"}, "inputs": {"x": 1}}
    for seg, unit, folder in (("own", "pulse", None), ("own", "strip", None), ("given", "pulse", str(tmp_path / "given"))):
        c = {**base, "segments": seg, "unit": unit}
        track.ensemble(c, s, 1)
        assert (got["segments"], got["unit"], got["given"]) == (seg, unit, folder)
        e = track.expected({"a": {"run": dict(r)}}, c, {"a": "sha"})("a")
        assert (e["segments"], e["unit"], e.get("given_sha256")) == (seg, unit, "sha" if folder else None)
