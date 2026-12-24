#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""From the hashed truth tables to the cell files track.py runs. No Arborama output is read.

    PYTHONPATH=study:src python study/scenes.py virtual TABLES RUNS PRESET FOLIAGE ARM [--development | --confirmatory]
    PYTHONPATH=study:src python study/scenes.py weiser TABLES INPUTS RUNS DENSITY ARM
    PYTHONPATH=study:src python study/scenes.py munich TABLES TILES RUNS ARM [--registered-dbh | --by-elevation]
    PYTHONPATH=study:src python study/scenes.py christchurch TABLES TILES RUNS ARM [--spread-is-radius] [--dry]
    PYTHONPATH=study:src python study/scenes.py given-trunk OUT WEISER_CELL

Writes RUNS/<cell>.json and a truth file a scene, and puts each scene's cloud in its raw/lidar folder (a link). The virtual
clouds are the folders scene.py leaves, RUNS/<preset>/<foliage>/<tree>. truth errors come from TABLES/truth_errors.json.
The Weiser clouds hold no ground class, so their cell needs a classified copy first: see --ground.

--given SEGMENTS (virtual, weiser, munich) makes the cell of the given segments segments.py wrote; it shares the scenes of the cell without.
--strip (virtual, weiser) makes the strip variant's cell, whose scenes stand apart under RUNS/strip. given-trunk puts the trunk position
scored on the authors' segments into the scored Weiser cell, where section 7.2 wants it, and keeps the other beside it."""
from __future__ import annotations

import argparse
import csv
import json
import os
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent / "truth"))

HALF, MARGIN = 30.0, 10.0                 # a virtual scene's half side; the border kept round a real scene's stems


