# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The operating-characteristics simulation (section 8) against the scoring code it stands in for."""
from __future__ import annotations

import math

import numpy as np
import pytest

from calib_study import bands, coverage, power, recalibrate
from calib_study.recalibrate import Case


def _exact(n):
    """P(calibrated) for n independent trees covered with probability 0.9: the binomial law and the Wilson rule."""
    return sum(math.comb(n, r) * 0.9 ** r * 0.1 ** (n - r) for r in range(n + 1)
               if coverage.WINDOW[0] <= coverage.wilson(r / n, n)[0] and coverage.wilson(r / n, n)[1] <= coverage.WINDOW[1])


def test_the_registered_expectations():
    # section 8: "With 400 pooled virtual trees and DE = 1, P is about 0.83. With about 258 Weiser trees and no
    # averaging it is about 0.55"
    assert _exact(400) == pytest.approx(0.83, abs=0.015) and _exact(258) == pytest.approx(0.55, abs=0.015)
    c = power._cell_job(({"trees": 400, "groups": None}, (0, 0.3, 0.7), 10000, [1]))
    assert (c == 0).mean() == pytest.approx(_exact(400), abs=0.015)


@pytest.mark.parametrize("groups", [None, [90, 15, 120, 75, 30, 60]])
@pytest.mark.parametrize("units", [1, 5])
def test_verdicts_are_the_scoring_codes_own(groups, units):
    n = 390
    lab = None if groups is None else np.repeat(np.arange(len(groups)), groups)
    g = np.random.default_rng(units)
    eta = 2.3 + g.uniform(-0.7, 0.7, (300, 1)) + (0 if lab is None else g.normal(0, 0.3, (300, len(groups)))[:, lab]) + g.normal(0, 0.5, (300, n))
    y = g.binomial(units, 1 / (1 + np.exp(-eta))) / units
    y[0], y[1] = 1, 0.6
    got = power.verdict_codes(y, n * units, lab)
    assert [power.VERDICTS[k] for k in got] == [coverage.verdict(coverage.interval(v, n * units, lab)) for v in y]
    assert len(set(got.tolist())) == 3
    assert (power.verdict_codes(y[:, :90], 90) == 3).all()
    assert (power.verdict_codes(y, n, np.minimum(np.arange(n), 3)) == 3).all()


def test_the_mean_coverage_is_090_and_the_correlations_are_the_ones_asked_for():
    assert power.tau2(0.5) == pytest.approx(math.pi ** 2 / 3)
    assert power.intercept(0) == pytest.approx(math.log(9))
    g = np.random.default_rng(0)
    y = power.draw_cell({"groups": [20] * 10, "replicates": 5}, 4000, g, 0.10, 0.3, 0.7)
    assert y.shape == (4000, 200) and y.mean() == pytest.approx(0.90, abs=0.004)
    # cells crossed with replicates: the mean holds, and a tree's coverage varies as its two shared effects say
    y = power.draw_cell({"trees": 50, "groups": None, "replicates": 5, "cells_per_tree": [40] * 50}, 1500, g, 0, 0.3, 0.7)
    a = power.intercept(power.tau2(0.7))
    v, w = (g.normal(0, math.sqrt(t), (4000, k)) for t, k in ((power.tau2(0.3), 1),
                                                             (power.tau2(0.7) - power.tau2(0.3), 40)))
    p = 1 / (1 + np.exp(-(a + v + w)))
    assert y.mean() == pytest.approx(0.90, abs=0.004)
    assert y.std() == pytest.approx(math.sqrt(p.mean(1).var() + (p * (1 - p)).mean() / 200), rel=0.05)


def test_the_critical_k_is_where_the_band_starts_to_cover():
    g = np.random.default_rng(3)
    x, t = g.normal(size=(40, 32)).astype(np.float32), g.normal(size=40).astype(np.float32)

    class Fixed:
        """Hands critical_k these members, then these truths."""
        def __init__(self):
            self.q = [x[None], t[None]]

        def standard_normal(self, shape, dtype):
            v = self.q.pop(0)
            assert v.shape == tuple(shape)
            return v.copy()

    k = power.critical_k(1, 40, Fixed())[0]
    for i in range(40):
        for f, want in ((1.001, True), (0.999, False)):
            assert bool(bands.covers(bands.inflate(x[i], k[i] * f, "additive"), float(t[i]), 90)) is want
    # and the k fitted from them is the scoring code's
    cases = [Case(str(i), [x[i].astype(float)], [float(t[i])]) for i in range(40)]
    need = np.sort(k)[math.ceil(0.9 * 40) - 1]
    assert recalibrate.fit_k(cases, "additive") == power.GRID[np.searchsorted(power.GRID, need)]


def test_a_run_reports_every_part():
    r = power.run({"cells": {"F1": {"trees": 120, "groups": None}, "F2": {"trees": 120, "groups": None},
                             "W": {"groups": [30] * 5, "replicates": 5}, "env": {"trees": 100, "groups": None,
                                                                                "cells_per_tree": [50] * 100}},
                   "quantities": {"dbh_cm": {"required": ["F1", "F2", "W"], "recalibration": "W"},
                                  "shadow_day_m2h": {"required": ["F1", "F2"], "recalibration": "sources",
                                                     "sources": [60, 60]}}}, studies=200)
    assert r["provisional"] and r["cells"]["W"]["indicators"] == 750 and len(r["cells"]["W"]["settings"]) == 9
    assert len(r["cells"]["env"]["settings"]) == 3 and r["cells"]["F1"]["underpowered"]
    for c in r["cells"].values():
        assert sum(s["decisive"] for s in c["settings"]) == 1
        assert all(sum(s[v] for v in power.VERDICTS) == pytest.approx(1) for s in c["settings"])
    q = r["quantities"]
    assert q["dbh_cm"]["overall"]["calibrated"] <= min(r["cells"][c]["p_calibrated"] for c in ("F1", "F2", "W"))
    assert 0.8 < q["shadow_day_m2h"]["held_out"]["k_median"] < 1.2
