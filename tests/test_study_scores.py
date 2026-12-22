# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The calibration study's scoring maths against cases worked by hand (docs/calibration/PREREGISTRATION.md, 6 and 8).
Each expected value is written out from the text, not taken from the code."""
from __future__ import annotations

import itertools
import math

import numpy as np
import pytest

from calib_study import bands, coverage, hypotheses, matching, recalibrate, scores, thinning
from calib_study.recalibrate import Case


# ------------------------------------------------------------------ bands

def test_type_6_band_of_32_members():
    # members 1..32: the p-quantile sits at order statistic p x 33: 0.05 -> 1.65, 0.95 -> 31.35
    x = np.arange(1, 33.0)
    assert bands.central_band(x, 90) == pytest.approx((1.65, 31.35))
    assert bands.central_band(x, 80) == pytest.approx((3.3, 29.7))
    assert bands.central_band(x, 50) == pytest.approx((8.25, 24.75))
    assert bands.covers(x, 1.6501, 90) and not bands.covers(x, 1.6499, 90)


def test_exchangeable_truth_is_covered_about_90_percent():
    # exactly 0.90 when the values are uniform (the ends are linear in the ranks); a little more, 0.91, when they are
    # normal, because the interpolation between the two outermost members lies outside the quantile there
    g = np.random.default_rng(1)
    for x, want in ((g.random((60000, 33)), 0.900), (g.normal(size=(60000, 33)), 0.909)):
        assert bands.covers(x[:, 1:], x[:, 0], 90).mean() == pytest.approx(want, abs=0.004)


def test_a_truth_on_a_band_end_is_covered():
    x = np.arange(1, 30.0)                  # 29 members: the ends sit at 1.5 and 28.5
    assert bands.covers(x, 1.5, 90) and bands.covers(x, 28.5, 90) and not bands.covers(x, 1.4999, 90)
    assert recalibrate.fit_k([Case("a", [np.arange(-15.5, 16)], [148.5])], "additive") == 10.0


def test_scales_and_inflation():
    assert bands.to_scale(0.0, "log01") == pytest.approx(math.log(0.1))
    assert bands.inflate(np.array([1.0, 2, 4]), 2, "additive") == pytest.approx([0, 2, 6])
    assert bands.inflate(np.array([1.0, 2, 4]), 2, "log") == pytest.approx([0.5, 2, 8])
    # log(r + 0.1): 0.9, 1.9, 3.9 are 1, 2, 4 there; k = 2 about 2 gives 0.5, 2, 8, less 0.1
    assert bands.inflate(np.array([0.9, 1.9, 3.9]), 2, "log01") == pytest.approx([0.4, 1.9, 7.9])
    assert bands.inflate(np.array([1.0, 2, 4]), 2, "additive", shift=1) == pytest.approx([-1, 1, 5])
    assert list(bands.valid_members([0, -1, np.nan, 2], "log")) == [2]


def test_trunk_disc():
    # four members on a cross: the centre is (0, 0); leaving out (1, 0) the others' median is (0, 0), so its distance
    # is 1; by symmetry all four are 1 and every quantile is 1
    xy = np.array([[1.0, 0], [-1, 0], [0, 1], [0, -1]])
    assert bands.loo_distances(xy) == pytest.approx([1, 1, 1, 1])
    assert bands.disc_covers(xy, (0.6, 0.8), 90) and not bands.disc_covers(xy, (0.7, 0.8), 90)
    assert bands.disc_covers(xy, (1.5, 0), 90, k=1.5)
    # three members on a line at 0, 1, 5: medians of the others are 3, 2.5, 0.5, so distances 3, 1.5, 4.5
    assert bands.loo_distances([[0, 0], [1, 0], [5, 0]]) == pytest.approx([3, 1.5, 4.5])


def test_inflating_positions_scales_the_leave_one_out_distances():
    xy = np.random.default_rng(3).normal(size=(29, 2))
    c = bands.centre(xy)
    assert bands.disc_radius(c + 1.7 * (xy - c), 90) == pytest.approx(bands.disc_radius(xy, 90, 1.7))


def test_truth_error_draws():
    g = np.random.default_rng(0)
    x = np.full(200000, 10.0)
    assert np.log(bands.add_truth_error(x, "log", 0.042, g)).std() == pytest.approx(0.042, rel=0.01)
    u = bands.add_truth_error(np.full(100000, 0.1), "log01", 0.25, g, "uniform")
    assert u.min() == 0 and u.max() == pytest.approx(0.35, abs=1e-3) and (u == 0).mean() == pytest.approx(0.3, abs=0.01)
    assert bands.add_truth_error(x[:3], "log", 0, g) is not None and (bands.add_truth_error(x[:3], "log", 0, g) == 10).all()


# ------------------------------------------------------------------ scores

def test_fair_crps_by_hand():
    # members 1, 2, 4, truth 3: mean |x - y| = (2 + 1 + 1) / 3 = 4/3; pairs |1-2| + |1-4| + |2-4| = 6, each twice, so
    # 12 / (2 x 3 x 2) = 1; the score is 1/3
    assert scores.crps_fair([1, 2, 4], 3) == pytest.approx(1 / 3)
    assert scores.crps_fair([2, 2], 5) == pytest.approx(3)
    # two members at 0 and 1, truth 0.5: 0.5 - 2 / (2 x 2 x 1) = 0
    assert scores.crps_fair([0, 1], 0.5) == pytest.approx(0)


def test_fair_energy_score_by_hand():
    # members (0,0), (3,4), truth (0,0): mean distance 2.5; the pair is 5 apart, twice 5 over 4 = 2.5; score 0
    assert scores.energy_fair([[0, 0], [3, 4]], [0, 0]) == pytest.approx(0)
    # truth (3,0): distances 3 and 4, mean 3.5, less 2.5
    assert scores.energy_fair([[0, 0], [3, 4]], [3, 0]) == pytest.approx(1.0)


def test_fair_crps_does_not_depend_on_the_ensemble_size():
    g = np.random.default_rng(5)
    a = [np.mean([scores.crps_fair(g.normal(size=n), t) for t in g.normal(size=20000)]) for n in (2, 32)]
    assert a[0] == pytest.approx(a[1], abs=0.02) and a[1] == pytest.approx(1 / math.sqrt(math.pi), abs=0.01)


def test_pit_ranks_and_ties():
    g = np.random.default_rng(2)
    u = np.array([scores.pit([1, 2, 3], 2.5, g) for _ in range(4000)])      # rank 3 of 4: u in [0.5, 0.75)
    assert u.min() >= 0.5 and u.max() < 0.75
    u = np.array([scores.pit([1, 1, 1], 1, g) for _ in range(8000)])        # all tied: uniform on [0, 1)
    assert np.histogram(u, 4, (0, 1))[0] / 8000 == pytest.approx([0.25] * 4, abs=0.02)
    h = scores.pit_histogram([0.05] * 6 + [0.95] * 4)
    # 10 values in 10 bins, one expected in each: (6-1)^2 + (4-1)^2 + 8 x 1 = 42
    assert h["counts"] == [6, 0, 0, 0, 0, 0, 0, 0, 0, 4] and h["chi2"] == pytest.approx(42)
    assert scores.pit_histogram(np.arange(10) / 10 + 0.05)["p"] == pytest.approx(1)
    # chi-square, 9 degrees of freedom: the upper 5% point is 16.919
    from scipy.special import gammaincc
    assert gammaincc(4.5, 16.919 / 2) == pytest.approx(0.05, abs=1e-4)


def test_point_error_and_bias_against_spread():
    e = scores.point_error([1, 2, 6], [2, 2, 2])
    assert (e["bias"], e["mae"], e["rmse"]) == pytest.approx((1, 5 / 3, math.sqrt(17 / 3)))
    x = np.arange(1, 33.0)
    # median 16.5; the band 1.65 to 31.35 has half-width 14.85
    b = scores.bias_and_spread([[x], [x], [x]], [[10.5], [14.5], [20.5]], "additive")
    assert (b["bias"], b["spread"], b["ratio"]) == pytest.approx((2, 14.85, 2 / 14.85))
    # one tree of three cells counts once: its bias is their mean, 2 here, beside trees at 6 and -4
    b = scores.bias_and_spread([[x, x, 2 * x], [x], [x]], [[16.5, 14.5, 29], [10.5], [20.5]], "additive")
    assert b["bias"] == pytest.approx(2) and b["spread"] == pytest.approx(14.85)


def test_cluster_bootstrap_moves_whole_groups():
    v, g = np.r_[np.zeros(5), np.ones(5)], np.repeat(["a", "b"], 5)
    seen = set()
    scores.bootstrap(v, g, lambda x: seen.add(float(x.mean())) or x.mean(), 200)
    assert seen == {0.0, 0.5, 1.0}


# ------------------------------------------------------------------ coverage

def test_wilson_interval_against_published_values():
    # Newcombe (1998), Table I, method 3 (score, no continuity correction): 81/263, 15/148, 0/20, 1/29
    for r, n, lo, hi in ((81, 263, 0.2553, 0.3662), (15, 148, 0.0624, 0.1605), (0, 20, 0.0, 0.1611),
                         (1, 29, 0.0061, 0.1718)):
        assert coverage.wilson(r / n, n) == pytest.approx((lo, hi), abs=5.1e-5)


def test_newcombe_difference_against_published_values():
    # Newcombe (1998), paper on differences, method 10: 56/70 - 48/80 gives 0.0524 to 0.3339; 9/10 - 3/10, 0.1705 to
    # 0.8090
    for a, m, b, n, lo, hi in ((56, 70, 48, 80, 0.0524, 0.3339), (9, 10, 3, 10, 0.1705, 0.8090)):
        s = [dict(zip(("lo", "hi"), coverage.wilson(r / k, k)), coverage=r / k) for r, k in ((a, m), (b, n))]
        assert coverage.newcombe(*s) == pytest.approx((a / m - b / n, lo, hi), abs=5.1e-5)


def test_effective_sample_size_for_binary_coverages_is_n_over_deff():
    y = np.r_[np.ones(90), np.zeros(10)]
    iv = coverage.interval(y)
    assert iv["n_eff"] == pytest.approx(100) and (iv["lo"], iv["hi"]) == pytest.approx(coverage.wilson(0.9, 100))


def test_effective_sample_size_for_averaged_coverages():
    # four trees at 0.8, 1.0, 0.8, 1.0 from 10 cells each: p = 0.9, s2 = 0.01, n p (1 - p) / s2 = 36, under N_ind = 40
    assert coverage.interval([0.8, 1, 0.8, 1], 40)["n_eff"] == pytest.approx(36)
    # and never above the number of indicators; with no spread at all, that number
    assert coverage.interval([0.8, 1, 0.8, 1], 30)["n_eff"] == pytest.approx(30)
    assert coverage.interval([0.9] * 7, 70)["n_eff"] == pytest.approx(70)
    assert coverage.interval([1.0] * 5)["n_eff"] == pytest.approx(5)


def test_anova_icc_and_design_effect_by_hand():
    # groups a: 1 1 0 0, b: 1 1 1 1 -> means 0.5, 1; grand 0.75; MSB = 4 (0.0625 x 2) / 1 = 0.5; MSW = 1 / 6;
    # m0 = 4; rho = (1/2 - 1/6) / (1/2 + 3/6) = 1/3; mbar = 32 / 8 = 4; DE = 1 + 3 / 3 = 2
    y, g = [1, 1, 0, 0, 1, 1, 1, 1], list("aaaabbbb")
    assert coverage.anova_icc(y, g) == pytest.approx(1 / 3)
    assert coverage.design_effect(y, g)[0] == pytest.approx(2)
    assert coverage.interval(y, groups=g)["n_eff"] == pytest.approx(4)
    # unequal groups 1 | 0 0 1: means 1, 1/3; grand 0.5; MSB = 1 x 0.25 + 3 / 36 = 1/3; MSW = (2/3) / 2 = 1/3: rho 0
    assert coverage.anova_icc([1, 0, 0, 1], list("abbb")) == 0
    assert coverage.anova_icc([1, 0, 1, 0], list("aabb")) == 0            # negative, set to 0
    assert coverage.design_effect([1, 0, 1], list("abc"))[0] == 1        # one tree a group


def _iv(lo, hi, n=400, groups=None):
    return {"n": n, "lo": lo, "hi": hi, "groups": groups}


def test_verdicts():
    v = coverage.verdict
    assert v(_iv(0.85, 0.95)) == "calibrated"
    assert v(_iv(0.80, 0.849)) == v(_iv(0.951, 0.99)) == "miscalibrated"
    assert v(_iv(0.80, 0.85)) == v(_iv(0.84, 0.96)) == v(_iv(0.90, 0.951)) == "inconclusive"
    assert v(_iv(0.86, 0.94, n=99)) == v(_iv(0.86, 0.94, groups=4)) == "insufficient data"
    assert v(_iv(0.86, 0.94, n=100, groups=5)) == "calibrated"
    o = coverage.overall
    c, m, i, n = "calibrated", "miscalibrated", "inconclusive", "insufficient data"
    assert (o([c, c, c]), o([c, m, n]), o([c, i, n]), o([c, i, c])) == (c, m, n, i)
    assert o([c, c], virtual_only=True) == "calibrated on the virtual track only"


# ------------------------------------------------------------------ recalibration

def _cases(offsets, group=lambda i: "a"):
    x = np.arange(-15.5, 16)            # 32 members about 0; the 90% ends are at 15.5 - 0.65 = 14.85 either side
    return [Case(str(i), [x], [float(t)], group(i)) for i, t in enumerate(offsets)]


def test_k_is_the_smallest_on_the_grid_that_covers_90_percent():
    # ten truths; nine must be covered. The ninth furthest is at 14.85 x 1.32, so k = 1.35
    assert recalibrate.fit_k(_cases([0] * 8 + [14.85 * 1.32, 1000]), "additive") == 1.35
    assert recalibrate.fit_k(_cases([0] * 10), "additive") == 0.10
    assert recalibrate.fit_k(_cases([0] * 8 + [14.85 * 9.99, 1000]), "additive") == 10.0
    assert recalibrate.fit_k(_cases([0] * 8 + [14.85 * 10.01, 1000]), "additive") is None
    assert len(recalibrate.GRID) == 199 and recalibrate.GRID[0] == 0.1 and recalibrate.GRID[-1] == 10


def test_k_of_a_position_and_of_a_log_quantity():
    xy = np.array([[1.0, 0], [-1, 0], [0, 1], [0, -1]])
    assert recalibrate.fit_k([Case("a", [xy], [(1.72, 0)])], "position") == 1.75
    x = np.exp(np.arange(-15.5, 16) / 20)
    end = np.log(bands.central_band(bands.inflate(x, 2.0, "log"), 90))[1]
    assert recalibrate.fit_k([Case("a", [x], [math.exp(end * 0.999)])], "log") == 2.0
    assert recalibrate.fit_k([Case("a", [x], [math.exp(end * 1.001)])], "log") == 2.05


def test_k_table_agrees_with_one_k_at_a_time():
    g = np.random.default_rng(4)
    c = [Case(str(i), [g.normal(size=30 + i % 3) for _ in range(3)], list(g.normal(size=3) * 2)) for i in range(6)]
    p = [Case(str(i), [g.normal(size=(30, 2))], [g.normal(size=2) * 3]) for i in range(6)]
    for cases, scale, shift in ((c, "additive", 0.0), (c, "additive", 0.3), (p, "position", np.array([0.2, -0.1]))):
        T = recalibrate.k_table(cases, scale, shift)
        for j in (0, 18, 60, 198):
            assert T[:, j] == pytest.approx(recalibrate.coverages(cases, scale, 90, recalibrate.GRID[j], shift))


def test_held_out_folds():
    # two sources of ten: a needs 1.35 (see above), b needs 2.0; each is scored with the other's k
    a = _cases([0] * 8 + [14.85 * 1.32, 1000], lambda i: "a")
    b = _cases([0] * 8 + [14.85 * 1.98, 1000], lambda i: "b")
    r = recalibrate.held_out(a + b, "additive", clusters=False)
    assert r["k_folds"] == {"a": 2.0, "b": 1.35} and r["k_range"] == [1.35, 2.0] and r["k"] == 2.0
    assert r["per_group"]["a"]["coverage"] == pytest.approx(0.9) and r["per_group"]["b"]["coverage"] == pytest.approx(0.8)
    assert r["held_out"]["coverage"] == pytest.approx(0.85) and r["recalibration"] == "inconclusive"
    # shifting every truth by 5: the spread-only k is the same as before the shift
    s = _cases([5] * 8 + [5 + 14.85 * 1.32, 1000], lambda i: "a") + _cases([5] * 10, lambda i: "b")
    r = recalibrate.held_out(s, "additive", clusters=False, spread_only=True)
    assert r["k_folds"]["b"] == 1.35 and recalibrate.median_bias(s, "additive") == -5
    # a fold that finds no k fails the quantity, whatever the pooled cell says
    f = a + _cases([0] * 7 + [1e6] * 3, lambda i: "b")
    assert recalibrate.held_out(f, "additive", clusters=False)["recalibration"] == "fails"
    # one group alone leaves nothing to train on: too few folds, not a need for k > 10
    r = recalibrate.held_out(_cases([0] * 120), "additive")
    assert r["recalibration"] == "inconclusive" and not r["needs_k_above_10"]
    assert recalibrate.held_out(_cases([0] * 120), "additive", clusters=False)["recalibration"] == "inconclusive"
    # four plots are too few folds: inconclusive
    g = np.random.default_rng(0)
    p = [Case(str(i), [g.normal(size=32)], [g.normal()], f"p{i % 4}") for i in range(400)]
    assert recalibrate.held_out(p, "additive")["verdict"] == "inconclusive"


def test_test_c():
    ok, bad, maybe = ({"recalibration": s} for s in ("succeeds", "fails", "inconclusive"))
    t = recalibrate.test_c
    assert t({"a": ok, "b": ok}, {"a": 0.9, "b": 0.9})["test_c"] == "passes"
    assert t({"a": ok, "b": maybe}, {"a": 0.9, "b": 0.4})["test_c"] == "passes"
    assert t({"a": ok, "b": bad}, {"a": 0.9, "b": 0.1})["test_c"] == "fails"          # low power never excuses a miss
    assert t({"a": maybe, "b": maybe}, {"a": 0.4, "b": 0.4})["test_c"] == "underpowered"
    assert t({"a": ok, "b": maybe}, {"a": 0.9, "b": 0.5})["test_c"] == "not passed (inconclusive)"


def test_relabelling():
    # log half-width 14.85 / 10 at k = 1 is above ln 3; at 14.85 / 20 it is not
    wide, narrow = (Case("a", [np.exp(np.arange(-15.5, 16) / d)], [1.0]) for d in (10, 20))
    xy = np.array([[1.0, 0], [-1, 0], [0, 1], [0, -1]])
    r = recalibrate.relabel([wide], 1.0, [Case("a", [xy], [(0, 0)])], 2.0, {"a": 1.9})
    assert r["dbh_cm"]["median_half_width_log"] == pytest.approx(1.485, abs=1e-3) and r["dbh_cm"]["guessed"]
    assert r["trunk_xy_m"]["median_radius_over_crown"] == pytest.approx(2 / 1.9) and r["trunk_xy_m"]["guessed"]
    r = recalibrate.relabel([narrow], 1.0, [Case("a", [xy], [(0, 0)])], 2.0, {"a": 2.1})
    assert not r["dbh_cm"]["guessed"] and not r["trunk_xy_m"]["guessed"]
    # k over 10: past the limit at 10 already, or left undecided; a zero-width quantity is not relabelled
    r = recalibrate.relabel([narrow], None, [Case("a", [xy], [(0, 0)])], None, {"a": 11.0})
    assert r["dbh_cm"]["guessed"] is True and r["trunk_xy_m"]["guessed"] is None
    assert recalibrate.relabel([], None, [], None, {}) == {}


# ------------------------------------------------------------------ hypotheses

def test_hypotheses():
    assert hypotheses.h1([{"hi": 0.84}] * 3) and not hypotheses.h1([{"hi": 0.84}, {"hi": 0.85}, {"hi": 0.2}])
    assert hypotheses.h2(["calibrated"] * 4, [False] * 4) == "supported"
    assert hypotheses.h2(["calibrated"] * 3 + ["inconclusive"], [False, True, False, False]).endswith("(underpowered)")
    assert hypotheses.h3({"trunk_xy_m": None, "dbh_cm": 2.0, "height_m": 2.0})
    assert not hypotheses.h3({"trunk_xy_m": None, "dbh_cm": 2.0, "height_m": 2.05})
    assert hypotheses.h3({"trunk_xy_m": None, "dbh_cm": None, "height_m": None})     # nothing is strictly greater
    assert hypotheses.h3({"dbh_cm": 2.0, "height_m": 1.0}) and hypotheses.h3({"height_m": 1.0}) is None
    d, lo, hi = hypotheses.paired_gap([0, 0, 1, 0], [1, 1, 1, 1], list("aabb"))
    assert d == -0.75 and (lo, hi) == (-1, -0.5)
    assert hypotheses.h4({"a": (0, -2, -1), "b": (0, -2, -1), "c": (0, -1, 1)}) and not hypotheses.h4(
        {"a": (0, -2, -1), "c": (0, -1, 1)})
    r = hypotheses.h6({"a": [2.0, 4], "b": [1.0, 2], "c": [3.0, 3]}, {"a": [1.0, 2], "b": [1.0, 2], "c": [1.0, 1]})
    assert r["quantities"]["a"]["R"] == 2 and r["quantities"]["a"]["worse"] and not r["quantities"]["b"]["worse"]
    assert r["supported"]


def test_h5_terms_by_hand():
    err = np.r_[np.full(20, 3.0), np.full(30, 1.0), np.full(20, 2.0), np.full(10, 9.0)]
    cls = np.array(["p"] * 20 + ["m"] * 30 + ["p"] * 20 + ["m"] * 10)
    dec = np.r_[np.full(50, 0), np.full(30, 5)]
    # decile 1: 3 - 1, weight 20; decile 6 has only 10 measured cells and is left out; E: median of the first 50 (1)
    # less the median of the other 30 (2)
    assert hypotheses._h5_terms(err, cls, dec) == pytest.approx((2, -1))


# ------------------------------------------------------------------ matching and thinning

def test_matching_prefers_more_pairs_then_less_distance():
    # one crown between two stems and one beyond: pairing the near one first would leave a stem out
    assert [(a, b) for a, b, _ in matching.match([[0, 0], [4, 0]], [[3, 0], [8, 0]])] == [(0, 0), (1, 1)]
    assert matching.match([[0, 0]], [[5, 0]]) == [(0, 0, 5.0)] and matching.match([[0, 0]], [[5.001, 0]]) == []
    # the total distance is what counts: 0-a 1, 1-b 1 beats 0-b, 1-a
    assert [(a, b) for a, b, _ in matching.match([[0, 0], [2, 0]], [[2, 1], [0, 1]])] == [(0, 1), (1, 0)]
    assert matching.match([], [[0, 0]]) == []


def test_matching_against_every_assignment():
    g = np.random.default_rng(7)
    for _ in range(60):
        A, B = g.uniform(0, 9, (int(g.integers(1, 6)), 2)), g.uniform(0, 9, (int(g.integers(1, 6)), 2))
        D = np.hypot(*(A[:, None] - B[None]).transpose(2, 0, 1))
        best = (0, 0.0)
        for cols in itertools.permutations(list(range(len(B))) + [None] * len(A), len(A)):
            p = [(i, j) for i, j in enumerate(cols) if j is not None and D[i, j] <= 5]
            best = min(best, (-len(p), sum(D[i, j] for i, j in p)))
        got = matching.match(A, B)
        assert (len(got), sum(d for *_, d in got)) == pytest.approx((-best[0], best[1]))


def test_matching_report():
    sq = np.array([[-1, -1], [3, -1], [3, 1], [-1, 1.0]])
    stems, h = [[0, 0], [2, 0], [50, 0], [90, 0]], [10, 20, 30, 40]
    pairs = matching.match(stems, [[0, 0], [70, 0]])
    r = matching.report(pairs, [True, True, True, False], h, stems, [sq, None])
    assert r["scored_trees"] == 3 and r["matched_scored_trees"] == 1 and r["unmatched_crowns"] == 1
    assert [r["unmatched_by_height_third"][k]["unmatched"] for k in ("lowest", "middle", "tallest")] == [0, 1, 1]
    assert r["crowns_with_two_or_more_truth_stems"] == 1
    assert matching.nearest_crown([0, 0], [[3, 4], [0, 1]]) == (1, 1.0, 2) and matching.nearest_crown([0, 0], [])[2] == 0


def test_thinning_keeps_whole_pulses():
    t = np.r_[np.repeat(np.arange(1, 20001.0), 3), np.zeros(1000)]
    keep, f = thinning.keep_pulses(t, 6, len(t) / 15, np.random.default_rng(0))
    assert f["probability"] == pytest.approx(0.4) and keep.mean() == pytest.approx(0.4, abs=0.01)
    assert (keep[:60000].reshape(-1, 3).std(1) == 0).all() and 300 < keep[60000:].sum() < 500
    assert thinning.keep_pulses(t, 20, len(t) / 15, np.random.default_rng(0))[0].all()
    # the density counts only the area; the draw is over every pulse
    inside = np.arange(len(t)) < 30000
    assert thinning.keep_pulses(t, 5, 3000, np.random.default_rng(0), inside)[1]["probability"] == pytest.approx(0.5)
