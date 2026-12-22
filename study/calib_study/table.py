# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""From uncertainty outputs and truth tables to one cell's results (section 6).

A cell is one track, preset, foliage and arm. score_cell() checks every file first (runrecord), builds one Case a tree
and quantity, and returns one record a quantity. The truth of a tree is a dict:
  height_m, crown_base_m, crown_radius_m, dbh_cm, wood_volume_5cm_m3, shadow_day_m2h   (any may be None: not scored)
  trunk_xy_m, ground_z_m   the true stem's position and the ground there, in the scene's frame
  cells                    operators.truth_cells() in the same frame, or None
  key                      the crown it was matched to (matching.py), or its given segment's name
  group                    plot or project (real tracks), or source (virtual track)"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from . import bands, operators, rng, runrecord, scores
from .coverage import interval, verdict
from .recalibrate import Case, coverages

SCALARS = ("height_m", "crown_base_m", "crown_radius_m", "dbh_cm", "wood_volume_5cm_m3", "shadow_day_m2h")
QUANTITIES = (*SCALARS, "trunk_xy_m", "envelope")


def built(doc) -> list[dict]:
    return [m for m in doc["members"] if "scored" in m and "failed" not in m and "error" not in m]


def scalar_case(tree: str, doc: dict, truth: dict, q: str, sigma: float = 0.0, kind: str = "normal",
                replicate: int = 0):
    """(Case, None), or (None, why the tree is not scored for q). The truth-error draws are seeded by the tree, the
    quantity, the arm and the thinning replicate, so no two ensembles share them."""
    t = truth.get(q)
    if t is None:
        return None, "no truth"
    # Arborama writes its values to 1e-6. The truth is held to the same, so that a crown of the same number of raster
    # cells on both sides is a tie and not a difference in the ninth decimal
    t = np.round(np.asarray(t, float), 6)
    rows = built(doc)
    if q == "trunk_xy_m":
        x = np.array([m["scored"][q] for m in rows], float).reshape(-1, 2)
    else:
        x = bands.valid_members([m["scored"][q] for m in rows], bands.SCALE[q])
        if bands.SCALE[q] == "log" and not t > 0:
            return None, "a truth of 0 has no log"
    if len(x) < bands.MIN_MEMBERS:
        return None, "fewer than 28 members"
    x = bands.add_truth_error(x, bands.SCALE[q], sigma, rng("truth_error", tree, q, doc["arm"], replicate), kind)
    if bands.SCALE[q] == "log":
        x = x[x > 0]
    labels = [m["labels"][q] for m in rows]
    return Case(tree, [x], [t if q == "trunk_xy_m" else float(t)], truth.get("group"),
                {"label": max(sorted(set(labels)), key=labels.count), "members": len(x)}), None


def envelope_case(tree: str, doc: dict, truth: dict, surfaces, leaf_on: bool = True, voxel: bool = False):
    """The envelope's Case: one unit a counted cell. surfaces: a member's record -> its exported surfaces."""
    cells = truth.get("cells")
    if cells is None:
        return None, "no truth"
    b, s = np.nonzero(cells["counted"])
    if not len(b):
        return None, "no counted cell"
    rows = built(doc)
    if len(rows) < bands.MIN_MEMBERS:
        return None, "fewer than 28 members"
    gz, R, N, votes = truth["ground_z_m"], [], [], 0
    for m in rows:
        P, cl = operators.model_samples(surfaces(m), m["envelope"],
                                        rng("model_samples", tree, m["member"]), leaf_on, voxel)
        r, n, v = operators.model_cells(P, cl, truth["trunk_xy_m"], gz, len(cells["n"]))
        R.append(r[b, s])
        N.append(n[b, s])
        votes = votes + v[b, s]
    R, N = np.array(R).T, np.array(N).T
    envs = [m["envelope"] for m in rows]
    return Case(tree, list(R), [float(v) for v in cells["r"][b, s]], truth.get("group"),
                {"band": b.tolist(), "sector": s.tolist(), "members": len(rows),
                 "class": [operators.cell_class(votes[i], envs, int(b[i]), int(s[i]), gz) for i in range(len(b))],
                 "relative_height": ((b + 0.5) / truth["height_m"]).tolist() if truth.get("height_m") else None,
                 "empty_member_cells": int((N == 0).sum()), "member_cells": int(N.size)}), None


