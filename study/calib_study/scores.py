# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Scores of an ensemble against the truth (section 6)."""
from __future__ import annotations

import numpy as np
from scipy.special import gammaincc

from . import bands


def pit(members, truth: float, generator) -> float:
    """The randomised rank r of the truth among the n + 1 values (ties broken at random), as u = (r - 1 + U)/(n + 1)."""
    x = np.asarray(members, float)
    below, equal = int((x < truth).sum()), int((x == truth).sum())
    r = 1 + below + int(generator.integers(0, equal + 1))
    return float((r - 1 + generator.random()) / (len(x) + 1))


def pit_position(xy, truth, generator) -> float:
    """Trunk position: the rank of the truth's distance from the centre among the leave-one-out distances."""
    d = float(np.hypot(*(np.asarray(truth, float) - bands.centre(xy))))
    return pit(bands.loo_distances(xy), d, generator)


def pit_histogram(u, weights=None, bins: int = 10) -> dict:
    """Counts in equal bins and Pearson's chi-square statistic against a uniform law. With weights (envelope cells:
    1 / the tree's cells), also the share of the weight in each bin. The statistic decides nothing."""
    u = np.asarray(u, float)
    n = np.histogram(u, bins, (0, 1))[0]
    e = len(u) / bins
    chi2 = float(((n - e) ** 2 / e).sum()) if len(u) else None
    out = {"counts": n.tolist(), "chi2": chi2, "df": bins - 1,
           "p": float(gammaincc((bins - 1) / 2, chi2 / 2)) if len(u) else None}
    if weights is not None and len(u):
        w = np.histogram(u, bins, (0, 1), weights=np.asarray(weights, float))[0]
        out["weighted_share"] = (w / w.sum()).tolist()
    return out


def energy_fair(xy, truth) -> float:
    """Fair energy score: mean |x_i - y| - sum_ij |x_i - x_j| / (2 n (n - 1)), Euclidean distances. In one dimension
    this is the fair CRPS (Ferro 2014)."""
    x = np.asarray(xy, float)
    x = x.reshape(len(x), -1)
    y = np.asarray(truth, float).reshape(1, -1)
    n = len(x)
    if n < 2:
        raise ValueError("the fair score needs two or more members")
    pair = np.sqrt(((x[:, None] - x[None]) ** 2).sum(-1)).sum()
    return float(np.sqrt(((x - y) ** 2).sum(1)).mean() - pair / (2 * n * (n - 1)))


def crps_fair(members, truth: float) -> float:
    return energy_fair(np.asarray(members, float)[:, None], [truth])


def point_error(medians, truths) -> dict:
    """Error of the ensemble median: bias, mean absolute error, root mean square error."""
    e = np.asarray(medians, float) - np.asarray(truths, float)
    return {"bias": float(e.mean()), "mae": float(np.abs(e).mean()), "rmse": float(np.sqrt((e ** 2).mean()))}


def bias_and_spread(members, truths, scale: str) -> dict:
    """On the quantity's scale: bias, the median over trees of (ensemble median - truth); spread, the median over
    trees of the half-width of the 90% band; and their ratio. members, truths: for each tree a list with one entry a
    unit (envelope cell, thinning replicate); a tree's own bias and half-width are the means over its units."""
    med, half = [], []
    for X, T in zip(members, truths):
        ends = [bands.to_scale(np.array(bands.central_band(x, 90)), scale) for x in X]
        med.append(np.mean([np.median(bands.to_scale(x, scale)) - float(bands.to_scale(t, scale)) for x, t in zip(X, T)]))
        half.append(np.mean([(hi - lo) / 2 for lo, hi in ends]))
    b, s = float(np.median(med)), float(np.median(half))
    return {"bias": b, "spread": s, "ratio": b / s if s > 0 else None}


def bootstrap(values, groups=None, statistic=np.mean, n: int = 2000, generator=None, level: float = 95.0):
    """Percentile interval of a statistic over n resamples of the rows of values: of trees, or, with groups, of whole
    plots or projects with every tree in them."""
    v = np.asarray(values, float)
    g = generator if generator is not None else np.random.default_rng(20261220)
    if groups is None:
        draws = [statistic(v[g.integers(0, len(v), len(v))]) for _ in range(n)]
    else:
        groups = np.asarray(groups)
        idx = [np.flatnonzero(groups == u) for u in np.unique(groups)]
        draws = [statistic(v[np.concatenate([idx[j] for j in g.integers(0, len(idx), len(idx))])]) for _ in range(n)]
    draws = np.asarray(draws, float)
    if not np.isfinite(draws).all():
        draws = draws[np.isfinite(draws)]
    if not len(draws):
        return None, None
    lo, hi = np.percentile(draws, [50 - level / 2, 50 + level / 2])
    return float(lo), float(hi)
