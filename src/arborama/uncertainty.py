# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Error bars from the guessed parts of each tree.

A tree's measured parts (its height, spread, envelope, the returns it grows into) are fixed. Its guessed parts are
not: the branching (the growth model's random choices), the leaf layout, which leaf texture it gets, its foliage
density, and its stem diameter, which comes from allometry with a wide spread for single trees (Jucker et al. 2017
report a residual spread of 0.45 in log units for individual trees). `ensemble` builds each tree N times, drawing
the guessed parts afresh each time, and reports how much the quantities people use from a tree model vary:

  leaf_area_m2      one-sided area of the leaf cards' opaque part
  wood_volume_m3    sum over branch segments of pi r^2 length
  shade_m2_el45 / shade_m2_el70   the tree's shadow on flat ground with the sun 45 / 70 degrees up (sun from the
                    north-west), cards as discs of their opaque area, 0.25 m raster
  sky_through       share of sky seen through the crown from the side (the leaf tuning's own measure)
  dbh_cm            stem diameter at 1.4 m

A drawn stem diameter outside 5 cm to 3 m is held at the limit (as the build does); such members carry
"dbh_clamped": true and the summary counts them in "dbh_clamped_members", since a held draw pulls the wood volume's
upper percentiles.

Writes <data>/out/uncertainty/<key>.json (every member and mean, sd, 5th and 95th percentiles) and
<data>/out/uncertainty/summary.csv. The spread shows what the guessed parts can change, not the error against the
real tree (that needs an independent reference such as a terrestrial or mobile scan).
"""
from __future__ import annotations

import csv
import json
import math

import shutil
import tempfile
import time
from pathlib import Path

import numpy as np

QUANTITIES = ("leaf_area_m2", "wood_volume_m3", "shade_m2_el45", "shade_m2_el70", "sky_through", "dbh_cm")


def shade_area(cards, opaque: float, el_deg: float, az_deg: float = 315.0, px: float = 0.25) -> float:
    if len(cards.pos) == 0:
        return 0.0
    el, az = math.radians(el_deg), math.radians(az_deg)
    d = np.array([math.sin(az) * math.cos(el), math.cos(az) * math.cos(el), math.sin(el)])
    P = cards.pos
    t = P[:, 2] / d[2]
    G = P[:, :2] - t[:, None] * d[:2]
    rad = cards.scale * math.sqrt(max(opaque, 0.05) / math.pi)
    lo = G.min(0) - rad.max() - 1
    shp = tuple(np.ceil((G.max(0) + rad.max() + 1 - lo) / px).astype(int) + 1)
    m = np.zeros(shp, bool)
    k = ((G - lo) / px).astype(int)
    rp = np.maximum(1, np.round(rad / px).astype(int))
    for ri in np.unique(rp):
        base = k[rp == ri]
        for dx in range(-ri, ri + 1):
            for dy in range(-ri, ri + 1):
                if dx * dx + dy * dy <= ri * ri:
                    m[np.clip(base[:, 0] + dx, 0, shp[0] - 1), np.clip(base[:, 1] + dy, 0, shp[1] - 1)] = True
    return float(m.sum() * px * px)


def measures(parts: dict, stats: dict) -> dict:
    sk, r, cards, opaque = parts["skeleton"], parts["radii"], parts["cards"], parts["opaque"]
    i = np.arange(1, len(sk.pos))
    seg = np.linalg.norm(sk.pos[i] - sk.pos[sk.parent[i]], axis=1)
    return {"leaf_area_m2": round(float((cards.scale ** 2).sum() * opaque), 2),
            "wood_volume_m3": round(float((math.pi * r[i] ** 2 * seg).sum()), 3),
            "shade_m2_el45": round(shade_area(cards, opaque, 45), 2),
            "shade_m2_el70": round(shade_area(cards, opaque, 70), 2),
            "sky_through": (stats.get("foliage") or {}).get("sky_through_model"),
            "dbh_cm": stats.get("dbh_model_cm")}


def member(entry, P, allom, sources, tint_ref, lib, k: int, rng) -> dict:
    """One draw of the guessed parts for one tree."""
    from . import library
    from .trees import procedural
    e = dict(entry)
    e["key"] = f"{entry['key']}~{k}"                    # a new seed for the growth model and leaf layout
    atl = [r for r in lib.get("leaves", []) if ("conifer" if entry["form"] == "conifer" else "broadleaf")
           in r.get("forms", []) and (lib.get("built", {}).get(r["id"]) or {}).get("path")]
    e["atlas"] = library.atlas_for(lib, None, entry["form"], e["key"]) if atl else entry.get("atlas")
    spec = procedural.make_spec(e, P, None, allom, tint_ref=tint_ref, sources=sources,
                                outline_world=np.asarray(entry["outline"]) if entry.get("outline") else None)
    clamped = None
    if spec.basis["dbh"]["status"] != "measured":
        s_trees = (allom.get(procedural.allometry.group_of(spec.form)) or {}).get("s_trees", 0.45)
        raw = spec.dbh * math.exp(rng.normal(0, s_trees))
        clamped = not 0.05 <= raw <= 3.0
        spec.dbh = float(np.clip(raw, 0.05, 3.0))
    if spec.basis["transparency"]["status"] == "guessed":
        spec.transparency = float(rng.uniform(0.15, 0.35))
    parts = {}
    tmp = tempfile.mkdtemp(prefix="arb_unc_")
    try:
        st = procedural.build_tree(spec, tmp, log=lambda *a: None, render_debug=False, parts=parts)
        out = measures(parts, st)
        if clamped is not None:
            out["dbh_clamped"] = bool(clamped)
        if clamped:
            out["dbh_drawn_cm"] = round(raw * 100, 1)
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _one(job):
    from . import build, library
    entry, allom, sources, tint_ref, members, out = job
    i = entry["id"]
    P = np.asarray(build._W["xyz"][build._W["starts"][i]:build._W["starts"][i + 1]], float)
    lib = library.load()
    import zlib
    rng = np.random.default_rng(zlib.crc32(entry["key"].encode()))
    rows = []
    for k in range(members):
        try:
            rows.append(member(entry, P, allom, sources, tint_ref, lib, k, rng))
        except Exception as e:  # noqa: BLE001
            rows.append({"error": f"{type(e).__name__}: {e}"})
    good = [r for r in rows if "error" not in r]
    summ = {}
    for q in QUANTITIES:
        v = np.array([r[q] for r in good if r.get(q) is not None], float)
        if len(v):
            summ[q] = {"mean": round(float(v.mean()), 3), "sd": round(float(v.std(ddof=1)) if len(v) > 1 else 0.0, 3),
                       "p5": round(float(np.percentile(v, 5)), 3), "p95": round(float(np.percentile(v, 95)), 3),
                       "cv": round(float(v.std(ddof=1) / v.mean()), 3) if len(v) > 1 and v.mean() else None}
    n_clamped = sum(1 for r in good if r.get("dbh_clamped"))
    if n_clamped:
        summ["dbh_clamped_members"] = {"n": n_clamped, "of": len(good),
                                       "note": "stem diameter draws outside 5 cm to 3 m were held at the limit"}
    doc = {"schema": "arborama.tree-uncertainty/1", "key": entry["key"], "members": rows, "summary": summ,
           "varied": ["branching and leaf layout (growth-model seed)", "leaf texture", "stem diameter "
                      "(allometry residual, individual trees)", "foliage density where guessed"],
           "fixed": ["height", "spread", "crown base", "envelope (the tree's own returns)", "position"]}
    Path(out, f"{entry['key']}.json").write_text(json.dumps(doc, indent=1))
    return entry["key"], summ


def ensemble(scene, members: int = 8, limit: int | None = None, keys_file: str | None = None, workers: int | None = None,
             log=print):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from . import build, library
    from .trees import allometry
    w = scene.path("work", "x").parent
    crowns = json.loads((w / "crowns.json").read_text())["crowns"]
    if keys_file:
        want = set(Path(keys_file).read_text().split())
        crowns = [c for c in crowns if c["key"] in want]
    if limit:
        crowns = sorted(crowns, key=lambda c: -c["height"])[:limit]
    lib = library.load()
    allom = allometry.params(scene.build.get("allometry", "global"))
    sources = build.scene_sources(scene)
    out = scene.path("out", "uncertainty", "x").parent
    groups = {}
    for c in crowns:
        c["atlas"] = library.atlas_for(lib, None, c["form"], c["key"])
        groups.setdefault(c["atlas"]["path"], []).append(c.get("photo_colour"))
    ref = {k: (np.median([v for v in vs if v], axis=0).tolist() if any(vs) else None) for k, vs in groups.items()}
    crowns_at = (w / "crowns.json").stat().st_mtime_ns

    def current(f):                    # a result older than the crowns belongs to the crown as it was
        return f.exists() and f.stat().st_mtime_ns >= crowns_at

    todo = [(c, allom, sources, ref[c["atlas"]["path"]], members, str(out)) for c in crowns
            if not current(out / f"{c['key']}.json")]
    log(f"[uncertainty] {len(todo)} trees x {members} members")
    t0 = time.time()
    res = {}
    with ProcessPoolExecutor(max_workers=workers or int(scene.build.get("workers") or 4),
                             initializer=build._init_worker,
                             initargs=(str(scene.root), str(scene.data_dir) if scene.data_dir else None)) as ex:
        futs = [ex.submit(_one, j) for j in todo]
        for n, f in enumerate(as_completed(futs), 1):
            k, s = f.result()
            res[k] = s
            if n % 20 == 0:
                log(f"[uncertainty] {n}/{len(todo)} ({(time.time() - t0) / 60:.1f} min)")
    rows = []
    for f in sorted(out.glob("*.json")):
        d = json.loads(f.read_text())
        row = {"key": d["key"]}
        for q, s in d["summary"].items():
            if "mean" not in s:                 # dbh_clamped_members: a count, not a quantity
                row[q] = s.get("n")
                continue
            row.update({f"{q}_mean": s["mean"], f"{q}_p5": s["p5"], f"{q}_p95": s["p95"], f"{q}_cv": s["cv"]})
        rows.append(row)
    if rows:
        with open(out / "summary.csv", "w", newline="") as fh:
            wr = csv.DictWriter(fh, fieldnames=sorted({k for r in rows for k in r}, key=lambda k: (k != "key", k)))
            wr.writeheader()
            wr.writerows(rows)
    return out