def join_replicates(per_replicate, min_matched: int = 3):
    """Section 7.2: one Case a tree from its thinning replicates, each unit of each replicate in which it is matched
    and scored kept as a unit. per_replicate: one {tree: Case} a replicate. A tree found in fewer than 3 of the 5 counts
    as unmatched. Returns (cases, {tree: replicates found}, trees in too few)."""
    found = {}
    for r in per_replicate:
        for t, c in r.items():
            found.setdefault(t, []).append(c)
    cases = []
    for t in sorted(found):
        cs = found[t]
        if len(cs) >= min_matched:
            info = {k: sum((list(c.info[k]) for c in cs), []) for k in ("class", "relative_height", "band", "sector")
                    if cs[0].info.get(k) is not None}
            info.update({k: sum(c.info[k] for c in cs) for k in ("empty_member_cells", "member_cells") if k in cs[0].info})
            labels = [c.info.get("label") for c in cs]
            info.update({"label": max(sorted(set(labels), key=str), key=labels.count), "replicates": len(cs),
                         "members": min(c.info["members"] for c in cs)})
            cases.append(Case(t, [x for c in cs for x in c.members], [v for c in cs for v in c.truth], cs[0].group, info))
    return cases, {t: len(c) for t, c in found.items()}, sorted(t for t, c in found.items() if len(c) < min_matched)


def replicates_as_misses(per_replicate, trees: dict, q: str, units: dict | None = None) -> dict:
    """The sensitivity analysis of section 7.2: every replicate in which a tree is not found counts as not covered.
    trees: every scored truth tree -> its plot. units: tree -> its indicators in one replicate (the envelope's counted
    cells; default 1)."""
    n = len(per_replicate)
    y = [sum(float(coverages([r[t]], bands.SCALE[q], 90)[0]) for r in per_replicate if t in r) / n for t in sorted(trees)]
    return interval(y, n * sum(units[t] if units else 1 for t in trees), [trees[t] for t in sorted(trees)])


def with_lost_trees(y, groups=None, lost_groups=None, lost: int = 0, n_ind: int | None = None, each: int = 1) -> dict:
    """The sensitivity analysis of section 7: trees that should have been scored and were not (unmatched, no crown)
    enter as not covered. With plots or projects, lost_groups names each lost tree's. each: the indicators a lost tree
    would have had (5 with five replicates)."""
    if groups is not None and lost:
        raise ValueError("with plots or projects, say which each lost tree was in (lost_groups)")
    y = np.asarray(y, float)
    lost = len(lost_groups) if lost_groups is not None else lost
    g = None if groups is None else [*groups, *(lost_groups or [])]
    return interval(np.r_[y, np.zeros(lost)], (len(y) if n_ind is None else n_ind) + lost * each, g)


def axis_cases(cases):
    """Trunk position along each axis (secondary): two lists of Cases, east and north."""
    return [[Case(c.id, [np.asarray(x)[:, a] for x in c.members], [float(t[a]) for t in c.truth], c.group, c.info)
             for c in cases] for a in (0, 1)]


