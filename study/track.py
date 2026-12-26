#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""One cell of the study from its folders to its tables, and all cells to the registered verdicts.

    PYTHONPATH=study:src python study/track.py build CELL.json [--workers 4]       crowns, matching, ensembles
    PYTHONPATH=study:src python study/track.py score CELL.json OUT [--boot 2000]   the cell's tables and its cases
    PYTHONPATH=study:src python study/track.py tables OUT [--oc oc.json]           verdicts, k and tests over the cells in OUT
    PYTHONPATH=study:src python study/track.py pair FLOWN SIMULATED OUT.json       H4 and Munich's part of test (e), from two scored cells

CELL.json: {"name", "role", "arm": "G" or "M", "leaf_on", "crs", "vegetation_classes", "trunk_height_m", "dbh_height_m",
"real": false on the virtual track, "sigma": {quantity: [size, "normal" or "uniform"]}, "scenes": [{"folder", "bbox",
"replicate", "truth"}]}. Paths are relative to CELL.json. role names the cell for `tables`: virtual F1, virtual F2, Weiser,
LINZ-mid-6 ... A scene's folder holds raw/lidar/*.las or .laz. Its truth file, made from the truth tables by scenes.py, holds
{"stems": [{"id", "x", "y", "scored", "height_m"}], "trees": {id: truth}} in the scene's coordinates.

A cell may also have "segments": "given" (default "own"), and then each scene a "given" folder of <tree>.npz (segments.py): nothing is
matched, each tree is built from its own segment. "unit": "strip" (default "pulse") is section 5's strip variant of arm M. It writes
where the pulses' run writes, so it needs scenes of its own, which scenes.py --strip makes.

Single-tree scenes take the crown nearest the stem. Scenes with more stems match every stem to the crowns (section 7).

**A tree that is not a development tree is refused** unless --confirmatory is given and the package is the released 0.2.0,
unchanged, at its tag (section 9)."""
from __future__ import annotations

import argparse
import contextlib
import csv
import fcntl
import hashlib
import json
import pickle
import subprocess
import sys
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
SEED, RELEASE = 20261220, "0.2.0"
VIRTUAL_ONLY = ("wood_volume_5cm_m3", "shadow_day_m2h")


# --------------------------------------------------------------------- the guard

def development_trees() -> set:
    d = json.loads((HERE / "truth" / "draw.json").read_text())["sources"]
    return {t["id"] for s in d.values() for t in s["trees"] if t["group"] == "development"}


def released() -> str | None:
    """Why the package is not the tagged release, or None."""
    import arborama
    if arborama.__version__ != RELEASE:
        return f"arborama is {arborama.__version__}, not {RELEASE}"
    src = Path(arborama.__file__).resolve().parent
    if subprocess.run(["git", "rev-parse", "-q", "--verify", f"refs/tags/v{RELEASE}"], cwd=src, capture_output=True).returncode:
        return f"there is no tag v{RELEASE}"
    if subprocess.run(["git", "diff", "--quiet", f"v{RELEASE}", "--", str(src)], cwd=src).returncode:
        return f"the package differs from the tag v{RELEASE}"
    new = subprocess.run(["git", "ls-files", "--others", "--exclude-standard", "--", str(src)], cwd=src, capture_output=True,
                         text=True).stdout.strip()
    return f"files that are not in the tag: {new.splitlines()[0]}" if new else None


def guard(ids, confirmatory: bool) -> None:
    other = sorted(set(ids) - development_trees())
    if not other:
        return
    if not confirmatory:
        raise SystemExit(f"{len(other)} trees are not development trees ({other[0]} ...): refused before the {RELEASE} tag")
    why = released()
    if why:
        raise SystemExit(f"confirmatory trees are refused: {why}")


# --------------------------------------------------------------------- a cell's files

def load(path: Path) -> dict:
    c = json.loads(Path(path).read_text())
    c["root"] = Path(path).resolve().parent
    need = {"name", "role", "arm", "leaf_on", "real", "crs", "trunk_height_m", "dbh_height_m", "scenes"}
    if need - set(c):
        raise SystemExit(f"{path}: missing {', '.join(sorted(need - set(c)))}")
    c.setdefault("segments", "own")
    c.setdefault("unit", "pulse")
    if c["segments"] not in ("own", "given") or c["unit"] not in ("pulse", "strip") or (c["unit"] == "strip" and c["arm"] != "M"):
        raise SystemExit(f"{path}: segments {c['segments']}, unit {c['unit']}, arm {c['arm']}")
    for s in c["scenes"]:
        if (c["segments"] == "given") != ("given" in s) or (c["unit"] == "strip") != s["folder"].startswith("strip/"):
            raise SystemExit(f"{s['folder']}: given segments and the strip variant need scenes made for them")
        s["dir"] = c["root"] / s["folder"]
        s["doc"] = json.loads((c["root"] / s["truth"]).read_text())
        s.setdefault("replicate", 0)
        odd = set(s["doc"]["trees"]) - {t["id"] for t in s["doc"]["stems"] if t["scored"]}
        if odd:
            raise SystemExit(f"{s['folder']}: a truth without a scored stem: {sorted(odd)[0]}")
    return c


def every_id(c) -> set:
    return {t["id"] for s in c["scenes"] for t in s["doc"]["stems"]}


def put(path: Path, text: str) -> None:
    """Write a file whole, and only when it changes: a new time on an input makes Arborama build again."""
    if path.is_file() and path.read_text() == text:
        return
    tmp = path.with_name(path.name + ".part")
    tmp.write_text(text)
    tmp.replace(path)


def cloud_hashes(d: Path) -> dict:
    """sha256 of the scene's clouds. A simulated cloud must be the one its audit names."""
    h = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((d / "raw" / "lidar").iterdir()) if p.suffix.lower() in (".las", ".laz")}
    a = d / "audit.json"
    if a.is_file() and set(h) != {"scan.las"}:
        raise RuntimeError(f"{d.name}: a simulated scene has one cloud, not {sorted(h)}")
    if a.is_file() and h.get("scan.las") != json.loads(a.read_text())["las_sha256"]:
        raise RuntimeError(f"{d.name}: the cloud is not the one its audit names")
    return h


