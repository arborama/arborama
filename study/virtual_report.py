#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The simulated track's scores, joined and read once (sections 6 to 8). No threshold is set here: they are calib_study's.

    PYTHONPATH=study:src python study/virtual_report.py RESULTS TABLES OUT [--development] [--workers 8]

RESULTS holds what `track.py score` wrote for each source and is only read. TABLES holds oc.json and virtual/virtual_truth_leaf_on.csv.
OUT must not exist. The script refuses a missing, extra or short cell, pools the two sources (scenes.py join), runs `track.py tables` with the
filed spread gate and power results, and writes beside.json: what section 6 to 8 want reported beside the tests, none of which decides anything.
Tests that need the Weiser or Munich track are listed as waiting, and test (c)'s two simulated quantities are not called a test."""
from __future__ import annotations

import argparse
import contextlib
import csv
import hashlib
import json
import pickle
import shutil
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import numpy as np

HERE = Path(__file__).resolve().parent
PRESETS, SOURCES, ARMS = ("LINZ-mid", "LINZ-mid-6", "LINZ-low", "AHN4-like", "3DEP-like"), ("Wytham", "TreeML"), ("G", "M")
POOLED = [f"{p}_{f}_{a}" for p in PRESETS for f in ("F1", "F2", "W") for a in ARMS]
SINGLE = [f"Bavaria-like_W_{a}_TreeML" for a in ARMS]
FILED = {"oc.json": "7a2b3357a235232b5a18d7fe0ec948aa43706a2e59a79a9976cfb63ab6765596",                    # A0, the hashes of the tables
         "virtual/virtual_truth_leaf_on.csv": "0e7980431a1a7d5a11efcef21dc2296d8d18e6ba5b01b1aac843fd9b7029aee3"}
WAITING = {"H1": "needs the Weiser track", "H3": "needs the Weiser track", "H4": "needs the Munich pairs", "test (c)": "needs the Weiser track",
           "test (d), relabelling": "needs the Weiser track", "test (e)": "needs the Weiser and Munich tracks",
           "overall verdicts": "of every quantity but wood volume and shadow need the Weiser track"}
NOT_MADE = ["the envelope with model and truth each centred on its own stem", "the shadow truth of the voxel grid (F2)",
            "the crown radius as a 95th percentile", "the strip variant (T22)", "the stand scene (T19: not flown)",
            "the spread over Wytham's ten models of each tree", "members that failed in trees that were left out for them (their files hold them)"]
NOTES = ["The true crown radius of a solid crown is about 0.13 m too large (D5).",
         "coverage90_lost_as_misses in coverage.csv counts trees left out for too few members as missed too; no_crown_and_split_as_misses does not.",
         "H5 and the held-out k are registered under F1. Under F2 they are secondary. H5 is registered for the ensemble median, so it is given for both arms."]


def gather(results: Path, out: Path, dev: bool, known: dict | None = None) -> None:
    """A copy of every cell, after checking that each is there, whole and what its name says. known: source -> its trees in the truth table."""
    from scenes import role
    tail, trees = ("_development", 30) if dev else ("", 200)
    want = {f"{s}_{x}" for s in POOLED for x in SOURCES} | set(SINGLE)
    have = {p.stem for p in results.glob("*.json")}
    if have != {w + tail for w in want}:
        raise SystemExit(f"missing {sorted({w + tail for w in want} - have)}, not asked for {sorted(have - {w + tail for w in want})}")
    out.mkdir(parents=True)
    ids = {}
    for w in sorted(want):
        p, f, arm, src = w.split("_")
        d = json.loads((results / f"{w}{tail}.json").read_text())
        if (d["name"], d["role"], d["arm"], d["leaf_on"], d["real"], d["replicates"]) != (w + tail, role(p, f), arm, f != "W", False, 1):
            raise SystemExit(f"{w}: the file says {d['name']}, {d['role']}, arm {d['arm']}")
        if d["scored_trees_in_the_truth"] != trees or len(d["matching"]) != trees:
            raise SystemExit(f"{w}: {d['scored_trees_in_the_truth']} trees, not {trees}")
        t = {k.rsplit("/", 1)[1] for k in d["matching"]}
        if ids.setdefault(src, known[src] if known else t) != t:
            raise SystemExit(f"{w}: not the trees of the other cells")
        for e in (".json", ".cases", ".csv"):
            shutil.copy2(results / f"{w}{tail}{e}", out / f"{w}{e}")


