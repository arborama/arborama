# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Error bars: each tree rebuilt as an ensemble of members, in one of two arms.

Arm G (guessed parts only, as in Arborama 0.1). A tree's measured parts (its height, spread, envelope, the returns it
grows into) are fixed. Its guessed parts are not: the branching (the growth model's random choices), the leaf layout,
which leaf texture it gets, its foliage density where guessed, and its stem diameter, which comes from allometry
with a wide spread for single trees (Jucker et al. 2017 report a residual spread of 0.45 in log units for individual
trees). Each member draws the guessed parts afresh.

Arm M (guessed parts and measurement noise). Each member also resamples the airborne returns around the tree (every
pulse within 10 m of the crown outline, ground-only pulses included, with replacement, a pulse's returns together)
and rebuilds the local canopy height model, crown outline, seed and segmentation from them (arborama.resample; with
given segments, only the segment's pulses, and no segmentation); height, crown base, crown radius,
envelope and trunk position are then estimated afresh from the member's own returns, and the stem diameter follows
from the member's height and crown diameter plus the allometry residual. Arm M is defined in
docs/calibration/PREREGISTRATION.md, section 5.

Each member reports (all on the model it built):

  leaf_area_m2      one-sided area of the leaf cards' opaque part
  wood_volume_m3    sum over branch segments of pi r^2 length
  shade_m2_el45 / shade_m2_el70   the tree's shadow on flat ground with the sun 45 / 70 degrees up (sun from the
                    north-west), cards as discs of their opaque area, 0.25 m raster
  sky_through       share of sky seen through the crown from the side (the leaf tuning's own measure)
  dbh_cm            the stem diameter the build was given (at 1.4 m, the build's measuring height)
  scored            the quantities of the calibration study (arborama.quantities): height_m, crown_base_m,
                    crown_radius_m, trunk_xy_m (stem centre at --trunk-height-m, scene frame), dbh_cm (model stem
                    diameter at --dbh-height-m), wood_volume_5cm_m3 (segments of 5 cm or more), shadow_day_m2h (one
                    day's shadow at the summer solstice)
  envelope          the model envelope's bands, radii and band-sector classes (measured, blended, profile)
  envelope_cells    the envelope scoring operator about the full-data stem: leaf cards and wood ('leaf_on') and wood
                    only ('wood'), sampled at 400 points per m^2

The scored height, crown base and crown radius are the estimators' own values (procedural.Spec.estimates), not the
values the geometry is built with where a physical limit applies (procedural.GEOMETRY_LIMITS; the build's evidence
records each such limit). The stem diameter draw is the allometric estimate times exp(N(0, s)), s = 0.45 for single
trees, with no truncation (PREREGISTRATION.md, section 5); the stem is built at the drawn diameter, whatever it is.

Every random draw comes from numpy generators seeded by (--seed, the tree key's CRC-32, the member's number, a
stream number: 0 guessed parts, 1 resampling, 2 surface samples), so a member is reproduced on its own and arms G
and M draw the same guessed parts for the same member. The growth model's seed is the tree key plus "~k" (plus the
seed when it is not 0).

Writes <data>/out/uncertainty/<key>.json (arm G) or <data>/out/uncertainty/M/<key>.json (arm M), in given/ below
them with --segments given, schema
arborama.tree-uncertainty/2 (schemas/tree-uncertainty-2.schema.json), a summary.csv and spread_gate.json beside
them. Bands use the Weibull plotting-position quantile (Hyndman and Fan 1996, type 6). The spread shows what the
varied parts can change; whether it covers the real tree at the stated rate is what the calibration study tests.
"""
from __future__ import annotations

import csv
import hashlib
import json
import math
import shutil
import tempfile
import time
import zlib
from pathlib import Path

import numpy as np

QUANTITIES = ("leaf_area_m2", "wood_volume_m3", "shade_m2_el45", "shade_m2_el70", "sky_through", "dbh_cm")
SCORED = ("height_m", "crown_base_m", "crown_radius_m", "trunk_xy_m", "dbh_cm", "wood_volume_5cm_m3",
          "shadow_day_m2h")
ENVELOPE_SETS = ("leaf_on", "wood")
# the scale on which each quantity's spread is measured (PREREGISTRATION.md, section 6)
SCALE = {"height_m": "additive", "crown_base_m": "additive", "crown_radius_m": "log(r + 0.1 m)",
         "trunk_xy_m": "distance from the coordinate-wise median", "dbh_cm": "log", "wood_volume_5cm_m3": "log",
         "shadow_day_m2h": "log", "envelope_leaf_on": "log(r + 0.1 m)", "envelope_wood": "log(r + 0.1 m)"}
BANDS = (50, 80, 90)
SAMPLE_DENSITY = 400.0
SCHEMA = "arborama.tree-uncertainty/2"
STREAM_GUESSED, STREAM_RESAMPLE, STREAM_SAMPLES = 0, 1, 2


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


def member_seed(seed: int, key: str, k: int, stream: int) -> list[int]:
    """The entropy of member k's generator for one stream (STREAM_*)."""
    return [int(seed), zlib.crc32(key.encode()), int(k), int(stream)]


def growth_key(key: str, k: int, seed: int = 0) -> str:
    return f"{key}~{k}" if not seed else f"{key}~s{seed}~{k}"


def _r6(v):
    return round(float(v), 6)


def scored(spec, parts: dict, base, opts: dict, ref: dict, rng) -> dict:
    """The study's quantities on one member's model, its envelope and the envelope operator's cells. base: the
    member's stem base (scene frame); ref: the full-data crown (its x, y, z are the frame of the envelope cells)."""
    from . import quantities as Q
    sk, r, cards, opaque, env = parts["skeleton"], parts["radii"], parts["cards"], parts["opaque"], parts["env"]
    base = np.asarray(base, float)
    multi = spec.stems > 1
    txy, _ = Q.stem_at(sk.pos, sk.parent, r, opts["trunk_height_m"], multi)
    _, dbh = Q.stem_at(sk.pos, sk.parent, r, opts["dbh_height_m"], multi)
    est = spec.estimates          # the section 3 estimators, before the geometry's limits
    out = {"height_m": _r6(est["height"]), "crown_base_m": _r6(est["crown_base"]),
           "crown_radius_m": _r6(est["crown_radius"]),
           "trunk_xy_m": [_r6(base[0] + txy[0]), _r6(base[1] + txy[1])],
           "dbh_cm": _r6(dbh * 100), "wood_volume_5cm_m3": _r6(Q.wood_volume_over(sk.pos, sk.parent, r, 0.05)),
           "shadow_day_m2h": _r6(Q.shadow_day(cards, opaque, sk.pos, sk.parent, r, opts["lat_deg"],
                                              opts["convergence_deg"]))}
    B = spec.basis
    labels = {"height_m": B["height"]["status"], "crown_base_m": B["crown_base"]["status"],
              "crown_radius_m": B["crown_radius"]["status"], "trunk_xy_m": B["position"]["status"],
              "dbh_cm": B["dbh"]["status"], "wood_volume_5cm_m3": "guessed", "shadow_day_m2h": "guessed"}
    # surfaces: leaf cards (discs of their opaque area) and wood cylinders, sampled uniformly by area
    leaf = Q.sample_cards(cards, opaque, SAMPLE_DENSITY, rng)
    wood = Q.sample_wood(sk.pos, sk.parent, r, SAMPLE_DENSITY, rng)
    cells = {"frame": {"stem_xy_m": [ref["x"], ref["y"]], "ground_z_m": ref["z"],
                       "basis": "the full-data crown's stem position and its ground"},
             "band_m": 1.0, "sectors": 16, "samples_per_m2": SAMPLE_DENSITY}
    for name, S in (("leaf_on", np.vstack([leaf, wood])), ("wood", wood)):
        k, s, span = env.cell_of(S)
        cls = np.where(span, env.cls[k, s], -1)
        c = Q.envelope_cells(S + base, cls, (ref["x"], ref["y"]), ref["z"])
        c["samples"] = int(len(S))
        cells[name] = c
    envelope = {**env.info(), "stem_xy_m": [_r6(base[0]), _r6(base[1])], "ground_z_m": _r6(base[2])}
    surfaces = {}
    if opts.get("surfaces_dir"):
        p = Path(opts["surfaces_dir"])
        p.mkdir(parents=True, exist_ok=True)
        i = np.arange(1, len(sk.pos))
        f = p / f"m{opts['k']:02d}.npz"
        np.savez_compressed(f, frame=np.array(["scene local frame, metres"]),
                            card_pos=cards.pos + base, card_normal=cards.normal, card_roll=cards.roll,
                            card_scale=cards.scale, card_opaque=np.array([opaque]),
                            wood_p0=sk.pos[sk.parent[i]] + base, wood_p1=sk.pos[i] + base, wood_r=r[i])
        # ties the surfaces the scoring code reads to this member
        surfaces = {"surfaces_file": {"name": f.name, "sha256": hashlib.sha256(f.read_bytes()).hexdigest()}}
    return {"scored": out, "labels": labels, "envelope": envelope, "envelope_cells": cells, **surfaces}


def draw_dbh(estimate_m: float, s: float, rng) -> float:
    """One member's stem diameter: the allometric estimate times exp(N(0, s)) (s in log units; 0.45 for single
    trees, Jucker et al. 2017; PREREGISTRATION.md, section 5). No truncation."""
    return float(estimate_m * math.exp(rng.normal(0, s)))


def member(entry, P, allom, sources, tint_ref, lib, k: int, rng, *, opts: dict | None = None,
           ref: dict | None = None, sample_rng=None) -> dict:
    """One member of one tree: draw the guessed parts (rng), build, measure. entry and P are the crown and its
    returns (for arm M, the member's own). With opts, also the study's quantities (scored)."""
    from . import library
    from .trees import procedural
    e = dict(entry)
    e["key"] = growth_key(entry["key"], k, (opts or {}).get("seed", 0))   # growth model and leaf layout
    e["tree_key"] = entry["key"]          # the guessed trunk lean stays the tree's own (section 5: arm G holds it)
    atl = [r for r in lib.get("leaves", []) if ("conifer" if entry["form"] == "conifer" else "broadleaf")
           in r.get("forms", []) and (lib.get("built", {}).get(r["id"]) or {}).get("path")]
    e["atlas"] = library.atlas_for(lib, None, entry["form"], e["key"]) if atl else entry.get("atlas")
    spec = procedural.make_spec(e, P, None, allom, tint_ref=tint_ref, sources=sources,
                                outline_world=np.asarray(entry["outline"]) if entry.get("outline") else None)
    if spec.basis["dbh"]["status"] != "measured":
        s_trees = (allom.get(procedural.allometry.group_of(spec.form)) or {}).get("s_trees", 0.45)
        spec.dbh = draw_dbh(spec.estimates["dbh"], s_trees, rng)
        spec.estimates["dbh"] = spec.dbh
    if spec.basis["transparency"]["status"] == "guessed":
        spec.transparency = float(rng.uniform(0.15, 0.35))
    parts = {}
    tmp = tempfile.mkdtemp(prefix="arb_unc_")
    try:
        st = procedural.build_tree(spec, tmp, log=lambda *a: None, render_debug=False, parts=parts)
        out = {"member": int(k), "growth_key": e["key"], **measures(parts, st)}
        built = {q: spec.basis[p]["built_value"] for q, p in (("height_m", "height"), ("crown_base_m", "crown_base"),
                                                              ("crown_radius_m", "crown_radius"))
                 if "built_value" in spec.basis[p]}
        if built:                       # the geometry used a limited value; the scored value is the estimate
            out["geometry_limits"] = built
        if opts is not None:
            out.update(scored(spec, parts, (entry["x"], entry["y"], entry["z"]), {**opts, "k": k}, ref or entry,
                              sample_rng or np.random.default_rng(0)))
        return out
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


# ------------------------------------------------------------------ summaries and the spread gate

def _q6(v, q):
    return float(np.percentile(v, q, method="weibull"))


def _bands(v) -> dict:
    return {str(b): [round(_q6(v, 50 - b / 2), 6), round(_q6(v, 50 + b / 2), 6)] for b in BANDS}


def trunk_bands(xy) -> dict:
    """Centre (coordinate-wise median) and disc radius per band: the type-6 quantile of the leave-one-out distances
    (each member's distance to the coordinate-wise median of the others)."""
    xy = np.asarray(xy, float)
    c = np.median(xy, axis=0)
    loo = np.array([np.hypot(*(xy[i] - np.median(np.delete(xy, i, 0), axis=0))) for i in range(len(xy))]) \
        if len(xy) > 1 else np.zeros(1)
    return {"centre": [round(float(c[0]), 6), round(float(c[1]), 6)],
            "disc_radius_m": {str(b): round(_q6(loo, b), 6) for b in BANDS}}


def _scaled(q, v):
    v = np.asarray(v, float)
    if SCALE[q] == "log":
        v = v[v > 0]                       # 0 or less counts as a failed member (PREREGISTRATION.md, section 6)
        return np.log(v)
    if SCALE[q].startswith("log(r"):
        return np.log(np.maximum(v, 0) + 0.1)
    return v


def _envelope_matrix(rows, name):
    """(members x cells) radii over the cells where any member has samples; 0 where a member has none."""
    cells = [m["envelope_cells"][name] for m in rows]
    nb = max((c["bands"] for c in cells), default=0)
    if nb == 0:
        return np.zeros((len(rows), 0))
    R = np.zeros((len(rows), nb, 16))
    N = np.zeros((len(rows), nb, 16), int)
    for i, c in enumerate(cells):
        for k in range(c["bands"]):
            for s in range(16):
                if c["n"][k][s] > 0:
                    R[i, k, s] = c["r_m"][k][s]
                    N[i, k, s] = c["n"][k][s]
    used = (N > 0).any(0)
    return R[:, used]


def spreads(rows) -> dict:
    """Each quantity's member spread for one tree, on its scale (SCALE): the standard deviation (ddof 1) of the
    scaled values; for trunk position the root mean square distance of the members from their coordinate-wise
    median; for the envelope the mean over cells of the per-cell standard deviation of log(r + 0.1 m), over the
    cells where any member has samples (a member with none there has radius 0). None with fewer than 2 members."""
    ok = [m for m in rows if "scored" in m]
    out = {}
    for q in SCORED:
        if q == "trunk_xy_m":
            xy = np.array([m["scored"][q] for m in ok], float).reshape(-1, 2)
            out[q] = float(np.sqrt(np.mean(np.sum((xy - np.median(xy, axis=0)) ** 2, axis=1)))) if len(xy) > 1 \
                else None
            continue
        v = _scaled(q, [m["scored"][q] for m in ok])
        # Subtract a member first. Even a constant vector can otherwise
        # have a positive floating-point SD and pass the strict > 0 test.
        out[q] = float(np.std(v - v[0], ddof=1)) if len(v) > 1 else None
    for name in ENVELOPE_SETS:
        R = _envelope_matrix(ok, name)
        v = _scaled(f"envelope_{name}", R)
        out[f"envelope_{name}"] = (float(np.mean(np.std(v - v[0], axis=0, ddof=1)))
                                   if R.shape[0] > 1 and R.shape[1] else None)
    return out


def member_counts(summ, built, members):
    """Keep build failures separate from individual log-scale failures."""
    counts = {q: summ.get("scored", {}).get(q, {}).get("n", 0) for q in SCORED}
    counts.update({f"envelope_{name}": built for name in ENVELOPE_SETS})
    minimum = 28 if members == 32 else 2
    return {"valid_members": counts, "eligible": {q: n >= minimum for q, n in counts.items()}}


def spread_gate(docs) -> dict:
    """PREREGISTRATION.md, section 5: a quantity is scored in an arm only if its member spread is above zero on
    every tree; otherwise it is zero-width in that arm."""
    q_all = list(SCORED) + [f"envelope_{n}" for n in ENVELOPE_SETS]
    res = {}
    for q in q_all:
        per = {d["key"]: d.get("spread", {}).get(q) for d in docs}
        excluded = [d["key"] for d in docs if d.get("eligible", {}).get(q) is False]
        res[q] = {"scale": SCALE[q], "spread": per, "insufficient_members": excluded,
                  "scored": bool(per) and not excluded and all(v is not None and v > 0 for v in per.values())}
    return {"rule": "positive spread on every tree and, for 32-member runs, at least 28 valid members per quantity",
            "trees": [d["key"] for d in docs], "quantities": res}


def summarise(rows) -> dict:
    good = [r for r in rows if "error" not in r and "failed" not in r]
    summ = {}
    for q in QUANTITIES:
        v = np.array([r[q] for r in good if r.get(q) is not None], float)
        if len(v):
            summ[q] = {"n": int(len(v)), "mean": round(float(v.mean()), 3),
                       "sd": round(float(v.std(ddof=1)) if len(v) > 1 else 0.0, 3),
                       "p5": round(_q6(v, 5), 3), "p95": round(_q6(v, 95), 3),
                       "cv": round(float(v.std(ddof=1) / v.mean()), 3) if len(v) > 1 and v.mean() else None}
    sc = [r for r in good if "scored" in r]
    if sc:
        out = {}
        for q in SCORED:
            if q == "trunk_xy_m":
                out[q] = {"n": len(sc), **trunk_bands([r["scored"][q] for r in sc])}
                continue
            v = np.array([r["scored"][q] for r in sc], float)
            failed = 0
            if SCALE[q] == "log":
                # "a member value of 0 or less counts as a failed member" (PREREGISTRATION.md, section 6)
                failed = int((v <= 0).sum())
                v = v[v > 0]
            if not len(v):
                out[q] = {"n": 0, "failed_members": failed}
                continue
            out[q] = {"n": int(len(v)), "median": round(float(np.median(v)), 6), "mean": round(float(v.mean()), 6),
                      "sd": round(float(v.std(ddof=1)) if len(v) > 1 else 0.0, 6), "bands": _bands(v)}
            if failed:
                out[q]["failed_members"] = failed
        summ["scored"] = out
    n_limited = sum(1 for r in good if r.get("geometry_limits"))
    if n_limited:
        summ["geometry_limited_members"] = {
            "n": n_limited, "of": len(good),
            "note": "members whose geometry was built with a limited height, crown base or crown radius "
                    "(arborama.trees.procedural.GEOMETRY_LIMITS); their scored values are the estimates"}
    return summ


# ------------------------------------------------------------------ running an arm

VARIED = {
    "G": ["branching and leaf layout (growth-model seed)", "leaf texture",
          "stem diameter (allometry residual, individual trees)", "foliage density where guessed"],
    "M": ["branching and leaf layout (growth-model seed)", "leaf texture",
          "stem diameter (allometry residual, individual trees)", "foliage density where guessed",
          "airborne returns: every pulse within 10 m of the crown outline, ground-only pulses included, resampled "
          "with replacement (strip variant: whole flight strips; given segments: the segment's pulses only)",
          "canopy height model, crown outline, crown seed and segmentation rebuilt from them (given segments: no "
          "segmentation)",
          "height, crown base, crown radius, envelope and trunk position estimated from the member's returns"],
}
FIXED = {
    "G": ["height", "spread", "crown base", "envelope (the tree's own returns)",
          "position (stem and guessed trunk lean)"],
    "M": ["ground model (the full-data build's; section 5 does not list it among the parts a member rebuilds)",
          "growth-form guess", "crown-top photo colour", "guessed trunk lean (the tree's own draw)"],
}


def _one(job):
    from . import build, library, resample
    entry, allom, sources, tint_ref, run, opts, out = job
    lib = library.load()
    key, seed, arm = entry["key"], run["seed"], run["arm"]
    ctx = None
    if run["segments"] == "given":
        seg = resample.load_given(Path(run["given_dir"]) / f"{key}.npz", build._W["work"])
        P = seg.xyz[~seg.ground_ret]
        if arm == "M":
            ctx = resample.given_context(seg, entry, build._W["work"]["grid"], run["crown_params"], unit=run["unit"])
    else:
        i = entry["id"]
        P = np.asarray(build._W["xyz"][build._W["starts"][i]:build._W["starts"][i + 1]], float)
        if arm == "M":
            ctx = resample.context(entry, build._W["work"], run["crown_params"], unit=run["unit"])
    rows = []
    for k in range(run["members"]):
        g = np.random.default_rng(member_seed(seed, key, k, STREAM_GUESSED))
        smp = np.random.default_rng(member_seed(seed, key, k, STREAM_SAMPLES))
        e_k, P_k, rinfo = entry, P, None
        if ctx is not None:
            e_k, P_k, rinfo = resample.member_crown(ctx, np.random.default_rng(member_seed(seed, key, k,
                                                                                           STREAM_RESAMPLE)))
            if e_k is None:
                rows.append({"member": k, "failed": rinfo["failed"], "resample": rinfo})
                continue
        sdir = str(Path(out) / "surfaces" / key) if run["surfaces"] else None
        try:
            row = member(e_k, P_k, allom, sources, tint_ref, lib, k, g, ref=entry, sample_rng=smp,
                         opts={**opts, "seed": seed, "surfaces_dir": sdir})
        except Exception as ex:  # noqa: BLE001
            row = {"member": k, "error": f"{type(ex).__name__}: {ex}"}
        if rinfo is not None:
            row["resample"] = rinfo
        rows.append(row)
    summ = summarise(rows)
    built = sum(1 for r in rows if "scored" in r)
    doc = {"schema": SCHEMA, "key": key, "arm": arm, "run": run_record(run),
           "frame": "scene local frame (manifest origin), metres; z above the stem's ground in the model frame",
           "full_data": {"x": entry["x"], "y": entry["y"], "z": entry["z"], "seed": entry.get("seed"),
                         "height": entry.get("height"), "crown_radius": entry.get("crown_radius")},
           "latitude_deg": round(opts["lat_deg"], 6), "grid_convergence_deg": round(opts["convergence_deg"], 6),
           "members_built": built, **member_counts(summ, built, run["members"]),
           "members_failed": sum(1 for r in rows if "error" in r or "failed" in r),
           "members": rows, "summary": summ, "spread": spreads([r for r in rows if "scored" in r]),
           "varied": VARIED[arm], "fixed": FIXED[arm]}
    if entry.get("given_segment"):
        doc["given_segment"] = entry["given_segment"]
    if ctx is not None:
        doc["resample"] = {"unit": ctx.unit_name, "segments": run["segments"], **ctx.info}
    Path(out, f"{key}.json").write_text(json.dumps(doc, indent=1))
    return key, summ


RUN_KEYS = ("arm", "members", "seed", "dbh_height_m", "trunk_height_m", "unit", "segments", "surfaces",
            "crown_params", "crown_base_rule", "allometry", "library", "inputs")


_SRC_HASH = None


def source_hash() -> str:
    """sha256 of Arborama's own source (every .py file of the arborama package, by relative path and content), so
    outputs written by other code under the same version number are not taken as current. Hidden files and folders and
    any other kind of file are left out: a .DS_Store that Finder drops in the folder is not a change of code. The
    package ships nothing but .py files (a test holds it to that)."""
    global _SRC_HASH
    if _SRC_HASH is None:
        root = Path(__file__).resolve().parent
        h = hashlib.sha256()
        for f in sorted(root.rglob("*")):
            rel = f.relative_to(root)
            if f.suffix == ".py" and f.is_file() and not any(p.startswith(".") for p in rel.parts):
                h.update(rel.as_posix().encode() + b"\0")
                h.update(f.read_bytes() + b"\0")
        _SRC_HASH = h.hexdigest()
    return _SRC_HASH


def run_record(run: dict) -> dict:
    """Everything that changes a tree's output: a tree already written with the same record is skipped. "inputs"
    fingerprints the scene's work files a member reads (and the given segments), so a rebuilt scene runs again;
    "arborama" is the version plus a hash of the package source, so changed code runs again too."""
    from . import __version__
    return {k: run[k] for k in RUN_KEYS if k in run} | {"arborama": f"{__version__}+src.{source_hash()[:16]}"}


def _init_worker(scene_root, data_dir, arm, segments="own"):
    from . import build, resample
    build._init_worker(scene_root, data_dir)
    if arm == "M" or segments == "given":
        build._W["work"] = resample.work_arrays(build._W["scene"].path("work", "x").parent)


def out_dir(scene, arm: str = "G") -> Path:
    base = scene.path("out", "uncertainty", "x").parent
    return base if arm == "G" else scene.path("out", "uncertainty", arm, "x").parent


def ensemble(scene, members: int = 32, limit: int | None = None, keys_file: str | None = None,
             workers: int | None = None, log=print, arm: str = "G", seed: int = 0, dbh_height_m: float = 1.3,
             trunk_height_m: float = 1.3, unit: str = "pulse", segments: str = "own", surfaces: bool = False,
             given: str | None = None):
    from concurrent.futures import ProcessPoolExecutor, as_completed
    from pyproj import Transformer
    from . import build, library, outputs, resample, stages
    from .trees import allometry
    arm = arm.upper()
    if arm not in ("G", "M"):
        raise ValueError(f"--arm {arm}: G (guessed parts only) or M (guessed parts and resampled returns)")
    if unit not in ("pulse", "strip") or segments not in ("own", "given"):
        raise ValueError("--unit is pulse or strip; --segments is own or given")
    if arm == "G" and unit != "pulse":
        raise ValueError("--unit applies to arm M only")
    if (segments == "given") != bool(given):
        raise ValueError("--segments given needs --given FOLDER (one <key>.npz a tree), and --given needs "
                         "--segments given")
    if members < 2:
        raise ValueError("--members needs 2 or more")
    w = scene.path("work", "x").parent
    cj = json.loads((w / "crowns.json").read_text())
    crowns, origin = cj["crowns"], cj["origin"]
    if arm == "M" or segments == "given":
        missing = resample.missing_work(w)
        if missing:
            raise RuntimeError(f"arm M and given segments need {', '.join(missing)}, which builds before Arborama "
                               f"0.2 do not write: run `arborama build {scene.root} --stage surfaces,crowns --force` "
                               "first")
        if arm == "M" and scene.build.get("stem_rule", "top") != "top" and crowns and "seed" not in crowns[0]:
            raise RuntimeError("arm M needs each crown's seed in crowns.json: run "
                               f"`arborama build {scene.root} --stage crowns --force` first")
    crown_params = {"min_tree_height_m": scene.build["min_tree_height_m"],
                    "min_crown_area_m2": scene.build["min_crown_area_m2"],
                    "crown_merge_drop_m": float(scene.build.get("crown_merge_drop_m", 0.0)),
                    "stem_rule": scene.build.get("stem_rule", "top")}
    inputs = {n: stages.file_hash(w / n) for n in ("grid.json", "dem.npy", "crowns.json", "crown_xyz.npy",
                                                   "crown_starts.npy", "crown_labels.npy", "veg_xyz.npy",
                                                   "veg_attr.npy", "veg_gps.npy", "veg_psid.npy", "other_xyz.npy",
                                                   "other_gps.npy", "other_psid.npy", "other_cls.npy")
              if (w / n).exists()}
    if segments == "given":
        files = resample.given_files(given)
        inputs["given_segments"] = resample.given_fingerprint(files)
        W = resample.work_arrays(w)
        crowns = []
        for f in files:
            e, _ = resample.given_entry(resample.load_given(f, W), W["grid"], crown_params)
            crowns.append(e)
    if keys_file:
        txt = Path(keys_file).read_text()
        want = set(json.loads(txt)) if txt.lstrip().startswith("[") else set(txt.split())
        crowns = [c for c in crowns if c["key"] in want]
        missing_keys = want - {c["key"] for c in crowns}
        if missing_keys:
            raise ValueError(f"unknown tree keys: {sorted(missing_keys)}")
    if limit:
        crowns = sorted(crowns, key=lambda c: -c["height"])[:limit]
    lib = library.load()
    allom = allometry.params(scene.build.get("allometry", "global"))
    sources = build.scene_sources(scene)
    out = out_dir(scene, arm) if segments == "own" else out_dir(scene, arm) / "given"
    out.mkdir(parents=True, exist_ok=True)
    run = {"arm": arm, "members": int(members), "seed": int(seed), "dbh_height_m": float(dbh_height_m),
           "trunk_height_m": float(trunk_height_m), "unit": unit, "segments": segments, "surfaces": bool(surfaces),
           "crown_params": crown_params, "crown_base_rule": scene.build.get("crown_base_rule", "p5"),
           "allometry": scene.build.get("allometry", "global"), "library": lib.get("version"), "inputs": inputs}
    if given:
        run["given_dir"] = str(Path(given).resolve())
    to_ll = Transformer.from_crs(scene.crs, "EPSG:4326", always_xy=True)
    lon0, lat0 = scene.centre_lonlat()
    conv = outputs.grid_convergence(scene.crs, lon0, lat0)
    groups = {}
    for c in crowns:
        c["atlas"] = library.atlas_for(lib, None, c["form"], c["key"])
        c["crown_base_rule"] = scene.build.get("crown_base_rule", "p5")
        groups.setdefault(c["atlas"]["path"], []).append(c.get("photo_colour"))
    ref = {k: (np.median([v for v in vs if v], axis=0).tolist() if any(vs) else None) for k, vs in groups.items()}
    want_run = run_record(run)
    todo = []
    for c in crowns:
        f = out / f"{c['key']}.json"
        if f.exists():
            try:
                cached = json.loads(f.read_text())
                if (cached.get("schema") == SCHEMA and cached.get("run") == want_run
                        and cached.get("key") == c["key"] and len(cached.get("members", [])) == members
                        and (not surfaces or all((out / "surfaces" / c["key"] / f"m{m['member']:02d}.npz").is_file()
                                                 for m in cached["members"] if "scored" in m))):
                    continue
            except ValueError:
                pass
        lon, lat = to_ll.transform(c["x"] + origin[0], c["y"] + origin[1])
        opts = {"dbh_height_m": float(dbh_height_m), "trunk_height_m": float(trunk_height_m),
                "lat_deg": float(lat), "convergence_deg": float(conv)}
        todo.append((c, allom, sources, ref[c["atlas"]["path"]], run, opts, str(out)))
    log(f"[uncertainty] arm {arm}: {len(todo)} trees x {members} members")
    t0 = time.time()
    with ProcessPoolExecutor(max_workers=workers or int(scene.build.get("workers") or 4), initializer=_init_worker,
                             initargs=(str(scene.root), str(scene.data_dir) if scene.data_dir else None, arm,
                                       segments)) as ex:
        futs = [ex.submit(_one, j) for j in todo]
        for n, f in enumerate(as_completed(futs), 1):
            f.result()
            if n % 20 == 0:
                log(f"[uncertainty] {n}/{len(todo)} ({(time.time() - t0) / 60:.1f} min)")
    docs = []
    for key in sorted(c["key"] for c in crowns):
        f = out / f"{key}.json"
        d = json.loads(f.read_text())
        if d.get("schema") != SCHEMA or d.get("run") != want_run or d.get("key") != key:
            raise RuntimeError(f"unexpected uncertainty output for {key}")
        docs.append({k: d[k] for k in ("key", "members_built", "members_failed", "summary", "spread",
                                       "valid_members", "eligible")})
    rows = []
    for d in docs:
        row = {"key": d["key"], "members_built": d["members_built"], "members_failed": d["members_failed"]}
        for q, n in d["valid_members"].items():
            row[f"valid_{q}"] = n
            row[f"eligible_{q}"] = d["eligible"][q]
        for q, s in d["summary"].items():
            if q == "scored":
                for sq, ss in s.items():
                    if sq == "trunk_xy_m":
                        row.update({"scored_trunk_x": ss["centre"][0], "scored_trunk_y": ss["centre"][1],
                                    "scored_trunk_r90": ss["disc_radius_m"]["90"]})
                    elif ss.get("n"):
                        row.update({f"scored_{sq}_median": ss["median"], f"scored_{sq}_lo90": ss["bands"]["90"][0],
                                    f"scored_{sq}_hi90": ss["bands"]["90"][1]})
                continue
            if "mean" not in s:                 # geometry_limited_members: a count, not a quantity
                row[q] = s.get("n")
                continue
            row.update({f"{q}_mean": s["mean"], f"{q}_p5": s["p5"], f"{q}_p95": s["p95"], f"{q}_cv": s["cv"]})
        rows.append(row)
    with open(out / "summary.csv", "w", newline="") as fh:
        fields = sorted({k for r in rows for k in r}, key=lambda k: (k != "key", k))
        wr = csv.DictWriter(fh, fieldnames=fields or ["key", "members_built", "members_failed"])
        wr.writeheader()
        wr.writerows(rows)
    (out / "spread_gate.json").write_text(json.dumps({"arm": arm, "run": want_run, **spread_gate(docs)}, indent=1))
    return out