def places(c, s) -> tuple[Path, Path, Path]:
    """(matches, keys, outputs) of a scene's build. Given segments have their own beside those of the scene's own crowns."""
    d, g = s["dir"], c.get("segments", "own") == "given"
    out = d / "out" / "uncertainty" / ("M" if c["arm"] == "M" else "")
    return d / f"matches{'_given' * g}.json", d / f"keys{'_given' * g}.txt", out / "given" if g else out


@contextlib.contextmanager
def only_one(d: Path):
    """The arms share a scene's work folder, so one process at a time may build in it."""
    with open(d / ".building", "w") as f:
        try:
            fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise RuntimeError(f"{d}: another process is building this scene") from None
        yield


def prepare(c, s) -> dict:
    """Surfaces and crowns of one scene, then which crown each scored stem gets (matches.json and keys.txt)."""
    import rasterio
    from arborama import build, config
    from calib_study import matching
    d, b = s["dir"], [float(v) for v in s["bbox"]]
    v = c.get("vegetation_classes")
    clouds = cloud_hashes(d) if not c["real"] else {}
    put(d / "scene.toml",
        f'name="{d.name}"\nbbox={b}\nbbox_crs="{c["crs"]}"\ncrs="{c["crs"]}"\n[lidar]\nprovider="{c["name"]}"\n'
        + (f"vegetation_classes={json.dumps(v)}\n" if v is not None else ""))
    if not (d / "sources.json").is_file():
        (d / "sources.json").write_text(json.dumps({"sources": [
            {"role": "lidar", "title": c.get("lidar_credit", c["name"])}, {"role": "ortho", "title": "constant colour"}]}))
    scene = config.load(d)
    build.stage_surfaces(scene, log=lambda *a: None)
    w, h = (int(np.ceil((b[i + 2] - b[i] + 140) / 0.5)) for i in (0, 1))
    ortho, at = d / "work" / "ortho.tif", rasterio.transform.from_origin(b[0] - 70, b[3] + 70, 0.5, 0.5)
    try:
        with rasterio.open(ortho) as f:
            old = (f.width, f.height, f.transform) == (w, h, at)
    except rasterio.errors.RasterioIOError:
        old = False
    if not old:                                                         # a new one would make the crowns, and so every tree, again
        tmp = ortho.with_name("ortho.part.tif")
        with rasterio.open(tmp, "w", driver="GTiff", width=w, height=h, count=3, dtype="uint8", crs=scene.crs, transform=at) as f:
            f.write(np.full((3, h, w), 110, np.uint8))                  # colour plays no part in the scores
        tmp.replace(ortho)
    build.stage_crowns(scene, log=lambda *a: None)
    j = json.loads((d / "work" / "crowns.json").read_text())
    matches, keys, _ = places(c, s)
    if c["segments"] == "given":
        doc = {"origin": j["origin"], **given(c, s, scene), "clouds": clouds}
        put(matches, json.dumps(doc, indent=1))
        put(keys, "\n".join(sorted(doc["matched"])) + "\n")
        return doc
    o, crowns, stems = np.array(j["origin"][:2], float), j["crowns"], s["doc"]["stems"]
    seeds = np.array([x["seed"] for x in crowns], float).reshape(-1, 2) + o
    P = np.array([[t["x"], t["y"]] for t in stems], float)
    if len(stems) == 1:
        i, dist, n = matching.nearest_crown(P[0], seeds)
        pairs, rep = [] if i is None else [(0, i, dist)], {"crowns": n, "scored_trees": 1, "matched_scored_trees": int(i is not None)}
    else:
        pairs = matching.match(P, seeds)
        rep = matching.report(pairs, [t["scored"] for t in stems], [t.get("height_m") or np.nan for t in stems], P,
                              [np.asarray(x["outline"], float) + o if x.get("outline") else None for x in crowns])
    m = {stems[a]["id"]: {"key": crowns[k]["key"], "distance_m": round(float(q), 3)} for a, k, q in pairs if stems[a]["scored"]}
    doc = {"origin": j["origin"], "matched": m, "report": rep,
           "unmatched": [t["id"] for t in stems if t["scored"] and t["id"] not in m], "clouds": clouds}
    put(matches, json.dumps(doc, indent=1))
    put(keys, "\n".join(sorted(x["key"] for x in m.values())) + "\n")
    return doc


