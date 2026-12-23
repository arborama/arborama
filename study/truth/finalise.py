#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""From the truth tables to the truth errors (section 7), the counts for the operating characteristics (section 8) and one
record of what is there, what is missing and what is doubtful. No Arborama output is read.

    PYTHONPATH=study:src python study/truth/finalise.py TABLES

TABLES holds virtual/, weiser/, christchurch/, munich/ and wytham_spread.csv. Writes truth_errors.json, counts.json,
doubtful.csv and summary.json into it. Whatever is not there yet is named in 'waiting' and the counts stay 'provisional'.
A doubtful tree stays in the scored set: the registered text has no rule for leaving it out."""
from __future__ import annotations

import collections
import csv
import hashlib
import json
import math
import sys
from pathlib import Path

import numpy as np

REQUIRED = {"height_m": 3, "crown_base_m": 3, "crown_radius_m": 3, "dbh_cm": 3, "trunk_xy_m": 3, "envelope": 3,
            "wood_volume_5cm_m3": 2, "shadow_day_m2h": 2}
SPREAD_RUNS = 5880                                      # 588 eligible trees, ten runs each


def read(path):
    if not path.is_file():
        return []
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def num(r, k):
    v = r.get(k)
    return float(v) if v not in (None, "") else math.nan


def col(R, k):
    return np.array([num(r, k) for r in R])


def paired(a, b, scale="additive"):
    from calib_study import sigma
    n = int((np.isfinite(a) & np.isfinite(b)).sum())
    return {"sigma": sigma.paired(a, b, scale) if n > 1 else None, "trees": n, "scale": scale}


def errors(W, spread):
    from calib_study import sigma
    out = {"Weiser": {}, "Munich": {"dbh_cm": {"sigma": math.log(1.043), "scale": "log", "from": "the text"}},
           "Christchurch": {"height_m": {"uniform": 0.5}, "crown_radius_m": {"uniform": 0.25, "if_spread_is_a_radius": 0.5}}}
    if W:
        out["Weiser"] = {
            "height_m": {**paired(col(W, "tls_top_above_ground"), col(W, "uls_height_published")),
                         "note": "the authors publish no TLS height; the TLS cloud's top above the ground is used"},
            "dbh_cm": paired(col(W, "dbh_tls_cm"), col(W, "dbh_tape_cm"), "log"),
            "crown_radius_m": paired(col(W, "crown_radius_m"), col(W, "crown_radius_uls_m"), "log01"),
            "crown_base_m": paired(col(W, "crown_base_m"), col(W, "crown_base_field")),
            "trunk_xy_m": {"sigma": 0.0, "note": "one position a tree is published, none from the field inventory"}}
    if spread:
        runs = collections.defaultdict(list)
        for r in spread:
            runs[r["id"]].append(r)
        for q, s in (("wood_volume_5cm_m3", "log"), ("crown_base_m", "additive")):
            out["Munich"][q] = {"sigma": sigma.pooled_within([col(v, q) for v in runs.values()], s), "scale": s,
                                "trees": len(runs), "runs": len(spread)}
    return out


def counts(V, on, W, munich):
    """counts.json for calib_study.power. The leaf-on table gives the virtual cells; the wood table stands in until then."""
    conf = [r for r in (on or V) if r["group"] == "confirmatory" and not r.get("problem")]
    cells = [int(r["counted_cells" if on else "counted_cells_wood"]) for r in conf]
    by = dict(sorted(collections.Counter(r["plot"] for r in W).items()))
    order = [r for p in by for r in W if r["plot"] == p]
    F = {"virtual F1": None, "virtual F2": None}
    C = {k: {"trees": len(conf), "groups": None} for k in F}
    C.update({f"{k} envelope": {"trees": len(conf), "groups": None, "cells_per_tree": cells} for k in F})
    C["Weiser"] = {"groups": list(by.values()), "replicates": 5}
    C["Weiser envelope"] = {**C["Weiser"], "cells_per_tree": [int(r["counted_cells"]) for r in order]}
    S = list(collections.Counter(r["source"] for r in conf).values())
    Q = {}
    for q, n in REQUIRED.items():
        e = " envelope" if q == "envelope" else ""
        Q[q] = {"required": [f"{k}{e}" for k in ("virtual F1", "virtual F2", "Weiser")[:n]],
                **({"recalibration": f"Weiser{e}"} if n == 3 else {"recalibration": "sources", "sources": S})}
    return {"cells": C, "quantities": Q, "weiser_plots": by,
            "munich_projects": dict(sorted(collections.Counter(r["project"] for r in munich if r["scored"] == "1").items()))}


def doubtful(V, on, W, M, C):
    out = []

    def add(track, r, why):
        out.append({"track": track, "id": r["id"], "group": r.get("group") or r.get("plot") or r.get("project") or "", "why": why})

    for r in V:
        if r.get("problem"):
            add("virtual", r, r["problem"])
            continue
        d = num(r, "height_wood_m") - num(r, "height_table_m")
        if abs(d) > 1:
            add("virtual", r, f"the model's top is {d:+.1f} m from the authors' height")
        if int(r["cylinders_without_length"]):
            add("virtual", r, f"{r['cylinders_without_length']} cylinders of no length left out")
    for r in on:
        if r.get("problem") or r.get("short_of_area") == "1":
            add("virtual", r, r.get("problem") or "leaves more than 1% short of the leaf area")
    for r in W:
        if int(r["stem_slices"]) == 0:
            add("Weiser", r, "no stem slice accepted: the axis is vertical at the authors' position")
        d = num(r, "tls_top_above_ground") - num(r, "uls_height_published")
        if abs(d) > 2:
            add("Weiser", r, f"TLS top {d:+.1f} m from the ULS height")
        d = num(r, "ground_z") - num(r, "stem_z_authors")
        if abs(d) > 0.5:
            add("Weiser", r, f"ground {d:+.2f} m from the authors' stem height")
        t = num(r, "dbh_tape_cm")
        if t and abs(math.log(num(r, "dbh_tls_cm") / t)) > 0.2:
            add("Weiser", r, f"TLS DBH {num(r, 'dbh_tls_cm'):.1f} cm, tape {t:.1f} cm")
        if not r["uls_height_published"]:
            add("Weiser", r, "no leaf-on ULS cloud")
    for r in M:
        if r.get("problem"):
            add("Munich", r, r["problem"])
        elif r["has_model"] != "1":
            add("Munich", r, "no TreeQSM model: in the matching only")
        if r.get("passes_g2") == "0":
            add("Munich", r, "fails G2: no airborne vegetation over 2 m in its crown")
        if num(r, "cloud_foot_from_stem_m") > 1:
            add("Munich", r, f"cloud's foot {num(r, 'cloud_foot_from_stem_m'):.1f} m from the authors' stem")
        if abs(num(r, "als_ground_z") - num(r, "base_z")) > 0.5:
            add("Munich", r, f"airborne ground {num(r, 'als_ground_z') - num(r, 'base_z'):+.1f} m from the tree's base")
        if abs(num(r, "cloud_top_above_base") - num(r, "height_m")) > 1:
            add("Munich", r, "cloud's top over 1 m from the authors' height")
        if r["scored"] == "1" and r["dbh_scored"] != "1":
            add("Munich", r, f"published DBH {r['dbh_cm'][:6] or 'missing'} cm, model {r['dbh_model_cm'][:5] or 'none'} cm: not scored for DBH")
    for r in C:
        if r["scored"] == "1":
            for k, n in (("crown_radius_m", "crown spread"), ("dbh_cm", "DBH")):
                if not r[k]:
                    add("Christchurch", r, f"no usable {n}: not scored for it")
    return out


def main():
    T = Path(sys.argv[1])
    V, on = read(T / "virtual/virtual_truth_wood.csv"), read(T / "virtual/virtual_truth_leaf_on.csv")
    W, M = read(T / "weiser/weiser_truth.csv"), read(T / "munich/munich_truth.csv")
    C, spread = read(T / "christchurch/christchurch_stems.csv"), read(T / "wytham_spread.csv")
    g1 = T / "munich/g1.json"
    waiting = [n for n, w in (("leaf-on virtual truth", len(on) < 460), ("Weiser ground", not W or any(
        r["ground_rule"].startswith("authors") for r in W)), ("Munich truth", not M), ("Christchurch", not C),
        ("Munich gate G1", not g1.is_file() or not json.loads(g1.read_text())["complete"]),
        ("Wytham QSM spread", len(spread) < SPREAD_RUNS)) if w]
    if M and sum(bool(r.get("cloud_points")) for r in M) < len(M):
        waiting.append(f"{sum(not r.get('cloud_points') for r in M)} Munich clouds")
    E, N, X = errors(W, spread), counts(V, on, W, M), doubtful(V, on, W, M, C)
    N = {"provisional": any(w in waiting for w in ("leaf-on virtual truth", "Weiser ground")), "waiting": waiting, **N}
    (T / "truth_errors.json").write_text(json.dumps(E, indent=1))
    (T / "counts.json").write_text(json.dumps(N))
    with open(T / "doubtful.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, ["track", "id", "group", "why"])
        w.writeheader()
        w.writerows(X)
    files = sorted(p for p in T.rglob("*") if p.is_file() and p.name != "summary.json" and "provisional" not in p.name)
    doc = {"waiting": waiting, "scored": {
        "virtual": dict(collections.Counter(f"{r['source']} {r['group']} {r['third']}" for r in V)),
        "Weiser": N["weiser_plots"], "Munich": N["munich_projects"],
        "Christchurch": sum(r["scored"] == "1" for r in C)},
        "doubtful": {" / ".join(k): v for k, v in collections.Counter(
            (x["track"], "".join(c for c in x["why"].split(":")[0] if not c.isdigit())) for x in X).most_common(40)},
        "sha256": {str(p.relative_to(T)): hashlib.sha256(p.read_bytes()).hexdigest() for p in files}}
    (T / "summary.json").write_text(json.dumps(doc, indent=1, ensure_ascii=False))
    print("waiting for:", ", ".join(waiting) or "nothing")
    print({k: sum(v.values()) if isinstance(v, dict) else v for k, v in doc["scored"].items()}, len(X), "remarks")
    print(json.dumps(E))


if __name__ == "__main__":
    main()