def join(x):
    import scenes
    scenes.join_sources(*x)


def load(out, stem):
    return json.loads((out / f"{stem}.json").read_text()), pickle.loads((out / f"{stem}.cases").read_bytes())       # written by track.py score


def without_a_crown(d) -> set:
    return set(d["trees_without_a_crown"])


def as_misses(d, cases, q) -> dict:
    """Section 7: trees with no crown, and trees split into several crowns, both counted as not covered."""
    from calib_study import table
    split = {k.rsplit("/", 1)[1] for k, r in d["matching"].items() if r["crowns"] > 1}
    y = [0.0 if c.id in split else table.tree_scores(c, q)["cov90"] for c in cases]
    n = [len(c.truth) for c in cases]
    return {"split_trees": sum(c.id in split for c in cases), **table.with_lost_trees(y, None, None, len(without_a_crown(d)), sum(n), max(1, round(float(np.mean(n)))))}


def beside_cell(x) -> tuple[str, dict]:
    """What is reported beside one cell."""
    from calib_study import bands, hypotheses, recalibrate, table
    from calib_study.coverage import interval, verdict
    out, stem, gate, lai, third = x
    d, K = load(out, stem)
    every = {k.rsplit("/", 1)[1] for k in d["matching"]}
    if any(not {c.id for c in cs} <= every or len({c.id for c in cs}) != len(cs) for cs in K.values()):
        raise SystemExit(f"{stem}: the cases are not the cell's trees")
    r = {"role": d["role"], "arm": d["arm"], "trees_without_a_crown": len(without_a_crown(d)), "left_out": {}, "trees_with_all_32_members": {},
         "trees_split_into_several_crowns": sum(v["crowns"] > 1 for v in d["matching"].values()), "no_crown_and_split_as_misses": {}, "another_verdict_by_source": {}}
    for q in (q for q in gate[d["arm"]] if K.get(q)):
        r["no_crown_and_split_as_misses"][q] = as_misses(d, K[q], q)
        ids = {c.id for c in K[q]}
        few = every - ids - without_a_crown(d)
        r["left_out"][q] = {"for_fewer_than_28_members": len(few), "members_that_failed_in_the_scored_trees": 1 - float(np.mean([c.info["members"] for c in K[q]])) / bands.MEMBERS,
                            "by_height_third": {t: sum(third[i] == t for i in every - ids) for t in ("lowest", "middle", "tallest")}}
        full = [c for c in K[q] if c.info["members"] == bands.MEMBERS]
        iv = interval([table.tree_scores(c, q)["cov90"] for c in full], sum(len(c.truth) for c in full))
        r["trees_with_all_32_members"][q] = {**iv, "verdict": verdict(iv)}
        s = {g: v["verdict"] for g, v in d["quantities"][q].get("by_source", {}).items()}
        if set(s.values()) - {d["quantities"][q]["verdict"]}:
            r["another_verdict_by_source"][q] = {"pooled": d["quantities"][q]["verdict"], **s}
    if K.get("shadow_day_m2h"):                                           # section 7.1: by tercile of the leaf area index
        by = sorted(K["shadow_day_m2h"], key=lambda c: (lai[c.id], c.id))
        r["shadow_by_leaf_area_index"] = {
            g: [{"from": lai[p[0].id], "to": lai[p[-1].id], **interval([table.tree_scores(c, "shadow_day_m2h")["cov90"] for c in p])}
                for p in (list(p) for p in np.array_split(np.array([c for c in by if g in ("both", c.group)], object), 3))] for g in ("both", *SOURCES)}
    if K.get("trunk_xy_m") and "trunk_xy_m" in gate[d["arm"]]:
        r["trunk_by_axis"] = {n: interval(recalibrate.coverages(c, "additive", 90)) for n, c in zip(("east", "north"), table.axis_cases(K["trunk_xy_m"]))}
    if d["role"] in ("virtual F1", "virtual F2"):
        r["standing"] = "registered" if d["role"] == "virtual F1" else "secondary"
        r["H5"] = hypotheses.h5(K["envelope"])
        r["held_out_by_source"] = {}
        for q in ("wood_volume_5cm_m3", "shadow_day_m2h"):                 # F1 is the registered cell, F2 is secondary
            h = recalibrate.held_out(K[q], bands.SCALE[q], clusters=False)
            r["held_out_by_source"][q] = {**h, "per_group": {g: {**v, "verdict": verdict(v)} for g, v in h["per_group"].items()},
                                          "spread_only_k": recalibrate.held_out(K[q], bands.SCALE[q], clusters=False, spread_only=True)["k"]}
    return stem, r