def given(c, s, scene) -> dict:
    """The scene's given segments that hold a tree, copied to its given/ folder. A segment with no return of a tree is listed as
    unmatched: Arborama would refuse the whole scene for it."""
    from arborama import resample
    src, to = c["root"] / s["given"], s["dir"] / "given"
    to.mkdir(exist_ok=True)
    W = resample.work_arrays(s["dir"] / "work")
    params = {"stem_rule": scene.build.get("stem_rule", "top")}
    m, lost, sha = {}, {}, {}
    for t in sorted(s["doc"]["trees"]):
        if t != "".join(t.split()):
            raise RuntimeError(f"{t!r}: a tree's name may hold no space")
        f, g = src / f"{t}.npz", to / f"{t}.npz"
        if not f.is_file():
            raise RuntimeError(f"{t}: no segment in {src}")
        seg = resample.load_given(f, W)                                # a file that cannot be read stops the scene
        try:
            resample.given_entry(seg, W["grid"], params)
        except ValueError as e:                                        # it was read, and holds no tree
            lost[t], sha[t] = str(e), hashlib.sha256(f.read_bytes()).hexdigest()
            g.unlink(missing_ok=True)
            continue
        raw = f.read_bytes()
        if not g.is_file() or g.read_bytes() != raw:
            g.with_suffix(".part").write_bytes(raw)
            g.with_suffix(".part").replace(g)
        sha[t] = hashlib.sha256(raw).hexdigest()
        m[t] = {"key": t, "sha256": sha[t]}
    for g in to.glob("*.npz"):
        if g.stem not in m:
            g.unlink()
    return {"matched": m, "report": {"scored_trees": len(m) + len(lost), "built_from_a_segment": len(m), "segments_without_a_tree": lost}, "unmatched": sorted(lost), "segments": sha}


def ensemble(c, s, workers: int) -> None:
    from arborama import config, uncertainty
    keys = places(c, s)[1]
    if keys.read_text().strip():
        uncertainty.ensemble(config.load(s["dir"]), arm=c["arm"], members=32, workers=workers, seed=SEED, surfaces=True,
                             keys_file=keys, unit=c["unit"], segments=c["segments"],
                             given=str(s["dir"] / "given") if c["segments"] == "given" else None, dbh_height_m=c["dbh_height_m"], trunk_height_m=c["trunk_height_m"],
                             log=lambda *a: None)


def is_machine(error: str) -> bool:
    """Whether a member's error (written as "Type: text") is the machine's: any OSError or MemoryError, a lost worker, or a system error number."""
    import builtins
    kind = getattr(builtins, error.split(":")[0].strip(), None)
    return (isinstance(kind, type) and issubclass(kind, (OSError, MemoryError))) or any(
        w in error for w in ("[Errno", "No space left", "Cannot allocate", "BrokenProcessPool", "RasterioIOError"))


def machine_faults(c, s) -> list[str]:
    """Trees with a member lost to the machine (a full disk, no memory) and not to the tree. Arborama writes such a member down as failed,
    which would count against the tree. Their files are deleted, so that the next build makes them again."""
    _, keys, base = places(c, s)
    bad = []
    for k in keys.read_text().split():
        f = base / f"{k}.json"
        if not f.is_file():
            bad.append(k)
            continue
        if any(is_machine(str(m["error"])) for m in json.loads(f.read_text())["members"] if "error" in m):
            f.unlink()
            bad.append(k)
    return bad


def cmd_build(a) -> None:
    from arborama import library
    c = load(a.cell)
    guard(every_id(c), a.confirmatory)
    for kind in ("broadleaf", "conifer"):
        library.atlas_for(library.load(), None, kind, "t00001")
    bad = []
    for s in c["scenes"]:
        try:
            with only_one(s["dir"]):
                doc = prepare(c, s)
                ensemble(c, s, a.workers)
                lost = machine_faults(c, s)
                if lost:
                    raise RuntimeError(f"members lost to the machine, not to the tree: {', '.join(lost[:5])}")
        except Exception as e:                                          # the other scenes go on; the cell cannot be scored until this is settled
            bad.append(s["folder"])
            print(s["folder"], "replicate", s["replicate"], "FAILED", type(e).__name__, str(e)[:300], flush=True)
            continue
        print(s["folder"], "replicate", s["replicate"], len(doc["matched"]), "scored,", len(doc["unmatched"]), "without a crown", flush=True)
    if bad:
        raise SystemExit(f"{len(bad)} of {len(c['scenes'])} scenes failed")