def tree_scores(case: Case, q: str) -> dict:
    """One tree's coverage, CRPS and median error, each the mean over its units, and a PIT value a unit."""
    scale, g = bands.SCALE[q], rng("pit", case.id, q)
    out = {f"cov{lv}": float(coverages([case], scale, lv)[0]) for lv in bands.LEVELS}
    if scale == "position":
        out["pit"] = [scores.pit_position(x, t, g) for x, t in zip(case.members, case.truth)]
        out["crps"] = float(np.mean([scores.energy_fair(x, t) for x, t in zip(case.members, case.truth)]))
        e = np.mean([bands.centre(x) - t for x, t in zip(case.members, case.truth)], axis=0)
        d = np.array([np.hypot(*(bands.centre(x) - t)) for x, t in zip(case.members, case.truth)])
        out["error"], out["abs_error"], out["sq_error"] = e.tolist(), float(d.mean()), float((d ** 2).mean())
        out["radius90"] = float(np.mean([bands.disc_radius(x, 90) for x in case.members]))
    else:
        out["pit"] = [scores.pit(x, t, g) for x, t in zip(case.members, case.truth)]
        out["crps"] = float(np.mean([scores.crps_fair(x, t) for x, t in zip(case.members, case.truth)]))
        e = np.array([np.median(x) - t for x, t in zip(case.members, case.truth)])
        out["error"], out["abs_error"], out["sq_error"] = float(e.mean()), float(np.abs(e).mean()), float((e ** 2).mean())
    return out


def _ratio(v):
    d = v[:, 1].mean()
    return v[:, 0].mean() / d if d > 0 else np.nan


def score_cases(cases, q: str, clustered: bool, n_boot: int = 2000) -> dict:
    """One quantity in one cell. clustered: whether the groups are plots or projects."""
    if not cases:
        return {"n": 0, "verdict": verdict(interval([], groups=[] if clustered else None))}
    T = [tree_scores(c, q) for c in cases]
    n_ind = sum(len(c.truth) for c in cases)
    group = [c.group for c in cases] if clustered else None
    out = {"n": len(cases), "indicators": n_ind,
           "coverage": {str(lv): interval([t[f"cov{lv}"] for t in T], n_ind, group) for lv in bands.LEVELS}}
    out["verdict"] = verdict(out["coverage"]["90"])
    u = np.concatenate([t["pit"] for t in T])
    out["pit"] = scores.pit_histogram(u, np.concatenate([np.full(len(c.truth), 1 / len(c.truth)) for c in cases])
                                      if n_ind > len(cases) else None)
    col = np.array([[t["crps"], t["abs_error"]] for t in T])

    def boot(v, f=np.mean):
        return scores.bootstrap(v, group, f, n_boot, rng("bootstrap", q))

    out["crps"] = {"mean": float(col[:, 0].mean()), "ci95": boot(col[:, 0]), "over_mae": float(_ratio(col)),
                   "over_mae_ci95": boot(col, _ratio)}
    e = np.array([t["error"] for t in T])
    out["point_error"] = {"mae": float(col[:, 1].mean()), "mae_ci95": boot(col[:, 1])}
    sq = np.array([t["sq_error"] for t in T])
    out["point_error"].update({"rmse": float(np.sqrt(sq.mean())), "rmse_ci95": boot(sq, lambda v: math.sqrt(v.mean()))})
    if q == "trunk_xy_m":
        out["point_error"].update({"bias_xy": e.mean(0).tolist(), "bias_xy_ci95": [boot(e[:, 0]), boot(e[:, 1])]})
        # in the plane: the length of the median offset, against the median radius of the 90% disc
        b, s = float(np.hypot(*np.median(e, axis=0))), float(np.median([t["radius90"] for t in T]))
        out["bias_spread"] = {"bias": b, "spread": s, "ratio": b / s if s > 0 else None}
    else:
        out["point_error"].update({"bias": float(e.mean()), "bias_ci95": boot(e)})
        out["bias_spread"] = scores.bias_and_spread([c.members for c in cases], [c.truth for c in cases], bands.SCALE[q])
    full = [t["cov90"] for t, c in zip(T, cases) if c.info.get("members") == bands.MEMBERS]
    out["all_32_members"] = {"n": len(full), "coverage90": float(np.mean(full)) if full else None}
    if q == "envelope":
        out.update(envelope_breakdown(cases))
    else:
        lab = np.array([c.info.get("label") for c in cases], object)
        out["by_label"] = {}
        for v in sorted(set(lab), key=str):
            i = np.flatnonzero(lab == v)
            out["by_label"][str(v)] = interval([T[k]["cov90"] for k in i], sum(len(cases[k].truth) for k in i),
                                               [cases[k].group for k in i] if clustered else None)
    if not clustered and len({c.group for c in cases}) > 1:
        out["by_source"] = {}
        for g in sorted({c.group for c in cases}):
            i = [k for k, c in enumerate(cases) if c.group == g]
            iv = interval([T[k]["cov90"] for k in i], sum(len(cases[k].truth) for k in i))
            out["by_source"][g] = {**iv, "verdict": verdict(iv)}
    return out