def preset_effect(out, gate) -> dict:
    """LINZ-low against LINZ-mid, arm M, F1: density, angle and scanner together. It tests nothing (H6)."""
    from calib_study import hypotheses, table
    A, B = (load(out, f"{p}_F1_M")[1] for p in ("LINZ-low", "LINZ-mid"))
    lo, mid = {}, {}
    for q in gate["M"]:
        a, b = ({c.id: table.tree_scores(c, q)["crps"] for c in K[q]} for K in (A, B))
        both = sorted(set(a) & set(b))
        lo[q], mid[q] = [a[i] for i in both], [b[i] for i in both]
    return hypotheses.h6(lo, mid)["quantities"]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    for x in ("results", "tables", "out"):
        ap.add_argument(x, type=Path)
    ap.add_argument("--development", action="store_true", help="the 60 development trees, to test this script")
    ap.add_argument("--workers", type=int, default=8)
    a = ap.parse_args()
    import track
    for f, h in FILED.items():
        if hashlib.sha256((a.tables / f).read_bytes()).hexdigest() != h:
            raise SystemExit(f"{f} is not the table filed in A0")
    gate = json.loads((HERE / "gate.json").read_text())
    with open(a.tables / "virtual/virtual_truth_leaf_on.csv", newline="") as f:
        R = [r for r in csv.DictReader(f) if r["group"] == ("development" if a.development else "confirmatory")]
    lai, third = {r["id"]: float(r["lai"]) for r in R}, {r["id"]: r["third"] for r in R}
    gather(a.results, a.out, a.development, {x: {r["id"] for r in R if r["source"] == x} for x in SOURCES})
    with ProcessPoolExecutor(a.workers) as pool:
        list(pool.map(join, [(a.out, s) for s in POOLED]))
        beside = dict(pool.map(beside_cell, [(a.out, s, gate, lai, third) for s in POOLED + SINGLE]))
    with contextlib.redirect_stdout(None):                                # it would print a test (c) made of two quantities
        track.cmd_tables(SimpleNamespace(out=a.out, oc=a.tables / "oc.json", gate=HERE / "gate.json"))
    T = json.loads((a.out / "tests.json").read_text())
    for o in T.values():                                                  # two of nine quantities are no test (c)
        o["wood_volume_and_shadow_part_of_test_c"] = o.pop("test_c")["recalibration"]
    doc = {"trees": "development, no result" if a.development else "confirmatory", "waiting": WAITING, "not_made_yet": NOT_MADE, "notes": NOTES,
           "LINZ-low_against_LINZ-mid": preset_effect(a.out, gate), "cells": beside}
    (a.out / "tests.json").write_text(json.dumps(T, indent=1))
    (a.out / "beside.json").write_text(json.dumps(doc, indent=1, default=float))
    print("VIRTUALREPORTDONE")


if __name__ == "__main__":
    main()