# --------------------------------------------------------------------- scoring

def truth_of(t: dict, origin, key: str) -> dict:
    """A truth in the scene's work frame, as calib_study.table wants it."""
    p = t.get("trunk_xy")
    if t.get("cells") and t.get("ground_z") is None:
        raise SystemExit(f"{key}: a truth with envelope cells needs its ground")
    cells = None
    if t.get("cells"):
        n = np.asarray(t["cells"]["n"])
        cells = {"n": n, "r": np.asarray(t["cells"]["r"], float), "counted": n >= 10}
    return {**{k: t.get(k) for k in ("height_m", "crown_base_m", "crown_radius_m", "dbh_cm", "wood_volume_5cm_m3",
                                     "shadow_day_m2h", "group")},
            "trunk_xy_m": None if p is None else np.array([p[0] - origin[0], p[1] - origin[1]]), "ground_z_m": float(t.get("ground_z") or 0), "cells": cells, "key": key}


def has_truth(t: dict, q: str) -> bool:
    """Whether the truth file asks for q of this tree. A tree without that truth is not one that Arborama lost."""
    if q == "envelope":
        return bool(t.get("cells")) and any(v >= 10 for row in t["cells"]["n"] for v in row)
    v = t.get("trunk_xy" if q == "trunk_xy_m" else q)
    if v is None or not np.isfinite(np.array(v, float)).all():
        return False
    return not (q in ("dbh_cm", "wood_volume_5cm_m3", "shadow_day_m2h") and v <= 0)                       # a truth of 0 has no log


def expected(files, c, segment=None) -> object:
    """What every run record must say. The build is the release for confirmatory trees, and one build in any case. segment: tree -> its given segment's sha256."""
    from calib_study import runrecord
    docs = list(files.values())
    build = {f["run"]["arborama"] for f in docs}
    if len(build) != 1:
        raise runrecord.Refused(f"the trees come from different builds: {sorted(build)}")
    version, source = build.pop().split("+src.")
    if not version.replace(".", "").isdigit():                   # a development version: the rest is checked all the same
        for f in docs:
            f["run"]["arborama"] = f"0.0.0+src.{source}"
        version = "0.0.0"
    r = docs[0]["run"]
    base = {"version": version, "source_hash": source, "arm": c["arm"], "seed": SEED, "dbh_height_m": c["dbh_height_m"],
            "trunk_height_m": c["trunk_height_m"], "unit": c["unit"], "segments": c["segments"], "library": r["library"],
            "crown_params": r["crown_params"]}
    return lambda t: {**base, "inputs": files[t]["run"]["inputs"], **({"given_sha256": segment[t]} if c["segments"] == "given" else {})}


def scene_files(c, s):
    matches, _, base = places(c, s)
    m = json.loads(matches.read_text())
    if m.get("clouds") and m["clouds"] != cloud_hashes(s["dir"]):
        raise SystemExit(f"{s['folder']}: the cloud changed after the build")
    for t, h in m.get("segments", {}).items():
        f = c["root"] / s["given"] / f"{t}.npz"
        if not f.is_file() or hashlib.sha256(f.read_bytes()).hexdigest() != h:
            raise SystemExit(f"{s['folder']}: the segment of {t} changed after the build")
    files, truths, folder = {}, {}, {}
    for t, x in m["matched"].items():
        files[t] = json.loads((base / f"{x['key']}.json").read_text())
        truths[t] = truth_of(s["doc"]["trees"][t], m["origin"], x["key"])
        folder[t] = base / "surfaces" / x["key"]
    return files, truths, folder, m


