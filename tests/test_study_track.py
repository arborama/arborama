# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The whole-track scripts: the guard, the joins and the registered tests on made-up ensembles."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "study"), str(ROOT / "study" / "truth")]
import finalise  # noqa: E402
import leaves  # noqa: E402
import scenes  # noqa: E402
import track  # noqa: E402
from calib_study import bands, table  # noqa: E402
from calib_study.recalibrate import Case  # noqa: E402

DRAW = json.loads((ROOT / "study/truth/draw.json").read_text())["sources"]


def test_a_confirmatory_tree_is_refused_before_the_tag(monkeypatch):
    dev = [t["id"] for s in DRAW.values() for t in s["trees"] if t["group"] == "development"]
    conf = next(t["id"] for t in DRAW["TreeML"]["trees"] if t["group"] == "confirmatory")
    track.guard(dev, False)
    for ids in ([*dev, conf], ["AceCam_BR01_P19T9"]):
        with pytest.raises(SystemExit, match="refused"):
            track.guard(ids, False)
    monkeypatch.setattr(track, "released", lambda: "arborama is 0.2.0.dev0, not 0.2.0")
    with pytest.raises(SystemExit, match="refused"):
        track.guard([conf], True)
    monkeypatch.setattr(track, "released", lambda: None)
    track.guard([conf], True)


def test_the_guard_knows_an_untagged_version(monkeypatch):
    import arborama
    monkeypatch.setattr(arborama, "__version__", "0.1.9")
    assert "not 0.2.0" in track.released()


def _cases(n, group, width, seed, q):
    g, out = np.random.default_rng(seed), []
    for i in range(n):
        if q == "trunk_xy_m":
            out.append(Case(f"t{i}", [g.normal(0, width, (32, 2))], [g.normal(0, 1, 2)], group(i), {"label": "estimated", "members": 32}))
        else:
            out.append(Case(f"t{i}", [np.exp(g.normal(0, width, 32)) * 10], [float(np.exp(g.normal(0, 1)) * 10)], group(i),
                            {"label": "measured", "members": 32}))
    return out


def _cell(role, arm, width, group, real, scored=("height_m", "dbh_cm", "trunk_xy_m", "crown_radius_m"), n=120):
    K = {q: _cases(n, group, width, 7 + i, q) for i, q in enumerate(scored)}
    Q = {q: {**table.score_cases(c, q, real, 20), "zero_width_trees": 0, "lost_trees": 0, "with_lost_trees_as_misses": {"coverage": 0.9}}
         for q, c in K.items()}
    return {"name": role, "role": role, "arm": arm, "quantities": Q, "crown_radius_m": {f"t{i}": 3.0 for i in range(n)}}, K


def test_the_registered_tests_from_cells():
    src, plot = (lambda i: "ab"[i % 2]), (lambda i: f"p{i % 6}")
    cells = [_cell("virtual F1", "M", 1.0, src, False), _cell("virtual F2", "M", 1.0, src, False), _cell("Weiser", "M", 0.3, plot, True)]
    D = {(d["role"], "M"): d for d, _ in cells}
    K = {(d["role"], "M"): k for d, k in cells}
    o = track.tests(D, K, None)["M"]
    v = o["verdicts"]["height_m"]
    assert v["virtual F1"] in ("calibrated", "inconclusive") and v["Weiser"] == "miscalibrated" == v["overall"]
    # members three times too narrow need widening by about 1/0.3, and the held-out plots are then covered
    assert 2 < o["recalibration"]["height_m"]["k"] < 5 and len(o["recalibration"]["height_m"]["k_folds"]) == 6
    assert o["test_c"]["test_c"] in ("passes", "not passed (inconclusive)")
    assert set(o["relabel"]) == {"dbh_cm", "trunk_xy_m"} and o["H2"] in ("supported", "not supported")
    d, lo, hi = o["test_e"]["dbh_cm"]["90"]
    assert d > 0.2 and lo > 0 and "H3" in o and "H1" not in o
    D.pop(("Weiser", "M")), K.pop(("Weiser", "M"))
    o = track.tests(D, K, None)["M"]
    assert o["verdicts"]["height_m"]["overall"] == "not run" and "test_c" not in o


def test_a_quantity_with_no_width_is_not_judged():
    d, k = _cell("virtual F1", "G", 1.0, lambda i: "a", False)
    d["quantities"]["height_m"]["zero_width_trees"] = 120
    assert "height_m" not in track.tests({("virtual F1", "G"): d}, {("virtual F1", "G"): k}, None)["G"]["scored_quantities"]


def test_truths_are_put_in_the_scene():
    r = {"x": "100", "y": "200", "tls_top_above_ground": "20", "crown_base_m": "5", "crown_radius_m": "3", "dbh_tls_cm": "", "ground_z": "50.5",
         "plot": "BR01"}
    t = track.truth_of(scenes.weiser_truth(r, {"n": [[10, 9]], "r": [[1.0, 2.0]]}), [90, 195, 0], "t00001")
    assert t["trunk_xy_m"].tolist() == [10, 5] and t["ground_z_m"] == 50.5 and t["dbh_cm"] is None and t["key"] == "t00001"
    assert t["cells"]["counted"].tolist() == [[True, False]] and t["group"] == "BR01"
    assert scenes.meets("laser_690_5335.laz", [690990, 5334990, 691100, 5335100])
    assert not scenes.meets("laser_690_5335.laz", [691100, 5334990, 691200, 5335100])
    assert scenes.role("LINZ-mid", "F2") == "virtual F2" and scenes.role("AHN4-like", "W") == "AHN4-like W"


def test_models_are_tidied_for_the_leaf_program():
    # 1 the stem, 2 of no length on it, 3 on 2, and 4's parent listed after it
    c = {"parent": np.array([0, 1, 2, 5, 1]), "length": np.array([1, 0, 1, 1, 1.0]), "radius": np.array([5, 4, 3, 2, 1.0])}
    t = leaves.tidy(c)
    assert (t["parent"] < np.arange(1, 5)).all() and sorted(t["radius"]) == [1, 2, 3, 5]
    by = {r: (t["radius"][p - 1] if p else None) for r, p in zip(t["radius"], t["parent"])}
    assert by == {5: None, 3: 5, 1: 5, 2: 1}
    with pytest.raises(ValueError, match="circle"):
        leaves.tidy({"parent": np.array([2, 1]), "length": np.ones(2), "radius": np.ones(2)})


def test_counts_for_the_simulation():
    from calib_study import power
    V = [{"group": "confirmatory", "source": s, "counted_cells_wood": "40", "problem": ""} for s in ("Wytham", "TreeML") for _ in range(60)]
    W = [{"plot": f"P{i % 6}", "counted_cells": "50"} for i in range(120)]
    c = finalise.counts(V, [], W, [])
    assert c["cells"]["Weiser"]["groups"] == [20] * 6 and c["cells"]["virtual F1"]["trees"] == 120
    assert c["quantities"]["shadow_day_m2h"]["sources"] == [60, 60] and set(c["quantities"]) == set(bands.SCALE) - {"dbh"}
    r = power.run({**c, "provisional": True}, 50)
    assert set(r["quantities"]) == set(c["quantities"])
