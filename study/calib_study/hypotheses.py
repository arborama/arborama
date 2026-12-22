# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The six registered hypotheses (section 2) and the paired gap of test (e)."""
from __future__ import annotations

import numpy as np

from . import rng
from .coverage import CALIBRATED
from .scores import bootstrap


def h1(dbh_cells) -> bool:
    """Arm G, DBH, 90%: supported if the interval's upper end is below 0.85 in all three required cells."""
    return len(dbh_cells) == 3 and all(c["hi"] is not None and c["hi"] < 0.85 for c in dbh_cells)


def h2(verdicts, underpowered) -> str:
    """Arm M: height and crown radius calibrated under F1 and F2 (four verdicts; four underpowered labels)."""
    if len(verdicts) == 4 and all(v == CALIBRATED for v in verdicts):
        return "supported"
    return "not supported (underpowered)" if any(underpowered) else "not supported"


def h3(k: dict) -> bool | None:
    """Arm M: no other quantity has a k strictly greater than the smaller of trunk position's and DBH's. k: quantity ->
    k on all Weiser plots, None for k > 10; zero-width quantities left out. If one of the two is itself left out, the
    other stands alone; None (cannot be judged) when both are."""
    v = {q: np.inf if x is None else x for q, x in k.items()}
    lim = min((v[q] for q in ("trunk_xy_m", "dbh_cm") if q in v), default=None)
    if lim is None:
        return None
    return not any(x > lim for q, x in v.items() if q not in ("trunk_xy_m", "dbh_cm"))


def paired_gap(flown, simulated, projects, name: str = "") -> tuple[float, float, float]:
    """Mean over paired trees of (flown - simulated) tree-level coverage, and its interval from 2,000 resamples of
    projects."""
    d = np.asarray(flown, float) - np.asarray(simulated, float)
    return (float(d.mean()), *bootstrap(d, projects, generator=rng("bootstrap", "paired", name)))


def h4(gaps: dict) -> bool:
    """More than half of the quantities scored on both sides are lower on the real flight (interval below 0)."""
    return sum(hi < 0 for _, _, hi in gaps.values()) > len(gaps) / 2


def _h5_terms(err, cls, dec):
    d, w = [], []
    for i in range(10):
        p, m = err[(dec == i) & (cls == "p")], err[(dec == i) & (cls == "m")]
        if len(p) >= 20 and len(m) >= 20:
            d.append(np.median(p) - np.median(m))
            w.append(min(len(p), len(m)))
    low, high = err[(dec >= 0) & (dec < 3)], err[dec >= 3]
    return (np.average(d, weights=w) if d else np.nan,
            np.median(low) - np.median(high) if len(low) and len(high) else np.nan)


def h5(envelope_cases, n: int = 2000) -> dict:
    """D: over height deciles with 20 or more cells of each class, the weighted mean of (profile minus measured) median
    absolute radius error. E: the same error in deciles 1 to 3 minus that in 4 to 10. Intervals over trees."""
    T = []
    for c in envelope_cases:
        e = np.abs(np.median(np.asarray(c.members, float), axis=1) - np.asarray(c.truth, float))
        T.append((e, np.array(c.info["class"]), np.clip((np.asarray(c.info["relative_height"]) * 10).astype(int), 0, 9)))

    def terms(i):
        return _h5_terms(*(np.concatenate([T[j][a] for j in i]) for a in range(3)))

    g = rng("bootstrap", "h5")
    draws = np.array([terms(g.integers(0, len(T), len(T))) for _ in range(n)], float)
    out = {}
    for name, v, col in zip("DE", terms(range(len(T))), draws.T):
        col = col[np.isfinite(col)]
        lo, hi = np.percentile(col, [2.5, 97.5]) if len(col) else (np.nan, np.nan)
        out[name] = {"value": float(v), "lo": float(lo), "hi": float(hi), "supported": bool(lo > 0),
                     "resamples": len(col)}
    return out


def h6(crps_low: dict, crps_mid: dict) -> dict:
    """R: mean CRPS on LINZ-mid-6 over that on LINZ-mid, on the same trees (rows aligned). Supported if R's interval
    lies above 1 for more than half of the quantities."""
    R = {}
    for q in crps_low:
        v = np.c_[crps_low[q], crps_mid[q]]

        def ratio(x):
            return x[:, 0].mean() / x[:, 1].mean()

        lo, hi = bootstrap(v, None, ratio, generator=rng("bootstrap", "h6", q))
        R[q] = {"R": float(ratio(v)), "lo": lo, "hi": hi, "worse": lo > 1}
    return {"quantities": R, "supported": sum(x["worse"] for x in R.values()) > len(R) / 2}