def score(c, n_boot: int = 2000) -> tuple[dict, dict]:
    """(results, cases by quantity). Replicates of a real track are joined as section 7.2 says."""
    from calib_study import bands, table
    c = {"segments": "own", "unit": "pulse", **c}
    sigma = {q: tuple(v) for q, v in (c.get("sigma") or {}).items()}
    reps = sorted({s["replicate"] for s in c["scenes"]})
    quantities = [q for q in table.QUANTITIES if (c["leaf_on"] or q != "shadow_day_m2h") and not (c["real"] and q in c.get("no_truth", ()))]
    per, raw, reports, lost, group, height, asked, few_strips = {}, {}, {}, {}, {}, {}, {q: set() for q in quantities}, {}
    found, need = {}, (len(reps) + 2) // 2
    for r in reps:
        files, truths, folder, segment = {}, {}, {}, {}
        for s in (s for s in c["scenes"] if s["replicate"] == r):
            f, t, d, m = scene_files(c, s)
            if set(f) & set(files):
                raise SystemExit("one tree in two scenes of a replicate")
            few = [i for i, x in f.items() if x["resample"]["strips_over_tree"] < 3] if c["unit"] == "strip" else []
            for i in few:
                few_strips.setdefault(i, []).append(r)
                f.pop(i), t.pop(i), d.pop(i)
            for i in f:
                found[i] = found.get(i, 0) + 1
            files.update(f), truths.update(t), folder.update(d)
            segment.update({i: x.get("sha256") for i, x in m["matched"].items()})
            reports[f"{s['folder']}"] = m["report"]
            for i in m["unmatched"]:
                lost.setdefault(i, []).append(r)
            for i, t in s["doc"]["trees"].items():
                group[i], height[i] = t.get("group"), t.get("height_m")
                for q in quantities:
                    if has_truth(t, q):
                        asked[q].add(i)
        if not files:
            continue
        exp = expected(files, c, segment)
        _, per[r] = table.score_cell(files, truths, exp, folder.get, c["leaf_on"], clustered=c["real"], sigma=sigma,
                                     quantities=quantities, n_boot=2, replicate=r)
        if sigma:
            raw[r] = table.score_cell(files, truths, exp, None, c["leaf_on"], clustered=c["real"],
                                      quantities=[q for q in quantities if q in sigma], n_boot=2)[1]
    # section 5 (reading T22): the strip variant is for trees under three or more strips. A tree whose strips are too few in so many
    # replicates that it cannot be scored is left out. It is not a tree Arborama lost
    out = {i for i, v in few_strips.items() if found.get(i, 0) < need <= found.get(i, 0) + len(v)}
    group = {i: g for i, g in group.items() if i not in out}
    res, cases = {}, {}
    for q in quantities:
        def joined(P, q=q):
            by = [{k.id: k for k in P[r][q]} if r in P else {} for r in reps]
            return ([x for b in by for x in b.values()], []) if len(reps) == 1 else table.join_replicates(by, need)[::2]
        cases[q], few = joined(per)
        few = [i for i in few if i not in out]
        res[q] = table.score_cases(cases[q], q, c["real"], n_boot)
        res[q]["trees_in_too_few_replicates"] = few
        if q in sigma:
            y = joined(raw)[0]
            res[q]["raw_coverage90"] = table.score_cases(y, q, c["real"], 2)["coverage"]["90"] if y else None
            res[q]["raw_coverage90_by_tree"] = {k.id: table.tree_scores(k, q)["cov90"] for k in y}
            res[q]["truth_error"] = list(sigma[q])
        # section 7: trees that should have been scored and were not enter as not covered
        gone = res[q]["lost"] = sorted(asked[q] - out - {k.id for k in cases[q]})
        if cases[q]:
            y = [table.tree_scores(k, q)["cov90"] for k in cases[q]]
            ind = [len(k.truth) for k in cases[q]]
            res[q]["lost_trees"] = len(gone)
            res[q]["with_lost_trees_as_misses"] = table.with_lost_trees(
                y, [k.group for k in cases[q]] if c["real"] else None, [group[g] for g in gone] if c["real"] else None, 0 if c["real"] else len(gone),
                sum(ind), max(1, round(float(np.mean(ind)))))
        # an arm is judged only on quantities whose every ensemble has width (section 5's gate is run on its own cell)
        # (for the envelope, a tree with no width in any cell: single cells may be empty in every member)
        res[q]["zero_width_trees"] = sum(max(float(np.ptp(np.asarray(x, float), axis=0).max()) for x in k.members) == 0 for k in cases[q])
        res[q]["scale"] = bands.SCALE[q]
        res[q]["segments"] = c["segments"]
    doc = {"name": c["name"], "role": c["role"], "arm": c["arm"], "leaf_on": c["leaf_on"], "real": c["real"], "replicates": len(reps),
           "segments": c["segments"], "unit": c["unit"], "groups": group, "left_out_for_too_few_strips": sorted(out), "replicates_with_too_few_strips": few_strips,
           "scored_trees_in_the_truth": len(group), "matching": reports, "trees_without_a_crown": {k: v for k, v in sorted(lost.items())},
           "crown_radius_m": {i: t.get("crown_radius_m") for s in c["scenes"] for i, t in s["doc"]["trees"].items()}, "quantities": res}
    return doc, cases


