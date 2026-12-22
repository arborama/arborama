# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Recalibration by a variance inflation factor k, test (c) and relabelling (sections 8c and 8d).

A Case is one tree in one cell: its members and truths for each unit scored on it. A unit is one 0/1 indicator: the
tree itself, one envelope cell, one thinning replicate, or one cell in one replicate. A tree's coverage is the mean
over its units."""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from . import bands
from .coverage import CALIBRATED, INCONCLUSIVE, MISCALIBRATED, interval, verdict

GRID = np.round(np.arange(2, 201) * 0.05, 2)          # 0.10, 0.15, ... 10.00
TARGET = 0.90


@dataclass
class Case:
    id: str
    members: list                       # one array a unit: (n,) values in units, or (n, 2) for trunk position
    truth: list                         # one a unit
    group: str | None = None            # plot, project or source
    info: dict = field(default_factory=dict)


def case_coverage(case: Case, scale: str, level: float = 90, k: float = 1.0, shift=0.0) -> float:
    """The tree-level coverage: the share of the case's units whose band, inflated by k, holds the truth."""
    if scale == "position":
        s = np.zeros(2) if np.ndim(shift) == 0 else shift
        return float(np.mean([bands.disc_covers(x, t, level, k, s) for x, t in zip(case.members, case.truth)]))
    n = {len(x) for x in case.members}
    if len(n) == 1:                     # every unit has as many members: all at once
        x = bands.inflate(np.asarray(case.members, float), k, scale, shift)
        return float(np.mean(bands.covers(x, np.asarray(case.truth, float), level)))
    return float(np.mean([bands.covers(bands.inflate(x, k, scale, shift), t, level)
                          for x, t in zip(case.members, case.truth)]))


def coverages(cases, scale, level=90, k=1.0, shift=0.0):
    return np.array([case_coverage(c, scale, level, k, shift) for c in cases])


def median_bias(cases, scale):
    """The median over trees of (ensemble median - truth) on the scale; a tree's own value is the mean over its
    units. Per axis for positions."""
    if scale == "position":
        return np.median([np.mean([bands.centre(x) - np.asarray(t, float) for x, t in zip(c.members, c.truth)], axis=0)
                          for c in cases], axis=0)
    return float(np.median([np.mean([np.median(bands.to_scale(x, scale)) - bands.to_scale(t, scale)
                                     for x, t in zip(c.members, c.truth)]) for c in cases]))


def k_table(cases, scale: str, shift=0.0):
    """Every case's 90% coverage at every k of the grid: (cases, len(GRID))."""
    if scale == "position":
        s = np.zeros(2) if np.ndim(shift) == 0 else shift
        rows = []
        for c in cases:
            r = np.array([bands.disc_radius(x, 90) for x in c.members])
            d = np.array([np.hypot(*(np.asarray(t, float) - (bands.centre(x) - s)))
                          for x, t in zip(c.members, c.truth)])
            rows.append((d[:, None] <= GRID[None] * r[:, None] + bands.TOL).mean(0))
        return np.array(rows)
    return np.column_stack([coverages(cases, scale, 90, k, shift) for k in GRID])


def smallest_k(table) -> float | None:
    """The smallest k on the grid whose mean tree-level 90% coverage is at least 0.90; None when none is (k > 10)."""
    ok = np.flatnonzero(np.asarray(table).mean(0) >= TARGET - 1e-12)
    return float(GRID[ok[0]]) if len(ok) else None


def fit_k(cases, scale: str, shift=0.0) -> float | None:
    return smallest_k(k_table(cases, scale, shift))