def envelope_breakdown(cases) -> dict:
    """Median absolute radius error and coverage per cell, by decile of relative height and by class (cells pooled with
    equal weight), and the share of model cells with no sample."""
    err, cov, cls, dec = [], [], [], []
    for c in cases:
        x, t = np.asarray(c.members, float), np.asarray(c.truth, float)
        err.append(np.abs(np.median(x, axis=1) - t))
        cov.append(bands.covers(x, t, 90))
        cls += c.info["class"]
        rh = c.info.get("relative_height")
        dec.append(np.clip((np.asarray(rh) * 10).astype(int), 0, 9) if rh is not None else np.full(len(t), -1))
    err, cov, cls, dec = np.concatenate(err), np.concatenate(cov), np.array(cls), np.concatenate(dec)

    def part(k):
        return {"cells": int(k.sum()), "median_abs_error_m": float(np.median(err[k])), "coverage90": float(cov[k].mean())}

    return {"by_class": {n: part(cls == c) for n, c in (("measured", "m"), ("blended", "b"), ("profile", "p"),
                                                        ("outside crown", "o")) if (cls == c).any()},
            "by_height_decile": {int(d) + 1: part(dec == d) for d in np.unique(dec) if d >= 0},
            "pooled_cells": part(np.ones(len(err), bool)),
            "empty_model_cells": {"n": sum(c.info["empty_member_cells"] for c in cases),
                                  "of": sum(c.info["member_cells"] for c in cases)}}


def score_cell(files: dict, truths: dict, expect, surfaces=None, leaf_on: bool = True, voxel: bool = False,
               clustered: bool = False, sigma: dict | None = None, quantities=QUANTITIES, n_boot: int = 2000,
               replicate: int = 0):
    """(results, cases) of one cell: files, tree id -> uncertainty document; truths, tree id -> truth; expect, what the
    run records must say (runrecord.check_cell refuses the cell otherwise); surfaces, tree id -> the folder of its
    exported surfaces, each file checked against its member's record; a truth with no file is counted as lost; sigma, quantity -> (sigma, 'normal' or 'uniform'), the truth-error draws, with raw coverage beside;
    replicate, the thinning replicate's number, which gives each its own truth-error draws."""
    odd = sorted(set(files) - set(truths))
    if odd:
        raise runrecord.Refused(f"no truth for {', '.join(odd)}")
    runrecord.check_cell(files, expect, {t: truths[t].get("key") for t in files})
    no_file = len(set(truths) - set(files))
    res, all_cases = {}, {}
    for q in quantities:
        if q == "shadow_day_m2h" and not leaf_on:
            continue
        s, kind = (sigma or {}).get(q, (0.0, "normal"))
        cases, raw, why = [], [], {"no output file": no_file} if no_file else {}
        for t in sorted(files):
            if q == "envelope":
                c, w = envelope_case(t, files[t], truths[t], lambda m, t=t: runrecord.read_surfaces(
                    Path(surfaces(t)) / m["surfaces_file"]["name"], m), leaf_on, voxel)
            else:
                c, w = scalar_case(t, files[t], truths[t], q, s, kind, replicate)
                if c is not None and s:
                    raw.append(scalar_case(t, files[t], truths[t], q)[0])
            if c is None:
                why[w] = why.get(w, 0) + 1
            else:
                cases.append(c)
        res[q] = score_cases(cases, q, clustered, n_boot)
        res[q]["not_scored"] = why
        if raw:
            y = coverages(raw, bands.SCALE[q], 90)
            res[q]["raw_coverage90"] = interval(y, groups=[c.group for c in raw] if clustered else None)
        all_cases[q] = cases
    return res, all_cases