def cell_table(doc, gate: dict | None = None) -> list[dict]:
    """gate: arm -> the quantities the spread gate lets be scored. The others get their point error only (section 5)."""
    rows = []
    for q, r in doc["quantities"].items():
        row = {"cell": doc["name"], "role": doc["role"], "arm": doc["arm"], "quantity": q, "trees": r["n"], "verdict": r["verdict"],
               "segments": r.get("segments", "own"), "scored_in_the_arm": int(r["n"] > 0 and (q in gate[doc["arm"]] if gate else not r["zero_width_trees"]))}
        if r["n"]:
            v = r["coverage"]["90"]
            row.update({f"coverage{lv}": round(r["coverage"][lv]["coverage"], 4) for lv in ("50", "80", "90")})
            row.update(lo90=round(v["lo"], 4), hi90=round(v["hi"], 4), n_eff=round(v["n_eff"], 1), design_effect=round(v["deff"], 3),
                       crps=r["crps"]["mean"], mae=r["point_error"]["mae"], rmse=r["point_error"]["rmse"],
                       bias_over_spread=r["bias_spread"]["ratio"], lost_trees=r["lost_trees"],
                       coverage90_lost_as_misses=round(r["with_lost_trees_as_misses"]["coverage"], 4))
            if r.get("raw_coverage90"):
                row["raw_coverage90"] = round(r["raw_coverage90"]["coverage"], 4)
            if gate and not row["scored_in_the_arm"]:
                row = {k: v for k, v in row.items() if "coverage" not in k and k not in ("lo90", "hi90", "n_eff", "design_effect", "bias_over_spread")}
                row["verdict"] = "point error only"
        rows.append(row)
    return rows


