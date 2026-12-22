# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Coverage, its interval and the verdicts (sections 6, 8b and 8e)."""
from __future__ import annotations

import math

import numpy as np

Z95 = 1.959963984540054
WINDOW = (0.85, 0.95)
MIN_TREES, MIN_GROUPS = 100, 5
CALIBRATED, MISCALIBRATED, INCONCLUSIVE, INSUFFICIENT = ("calibrated", "miscalibrated", "inconclusive",
                                                         "insufficient data")


def wilson(p: float, n: float, z: float = Z95):
    """Wilson (1927) score interval for a proportion p on a (possibly fractional) sample size n."""
    if n <= 0:
        return 0.0, 1.0
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z / d * math.sqrt(max(p * (1 - p), 0.0) / n + z * z / (4 * n * n))
    return max(0.0, c - h), min(1.0, c + h)


def anova_icc(y, groups) -> float:
    """One-way ANOVA estimate of the intraclass correlation, set to 0 if negative or undefined."""
    y, groups = np.asarray(y, float), np.asarray(groups)
    _, inv, m = np.unique(groups, return_inverse=True, return_counts=True)
    J, n = len(m), len(y)
    if J < 2 or n <= J:
        return 0.0
    mean = np.bincount(inv, y) / m
    msb = (m * (mean - y.mean()) ** 2).sum() / (J - 1)
    msw = ((y - mean[inv]) ** 2).sum() / (n - J)
    m0 = (n - (m ** 2).sum() / n) / (J - 1)
    den = msb + (m0 - 1) * msw
    return max(0.0, float((msb - msw) / den)) if den > 1e-15 else 0.0


def design_effect(y, groups=None) -> tuple[float, float]:
    """(DE, rho): DE = 1 + (sum m^2 / sum m - 1) rho; 1 with no groups (the virtual track: each tree its own scene)."""
    if groups is None:
        return 1.0, 0.0
    m = np.unique(np.asarray(groups), return_counts=True)[1]
    rho = anova_icc(y, groups)
    return float(1 + ((m ** 2).sum() / m.sum() - 1) * rho), rho


def interval(y, n_ind: int | None = None, groups=None) -> dict:
    """Mean of the tree-level coverages y and its 95% interval: Wilson's, on n_eff = min(N_ind, n p (1 - p) / s^2) / DE
    (N_ind / DE when s^2 = 0). n_ind: how many 0/1 indicators the y average in all (default: one a tree)."""
    y = np.asarray(y, float)
    n = len(y)
    if n == 0:
        return {"n": 0, "coverage": None, "lo": None, "hi": None, "n_eff": 0.0, "deff": 1.0, "icc": 0.0, "n_ind": 0,
                "groups": 0 if groups is not None else None}
    n_ind = n if n_ind is None else int(n_ind)
    p, s2 = float(y.mean()), float(y.var())
    de, rho = design_effect(y, groups)
    ne = (min(n_ind, n * p * (1 - p) / s2) if s2 > 0 else n_ind) / de
    lo, hi = wilson(p, ne)
    return {"n": n, "coverage": p, "lo": lo, "hi": hi, "n_eff": ne, "deff": de, "icc": rho, "n_ind": n_ind,
            "groups": None if groups is None else int(len(np.unique(np.asarray(groups))))}


def verdict(iv: dict) -> str:
    """Section 8b, for one cell's 90% band. iv: interval()'s result; its groups are plots or projects."""
    if iv["n"] < MIN_TREES or (iv["groups"] is not None and iv["groups"] < MIN_GROUPS):
        return INSUFFICIENT
    if WINDOW[0] <= iv["lo"] and iv["hi"] <= WINDOW[1]:
        return CALIBRATED
    if iv["hi"] < WINDOW[0] or iv["lo"] > WINDOW[1]:
        return MISCALIBRATED
    return INCONCLUSIVE


def overall(verdicts, virtual_only: bool = False) -> str:
    """A quantity's verdict from its required cells. virtual_only: wood volume and shadow, with no Weiser truth."""
    v = list(verdicts)
    if v and all(x == CALIBRATED for x in v):
        return CALIBRATED + (" on the virtual track only" if virtual_only else "")
    for x in (MISCALIBRATED, INSUFFICIENT):
        if x in v:
            return x
    return INCONCLUSIVE


def newcombe(a: dict, b: dict) -> tuple[float, float, float]:
    """(difference, lo, hi) of two independent coverages a - b: Newcombe's (1998) hybrid score interval from each
    side's Wilson interval."""
    d = a["coverage"] - b["coverage"]
    return (d, d - math.hypot(a["coverage"] - a["lo"], b["hi"] - b["coverage"]),
            d + math.hypot(a["hi"] - a["coverage"], b["coverage"] - b["lo"]))
