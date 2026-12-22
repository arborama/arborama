# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Bands of an ensemble (section 6), on numpy arrays whose last axis is the members.

A band is taken from the member values in the quantity's own units. Inflation and the truth-error draws work on the
quantity's scale (SCALE) and the values are then turned back into units, so k = 1 gives the plain band exactly."""
from __future__ import annotations

import numpy as np

LEVELS = (50, 80, 90)
SCALE = {"height_m": "additive", "crown_base_m": "additive", "crown_radius_m": "log01", "dbh_cm": "log",
         "wood_volume_5cm_m3": "log", "shadow_day_m2h": "log", "envelope": "log01", "trunk_xy_m": "position"}
MIN_MEMBERS, MEMBERS = 28, 32
TOL = 1e-9


def to_scale(x, scale: str):
    x = np.asarray(x, float)
    if scale == "additive":
        return x
    if scale == "log":
        return np.log(x)
    if scale == "log01":
        return np.log(x + 0.1)
    raise ValueError(scale)


def from_scale(v, scale: str):
    v = np.asarray(v, float)
    return v if scale == "additive" else np.exp(v) - (0.1 if scale == "log01" else 0.0)


def valid_members(x, scale: str):
    """The members that count: finite, and above 0 on a log scale (section 6: 0 or less is a failed member)."""
    x = np.asarray(x, float)
    ok = np.isfinite(x) & ((x > 0) if scale == "log" else True)
    return x[ok]


def q6(x, q):
    """Weibull plotting-position quantile (Hyndman and Fan 1996, type 6) over the last axis, q in percent."""
    return np.percentile(np.asarray(x, float), q, axis=-1, method="weibull")


def central_band(x, level: float):
    return q6(x, 50 - level / 2), q6(x, 50 + level / 2)


def inflate(x, k: float, scale: str, shift: float = 0.0):
    """Section 8c: on the scale, each member y becomes m + k (y - m), m the ensemble median there. shift is taken off
    every member first (the spread-only k: the training data's median bias)."""
    if k == 1 and shift == 0:
        return np.asarray(x, float)
    v = to_scale(x, scale) - shift
    m = np.median(v, axis=-1, keepdims=True)
    return from_scale(m + k * (v - m), scale)


def covers(x, truth, level: float):
    """Whether the central band holds the truth, its ends included (to 1e-9 of their size: a truth that sits exactly on
    an end must not be lost to rounding in the interpolation)."""
    lo, hi = central_band(x, level)
    tol = TOL * np.maximum(1.0, np.abs(truth))
    return (lo - tol <= truth) & (truth <= hi + tol)


# ------------------------------------------------------------------ trunk position

def centre(xy):
    return np.median(np.asarray(xy, float), axis=-2)


def loo_distances(xy):
    """Each member's distance to the coordinate-wise median of the other members. xy: (members, 2)."""
    xy = np.asarray(xy, float)
    return np.array([np.hypot(*(xy[i] - np.median(np.delete(xy, i, 0), axis=0))) for i in range(len(xy))])


def disc_radius(xy, level: float, k: float = 1.0) -> float:
    """The disc's radius: the type-6 quantile of the leave-one-out distances. Scaling the members about their centre
    by k scales every one of those distances by k."""
    return float(k * q6(loo_distances(xy), level))


def disc_covers(xy, truth, level: float, k: float = 1.0, shift=(0.0, 0.0)) -> bool:
    d = np.hypot(*(np.asarray(truth, float) - (centre(xy) - np.asarray(shift, float))))
    return bool(d <= disc_radius(xy, level, k) + TOL)


# ------------------------------------------------------------------ truth error

def add_truth_error(x, scale: str, sigma: float, generator, kind: str = "normal"):
    """Section 7: an independent draw for each member, before bands are taken. 'normal': sigma on the quantity's
    scale (per axis, in metres, for positions). 'uniform': +-sigma in metres, before the scale; a radius below 0 is
    set to 0."""
    x = np.asarray(x, float)
    if sigma == 0:
        return x
    if kind == "uniform":
        y = x + generator.uniform(-sigma, sigma, x.shape)
        return np.maximum(y, 0.0) if scale == "log01" else y
    e = generator.normal(0, sigma, x.shape)
    return x + e if scale == "position" else from_scale(to_scale(x, scale) + e, scale)