def write_rows(path, rows) -> None:
    with open(path, "w", newline="") as f:
        w = csv.DictWriter(f, list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader()
        w.writerows(rows)


def cmd_score(a) -> None:
    c = load(a.cell)
    guard(every_id(c), a.confirmatory)
    doc, cases = score(c, a.boot)
    a.out.mkdir(parents=True, exist_ok=True)
    (a.out / f"{c['name']}.json").write_text(json.dumps(doc, indent=1, default=float))
    with open(a.out / f"{c['name']}.cases", "wb") as f:
        pickle.dump(cases, f)
    write_rows(a.out / f"{c['name']}.csv", cell_table(doc))
    for r in cell_table(doc):
        print(f"{r['quantity']:20s} n {r['trees']:4d}  90% {r.get('coverage90', '')}  [{r.get('lo90', '')}, {r.get('hi90', '')}]  {r['verdict']}")


# --------------------------------------------------------------------- the registered tests over the cells

def tests(D: dict, K: dict, oc: dict | None, gate: dict | None = None) -> dict:
    """D: (role, arm) -> a cell's results. K: (role, arm) -> its cases. oc: power.py's output. gate: arm -> the quantities
    the spread gate lets be scored (default: those with width in the cells)."""
    from calib_study import bands, hypotheses, recalibrate, table
    from calib_study.coverage import newcombe, overall
    out = {}
    for arm in sorted({k[1] for k in D}):
        A = {r: D[r, arm] for r, x in D if x == arm}
        req = {q: [r for r in ("virtual F1", "virtual F2", "Weiser") if r != "Weiser" or q not in VIRTUAL_ONLY] for q in table.QUANTITIES}
        have = {q for x in A.values() for q, r in x["quantities"].items() if r["n"]}
        scored = [q for q in table.QUANTITIES if q in have and (q in gate[arm] if gate else not any(
            x["quantities"].get(q, {}).get("zero_width_trees") for x in A.values()))]
        o = out[arm] = {"scored_quantities": scored, "not_judged_for_want_of_width": sorted(have - set(scored)), "verdicts": {}, "recalibration": {}}
        for q in scored:
            v = {r: A[r]["quantities"][q]["verdict"] if r in A and q in A[r]["quantities"] else "not run" for r in req[q]}
            o["verdicts"][q] = {**v, "overall": overall(v.values(), q in VIRTUAL_ONLY) if "not run" not in v.values() else "not run"}
        held, power = {}, {}
        for q in scored:
            role = "virtual F1" if q in VIRTUAL_ONLY else "Weiser"
            if (role, arm) not in K:
                continue
            cs = K[role, arm].get(q, [])
            held[q] = recalibrate.held_out(cs, bands.SCALE[q], clusters=role == "Weiser")
            s = recalibrate.held_out(cs, bands.SCALE[q], clusters=role == "Weiser", spread_only=True)
            power[q] = oc["quantities"][q]["held_out"]["calibrated"] if oc else 1.0
            o["recalibration"][q] = {**held[q], "spread_only_k": s["k"], "p_calibrated_if_calibrated": power[q] if oc else None}
        if held:
            o["test_c"] = recalibrate.test_c(held, power)
        if arm == "M" and ("Weiser", arm) in K:
            C, R = K["Weiser", arm], A["Weiser"]["crown_radius_m"]
            o["relabel"] = recalibrate.relabel(C["dbh_cm"], held.get("dbh_cm", {}).get("k"), C["trunk_xy_m"],
                                               held.get("trunk_xy_m", {}).get("k"), R)
            o["H3"] = hypotheses.h3({q: r["k"] for q, r in held.items() if q not in VIRTUAL_ONLY})
        if {"virtual F1", "Weiser"} <= set(A):
            o["test_e"] = {q: {lv: newcombe(A["virtual F1"]["quantities"][q]["coverage"][lv], A["Weiser"]["quantities"][q]["coverage"][lv])
                               for lv in ("50", "80", "90")} for q in scored if q not in VIRTUAL_ONLY
                           and all(A[r]["quantities"][q]["n"] for r in ("virtual F1", "Weiser"))}
        if arm == "M" and {"virtual F1", "Weiser given"} <= set(A):       # H4, secondary and not tested: the authors' segments
            o["H4_secondary_weiser_given"] = {q: newcombe(A["virtual F1"]["quantities"][q]["coverage"]["90"], A["Weiser given"]["quantities"][q]["coverage"]["90"])
                                              for q in scored if q not in VIRTUAL_ONLY and all(A[r]["quantities"][q]["n"] for r in ("virtual F1", "Weiser given"))}
        if arm == "G" and "dbh_cm" in have and all(r in A for r in req["dbh_cm"]):
            o["H1"] = hypotheses.h1([A[r]["quantities"]["dbh_cm"]["coverage"]["90"] for r in req["dbh_cm"]])
        if arm == "M" and {"virtual F1", "virtual F2"} <= set(A):
            two = [(r, q) for r in ("virtual F1", "virtual F2") for q in ("height_m", "crown_radius_m")]
            weak = [oc["cells"][r]["p_calibrated"] < 0.5 for r, q in two] if oc else [False] * 4
            o["H2"] = hypotheses.h2([A[r]["quantities"][q]["verdict"] for r, q in two], weak)
        if ("virtual F1", arm) in K and K["virtual F1", arm].get("envelope"):
            o["H5"] = hypotheses.h5(K["virtual F1", arm]["envelope"])
        if arm == "M" and {("virtual F1", arm), ("LINZ-mid-6", arm)} <= set(K):          # H6 is registered for arm M
            lo, mid = {}, {}
            for q in scored:
                a, b = ({x.id: table.tree_scores(x, q)["crps"] for x in K[r, arm].get(q, [])} for r in ("LINZ-mid-6", "virtual F1"))
                both = sorted(set(a) & set(b))
                if both:
                    lo[q], mid[q] = [a[i] for i in both], [b[i] for i in both]
            o["H6"] = hypotheses.h6(lo, mid)
    return out


def cmd_tables(a) -> None:
    D, K, rows, gate = {}, {}, [], json.loads(a.gate.read_text())
    for p in sorted(a.out.glob("*.cases")):
        d = json.loads(p.with_suffix(".json").read_text())
        k = (d["role"], d["arm"])
        if k in D:
            raise SystemExit(f"two cells with the role {k}")
        if d["role"].startswith("Weiser") and not d["role"].endswith((" given", " strip")) and d["quantities"]["trunk_xy_m"].get("segments") != "given":
            raise SystemExit(f"{d['role']}: trunk position is judged on the authors' segments (section 7.2): run scenes.py given-trunk first")
        with open(p, "rb") as f:                                        # written by `score` in the same folder
            K[k] = pickle.load(f)
        D[k] = d
        rows += cell_table(d, gate)
    for (role, arm), d in D.items():                                   # the given cell may have been scored again since
        g = D.get((f"{role} given", arm)) if role.startswith("Weiser") and not role.endswith(" strip") else None
        if g and g["quantities"]["trunk_xy_m"] != d["quantities"]["trunk_xy_m"]:
            raise SystemExit(f"{role}: its trunk position is not the given cell's: run scenes.py given-trunk again")
    doc = tests(D, K, json.loads(a.oc.read_text()) if a.oc else None, gate)
    write_rows(a.out / "coverage.csv", rows)
    (a.out / "tests.json").write_text(json.dumps(doc, indent=1, default=float))
    for arm, o in doc.items():
        print(arm, {q: v["overall"] for q, v in o["verdicts"].items()}, o.get("test_c", {}).get("test_c"))


PAIRS = {("Munich given", "Bavaria-like W given"): "given", ("Munich", "Bavaria-like W"): "own"}


def paired(flown, F: dict, simulated, S: dict, gate=None) -> dict:
    """Section 7.3 and test (e): the same trees flown and simulated. flown, simulated: the two cells' results; F, S: their cases.
    A tree counts for a quantity when both sides are scored for it. H4 rests on the 90% bands. gate: the quantities the spread gate of
    section 5 lets be scored in arm M; without it, those in which every tree has width."""
    from calib_study import hypotheses, table
    out, gaps, dropped = {}, {"both": {}, "misses": {}}, {}
    g, drawn = flown["groups"], set(simulated["groups"])                # a flown tree that was never simulated is no pair
    for q in table.QUANTITIES:
        a, b = flown["quantities"].get(q), simulated["quantities"].get(q)
        if not (a and b and a["n"] and b["n"]):
            continue
        if q not in gate if gate is not None else a["zero_width_trees"] or b["zero_width_trees"]:
            dropped[q] = "the spread gate" if gate is not None else f"no width in {a['zero_width_trees']} flown and {b['zero_width_trees']} simulated trees"
            continue
        x, y = ({k.id: table.tree_scores(k, q) for k in K[q] if k.id in drawn} for K in (F, S))
        both, gone = sorted(set(x) & set(y)), sorted(set(a["lost"]) & set(y))                  # gone: built only on the simulated side
        r = out[q] = {"pairs": len(both), "projects": len({g[i] for i in both}), "lost_on_the_flown_side_only": len(gone),
                      "lost_on_the_simulated_side_only": len(set(x) & set(b["lost"])), "lost_on_both_sides": len(set(a["lost"]) & set(b["lost"])),
                      "no_flown_truth": len(drawn - set(x) - set(a["lost"])), "gap": {}}
        for lv in ("50", "80", "90"):
            u, v, p = [x[i][f"cov{lv}"] for i in both], [y[i][f"cov{lv}"] for i in both], [g[i] for i in both]
            if not both:
                continue
            w = hypotheses.paired_gap(u, v, p, f"{q} {lv}")
            r["gap"][lv] = {"flown": float(np.mean(u)), "simulated": float(np.mean(v)), "difference": w[0], "lo": w[1], "hi": w[2]}
            if lv == "90":
                more = u + [0.0] * len(gone), v + [y[i]["cov90"] for i in gone], p + [g[i] for i in gone]
                gaps["both"][q], gaps["misses"][q] = w, hypotheses.paired_gap(*more, f"{q} {lv} misses")
                r["flown_losses_as_misses"] = dict(zip(("difference", "lo", "hi"), gaps["misses"][q]))
                raw = a.get("raw_coverage90_by_tree")
                if raw:                                                 # the simulated side has no truth error to draw
                    r["without_truth_error"] = dict(zip(("difference", "lo", "hi"), hypotheses.paired_gap([raw[i] for i in both], v, p, f"{q} {lv} raw")))
    return {"flown": flown["name"], "simulated": simulated["name"], "arm": flown["arm"], "segments": flown["segments"], "quantities": out,
            "quantities_left_out": dropped, "H4": hypotheses.h4(gaps["both"]) if gaps["both"] else None,
            "H4_with_flown_losses_as_misses": hypotheses.h4(gaps["misses"]) if gaps["misses"] else None}


def cmd_pair(a) -> None:
    D, K = [], []
    for p in (a.flown, a.simulated):
        D.append(json.loads(p.with_suffix(".json").read_text()))
        with open(p.with_suffix(".cases"), "rb") as f:                      # written by `score`
            K.append(pickle.load(f))
        if "groups" not in D[-1]:
            raise SystemExit(f"{p.name}: scored by an older version of this script; score it again from its builds")
    kind = PAIRS.get(tuple(d["role"] for d in D))
    if kind is None or {d["arm"] for d in D} != {"M"} or {d["segments"] for d in D} != {kind}:
        raise SystemExit("give the flown Munich cell, then the simulated Bavaria-like W one, both of arm M and with the same kind of segments")
    doc = paired(D[0], K[0], D[1], K[1], json.loads(a.gate.read_text())["M"])
    a.out.write_text(json.dumps(doc, indent=1, default=float))
    for q, r in doc["quantities"].items():
        if r["pairs"]:
            g = r["gap"]["90"]
            print(f"{q:20s} pairs {r['pairs']:4d}  flown {g['flown']:.3f}  simulated {g['simulated']:.3f}  gap {g['difference']:+.3f} [{g['lo']:+.3f}, {g['hi']:+.3f}]")
    print("H4", doc["H4"], "left out", doc["quantities_left_out"])


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    for n in ("build", "score"):
        p = sub.add_parser(n)
        p.add_argument("cell", type=Path)
        p.add_argument("--confirmatory", action="store_true", help="only with the released, tagged package")
        if n == "build":
            p.add_argument("--workers", type=int, default=4)
        else:
            p.add_argument("out", type=Path)
            p.add_argument("--boot", type=int, default=2000)
    p = sub.add_parser("tables")
    p.add_argument("out", type=Path)
    p.add_argument("--oc", type=Path)
    p.add_argument("--gate", type=Path, default=HERE / "gate.json", help="the quantities each arm is scored on (A0, spread gate)")
    p = sub.add_parser("pair")
    for n in ("flown", "simulated", "out"):
        p.add_argument(n, type=Path)
    p.add_argument("--gate", type=Path, default=HERE / "gate.json", help="the quantities each arm is scored on (A0, spread gate)")
    a = ap.parse_args(argv)
    {"build": cmd_build, "score": cmd_score, "tables": cmd_tables, "pair": cmd_pair}[a.cmd](a)


if __name__ == "__main__":
    sys.exit(main())