# ------------------------------------------------------------------ the virtual track's truth

def virtual_truth(qsm: dict, leaves=None, lat_deg: float = 0.0, convergence_deg: float = 0.0, shift=(0.0, 0.0, 0.0),
                  source: str | None = None, name: str = "") -> dict:
    """Truth of one reference tree standing with its base at shift in the scene's frame (section 7.1). qsm: start,
    axis, length, radius and BranchOrder (or branch, the stem's number first) of its cylinders, base cylinder first; leaves: (vertices, faces from 0) in
    the QSM's frame, or None for wood alone. The same leaves serve F1 and F2."""
    base = np.asarray(qsm["start"], float)[0]
    off = np.asarray(shift, float)
    a = np.asarray(qsm["axis"], float)
    a = a / np.linalg.norm(a, axis=1)[:, None]
    p0 = np.asarray(qsm["start"], float) - base + off
    p1 = p0 + a * np.asarray(qsm["length"], float)[:, None]
    r = np.asarray(qsm["radius"], float)
    # branch order 0 is the stem, and it is one branch: the first
    stem = (np.asarray(qsm["BranchOrder"]) == 0 if "BranchOrder" in qsm else
            np.asarray(qsm["branch"]) == np.asarray(qsm["branch"])[0])
    st = (p0[stem], p1[stem], r[stem])
    gz = float(off[2])
    P = operators.sample_cylinders(p0, p1, r, rng("truth_samples", name, "wood"))
    V = F = None
    if leaves is not None:
        V, F = np.asarray(leaves[0], float) - base + off, np.asarray(leaves[1], int)
        P = np.vstack([P, operators.sample_triangles(V, F, rng("truth_samples", name, "leaf"))])
    at = operators.stem_at(st, 1.3, gz)
    if at is None:
        raise ValueError(f"{name}: no stem cylinder crosses 1.3 m")
    d = np.hypot(*(P[:, :2] - at[0]).T)
    # the crown's vertical projection: every raster cell the wood or a leaf reaches. Samples at 400 a m2 miss cells that
    # hold only a twig or one leaf, so the twigs' centre lines and the leaves' corners are added
    n = np.maximum(1, np.ceil(np.asarray(qsm["length"], float) / 0.05)).astype(int) + 1
    j = np.repeat(np.arange(len(n)), n)
    f = (np.arange(len(j)) - np.repeat(np.cumsum(n) - n, n)) / np.repeat(n - 1, n)
    over = np.vstack([P, p0[j] + (p1[j] - p0[j]) * f[:, None]] + ([V[np.unique(F)]] if V is not None else []))
    return {"height_m": operators.top_height(p0, p1, r, V, gz), "crown_base_m": operators.crown_base(P, st, gz),
            "crown_radius_m": operators.equal_area_radius(over), "crown_radius_p95_m": float(np.percentile(d, 95)),
            "dbh_cm": 100 * at[1], "wood_volume_5cm_m3": operators.wood_volume(p0, p1, r),
            "shadow_day_m2h": None if V is None else operators.shadow_day(p0, p1, r, V, F, lat_deg, convergence_deg, gz),
            "trunk_xy_m": at[0], "ground_z_m": gz, "cells": operators.truth_cells(P, at[0], gz), "group": source}
