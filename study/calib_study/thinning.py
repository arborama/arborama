# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Thinning by pulse (sections 7.1 and 7.2)."""
from __future__ import annotations

import numpy as np


def keep_pulses(gps_time, target_density: float, area_m2: float, generator, in_area=None):
    """Which returns stay: each pulse (every return of one GPS time) is kept with probability target / D, D the
    returns of every class inside the area divided by the area. in_area: which returns lie in it (default: all).
    Returns without a time (0 or not a number) are pulses of their own. Returns (keep, facts)."""
    t = np.asarray(gps_time, float)
    n = len(t) if in_area is None else int(np.asarray(in_area, bool).sum())
    d = n / area_m2
    p = 1.0 if d <= target_density else target_density / d
    none = ~np.isfinite(t) | (t == 0)
    pulse = np.empty(len(t), int)
    times, pulse[~none] = np.unique(t[~none], return_inverse=True)
    pulse[none] = len(times) + np.arange(none.sum())
    total = len(times) + int(none.sum())
    kept = generator.random(total) < p
    keep = kept[pulse]
    return keep, {"density_before": d, "probability": p, "pulses": total, "pulses_kept": int(kept.sum()),
                  "returns_kept": int(keep.sum())}