def read(path):
    with open(path, encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def num(r, k):
    return float(r[k]) if r.get(k) not in (None, "") else None


def sigmas(tables, track):
    e = json.loads((Path(tables) / "truth_errors.json").read_text())[track]
    out = {}
    for q, v in e.items():
        s, kind = (v["uniform"], "uniform") if "uniform" in v else (v["sigma"], "normal")
        if s is None:
            raise SystemExit(f"{track}: no truth error for {q} yet")
        if s:
            out[q] = [s, kind]
    return out


def variant(a) -> tuple[str, str, dict]:
    """(what the folders start with, the end of the cell's name, its settings) for --given and --strip."""
    if getattr(a, "strip", False):
        if a.arm != "M":
            raise SystemExit("the strip variant is arm M's")
        return "strip/", "_strip", {"unit": "strip"}
    return ("", "_given", {"segments": "given"}) if a.given else ("", "", {})


def virtual_truth(r, cells, leaf_on: bool) -> dict:
    from virtual import SCENE
    e, n, _ = SCENE[r["source"]]
    k = ("height_m", "crown_base_m", "crown_radius_m") if leaf_on else ("height_wood_m", "crown_base_wood_m", "crown_radius_wood_m")
    return {"height_m": num(r, k[0]), "crown_base_m": num(r, k[1]), "crown_radius_m": num(r, k[2]), "dbh_cm": num(r, "dbh_cm"),
            "wood_volume_5cm_m3": num(r, "wood_volume_5cm_m3"), "shadow_day_m2h": num(r, "shadow_day_m2h") if leaf_on else None,
            "trunk_xy": [e + num(r, "stem_x_from_foot_m"), n + num(r, "stem_y_from_foot_m")], "ground_z": 0.0, "cells": cells,
            "group": r["source"]}


def weiser_truth(r, cells) -> dict:
    return {"height_m": num(r, "tls_top_above_ground"), "crown_base_m": num(r, "crown_base_m"), "crown_radius_m": num(r, "crown_radius_m"),
            "dbh_cm": num(r, "dbh_tls_cm"), "trunk_xy": [num(r, "x"), num(r, "y")], "ground_z": num(r, "ground_z"), "cells": cells,
            "group": r["plot"]}


def munich_truth(r, cells, offset, registered_dbh=False, by_elevation=False) -> dict:
    """The truth's bands start at the TreeML base; the model's start at the airborne ground under the same stem. The DBH is left out
    where reading T14 leaves it out, or with registered_dbh only where the table has none. by_elevation (reading T16, reported beside)
    counts the truth's height and crown base from the airborne ground too, so tops and bases are compared as elevations."""
    up = num(r, "base_z") - num(r, "als_ground_z") if by_elevation else 0.0
    h, cb = num(r, "height_m"), num(r, "crown_base_m")
    return {"height_m": h + up, "crown_base_m": None if cb is None else cb + up,
            "dbh_cm": num(r, "dbh_cm") if registered_dbh or r["dbh_scored"] == "1" else None,
            "wood_volume_5cm_m3": num(r, "wood_volume_5cm_m3"), "trunk_xy": [num(r, "x") + offset[0], num(r, "y") + offset[1]],
            "ground_z": num(r, "als_ground_z"), "cells": cells, "group": r["project"]}


def write_cell(runs, cell, scenes, truth="truth.json") -> Path:
    """scenes: [{folder, bbox, replicate, clouds, stems, trees}]"""
    runs.mkdir(parents=True, exist_ok=True)
    out = []
    for s in scenes:
        d = runs / s["folder"]
        (d / "raw" / "lidar").mkdir(parents=True, exist_ok=True)
        for p in s.get("clouds", ()):
            q = d / "raw" / "lidar" / p.name
            if not q.exists():
                os.symlink(p.resolve(), q)
        (d / truth).write_text(json.dumps({"stems": s["stems"], "trees": s["trees"]}))
        out.append({"folder": s["folder"], "bbox": s["bbox"], "replicate": s.get("replicate", 0), "truth": f"{s['folder']}/{truth}",
                    **({"given": str(Path(s["given"]).resolve())} if s.get("given") else {})})
    p = runs / f"{cell['name']}.json"
    p.write_text(json.dumps({**cell, "scenes": out}, indent=1))
    print(p, len(out), "scenes,", sum(len(s["trees"]) for s in scenes), "scored trees")
    return p


def virtual(a):
    """One cell a source, because Wytham's and TreeML's scenes stand in two zones. `track.py tables` wants one cell a role, so
    track.py score is run on each and join_sources() below pools them."""
    from run_virtual import settings
    from virtual import SCENE
    on = a.foliage != "W"
    tag = "leaf_on" if on else "wood"
    C = json.loads((a.tables / f"virtual/virtual_cells_{tag}.json").read_text())
    R = [r for r in read(a.tables / f"virtual/virtual_truth_{tag}.csv") if r["group"] == a.group and not r.get("problem")]
    missing, cells, dev = [], [], "_development" if a.group == "development" else ""
    apart, end, kind = variant(a)
    if a.given and a.preset != "Bavaria-like":
        raise SystemExit("given segments are for the pairs with Munich: Bavaria-like, W")
    for source, (e, n, epsg) in SCENE.items():
        scenes = []
        for r in (r for r in R if r["source"] == source):
            f = f"{a.preset}/{a.foliage}/{r['id']}"
            if not (a.runs / f / "raw/lidar/scan.las").is_file():
                missing.append(f)
                continue
            if a.preset != "LINZ-mid-6" and (a.runs / f / "flight.json").is_file():
                why = settings(a.runs / f, a.preset, r["id"])
                if why:
                    raise SystemExit(f"{f}: {why}")
            t = virtual_truth(r, C[r["id"]], on)
            if apart:
                copy_scene(a.runs / f, a.runs / apart / f)
            scenes.append({"folder": apart + f, "bbox": [e - HALF, n - HALF, e + HALF, n + HALF], "given": a.given and a.given / "simulated", "trees": {r["id"]: t}, "stems": [
                {"id": r["id"], "x": t["trunk_xy"][0], "y": t["trunk_xy"][1], "scored": True, "height_m": t["height_m"]}]})
        if scenes:
            cells.append(({"name": f"{a.preset}_{a.foliage}_{a.arm}{end}_{source}{dev}", "role": role(a.preset, a.foliage) + end.replace("_", " "), "arm": a.arm, **kind,
                           "leaf_on": on, "real": False, "crs": f"EPSG:{epsg}", "vegetation_classes": [5],
                           "trunk_height_m": 1.3, "dbh_height_m": 1.3}, scenes))
    want = [r["id"] for r in R if a.preset != "Bavaria-like" or r["source"] == "TreeML"]
    missing = [f for f in missing if f.rsplit("/", 1)[1] in want]
    if missing and not (a.some and dev):                                 # a cell short of a tree must never pass for a whole one
        raise SystemExit(f"{len(missing)} of {len(want)} clouds are missing, the first {missing[0]}")
    for cell, scenes in cells:
        write_cell(a.runs, cell, scenes)


def copy_scene(src: Path, to: Path) -> None:
    """The same simulated cloud, with its audit, in a scene folder of its own."""
    (to / "raw" / "lidar").mkdir(parents=True, exist_ok=True)
    for n in ("raw/lidar/scan.las", "audit.json"):
        if (src / n).is_file() and not (to / n).exists():
            os.symlink((src / n).resolve(), to / n)


def role(preset, foliage):
    return f"virtual {foliage}" if preset == "LINZ-mid" else preset if foliage == "F1" else f"{preset} {foliage}"


def box(P):
    P = np.asarray(P, float)
    return [*(np.floor(P.min(0)) - MARGIN).tolist(), *(np.ceil(P.max(0)) + MARGIN).tolist()]


def weiser(a):
    # the authors' stem position is the mean of a slice through the bottom of the stem, so the model's is taken at its foot
    C = json.loads((a.tables / "weiser/weiser_cells.json").read_text())
    W = {r["id"]: r for r in read(a.tables / "weiser/weiser_truth.csv")}
    S, scenes = read(a.tables / "weiser/weiser_stems.csv"), []
    src = a.ground or a.inputs
    apart, end, kind = variant(a)
    for plot in sorted({r["plot"] for r in W.values()}):
        stems = [r for r in S if r["plot"] == plot]
        for rep in range(1 if a.density == "full" else 5):               # full density is reported too (section 7.2)
            f = src / a.density / f"{plot}_r{rep}.laz"
            has_ground(f)
            scenes.append({"folder": f"{apart}weiser/{a.density}/{plot}_r{rep}", "clouds": [f], "given": a.given and a.given / a.density / f"{plot}_r{rep}", "replicate": rep,
                           "bbox": box([[num(r, "x"), num(r, "y")] for r in stems]),
                           "trees": {r["id"]: weiser_truth(W[r["id"]], C[r["id"]]) for r in stems if r["id"] in W},
                           "stems": [{"id": r["id"], "x": num(r, "x"), "y": num(r, "y"), "scored": r["id"] in W, "height_m": num(
                               W.get(r["id"], {}), "tls_top_above_ground")} for r in stems]})
    write_cell(a.runs, {"name": f"weiser_{a.density}_{a.arm}{end}", "role": ("Weiser" if a.density == "LINZ-mid" else f"Weiser {a.density}") + end.replace("_", " "),
                        "arm": a.arm, **kind, "leaf_on": True, "real": True, "crs": "EPSG:25832", "vegetation_classes": [],
                        "trunk_height_m": 0.0, "dbh_height_m": 1.3, "no_truth": ["wood_volume_5cm_m3", "shadow_day_m2h"],
                        "sigma": sigmas(a.tables, "Weiser"), "lidar_credit": "Weiser et al. 2022, thinned, CC BY-SA 4.0"}, scenes)


def has_ground(path):
    import laspy
    with laspy.open(path) as f:
        if not any((np.asarray(c.classification) == 2).any() for c in f.chunk_iterator(1_000_000)):
            raise SystemExit(f"{path.name}: no ground class. Arborama needs one; classify the ground first and give --ground")


def munich(a):
    C = json.loads((a.tables / "munich/munich_cells.json").read_text())
    g1 = json.loads((a.tables / "munich/g1.json").read_text())
    if not g1["complete"]:
        raise SystemExit("gate G1 is not complete")
    off = g1["buildings"]["offset_m"] if g1["passes"] else [0.0, 0.0]
    R, scenes = read(a.tables / "munich/munich_truth.csv"), []
    for p in sorted({r["project"] for r in R}):
        rows = [r for r in R if r["project"] == p]
        # the pairs are the drawn confirmatory trees that pass G2, each on its own segment (section 7.3)
        scored = [r for r in rows if r["scored"] == "1" and (not a.given or r["draw"] == "confirmatory")]
        if not scored:
            continue
        b = box([[num(r, "x") + off[0], num(r, "y") + off[1]] for r in rows])
        tiles = [t for t in sorted(a.tiles.glob("laser_*.laz")) if meets(t.name, b)]
        scenes.append({"folder": f"munich/{p}", "clouds": tiles, "bbox": b,
                       "trees": {r["id"]: munich_truth(r, C.get(r["id"]), off, a.registered_dbh, a.by_elevation) for r in scored},
                       "given": a.given and a.given / "flown", "stems": [{"id": r["id"], "x": num(r, "x") + off[0], "y": num(r, "y") + off[1], "scored": r in scored,
                                  "height_m": num(r, "height_m")} for r in (scored if a.given else rows)]})
    # the same scenes and builds with another truth, reported beside the main result (T14, T16)
    tag = "_registered_dbh" if a.registered_dbh else "_by_elevation" if a.by_elevation else ""
    tag += "_given" if a.given else ""
    if a.given and not g1["passes"]:
        raise SystemExit("gate G1 did not pass: section 7.3 then compares on Arborama's own crowns")
    write_cell(a.runs, {"name": f"munich_{a.arm}{tag}", "role": "Munich" + tag.replace("_", " "), "arm": a.arm, **({"segments": "given"} if a.given else {}), "leaf_on": False, "real": True, "crs": "EPSG:25832",
                        "vegetation_classes": [20], "trunk_height_m": 0.0, "dbh_height_m": 1.3, "sigma": sigmas(a.tables, "Munich"),
                        "no_truth": ["crown_radius_m", "shadow_day_m2h"] + ([] if g1["passes"] else ["trunk_xy_m"]),
                        "lidar_credit": "Bayerische Vermessungsverwaltung, CC BY 4.0"}, scenes, f"truth{tag}.json")


def christchurch_scenes(R, size=1000.0) -> dict:
    """{(east, north) of a block's corner: (scored trees in it, every stem of its scene)}. A scored tree belongs to the one block
    it stands in. The scene reaches MARGIN further, and every record in it enters the matching."""
    P = np.array([[float(r["x"]), float(r["y"])] for r in R])
    block = [tuple(k) for k in (np.floor(P / size) * size).tolist()]
    own = {}
    for r, k in zip(R, block):
        if r["scored"] == "1":
            own.setdefault(k, []).append(r)
    out = {}
    for k in sorted(own):
        near = ((P >= np.array(k) - MARGIN) & (P <= np.array(k) + size + MARGIN)).all(1)
        out[k] = own[k], [R[i] for i in np.flatnonzero(near)]
    return out


def christchurch_truth(r, group, spread_is_radius=False) -> dict:
    """Heights and spreads are visual estimates. A trunk position counts only where the council calls it survey accurate."""
    c = num(r, "crown_radius_m")
    return {"height_m": num(r, "height_m"), "crown_radius_m": c if c is None or not spread_is_radius else 2 * c, "dbh_cm": num(r, "dbh_cm"),
            "trunk_xy": [num(r, "x"), num(r, "y")] if r["survey_accurate"] == "1" else None, "group": group}


def christchurch(a):
    """The 1 km squares are the clusters of the intervals too (reading T15). TILES holds the 2024-25 flight's .laz files. They meet a scene by the box in their own header. --dry lists what is needed."""
    sig = json.loads((a.tables / "truth_errors.json").read_text())["Christchurch"]
    S = christchurch_scenes(read(a.tables / "christchurch/christchurch_stems.csv"))
    if a.dry:
        print(len(S), "scenes,", sum(len(o) for o, _ in S.values()), "scored trees,", sum(len(n) for _, n in S.values()), "stems")
        return
    if not a.credit or not a.vegetation_classes:
        raise SystemExit("give the flight's --credit line and its --vegetation-classes")
    import laspy
    boxes = {}
    for f in sorted(a.tiles.glob("*.la[sz]")):
        with laspy.open(f) as h:
            boxes[f] = [*h.header.mins[:2], *h.header.maxs[:2]]
    scenes = []
    for (e, n), (own, near) in S.items():
        b, name, ids = [e - MARGIN, n - MARGIN, e + 1000 + MARGIN, n + 1000 + MARGIN], f"{e / 1000:.0f}_{n / 1000:.0f}", {r["id"] for r in own}
        tiles = [f for f, t in boxes.items() if t[0] < b[2] + 70 and t[2] > b[0] - 70 and t[1] < b[3] + 70 and t[3] > b[1] - 70]
        if not tiles:
            raise SystemExit(f"no cloud for scene {name}")
        scenes.append({"folder": f"christchurch/{name}", "clouds": tiles, "bbox": b,
                       "trees": {r["id"]: christchurch_truth(r, name, a.spread_is_radius) for r in own},
                       "stems": [{"id": r["id"], "x": num(r, "x"), "y": num(r, "y"), "scored": r["id"] in ids, "height_m": num(r, "height_m")}
                                 for r in near]})
    tag = "_spread_is_radius" if a.spread_is_radius else ""
    r = sig["crown_radius_m"]
    write_cell(a.runs, {"name": f"christchurch_{a.arm}{tag}", "role": "Christchurch" + tag.replace("_", " "), "arm": a.arm, "leaf_on": True,
                        "real": True, "crs": "EPSG:2193", "vegetation_classes": a.vegetation_classes, "trunk_height_m": 0.0, "dbh_height_m": 1.4,
                        "sigma": {"height_m": [sig["height_m"]["uniform"], "uniform"],
                                  "crown_radius_m": [r["if_spread_is_a_radius" if a.spread_is_radius else "uniform"], "uniform"]},
                        "no_truth": ["crown_base_m", "wood_volume_5cm_m3", "shadow_day_m2h", "envelope"],
                        "lidar_credit": a.credit}, scenes, f"truth{tag}.json")


def meets(name, b, side=1000, pad=70):
    e, n = (int(v) * 1000 for v in name.removesuffix(".laz").split("_")[-2:])
    return e < b[2] + pad and e + side > b[0] - pad and n < b[3] + pad and n + side > b[1] - pad


def join_sources(out: Path, stem: str) -> None:
    """Pool the two sources' cases of one virtual cell into the registered cell (section 7.1: the pooled result decides)."""
    import pickle

    from calib_study import table
    parts = [out / f"{stem}_{s}" for s in ("Wytham", "TreeML")]
    docs = [json.loads(p.with_suffix(".json").read_text()) for p in parts if p.with_suffix(".json").is_file()]
    if len(docs) != 2:
        raise SystemExit(f"{stem}: both sources are needed")
    K = [pickle.loads(p.with_suffix(".cases").read_bytes()) for p in parts]
    cases = {q: K[0][q] + K[1][q] for q in K[0]}
    d = {**docs[0], "name": stem, "scored_trees_in_the_truth": sum(x["scored_trees_in_the_truth"] for x in docs),
         "matching": {**docs[0]["matching"], **docs[1]["matching"]}, "quantities": {},
         "trees_without_a_crown": {**docs[0]["trees_without_a_crown"], **docs[1]["trees_without_a_crown"]},
         "crown_radius_m": {**docs[0]["crown_radius_m"], **docs[1]["crown_radius_m"]}}
    for k in ("groups", "replicates_with_too_few_strips"):               # cells scored by an older version lack them
        if all(k in x for x in docs):
            d[k] = {**docs[0][k], **docs[1][k]}
        else:
            d.pop(k, None)
    d["left_out_for_too_few_strips"] = sorted(i for x in docs for i in x.get("left_out_for_too_few_strips", ()))
    for q, cs in cases.items():
        r = d["quantities"][q] = table.score_cases(cs, q, False)
        lost = sum(x["quantities"][q].get("lost_trees", 0) for x in docs)
        if cs:
            n = [len(c.truth) for c in cs]
            r["with_lost_trees_as_misses"] = table.with_lost_trees([table.tree_scores(c, q)["cov90"] for c in cs], None, None, lost,
                                                                   sum(n), max(1, round(float(np.mean(n)))))
        r["segments"] = docs[0]["quantities"][q].get("segments", "own")
        if all("lost" in x["quantities"][q] for x in docs):
            r["lost"] = sorted(i for x in docs for i in x["quantities"][q]["lost"])
        r["lost_trees"], r["zero_width_trees"] = lost, sum(x["quantities"][q]["zero_width_trees"] for x in docs)
    (out / f"{stem}.json").write_text(json.dumps(d, indent=1, default=float))
    (out / f"{stem}.cases").write_bytes(pickle.dumps(cases))
    for p in parts:                                              # `tables` takes the pooled cell; the parts stay beside it
        (out / "by_source").mkdir(exist_ok=True)
        for x in (".json", ".cases", ".csv"):
            if p.with_suffix(x).is_file():
                p.with_suffix(x).rename(out / "by_source" / p.with_suffix(x).name)


def given_trunk(out: Path, stem: str) -> None:
    """Section 7.2: on the Weiser track the trunk position is judged on the authors' own segments. The one found with Arborama's own
    crowns stays in the cell as secondary, and every other quantity stays as it is."""
    import pickle
    from track import cell_table, write_rows
    q = "trunk_xy_m"
    d, g = (json.loads((out / f"{stem}{e}.json").read_text()) for e in ("", "_given"))
    K, G = (pickle.loads((out / f"{stem}{e}.cases").read_bytes()) for e in ("", "_given"))
    if d["segments"] != "own" or g["segments"] != "given" or g["arm"] != d["arm"] or g["role"] != d["role"] + " given":
        raise SystemExit(f"{stem}: not a cell and its given segments")
    if d["quantities"][q].get("segments") != "given":                    # a second run takes the given cell as it is now
        d["secondary"] = {**d.get("secondary", {}), "trunk_xy_m on Arborama's own crowns": d["quantities"][q]}
    d["quantities"][q], K[q] = g["quantities"][q], G[q]
    (out / f"{stem}.cases").write_bytes(pickle.dumps(K))
    (out / f"{stem}.json").write_text(json.dumps(d, indent=1, default=float))
    write_rows(out / f"{stem}.csv", cell_table(d))
    print(stem, "trunk position from the given segments,", d["quantities"][q]["n"], "trees")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n, args in (("virtual", ("tables", "runs")), ("weiser", ("tables", "inputs", "runs")), ("munich", ("tables", "tiles", "runs")),
                    ("christchurch", ("tables", "tiles", "runs"))):
        p = sub.add_parser(n)
        for x in args:
            p.add_argument(x, type=Path)
        if n == "virtual":
            p.add_argument("preset")
            p.add_argument("foliage", choices=("F1", "F2", "W"))
        if n == "weiser":
            p.add_argument("density", choices=("LINZ-mid", "LINZ-low", "full"))
            p.add_argument("--ground", type=Path, help="the same clouds with their ground classified")
        p.add_argument("arm", choices=("G", "M"))
        if n != "christchurch":
            other = p.add_mutually_exclusive_group()
            other.add_argument("--given", type=Path, help="segments.py's folder: build each tree from its given segment")
        if n in ("virtual", "weiser"):
            other.add_argument("--strip", action="store_true", help="arm M's strip variant, in scenes of its own")
        if n == "munich":
            other = p.add_mutually_exclusive_group()
            other.add_argument("--registered-dbh", action="store_true", help="every published DBH that is a number, as registered")
            other.add_argument("--by-elevation", action="store_true", help="heights and crown bases counted from the airborne ground")
        if n == "virtual":
            p.add_argument("--confirmatory", dest="group", action="store_const", const="confirmatory", default="development")
            p.add_argument("--some", action="store_true", help="development trees only: a cell of the clouds that are there, for tests")
        if n == "christchurch":
            p.add_argument("--spread-is-radius", action="store_true", help="the sensitivity analysis of section 7.4")
            p.add_argument("--vegetation-classes", type=int, nargs="*", help="as the flight's own report names them")
            p.add_argument("--credit", default="", help="the credit line the source asks for")
            p.add_argument("--dry", action="store_true", help="only count the scenes; needs no cloud")
    p = sub.add_parser("join")
    p.add_argument("out", type=Path)
    p.add_argument("stem")
    p = sub.add_parser("given-trunk")
    p.add_argument("out", type=Path)
    p.add_argument("stem")
    a = ap.parse_args()
    if a.cmd in ("join", "given-trunk"):
        (join_sources if a.cmd == "join" else given_trunk)(a.out, a.stem)
    else:
        {"virtual": virtual, "weiser": weiser, "munich": munich, "christchurch": christchurch}[a.cmd](a)


if __name__ == "__main__":
    main()
