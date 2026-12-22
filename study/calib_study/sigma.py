# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The truth-error sizes of section 7, from truth-only comparisons. Nothing here reads an Arborama output."""
from __future__ import annotations

import math

import numpy as np

from .bands import to_scale


def paired(a, b, scale: str = "additive") -> float:
    """Weiser height, DBH, crown radius and crown base: the standard deviation (n - 1) of the difference between two
    methods on the quantity's scale, over the trees with both, divided by sqrt(2) (equal errors assumed)."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    ok = np.isfinite(a) & np.isfinite(b) & ((a > 0) & (b > 0) if scale == "log" else True)
    if ok.sum() < 2:
        raise ValueError("fewer than two trees with both values")
    return float(np.std(to_scale(a[ok], scale) - to_scale(b[ok], scale), ddof=1) / math.sqrt(2))


def paired_position(a, b, plots) -> tuple[float, float]:
    """Weiser trunk position, per axis: as paired(), after taking off each plot's mean offset. Each plot costs a degree
    of freedom."""
    d, plots = np.asarray(a, float) - np.asarray(b, float), np.asarray(plots)
    groups = np.unique(plots)
    if len(d) <= len(groups):
        raise ValueError("too few trees for the number of plots")
    for g in groups:
        d[plots == g] -= d[plots == g].mean(0)
    return tuple(float(v) for v in np.sqrt((d ** 2).sum(0) / (len(d) - len(groups)) / 2))


def pooled_within(runs, scale: str = "additive") -> float:
    """Munich wood volume and crown base: the square root of the mean, over the eligible Wytham trees, of the variance
    (n - 1) across each tree's QSM runs. runs: (trees, runs)."""
    v = to_scale(np.asarray(runs, float), scale)
    return float(math.sqrt(np.var(v, axis=1, ddof=1).mean()))
