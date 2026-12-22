# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Operating characteristics (section 8): how often each verdict comes out when the ensembles are exactly calibrated.

    PYTHONPATH=study:src python -m calib_study.power counts.json --out oc.json [--studies 10000] [--workers 4]

counts.json (section 8, "Design": the actual counts, from the hashed truth tables) holds
  {"provisional": bool, "cells": {name: {"groups": [trees a plot or project] or null, "replicates": 1 or 5,
                                         "cells_per_tree": [counted envelope cells of each tree] or null}},
   "quantities": {name: {"required": [three or two cell names], "recalibration": cell name or "sources",
                         "sources": [trees a source]}}}
"groups": null is the virtual track, where each tree is its own scene; "trees" then gives their number.

Model. Each 0/1 indicator is Bernoulli(p), logit p = a + u_j + v_i (+ w_ic): u_j a plot or project effect, v_i a tree
effect shared by the tree's cells or replicates, each normal with variance t2 = ICC / (1 - ICC) x pi^2 / 3, and a set
so that E[p] = 0.90. An effect belonging to a single indicator changes nothing once a is set (the indicator is still
Bernoulli with the same mean), so w is needed only where cells and replicates cross: w_ic is then a cell effect shared
by the replicates, of the size that gives two replicates of one cell the replicate ICC."""
from __future__ import annotations

import argparse
import json
import math
import time
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .bands import MEMBERS
from .coverage import CALIBRATED, INCONCLUSIVE, INSUFFICIENT, MIN_GROUPS, MIN_TREES, MISCALIBRATED, WINDOW, Z95
from .recalibrate import GRID, TARGET

SEED = 20261220
VERDICTS = (CALIBRATED, INCONCLUSIVE, MISCALIBRATED, INSUFFICIENT)
GROUP_ICC, CELL_ICC, REPLICATE_ICC = (0.0, 0.05, 0.10), (0.1, 0.3, 0.5), (0.5, 0.7, 0.9)      # the middle is central
LOGISTIC_VAR = math.pi ** 2 / 3


def tau2(icc: float) -> float:
    return icc / (1 - icc) * LOGISTIC_VAR


def intercept(var: float, target: float = 0.90) -> float:
    """a with E[expit(a + N(0, var))] = target."""
    x, w = np.polynomial.hermite.hermgauss(200)
    x, w = x * math.sqrt(2 * var), w / math.sqrt(math.pi)
    lo, hi = 0.0, 60.0
    for _ in range(100):
        a = (lo + hi) / 2
        lo, hi = (a, hi) if (w / (1 + np.exp(-(a + x)))).sum() < target else (lo, a)
    return (lo + hi) / 2


def verdict_codes(y, n_ind: int, groups=None):
    """The verdict (index into VERDICTS) of each study: y (studies, trees) tree-level coverages, groups (trees,) or
    None. The same arithmetic as coverage.interval and coverage.verdict, for many studies at once (a test holds the
    two together)."""
    S, n = y.shape
    if n < MIN_TREES or (groups is not None and len(np.unique(groups)) < MIN_GROUPS):
        return np.full(S, 3)
    p, s2 = y.mean(1), y.var(1)
    de = np.ones(S)
    if groups is not None:
        _, inv, m = np.unique(groups, return_inverse=True, return_counts=True)
        J = len(m)
        if n > J:
            order = np.argsort(inv, kind="stable")
            tot = np.add.reduceat(y[:, order], np.r_[0, np.cumsum(m)[:-1]], axis=1)
            msb = (m * (tot / m - p[:, None]) ** 2).sum(1) / (J - 1)
            msw = np.maximum((y ** 2).sum(1) - (tot ** 2 / m).sum(1), 0) / (n - J)
            m0 = (n - (m ** 2).sum() / n) / (J - 1)
            den = msb + (m0 - 1) * msw
            rho = np.where(den > 1e-15, np.maximum(0, (msb - msw) / np.where(den > 1e-15, den, 1)), 0)
            de = 1 + ((m ** 2).sum() / n - 1) * rho
    ne = np.where(s2 > 1e-18, np.minimum(n_ind, n * p * (1 - p) / np.where(s2 > 1e-18, s2, 1)), n_ind) / de
    d = 1 + Z95 ** 2 / ne
    c = (p + Z95 ** 2 / (2 * ne)) / d
    h = Z95 / d * np.sqrt(p * (1 - p) / ne + Z95 ** 2 / (4 * ne ** 2))
    lo, hi = c - h, c + h
    out = np.full(S, 1)
    out[(lo >= WINDOW[0]) & (hi <= WINDOW[1])] = 0
    out[(hi < WINDOW[0]) | (lo > WINDOW[1])] = 2
    return out


def draw_cell(cell: dict, studies: int, g, icc_group: float, icc_cell: float, icc_rep: float):
    """(studies, trees) tree-level coverages of an exactly calibrated ensemble in one cell."""
    groups = cell.get("groups")
    n = sum(groups) if groups else cell["trees"]
    reps, cells = cell.get("replicates", 1), cell.get("cells_per_tree")
    vg = tau2(icc_group) if groups else 0.0
    vt = tau2(icc_cell) if cells is not None else tau2(icc_rep) if reps > 1 else 0.0
    vw = max(0.0, tau2(icc_rep) - vt) if cells is not None and reps > 1 else 0.0
    a = intercept(vg + vt + vw)
    eta = np.full((studies, n), a)
    if vg:
        eta += np.repeat(g.normal(0, math.sqrt(vg), (studies, len(groups))), groups, axis=1)
    if vt:
        eta += g.normal(0, math.sqrt(vt), (studies, n))
    if cells is None:
        return g.binomial(reps, 1 / (1 + np.exp(-eta))) / reps
    c = np.asarray(cells, int)
    if not vw:
        return g.binomial(c, 1 / (1 + np.exp(-eta))) / c
    y = np.empty((studies, n))
    for i in range(n):                  # each cell's effect is shared by its replicates
        e = eta[:, i, None] + math.sqrt(vw) * g.standard_normal((studies, c[i]), np.float32)
        y[:, i] = g.binomial(reps, 1 / (1 + np.exp(-e))).sum(1) / (reps * c[i])
    return y


def indicators(cell: dict) -> int:
    n = sum(cell["groups"]) if cell.get("groups") else cell["trees"]
    return int(np.sum(cell["cells_per_tree"]) if cell.get("cells_per_tree") is not None else n) * cell.get(
        "replicates", 1)


def _cell_job(job):
    cell, icc, studies, entropy = job
    g = np.random.default_rng(entropy)
    lab = np.repeat(np.arange(len(cell["groups"])), cell["groups"]) if cell.get("groups") else None
    n_ind, out, left = indicators(cell), [], studies
    while left:
        s = min(left, 1000)
        out.append(verdict_codes(draw_cell(cell, s, g, *icc), n_ind, lab))
        left -= s
    return np.concatenate(out)


def critical_k(studies: int, trees: int, g, members: int = MEMBERS):
    """(studies, trees): the smallest k > 0 at which each tree's 90% band holds its truth, members and truth drawn from
    one normal law. The type-6 ends sit at order statistics 0.05 (n + 1) and 0.95 (n + 1), and k scales each end's
    distance from the median, so the band covers from (truth - m) / (end - m) on."""
    x = np.sort(g.standard_normal((studies, trees, members), np.float32), axis=2)
    h = 0.05 * (members + 1)
    i, f = int(h), h - int(h)
    lo = x[..., i - 1] * (1 - f) + x[..., i] * f
    hi = x[..., members - i] * (1 - f) + x[..., members - i - 1] * f
    m = (x[..., members // 2 - 1] + x[..., members // 2]) / 2 if members % 2 == 0 else x[..., members // 2]
    t = g.standard_normal((studies, trees), np.float32) - m
    return np.where(t >= 0, t / (hi - m), t / (lo - m))


def sources_recalibration(sources, studies: int, entropy):
    """Test (c) for wood volume and shadow: k fitted on one source, applied to the other, both ways, and the held-out
    trees pooled into one cell. Returns (verdict codes, k of each fold)."""
    g = np.random.default_rng(entropy)
    codes, ks, left = [], [], studies
    while left:
        s = min(left, 500)
        K = [critical_k(s, n, g) for n in sources]
        held, fit = [None, None], np.full((s, 2), np.nan)
        for train, test in ((0, 1), (1, 0)):
            need = math.ceil(TARGET * sources[train] - 1e-9)                # covered trees that make 90%
            at = np.partition(K[train], need - 1, axis=1)[:, need - 1]
            j = np.searchsorted(GRID, at)                                   # smallest grid k at or above it
            fit[:, train] = np.where(j < len(GRID), GRID[np.minimum(j, len(GRID) - 1)], np.nan)
            held[test] = K[test] <= fit[:, train, None]
        y = np.concatenate(held, axis=1).astype(float)
        c = verdict_codes(y, y.shape[1])
        c[np.isnan(fit).any(1)] = 2                                         # k > 10 fails
        codes.append(c)
        ks.append(fit)
        left -= s
    return np.concatenate(codes), np.concatenate(ks)


def shares(codes) -> dict:
    return {v: float((codes == i).mean()) for i, v in enumerate(VERDICTS)}


def run(counts: dict, studies: int = 10000, workers: int = 1) -> dict:
    cells = counts["cells"]
    jobs, keys = [], []
    for ci, (name, cell) in enumerate(sorted(cells.items())):
        gi = GROUP_ICC if cell.get("groups") else (0.0,)
        wc = CELL_ICC if cell.get("cells_per_tree") is not None else (CELL_ICC[1],)
        wr = REPLICATE_ICC if cell.get("replicates", 1) > 1 else (REPLICATE_ICC[1],)
        for a in gi:
            for b in wc:
                for c in wr:
                    keys.append((name, (a, b, c)))
                    jobs.append((cell, (a, b, c), studies, [SEED, 8, ci, int(1000 * a), int(1000 * b), int(1000 * c)]))
    if workers > 1:
        with ProcessPoolExecutor(workers) as ex:
            res = dict(zip(keys, ex.map(_cell_job, jobs)))
    else:
        res = {k: _cell_job(j) for k, j in zip(keys, jobs)}
    central = (GROUP_ICC[0], CELL_ICC[1], REPLICATE_ICC[1])
    out = {"studies": studies, "provisional": bool(counts.get("provisional", True)), "counts": counts,
           "decisive_setting": dict(zip(("group_icc", "cell_icc", "replicate_icc"), central)), "cells": {},
           "quantities": {}}
    for name, cell in cells.items():
        rows = []
        for (n, icc), codes in res.items():
            if n == name:
                rows.append({"group_icc": icc[0] if cell.get("groups") else None,
                             "cell_icc": icc[1] if cell.get("cells_per_tree") is not None else None,
                             "replicate_icc": icc[2] if cell.get("replicates", 1) > 1 else None,
                             "decisive": icc == central, **shares(codes)})
        p = next(r[CALIBRATED] for r in rows if r["decisive"])
        out["cells"][name] = {"trees": sum(cell["groups"]) if cell.get("groups") else cell["trees"],
                              "indicators": indicators(cell), "settings": rows, "p_calibrated": p,
                              "underpowered": p < 0.5}
    for q, spec in counts.get("quantities", {}).items():
        codes = np.array([res[(c, central)] for c in spec["required"]])
        every = (codes == 0).all(0)
        o = np.where(every, 0, np.where((codes == 2).any(0), 2, np.where((codes == 3).any(0), 3, 1)))
        p = [float((c == 0).mean()) for c in codes]
        rec = {"required": spec["required"], "overall": shares(o),
               "overall_calibrated_if_the_cells_moved_together": min(p)}
        if spec["recalibration"] == "sources":
            c, k = sources_recalibration(spec["sources"], studies, [SEED, 9, len(q)])
            rec["held_out"] = {"cell": "both sources, k fitted on the other", **shares(c),
                               "k_median": float(np.nanmedian(k)),
                               "k_p5_p95": [float(v) for v in np.nanpercentile(k, [5, 95])]}
            ph = rec["held_out"][CALIBRATED]
        else:
            ph = out["cells"][spec["recalibration"]]["p_calibrated"]
            rec["held_out"] = {"cell": spec["recalibration"], CALIBRATED: ph,
                               "note": "the (b) simulation for the same trees; the noise from fitting k is left out"}
        rec["held_out"]["underpowered"] = ph < 0.5
        out["quantities"][q] = rec
    return out


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("counts")
    ap.add_argument("--out", required=True)
    ap.add_argument("--studies", type=int, default=10000)
    ap.add_argument("--workers", type=int, default=4)
    a = ap.parse_args(argv)
    t = time.time()
    with open(a.counts) as fh:
        r = run(json.load(fh), a.studies, a.workers)
    with open(a.out, "w") as fh:
        json.dump(r, fh, indent=1)
    print(f"{a.out}: {len(r['cells'])} cells, {len(r['quantities'])} quantities, {time.time() - t:.0f} s"
          + (" (provisional counts)" if r["provisional"] else ""))


if __name__ == "__main__":
    main()