def held_out(cases, scale: str, clusters: bool = True, spread_only: bool = False, min_folds: int = 5) -> dict:
    """Leave one group out (plot, project or source): fit k on the other groups, apply it to the group left out, and
    pool the held-out tree-level coverages into one cell. clusters: whether the groups are plots or projects, which
    carry a design effect and need min_folds folds; False for the two sources of the virtual track."""
    groups = sorted({c.group for c in cases})
    ks, y, g, n_ind, per = {}, [], [], 0, {}
    group = np.array([c.group for c in cases])
    table = None if spread_only or not cases else k_table(cases, scale)     # the same in every fold without a shift
    for u in groups:
        train = [c for c in cases if c.group != u]
        test = [c for c in cases if c.group == u]
        shift = median_bias(train, scale) if spread_only and train else 0.0
        k = None if not train else fit_k(train, scale, shift) if spread_only else smallest_k(table[group != u])
        ks[u] = k
        if k is None:
            continue
        cov = coverages(test, scale, 90, k, shift)
        per[u] = {**interval(cov, sum(len(c.truth) for c in test)), "k": k}
        y += cov.tolist()
        g += [u] * len(test)
        n_ind += sum(len(c.truth) for c in test)
    shift = median_bias(cases, scale) if spread_only and cases else 0.0
    k_all = None if not cases else fit_k(cases, scale, shift) if spread_only else smallest_k(table)
    iv = interval(y, n_ind, g if clusters else None)
    # with a single group there is nothing to train on: that is too few folds, not a need for k > 10
    needs_more = bool(cases) and (k_all is None or (len(groups) > 1 and any(k is None for k in ks.values())))
    v = verdict(iv)
    if len(groups) < (min_folds if clusters else 2):
        v = INCONCLUSIVE
    result = "fails" if needs_more or v == MISCALIBRATED else "succeeds" if v == CALIBRATED else "inconclusive"
    fitted = [k for k in ks.values() if k is not None]
    return {"k": k_all, "k_folds": ks, "k_range": [min(fitted), max(fitted)] if fitted else None,
            "needs_k_above_10": needs_more, "folds_above_10": [u for u, k in ks.items() if k is None and len(groups) > 1],
            "flag_k_above_3": bool(cases) and (k_all is None or k_all > 3), "held_out": iv, "verdict": v, "per_group": per, "recalibration": result}


def test_c(results: dict, power: dict) -> dict:
    """Section 8c for one arm. results: quantity -> held_out()'s result, for the quantities the spread gate lets be
    scored. power: quantity -> P(calibrated | calibrated) in its held-out cell."""
    excused = [q for q, r in results.items() if r["recalibration"] == "inconclusive" and power[q] < 0.5]
    if any(r["recalibration"] == "fails" for r in results.values()):
        out = "fails"
    elif results and len(excused) == len(results):
        out = "underpowered"
    elif results and all(r["recalibration"] == "succeeds" for q, r in results.items() if q not in excused):
        out = "passes"
    else:
        out = "not passed (inconclusive)" if results else "no quantity to test"
    return {"test_c": out, "underpowered": excused, "recalibration": {q: r["recalibration"] for q, r in results.items()}}


def relabel(dbh_cases, dbh_k, trunk_cases, trunk_k, crown_radius: dict) -> dict:
    """Section 8d, arm M, k fitted on all Weiser plots. crown_radius: tree id -> truth overall crown radius (m). A k of
    None is over 10: the widths are then taken at 10, which they exceed, so a limit passed there is passed, and one not
    passed is left undecided (None). No cases: a zero-width quantity, not relabelled."""
    out = {}

    def label(q, m, limit, k):
        return {**q, "limit": limit, "k_above_10": k is None, "guessed": True if m > limit else None if k is None else False}

    if dbh_cases:
        k = dbh_k or 10.0
        half = []
        for c in dbh_cases:
            h = [np.diff(np.log(bands.central_band(bands.inflate(x, k, "log"), 90)))[0] / 2 for x in c.members]
            half.append(float(np.mean(h)))
        m = float(np.median(half))
        out["dbh_cm"] = label({"median_half_width_log": m}, m, math.log(3), dbh_k)
    if trunk_cases:
        r = [float(np.mean([bands.disc_radius(x, 90, trunk_k or 10.0) for x in c.members])) / crown_radius[c.id]
             for c in trunk_cases]
        m = float(np.median(r))
        out["trunk_xy_m"] = label({"median_radius_over_crown": m}, m, 1.0, trunk_k)
    return out
