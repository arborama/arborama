# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Procedural trees: space colonisation inside each tree's own airborne LiDAR envelope.

Method
------
Space colonisation after Runions, Lane and Prusinkiewicz (2007), "Modeling trees with a
space colonization algorithm", Eurographics Workshop on Natural Phenomena. A set of
attraction points fills the crown; the tree grows from its trunk in steps of D: each
attraction point pulls the nearest node within the influence distance di, each pulled node
grows one new node of length D towards the mean direction of its points (plus a little of
its own direction and a tropism), and points within the kill distance dk of any node are
removed. Growth stops when no point is left in reach.

Attraction points
  * the tree's own airborne returns (the vegetation returns of its crown, from the crowns stage
    in arborama.build and arborama.crowns), relative to the stem base: they mark where foliage was when the LiDAR was flown;
  * interior fill sampled uniformly inside the envelope (Envelope below), so branches fill
    the crown rather than only its shell.
  When the inventory height and the returns' 99th-percentile height disagree, the returns
  above the crown base are stretched to the measured height (factor in evidence).

Constraints
  stem position; total height; crown base (height - crown height); crown radius (projection
  area) as a cap on the envelope; DBH (inventory, else allometry: arborama.trees.allometry, the
  published global coefficients of Jucker et al. 2017); trunk height to the first fork;
  trunk lean angle (inventory) with its bearing from the crown's offset from the stem;
  crown lean (the envelope's band centres follow the returns); number of stems; foliage
  transparency (leaf cards are sized and thinned until the sky seen through the crown from
  the side matches it, within SKY_RANGE).

Architecture by growth form and genus (ARCH, GENUS_ARCH)
  decurrent   trunk to the first fork, then 2-6 scaffold limbs aimed at clusters of the
              attraction points (oaks, pohutukawa, puriri ...);
  leader      a central leader through most of the crown, branches anywhere along it
              (plane, birch, poplar, liquidambar);
  excurrent   conifers: a leader to the top with whorls of laterals (4-7 per whorl, the
              whorls turned by the golden angle), lower whorls more horizontal;
  kauri       a long clean bole to the crown base, then a few steep heavy limbs.
Palms use arborama.trees.palm's template (fronds fitted to height, crown height and spread);
cabbage trees (Cordyline) a branched stem with tufts of strap leaves.

Wood: pipe model (Shinozaki et al. 1964, doi:10.18960/seitai.14.3_97; area-preserving, exponent 2 as arborama.trees.radii) from
the tips down, scaled so the stem(s) at 1.4 m match the DBH, a gentle taper and butt flare
below the first fork; tapered tubes (arborama.trees.mesh). Bark by genus (arborama.trees.barklib). Leaves:
cards from the genus or growth-form atlas (stage 1 leaf library), tinted by the tree's own
crown colour in the orthophoto relative to the median of the trees sharing that atlas,
placed along the last metre of every twig in a golden-angle spiral with jitter, thinned in
the shaded interior (openness rays as arborama.trees.foliage) and shaded in three levels.

Everything is seeded by the tree key, so a tree rebuilds identically.

Output: GLB with the wood mesh (material 'bark') and EXT_mesh_gpu_instancing leaf cards
(materials foliage_shade0..2), skeleton.json in the tree's own frame, stats.json, evidence.json (part by part: measured /
estimated / guessed, basis, errors).
"""
from __future__ import annotations

import json
import math
import os
import time
import zlib
from dataclasses import dataclass, field

import numpy as np
from PIL import Image
from scipy.spatial import cKDTree

from . import allometry, crown as crown_mod, foliage, mesh as mesh_mod, metrics, palm, skeleton as skel_mod, textures

GOLDEN = math.radians(137.508)
PIPE_EXPONENT = 2.0
SCHEMA_EVIDENCE = "arborama.tree-evidence/1"
FRAME = "x east, y north, z up; origin stem base on ground"

# Growth-model settings per architecture (and per genus below): guesses, not fitted to any data.
ARCH = {
    "decurrent": {"tropism": 0.10, "inertia": 0.35, "elev": (20.0, 70.0)},
    "leader": {"tropism": 0.14, "inertia": 0.40, "elev": (30.0, 75.0), "leader_top": 0.78},
    "excurrent": {"tropism": -0.08, "inertia": 0.65, "per_whorl": (4, 6), "angle_low": 100.0, "angle_high": 55.0,
                  "leader_top": 0.97},
    "kauri": {"tropism": 0.16, "inertia": 0.40, "elev": (35.0, 72.0)},
    "fastigiate": {"tropism": 0.45, "inertia": 0.45, "elev": (62.0, 85.0), "leader_top": 0.85},
}
GENUS_ARCH = {
    "Araucaria": ("excurrent", {"per_whorl": (5, 7), "angle_low": 95.0, "angle_high": 78.0, "tiers": True,
                                "whorl_m": (1.0, 2.2)}),
    "Sequoia": ("excurrent", {"angle_low": 105.0, "angle_high": 70.0}),
    "Sequoiadendron": ("excurrent", {}), "Metasequoia": ("excurrent", {}), "Taxodium": ("excurrent", {}),
    "Cupressus": ("excurrent", {"angle_low": 70.0, "angle_high": 35.0}), "Cedrus": ("excurrent", {}),
    "Abies": ("excurrent", {}), "Picea": ("excurrent", {}), "Larix": ("excurrent", {}),
    "Dacrycarpus": ("excurrent", {"angle_low": 80.0, "angle_high": 45.0}),
    "Dacrydium": ("excurrent", {"angle_low": 95.0, "angle_high": 60.0}),
    "Pinus": ("decurrent", {"elev": (15.0, 60.0)}), "Podocarpus": ("decurrent", {}),
    "Agathis": ("kauri", {}),
    "Platanus": ("leader", {}), "Betula": ("leader", {"tropism": 0.05}), "Liquidambar": ("leader", {}),
    "Liriodendron": ("leader", {}), "Alnus": ("leader", {}), "Populus": ("leader", {"tropism": 0.25}),
    "Quercus": ("decurrent", {"elev": (12.0, 55.0), "tropism": 0.06}),
    "Metrosideros": ("decurrent", {"elev": (10.0, 50.0), "tropism": 0.05}),
    "Ficus": ("decurrent", {"elev": (10.0, 45.0)}), "Ulmus": ("decurrent", {"elev": (35.0, 75.0)}),
    "Prunus": ("decurrent", {"elev": (35.0, 70.0)}), "Melaleuca": ("decurrent", {"elev": (40.0, 80.0)}),
}
FORM_ARCH = {"conifer": "excurrent", "kauri": "kauri"}
PALM_GENERA = {
    # frond length range and prior: a guess, not fitted to any data
    "Phoenix": {"fronds": 90, "length": (4.0, 6.0), "prior": 5.0, "width": 0.85, "bark": "diamond",
                "stem_colour": (0.50, 0.44, 0.37), "pineapple": True, "r0": 0.42},
    "Rhopalostylis": {"fronds": 11, "length": (1.8, 3.4), "prior": 2.7, "width": 0.95, "bark": "ringed",
                      "stem_colour": (0.50, 0.52, 0.46), "crownshaft": (0.42, 0.50, 0.33), "r0": 0.13},
    "Howea": {"fronds": 14, "length": (2.0, 3.6), "prior": 2.8, "width": 0.9, "bark": "ringed",
              "stem_colour": (0.48, 0.47, 0.42), "r0": 0.15},
    "Cocos": {"fronds": 18, "length": (2.5, 4.6), "prior": 3.6, "width": 0.85, "bark": "ringed",
              "stem_colour": (0.55, 0.53, 0.48), "r0": 0.2},
    "Syagrus": {"fronds": 18, "length": (2.5, 4.6), "prior": 3.6, "width": 0.85, "bark": "ringed",
                "stem_colour": (0.55, 0.53, 0.48), "r0": 0.2},
    "Archontophoenix": {"fronds": 12, "length": (2.0, 3.6), "prior": 2.8, "width": 0.9, "bark": "ringed",
                        "stem_colour": (0.55, 0.54, 0.50), "crownshaft": (0.40, 0.48, 0.30), "r0": 0.14},
    "Trachycarpus": {"fronds": 24, "length": (0.9, 1.8), "prior": 1.3, "width": 1.0, "bark": "fibrous",
                     "stem_colour": (0.33, 0.26, 0.20), "r0": 0.12},
    "Washingtonia": {"fronds": 30, "length": (1.4, 2.6), "prior": 2.0, "width": 1.1, "bark": "fibrous",
                     "stem_colour": (0.45, 0.40, 0.34), "r0": 0.3},
    "_generic": {"fronds": 30, "length": (2.5, 5.0), "prior": 3.8, "width": 0.85, "bark": "diamond",
                 "stem_colour": (0.50, 0.45, 0.38), "r0": 0.3},
}
CABBAGE_GENERA = {"Cordyline", "Dracaena", "Yucca"}
CABBAGE_BRANCH_MIN_RADIUS_M = 0.04
# inventory fields a tree record may carry (any subset); names are Arborama's own, see docs/inventory.md
INVENTORY_FIELDS = ("height_m", "dbh_cm", "crown_height_m", "crown_diameter_m", "trunk_height_m", "trunk_lean_deg",
                    "crown_lean_deg", "stems", "transparency_pct")
# sky-through target range for the card tuning: a guess at how much sky shows through a crown
# seen from the side, not fitted to any data
SKY_RANGE = (0.1, 0.35)
# what the pass/fail checks of a procedural tree can and cannot show
CHECK_REFERENCE = ("envelope_iou_top, crown_radius_sectors, outline_iou and height_error_m compare the model with "
                   "the same airborne returns (or envelope) it was grown into: they show the build kept to its "
                   "inputs, not that the tree looks real. Realism is judged by eye against photos and the "
                   "orthophoto.")


def seed_of(key: str) -> int:
    return zlib.crc32(key.encode()) & 0x7FFFFFFF


def _unit(v):
    v = np.asarray(v, float)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    return v / np.maximum(n, 1e-12)


# ------------------------------------------------------------------ spec

@dataclass
class Spec:
    key: str
    cls: str
    form: str
    genus: str | None
    species: str | None
    name: str
    height: float
    crown_base: float
    crown_radius: float
    dbh: float
    trunk_height: float
    trunk_lean_deg: float
    lean_bearing_deg: float
    crown_lean_deg: float | None
    stems: int
    transparency: float
    pts: np.ndarray                      # airborne returns, stem-base frame (z above the stem's ground)
    seed: int
    basis: dict = field(default_factory=dict)       # field -> {"status", "basis", ...}
    outline: np.ndarray | None = None               # crown outline, stem-base frame
    photo_colour: list | None = None                # orthophoto lit crown colour, sRGB
    tint_ref: list | None = None                    # median photo colour of the atlas group
    atlas_path: str | None = None
    atlas_evidence: str = "guessed"             # the leaf texture: own photos / same genus / other genera
    atlas_colour_evidence: str = "guessed"      # the atlas's own colour, before any ortho tint
    atlas_basis: str = ""
    height_air: float | None = None
    stretch: float = 1.0
    inventory: dict = field(default_factory=dict)
    sources: dict = field(default_factory=dict)
    atlas_meta: dict = field(default_factory=dict)
    # the estimators' own values (height, crown_base, crown_radius in m, dbh in m), before the geometry's limits:
    # height, crown_base and crown_radius above are the values the geometry is built with (GEOMETRY_LIMITS), which
    # differ from these only where a limit applies (each such part's evidence carries built_value and built_limit)
    estimates: dict = field(default_factory=dict)


def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _p(status, basis, **kw):
    return {"status": status, "basis": basis, **kw}


# The geometry's physical limits. The envelope, growth model and stem need a tree at least 2 m tall, a crown at
# least 0.6 m in radius and a crown base between 0.3 m and 0.8 of the height; a stem diameter from an inventory record
# outside 5 cm to 3 m is taken as a recording error. These limits shape the built model only: the estimate stays
# the part's evidence value (and the value `arborama uncertainty` scores, docs/calibration/PREREGISTRATION.md,
# section 3), and the evidence records the built value and why. A stem diameter from allometry has no limit: the
# pipe model builds a stem of any diameter, and the scored DBH is read from that stem.
GEOMETRY_LIMITS = {"height_min_m": 2.0, "crown_radius_min_m": 0.6, "crown_base_min_m": 0.3,
                   "crown_base_max_share": 0.8, "inventory_dbh_m": (0.05, 3.0)}


def _built(B: dict, part: str, est: float, built: float, why: str) -> float:
    """Record in the part's evidence that the geometry is built with a limited value (the estimate stays 'value')."""
    if abs(built - est) > 1e-12:
        B[part]["built_value"] = round(float(built), 3)
        B[part]["built_limit"] = why
    return float(built)


def make_spec(entry: dict, pts_world: np.ndarray, inv: dict | None, allom: dict, out_root: str | None = None,
              outline_world: np.ndarray | None = None, tint_ref=None, sources: dict | None = None) -> Spec:
    """Spec from a manifest entry, the tree's airborne returns (scene frame, absolute z), an optional
    inventory record (INVENTORY_FIELDS, any subset; None for a crown found in the LiDAR alone) and the
    allometry parameters (arborama.trees.allometry). `sources` names the LiDAR survey and the inventory
    for the evidence text, e.g. {"lidar": "LINZ Wellington City 2019-20 airborne LiDAR",
    "inventory": "City tree register 2024"}."""
    key = entry["key"]
    seed = seed_of(key)
    # the guessed trunk lean is drawn from the tree's own key, not the growth model's: `arborama uncertainty` gives
    # each member a growth key of its own ("tree_key" keeps the tree's), and arm G holds trunk position fixed while
    # it redraws only the growth-model seed, leaf texture, DBH residual and guessed foliage density
    # (docs/calibration/PREREGISTRATION.md, section 5)
    rng = np.random.default_rng(seed_of(entry.get("tree_key") or key))
    src = {"lidar": "airborne LiDAR", "inventory": "inventory record", **(sources or {})}
    lidar = src["lidar"]
    base = np.array([entry["x"], entry["y"], entry["z"]], float)
    pts = (np.asarray(pts_world, float) - base) if len(pts_world) else np.zeros((0, 3))
    inv = {k: v for k, v in dict(inv or {}).items() if _num(v) is not None}
    form = entry.get("form") or "unknown"
    B = {}
    n_pts = len(pts)
    B["position"] = (_p("measured", f"{src['inventory']}: stem position")
                     if entry.get("position_source") == "inventory" else
                     _p("estimated", entry.get("position_basis") or
                        "crown seed (highest point of the crown in the canopy height model); "
                        "the real stem may stand elsewhere under the crown"))
    # heights relative to the stem's ground
    good = pts[pts[:, 2] > 0.5] if n_pts else pts
    h_air = float(np.percentile(good[:, 2], 99)) if len(good) >= 20 else None
    H_inv = _num(inv.get("height_m"))
    if H_inv:
        H = H_inv
        B["height"] = _p("measured", f"{src['inventory']}: total height", value=H,
                         airborne_p99_m=None if h_air is None else round(h_air, 2))
    elif h_air:
        H = h_air
        B["height"] = _p("measured", f"{lidar}, 99th percentile of the tree's {len(good)} returns "
                                     "above the stem's ground", value=round(H, 2), crown_height_m=entry.get("height"))
    else:
        # fewer than 20 usable returns: the height is guessed (docs/calibration/PREREGISTRATION.md, section 3:
        # "measured (guessed if fewer than 20 usable returns)"), whatever stands in for it
        H = float(entry.get("height") or 8.0)
        B["height"] = _p("guessed", (f"only {len(good)} usable returns (fewer than 20): the crown's height in the "
                                     "canopy height model" if entry.get("height") else
                                     f"only {len(good)} usable returns (fewer than 20) and no height on record: 8 m"),
                         value=H)
    # crown radius
    cd = _num(inv.get("crown_diameter_m"))
    R = cd / 2 if cd else _num(entry.get("crown_radius"))
    if cd:
        B["crown_radius"] = _p("measured", f"{src['inventory']}: crown diameter", value=round(R, 2))
    elif R:
        B["crown_radius"] = _p("measured", "crown outline area in the canopy height model (circle of equal area)",
                               value=round(R, 2))
    elif n_pts >= 1:
        # section 3: "CHM crown outline (circle of equal area), else the 95th percentile radius of returns ...
        # (guessed fallback when there is neither outline nor returns: a quarter of the height)"
        R = float(np.percentile(np.hypot(pts[:, 0], pts[:, 1]), 95))
        B["crown_radius"] = _p("measured", "95th percentile radius of the tree's airborne returns", value=round(R, 2))
    else:
        R = 0.25 * H
        B["crown_radius"] = _p("guessed", "a quarter of the height", value=round(R, 2))
    R = float(R)
    grp = allometry.group_of(form)
    gp = allom.get(grp) or allometry.DEFAULTS[grp]
    # crown base
    ch = _num(inv.get("crown_height_m"))
    if ch is not None and 0 < ch <= H:
        cb = H - ch
        B["crown_base"] = _p("measured", f"{src['inventory']}: total height minus crown height", value=round(cb, 2))
    elif n_pts >= 40 and (pts[:, 2] > 1.0).any():
        # section 3: "5th percentile height of returns above 1 m; growth-form default if fewer than 40 returns",
        # labelled "estimated, or guessed when returns are sparse". With 40 or more returns the percentile is taken
        # however few lie above 1 m.
        low = pts[pts[:, 2] > 1.0]
        lowest = entry.get("crown_base_rule") == "lowest"
        cb = float(low[:, 2].min()) if lowest else float(np.percentile(low[:, 2], 5))
        B["crown_base"] = _p("estimated", ("lowest" if lowest else "5th percentile") +
                             f" height of the tree's {len(low)} {lidar} returns above 1 m",
                             value=round(cb, 2))
    else:
        # fewer than 40 returns (or, with 40 or more, none above 1 m, where no percentile exists): the default
        cb = gp["crown_base_share"] * H
        why = (f"only {n_pts} returns (fewer than 40)" if n_pts < 40 else
               f"none of the tree's {n_pts} returns lies more than 1 m above the stem's ground")
        B["crown_base"] = _p("guessed", f"{why}: default crown base share for {grp} trees "
                                        f"({gp['crown_base_share']:.2f} of the height; "
                                        f"{gp.get('crown_base_source', 'default')})", value=round(cb, 2))
    cb = float(cb)
    # DBH
    dbh_cm = _num(inv.get("dbh_cm"))
    if dbh_cm:
        dbh = dbh_cm / 100
        B["dbh"] = _p("measured", f"{src['inventory']}: DBH", value=dbh)
    else:
        # from the estimated height and crown diameter (section 5: "DBH follows from the member's height and crown
        # diameter"), not from the geometry's limited values
        dbh = allometry.dbh_cm(allom, form, H, 2 * R) / 100
        B["dbh"] = _p("estimated", f"allometry D = a (H x CD)^b exp(s^2/2), {gp.get('source')}",
                      value=round(dbh, 3), group=grp)
    dbh = float(dbh)
    est = {"height": float(H), "crown_base": cb, "crown_radius": R, "dbh": dbh}
    # the geometry's limits (GEOMETRY_LIMITS): the built values; the estimates above stay the evidence values
    L = GEOMETRY_LIMITS
    H = _built(B, "height", H, max(H, L["height_min_m"]),
               f"the geometry needs a tree at least {L['height_min_m']:g} m tall; the estimate is the value")
    R = _built(B, "crown_radius", R, max(R, L["crown_radius_min_m"]),
               f"the geometry needs a crown radius of at least {L['crown_radius_min_m']:g} m; "
               "the estimate is the value")
    cb = _built(B, "crown_base", cb, float(np.clip(cb, L["crown_base_min_m"], L["crown_base_max_share"] * H)),
                f"the geometry needs a crown base between {L['crown_base_min_m']:g} m and "
                f"{L['crown_base_max_share']:g} of the built height ({H:.2f} m); the estimate is the value")
    if B["dbh"]["status"] == "measured":
        lo, hi = L["inventory_dbh_m"]
        dbh = _built(B, "dbh", dbh, float(np.clip(dbh, lo, hi)),
                     f"a recorded stem diameter outside {lo * 100:g} cm to {hi:g} m is taken as a recording error: "
                     f"the stem is built at the limit")
    # trunk height to the first fork
    th = _num(inv.get("trunk_height_m"))
    if th:
        B["trunk_height"] = _p("measured", f"{src['inventory']}: trunk height", value=th)
    else:
        th = gp["trunk_share_of_base"] * cb
        B["trunk_height"] = _p("guessed", f"default trunk height share of the crown base for {grp} trees "
                                          f"({gp['trunk_share_of_base']:.2f})", value=round(th, 2))
    th = float(np.clip(th, 0.4, max(0.5, 0.85 * H)))
    # stems
    st = _num(inv.get("stems"))
    stems = int(st) if st and st >= 1 else 1
    B["stems"] = (_p("measured", src["inventory"], value=stems) if st else
                  _p("guessed", "one stem (no record)", value=1))
    # lean: angle from the inventory, bearing from the crown's offset from the stem
    off = np.median(good[:, :2], axis=0) if len(good) >= 20 else np.zeros(2)
    off_m = float(np.hypot(*off))
    lean = _num(inv.get("trunk_lean_deg"))
    if off_m >= 0.3:
        bearing = float(np.degrees(np.arctan2(off[0], off[1])) % 360)
        bbasis = f"bearing of the crown's offset from the stem in the airborne returns ({off_m:.2f} m)"
        bstat = "estimated"
    else:
        bearing = float(rng.uniform(0, 360))
        bbasis = "crown centred over the stem: bearing random"
        bstat = "guessed"
    if lean is not None:
        B["trunk_lean"] = _p("measured", f"{src['inventory']}: trunk lean angle", value=lean,
                             bearing_deg=round(bearing, 1), bearing_status=bstat, bearing_basis=bbasis)
    elif entry.get("position_source") != "inventory" and off_m >= 0.3:
        lean = float(min(10.0, np.degrees(np.arctan2(off_m, max(cb, 1.0)))))
        B["trunk_lean"] = _p("estimated", "towards the crown's centre at the crown base, at most 10 degrees "
                                          "(the stem position is the crown seed)", value=round(lean, 1),
                             bearing_deg=round(bearing, 1), bearing_status=bstat, bearing_basis=bbasis)
    else:
        lean = float(rng.uniform(0, 3))
        B["trunk_lean"] = _p("guessed", "no lean on record: 0-3 degrees", value=round(lean, 1),
                             bearing_deg=round(bearing, 1), bearing_status=bstat, bearing_basis=bbasis)
    lean = float(np.clip(lean, 0, 30))
    cl = _num(inv.get("crown_lean_deg"))
    B["crown_lean"] = (_p("measured", f"{src['inventory']}: crown lean; the envelope's band centres follow the "
                                      "airborne returns", value=cl) if cl is not None else
                       _p("measured" if n_pts >= 40 else "guessed",
                          "the envelope's band centres follow the airborne returns" if n_pts >= 40 else
                          "no returns: crown centred over the stem"))
    # transparency (sky seen through the crown from the side)
    tr = _num(inv.get("transparency_pct"))
    if tr is not None:
        sky = tr / 100
        B["transparency"] = _p("measured", f"{src['inventory']}: foliage transparency", value=round(sky, 3))
    else:
        sky = gp["transparency"]
        B["transparency"] = _p("guessed", f"default foliage transparency for {grp} trees "
                                          f"({gp.get('transparency_source', 'default')})", value=round(sky, 3))
    # stretch the returns above the crown base to the measured height
    stretch = 1.0
    if h_air and H_inv and abs(h_air - H) > 0.3 and h_air > cb + 1:
        stretch = float(np.clip((H - cb) / (h_air - cb), 0.6, 1.6))
        m = pts[:, 2] > cb
        pts = pts.copy()
        pts[m, 2] = cb + (pts[m, 2] - cb) * stretch
    B["envelope"] = (_p("measured", f"{lidar}: {n_pts} returns owned by this tree"
                                    + (f"; heights above the crown base scaled x{stretch:.2f} to the measured height"
                                       if stretch != 1.0 else ""), returns=n_pts, stretch=round(stretch, 3))
                     if n_pts >= 25 else
                     _p("guessed", f"only {n_pts} airborne returns: envelope from the height, crown "
                                   "base and spread and a growth-form shape", returns=n_pts))
    outline = None
    if outline_world is not None:
        outline = np.asarray(outline_world, float) - base[:2]
    atlas = entry.get("atlas") or {}
    ap = atlas.get("path") or (os.path.join(out_root, atlas["file"]) if out_root and atlas.get("file") else None)
    return Spec(key=key, cls=entry.get("class", ""), form=form, genus=entry.get("genus"),
                species=entry.get("species"), name=entry.get("name") or "", height=float(H), crown_base=cb,
                crown_radius=R, dbh=dbh, trunk_height=th, trunk_lean_deg=lean, lean_bearing_deg=bearing,
                crown_lean_deg=cl, stems=stems, transparency=float(sky), pts=pts, seed=seed, basis=B,
                outline=outline, photo_colour=entry.get("photo_colour"), tint_ref=tint_ref, atlas_path=ap,
                atlas_evidence=atlas.get("texture_evidence") or atlas.get("evidence", "guessed"),
                atlas_colour_evidence=atlas.get("colour_evidence") or atlas.get("evidence", "guessed"),
                atlas_basis=atlas.get("basis", ""),
                height_air=h_air, stretch=stretch, inventory=inv, sources=src, atlas_meta=dict(atlas), estimates=est)


def arch_for(spec: Spec) -> tuple[str, dict]:
    name, over = GENUS_ARCH.get(spec.genus or "", (FORM_ARCH.get(spec.form, "decurrent"), {}))
    p = dict(ARCH[name])
    p.update(over)
    return name, p


# ------------------------------------------------------------------ envelope

def profile(t: np.ndarray, form: str) -> np.ndarray:
    """Relative crown radius from the crown base (t=0) to the top (t=1) by growth form,
    used where the returns are too sparse to give the radius."""
    t = np.clip(t, 0, 1)
    if form == "conifer":
        return np.clip(1.0 - 0.85 * t ** 1.1, 0.1, 1)
    if form == "kauri":
        return np.clip(np.sin(np.pi * (0.25 + 0.75 * t)) ** 0.5, 0.15, 1)
    return np.clip(np.sin(np.pi * (0.12 + 0.88 * t)) ** 0.6, 0.12, 1)


ENVELOPE_CLASSES = ("profile", "blended", "measured")     # Envelope.cls codes 0, 1, 2


class Envelope:
    """Crown envelope as a radius per height band and compass sector around each band's
    centre. Bands with enough returns take the returns' 95th-percentile radius per sector
    (gaps filled round the circle); sparse bands blend towards a growth-form profile scaled
    to the sector's widest measured radius. Radii are capped at r_cap.

    `cls` records where each band-sector's radius came from (ENVELOPE_CLASSES), before the
    smoothing between neighbours: 'measured' when the sector has its own radius (3 or more
    returns) in a band of 20 or more returns; 'blended' when the band has fewer than 20
    returns (blended towards the profile with weight count / 20) or the sector was filled by
    circular interpolation between measured sectors; 'profile' when fewer than 3 of the
    band's sectors have their own radius (the band then takes the growth-form profile)."""

    def __init__(self, pts: np.ndarray, height: float, crown_base: float, r_cap: float, form: str,
                 crown_radius: float, n_sec: int = 16, min_band_pts: int = 12):
        self.H = float(height)
        self.cb = float(min(crown_base, height - 0.5))
        span = self.H - self.cb
        nb = int(np.clip(round(span / max(0.6, span / 14)), 3, 24))
        self.nb, self.ns = nb, n_sec
        self.dz = span / nb
        P = pts[(pts[:, 2] >= self.cb - 0.25) & (pts[:, 2] <= self.H + 0.25)] if len(pts) else np.zeros((0, 3))
        b = np.clip(((P[:, 2] - self.cb) / self.dz).astype(int), 0, nb - 1)
        cnt = np.bincount(b, minlength=nb)
        cen = np.full((nb, 2), np.nan)
        for k in range(nb):
            if cnt[k] >= min_band_pts:
                cen[k] = np.median(P[b == k, :2], axis=0)
        ok = np.isfinite(cen[:, 0])
        zc = np.arange(nb)
        if ok.any():
            for a in range(2):
                cen[:, a] = np.interp(zc, zc[ok], cen[ok, a])
            if nb >= 3:
                c2 = cen.copy()
                c2[1:-1] = (cen[:-2] + cen[1:-1] + cen[2:]) / 3
                cen = c2
            lim = 0.6 * r_cap
            nrm = np.hypot(*cen.T)
            cen *= np.minimum(1, lim / np.maximum(nrm, 1e-9))[:, None]
        else:
            cen[:] = 0
        self.cen = cen
        self.measured_bands = int(ok.sum())
        rel = P[:, :2] - cen[b]
        rad = np.hypot(*rel.T)
        sec = ((np.arctan2(rel[:, 0], rel[:, 1]) % (2 * np.pi)) / (2 * np.pi) * n_sec).astype(int) % n_sec
        r = np.full((nb, n_sec), np.nan)
        self.r_measured = r                      # p95 radius where >= 3 returns (NaN elsewhere)
        for k in range(nb):
            mk = b == k
            if mk.sum() < 3:
                continue
            for s in range(n_sec):
                m = mk & (sec == s)
                if m.sum() >= 3:
                    r[k, s] = np.percentile(rad[m], 95)
        # widest measured radius per sector (filled round the circle), else the crown radius
        Rs = np.nanmax(np.where(np.isfinite(r), r, -1), axis=0)
        Rs[Rs <= 0] = np.nan
        Rs = _circ_fill(Rs, fallback=min(crown_radius, r_cap))
        t = (np.arange(nb) + 0.5) / nb
        templ = profile(t, form)[:, None] * Rs[None, :]
        rf = np.empty_like(r)
        cls = np.zeros((nb, n_sec), np.int8)                # 0 profile, 1 blended, 2 measured
        for k in range(nb):
            own = np.isfinite(r[k])
            if own.sum() >= 3:
                rf[k] = _circ_fill(r[k], fallback=np.nan)
                cls[k] = np.where(own & (cnt[k] >= 20), 2, 1)
            else:
                rf[k] = templ[k]
        self.cls = cls
        w = np.clip(cnt / 20.0, 0, 1)[:, None]
        rf = np.where(np.isfinite(rf), rf, templ)
        rr = w * rf + (1 - w) * np.maximum(rf, templ * 0.75)
        rr = np.clip(rr, 0.25, r_cap)
        rr = (rr + np.roll(rr, 1, axis=1) + np.roll(rr, -1, axis=1)) / 3
        if nb >= 3:
            r2 = rr.copy()
            r2[1:-1] = 0.25 * rr[:-2] + 0.5 * rr[1:-1] + 0.25 * rr[2:]
            rr = r2
        rr[-1] = np.minimum(rr[-1], 0.7 * rr[-2]) if nb >= 2 else rr[-1]
        if form == "conifer" and nb >= 3:
            # conical crowns: per sector the radius does not grow again above its widest
            # band, and the centre line is a straight lean (least squares), not a wiggle
            kmax = np.argmax(rr, axis=0)
            for s_ in range(n_sec):
                k0 = kmax[s_]
                rr[k0:, s_] = np.minimum.accumulate(rr[k0:, s_])
            zz = np.arange(nb)
            for a in range(2):
                p = np.polyfit(zz, cen[:, a], 1)
                cen[:, a] = np.polyval(p, zz)
            self.cen = cen
        self.r = rr
        self.band_points = cnt

    def _coords(self, P):
        u = np.clip((P[:, 2] - self.cb) / self.dz - 0.5, 0, self.nb - 1)
        k0 = np.floor(u).astype(int)
        k1 = np.minimum(k0 + 1, self.nb - 1)
        fu = u - k0
        c = self.cen[k0] * (1 - fu)[:, None] + self.cen[k1] * fu[:, None]
        rel = P[:, :2] - c
        rad = np.hypot(*rel.T)
        v = (np.arctan2(rel[:, 0], rel[:, 1]) % (2 * np.pi)) / (2 * np.pi) * self.ns - 0.5
        s0 = np.floor(v).astype(int) % self.ns
        s1 = (s0 + 1) % self.ns
        fv = v - np.floor(v)
        rl = ((self.r[k0, s0] * (1 - fv) + self.r[k0, s1] * fv) * (1 - fu)
              + (self.r[k1, s0] * (1 - fv) + self.r[k1, s1] * fv) * fu)
        return rad, rl

    def cell_of(self, P: np.ndarray):
        """(band, sector, in_span) of points P (stem-base frame): the band-sector each point lies in, sectors
        numbered clockwise from grid north about the band's centre, as the returns were binned. in_span is False
        below the crown base or above the top (band clamped)."""
        P = np.asarray(P, float).reshape(-1, 3)
        k = np.clip(np.floor((P[:, 2] - self.cb) / self.dz).astype(int), 0, self.nb - 1)
        rel = P[:, :2] - self.cen[k]
        s = ((np.arctan2(rel[:, 0], rel[:, 1]) % (2 * np.pi)) / (2 * np.pi) * self.ns).astype(int) % self.ns
        return k, s, (P[:, 2] >= self.cb) & (P[:, 2] <= self.H)

    def info(self) -> dict:
        """The envelope's geometry and band-sector classes, for scoring outside Arborama."""
        return {"crown_base_m": round(float(self.cb), 6), "top_m": round(float(self.H), 6),
                "band_m": round(float(self.dz), 6), "bands": int(self.nb),
                "sectors": int(self.ns), "centres_m": np.round(self.cen, 4).tolist(),
                "radius_m": np.round(self.r, 4).tolist(),
                "class": ["".join(ENVELOPE_CLASSES[c][0] for c in row) for row in self.cls]}

    def inside(self, P: np.ndarray, margin: float = 0.0) -> np.ndarray:
        if len(P) == 0:
            return np.zeros(0, bool)
        rad, rl = self._coords(P)
        return (rad <= rl + margin) & (P[:, 2] >= self.cb) & (P[:, 2] <= self.H)

    def depth(self, P: np.ndarray) -> np.ndarray:
        """Horizontal depth inside the envelope (m; negative outside)."""
        rad, rl = self._coords(P)
        return rl - rad

    def volume(self) -> float:
        return float(self.dz * 0.5 * (self.r ** 2).sum() * 2 * np.pi / self.ns)

    def sample(self, n: int, rng) -> np.ndarray:
        rmax = float(self.r.max())
        lo = np.r_[self.cen.min(0) - rmax, self.cb]
        hi = np.r_[self.cen.max(0) + rmax, self.H]
        out, got = [], 0
        for _ in range(60):
            m = max(1000, int((n - got) * 2.5))
            Q = lo + rng.random((m, 3)) * (hi - lo)
            Q = Q[self.inside(Q)]
            out.append(Q)
            got += len(Q)
            if got >= n:
                break
        Q = np.vstack(out) if out else np.zeros((0, 3))
        return Q[:n]


def _circ_fill(v: np.ndarray, fallback) -> np.ndarray:
    v = np.asarray(v, float)
    ok = np.isfinite(v)
    n = len(v)
    if ok.sum() == 0:
        return np.full(n, fallback, float)
    if ok.sum() == 1:
        return np.full(n, v[ok][0])
    a = np.arange(n)
    xp = np.r_[a[ok] - n, a[ok], a[ok] + n]
    fp = np.r_[v[ok], v[ok], v[ok]]
    return np.interp(a, xp, fp)


# ------------------------------------------------------------------ space colonisation

@dataclass
class Grown:
    pos: np.ndarray
    parent: np.ndarray
    built: np.ndarray        # node was laid out before growth (trunk, leader, stubs)
    info: dict


def colonise(pos, parent, growable, attract: np.ndarray, D: float, di: float, dk: float, rng,
             tropism=(0.0, 0.0, 0.0), inertia: float = 0.35, jitter: float = 0.06, max_iter: int = 700,
             max_nodes: int = 80000, max_children: int = 4, escalate: int = 3, direction=None,
             early_tropism: float = 0.0, early_iters: int = 20) -> Grown:
    """Runions et al. (2007) space colonisation from an initial node set.

    pos (n,3), parent (n,) with parent[i] < i, growable (n,) bool: nodes that may sprout.
    Returns all nodes (initial first) and info."""
    n = len(pos)
    P = np.zeros((max_nodes, 3))
    P[:n] = pos
    par = np.full(max_nodes, -1, int)
    par[:n] = parent
    dirn = np.zeros((max_nodes, 3))
    dirn[:, 2] = 1
    if direction is not None:
        dirn[:n] = direction
    else:
        for i in range(1, n):
            dirn[i] = _unit(P[i] - P[par[i]])
    grow = np.zeros(max_nodes, bool)
    grow[:n] = growable
    nchild = np.zeros(max_nodes, int)
    np.add.at(nchild, par[1:n][par[1:n] >= 0], 1)
    A = np.asarray(attract, float)
    alive = np.ones(len(A), bool)
    if len(A) == 0:
        return Grown(P[:n].copy(), par[:n].copy(), np.ones(n, bool),
                     {"attractors": 0, "attractors_reached_share": 0.0, "iterations": 0, "nodes": int(n),
                      "grown_nodes": 0, "influence_m": round(di, 3), "influence_escalations": 0,
                      "kill_m": round(dk, 3), "step_m": round(D, 3)})
    d, _ = cKDTree(P[:n]).query(A, distance_upper_bound=dk)
    alive &= ~(d < dk)
    trop = np.asarray(tropism, float)
    best = np.full(len(A), -1)
    best_d = np.full(len(A), np.inf)

    def reassign(radius):
        gi = np.flatnonzero(grow[:n_now[0]])
        best[:] = -1
        best_d[:] = np.inf
        if len(gi) == 0:
            return
        idx = np.flatnonzero(alive)
        dd, jj = cKDTree(P[gi]).query(A[idx], distance_upper_bound=radius)
        ok = np.isfinite(dd)
        best[idx[ok]] = gi[jj[ok]]
        best_d[idx[ok]] = dd[ok]

    n_now = [n]
    reassign(di)
    it = 0
    esc = 0
    di_used = di
    for it in range(max_iter):
        act = alive & (best >= 0)
        if not act.any():
            # nothing in reach: widen the influence radius (up to `escalate` times in all)
            # until some attractor is in reach; a shallow crown high above the scaffolds
            # needs more than one step
            found = False
            while alive.sum() > 0.03 * len(A) and esc < escalate:
                esc += 1
                di_used *= 1.6
                reassign(di_used)
                if (alive & (best >= 0)).any():
                    found = True
                    break
            if found:
                continue
            break
        nodes = best[act]
        vec = _unit(A[act] - P[nodes])
        uniq, inv = np.unique(nodes, return_inverse=True)
        S = np.zeros((len(uniq), 3))
        np.add.at(S, inv, vec)
        cnt = np.bincount(inv)
        Sn = np.linalg.norm(S, axis=1)
        mean = np.where((Sn / cnt > 0.15)[:, None], S / np.maximum(Sn, 1e-9)[:, None], dirn[uniq])
        # early growth (the future thick limbs) rises more: heavy limbs are rarely level
        tr_it = trop + np.array([0, 0, early_tropism * max(0.0, 1 - it / early_iters)])
        dvec = mean + inertia * dirn[uniq] + tr_it + rng.normal(0, jitter, (len(uniq), 3))
        dvec = _unit(dvec)
        k = len(uniq)
        if n_now[0] + k > max_nodes:
            break
        new = P[uniq] + D * dvec
        ids = np.arange(n_now[0], n_now[0] + k)
        P[ids] = new
        par[ids] = uniq
        dirn[ids] = dvec
        grow[ids] = True
        nchild[uniq] += 1
        full = uniq[nchild[uniq] >= max_children]
        n_now[0] += k
        if len(full):
            grow[full] = False
            stale = np.isin(best, full)
            best[stale] = -1
            best_d[stale] = np.inf
        idx = np.flatnonzero(alive)
        dd, jj = cKDTree(new).query(A[idx], distance_upper_bound=max(di_used, dk))
        kill = dd < dk
        alive[idx[kill]] = False
        upd = (dd < best_d[idx]) & (dd < di_used) & ~kill
        best[idx[upd]] = ids[jj[upd]]
        best_d[idx[upd]] = dd[upd]
        best[~alive] = -1
        if it % 25 == 24:
            reassign(di_used)
    m = n_now[0]
    built = np.zeros(m, bool)
    built[:n] = True
    info = {"attractors": int(len(A)), "attractors_reached_share": round(float(1 - alive.mean()), 4),
            "iterations": int(it + 1), "nodes": int(m), "grown_nodes": int(m - n), "influence_m": round(di_used, 3),
            "influence_escalations": esc, "kill_m": round(dk, 3), "step_m": round(D, 3)}
    return Grown(P[:m].copy(), par[:m].copy(), built, info)


def _kmeans_dirs(U: np.ndarray, k: int, rng, iters: int = 12) -> np.ndarray:
    """k mean directions of unit vectors (spherical k-means)."""
    k = max(1, min(k, len(U)))
    C = U[rng.choice(len(U), k, replace=False)]
    for _ in range(iters):
        lab = np.argmax(U @ C.T, axis=1)
        for j in range(k):
            m = lab == j
            if m.any():
                C[j] = _unit(U[m].sum(0))
    return C


def _chain(p0, p1, step):
    L = np.linalg.norm(p1 - p0)
    n = max(1, int(np.ceil(L / step)))
    t = np.linspace(0, 1, n + 1)[1:]
    return p0 + t[:, None] * (p1 - p0)


def _lean_dir(lean_deg, bearing_deg):
    a, b = math.radians(lean_deg), math.radians(bearing_deg)
    return np.array([math.sin(a) * math.sin(b), math.sin(a) * math.cos(b), math.cos(a)])


def whorl_spacing(H: float, arch: dict) -> float:
    lo, hi = arch.get("whorl_m", (0.35, 1.0))
    return float(np.clip(0.045 * H, lo, hi))


def initial_structure(spec: Spec, env: Envelope, arch_name: str, arch: dict, attract: np.ndarray, D: float, rng):
    """Root, trunk(s), and the arch's pre-laid nodes. Returns pos, parent, growable."""
    pos = [np.array([0.0, 0.0, -0.12])]
    par = [-1]
    grow = [False]

    def add(p, parent, g):
        pos.append(np.asarray(p, float))
        par.append(parent)
        grow.append(g)
        return len(pos) - 1

    def chain_from(i0, pts, g):
        last = i0
        for p in pts:
            last = add(p, last, g)
        return last

    H, cb = spec.height, env.cb
    ldir = _lean_dir(spec.trunk_lean_deg, spec.lean_bearing_deg)
    th = spec.trunk_height
    if arch_name == "kauri":
        th = max(th, 0.85 * cb)
    elif arch_name == "excurrent":
        th = min(th, max(cb, 0.5))
    tops = []
    if spec.stems > 1:
        k = min(spec.stems, 6)
        U = attract[:, :2] - 0
        ang = np.arctan2(U[:, 0], U[:, 1]) if len(U) else rng.uniform(0, 2 * np.pi, k)
        dirs = _kmeans_dirs(np.c_[np.sin(ang), np.cos(ang), np.zeros(len(ang))], k, rng) if len(U) >= k else \
            np.c_[np.sin(np.linspace(0, 2 * np.pi, k, endpoint=False)), np.cos(np.linspace(0, 2 * np.pi, k, endpoint=False)), np.zeros(k)]
        th_s = max(th, 1.6)
        for j, d in enumerate(dirs):
            tilt = math.radians(rng.uniform(10, 24))
            v = _unit(np.r_[math.sin(tilt) * _unit(d[:2] + 1e-9), math.cos(tilt)])
            b0 = np.r_[0.04 * d[:2], -0.08]
            mid = b0 + v * th_s * 0.5 + np.r_[0, 0, 0.1]
            topp = b0 + v * th_s / v[2]
            pts = np.vstack([_chain(b0, mid, D), _chain(mid, topp, D)])
            tops.append(chain_from(0, pts, False))
    else:
        top = ldir * th / ldir[2]
        # a gentle bend: the upper trunk turns a little towards the crown centre
        c0 = np.r_[env.cen[0], 0] if env.cen is not None else np.zeros(3)
        top[:2] = 0.8 * top[:2] + 0.2 * np.clip(c0[:2], -0.15 * th, 0.15 * th)
        mid = 0.5 * top + np.r_[0, 0, 0.05 * th]
        pts = np.vstack([_chain(pos[0], mid, D), _chain(mid, top, D)])
        tops.append(chain_from(0, pts, False))
    for t in tops:
        grow[t] = True

    if arch_name in ("excurrent", "leader", "fastigiate"):
        lt = arch.get("leader_top", 0.9) * H
        i = tops[0]
        z = pos[i][2]
        zs = np.arange(z + D, lt, D)
        last = i
        leader = []
        for zz in zs:
            u = np.clip((zz - env.cb) / env.dz - 0.5, 0, env.nb - 1)
            k0 = int(u)
            c = env.cen[k0] * (1 - (u - k0)) + env.cen[min(k0 + 1, env.nb - 1)] * (u - k0)
            # the leader follows the crown's centre line, turning at most 6 degrees per step
            step = (c - pos[last][:2]) if zz >= env.cb else np.zeros(2)
            ns = np.hypot(*step)
            lim = math.tan(math.radians(6)) * D
            xy = pos[last][:2] + (step * min(1.0, lim / ns) if ns > 1e-9 else 0)
            last = add(np.r_[xy, zz], last, arch_name != "excurrent" and zz >= env.cb)
            leader.append(last)
        if leader:
            grow[leader[-1]] = True
            for j in leader[-3:]:
                grow[j] = True
        if arch_name == "excurrent" and leader:
            wsp = whorl_spacing(H, arch)
            lo_n, hi_n = arch.get("per_whorl", (4, 6))
            phi0 = rng.uniform(0, 2 * np.pi)
            zw = env.cb + 0.3 * wsp
            Lz = np.array([pos[j][2] for j in leader])
            while zw < 0.95 * H:
                j = leader[int(np.argmin(np.abs(Lz - zw)))]
                tt = (zw - env.cb) / max(H - env.cb, 1e-6)
                ang = math.radians(arch["angle_low"] + (arch["angle_high"] - arch["angle_low"]) * tt)
                kk = int(rng.integers(lo_n, hi_n + 1))
                for q in range(kk):
                    phi = phi0 + q * 2 * np.pi / kk + rng.normal(0, 0.15)
                    v = np.array([math.sin(ang) * math.sin(phi), math.sin(ang) * math.cos(phi), math.cos(ang)])
                    a = add(pos[j] + v * D, j, True)
                    add(pos[a] + v * D, a, True)
                phi0 += GOLDEN
                zw += wsp * (1.0 if arch.get("tiers") else rng.uniform(0.8, 1.2))
    if arch_name in ("decurrent", "kauri"):
        for t in tops:
            F = pos[t]
            sel = attract[attract[:, 2] > F[2] - 0.5]
            if len(sel) < 10:
                continue
            U = _unit(sel - F)
            k = int(np.clip(round(1.5 + spec.crown_radius / 2.5 + rng.normal(0, 0.6)), 2, 6))
            if spec.stems > 1:
                k = max(2, k - 1)
            C = _kmeans_dirs(U, k, rng)
            lo, hi = arch["elev"]
            L = float(np.clip(0.22 * min(spec.crown_radius, H - F[2]), 0.6, 3.0))
            for c in C:
                el = math.degrees(math.asin(np.clip(c[2], -1, 1)))
                el = float(np.clip(el, lo, hi))
                h = _unit(c[:2] + 1e-9)
                v = np.r_[math.cos(math.radians(el)) * h, math.sin(math.radians(el))]
                Lc = L
                gap = (cb - 0.3) - (F[2] + v[2] * L)
                if gap > 1.0:
                    # a low first fork under a much higher crown base: the limbs rise bare
                    # from the fork to the crown, so the
                    # scaffold follows the cluster's own direction (steeper than the usual
                    # elevation range) until it reaches the crown base; the colonisation then
                    # finds the attractors within its influence distance
                    near_c = U @ c > 0.8
                    reach = float(np.percentile(np.linalg.norm(sel[near_c] - F, axis=1), 10)) if near_c.any() else H
                    v = _unit(np.r_[c[:2], max(c[2], math.sin(math.radians(lo)))])
                    Lc = float(min(((cb - 0.3) - F[2]) / max(v[2], 0.2), reach, H))
                    Lc = max(Lc, L)
                chain_from(t, _chain(F, F + v * Lc, D), True)
    return np.asarray(pos), np.asarray(par), np.asarray(grow, bool)


# ------------------------------------------------------------------ radii

def subtree_tips(parent: np.ndarray) -> np.ndarray:
    n = len(parent)
    has = np.zeros(n, bool)
    has[parent[parent >= 0]] = True
    t = (~has).astype(float)
    for i in range(n - 1, 0, -1):          # parent[i] < i
        t[parent[i]] += t[i]
    return t


def pipe_radii(pos, parent, dbh: float, multi: bool, exponent: float = PIPE_EXPONENT, r_min: float = 0.004,
               flare: float = 0.3):
    """Pipe-model radii from the tips, a taper and butt flare on the stem(s) below the first
    fork, scaled so the stem(s) at 1.4 m match the DBH ('area' rule for one stem: summed
    cross-sections; 'largest' for several: the largest stem's diameter, as arborama.trees.radii)."""
    nt = subtree_tips(parent)
    r = nt ** (1.0 / exponent)
    n = len(pos)
    ch = [[] for _ in range(n)]
    for i in range(1, n):
        ch[parent[i]].append(i)
    # stems below their first fork: chains from the root while one child
    stem_nodes = []
    for s in ch[0]:
        c = s
        chain = [c]
        while len(ch[c]) == 1:
            c = ch[c][0]
            chain.append(c)
        stem_nodes.append(chain)
    for chain in stem_nodes:
        zf = max(pos[chain[-1], 2], 0.5)
        z = np.maximum(pos[chain, 2], 0)
        mult = 1 + 0.10 * np.clip((zf - z) / zf, 0, 1) + flare * np.clip(1 - z / 0.6, 0, 1) ** 2
        r[chain] *= mult
    r[0] = r[ch[0]].max() if ch[0] else r[0]
    # Enforce taper before scaling. Changing either end of a crossing afterwards
    # would change the interpolated diameter at the measuring height.
    for j in range(1, n):
        r[j] = min(r[j], r[parent[j]])
    # stems at 1.4 m
    i = np.arange(1, n)
    z0, z1 = pos[parent[i], 2], pos[i, 2]
    cross = i[(z0 < 1.4) & (z1 >= 1.4)]
    cross = cross[nt[cross] >= 0.04 * nt[0]] if len(cross) else cross
    if len(cross) == 0:
        cross = np.array([0])  # same root fallback as quantities.stem_at
        r14 = r[cross]
    else:
        f = (1.4 - pos[parent[cross], 2]) / np.maximum(pos[cross, 2] - pos[parent[cross], 2], 1e-6)
        r14 = r[parent[cross]] * (1 - f) + r[cross] * f
    k = (dbh / 2) / float(r14.max()) if multi else math.sqrt((dbh / 2) ** 2 / float((r14 ** 2).sum()))
    r = r * k
    # The twig floor must never thicken a measured section, even when a
    # sapling has several branches crossing 1.4 m. Parents are at least as thick.
    r_min = min(r_min, float(r[cross].min()))
    return np.maximum(r, r_min), {"exponent": exponent, "dbh_rule": "largest" if multi else "area",
                                  "stems_at_1_4m": int(len(cross)), "tips": int((nt == 1).sum()),
                                  "tip_radius_m": round(float(k), 5), "scale": round(float(k), 5)}


# ------------------------------------------------------------------ leaves

def _branch_units(pos, parent, nodes, clump_m):
    """For each node, the id of its ancestor about clump_m back along the branch."""
    n = len(pos)
    L = np.zeros(n)
    L[1:] = np.linalg.norm(pos[1:] - pos[parent[1:]], axis=1)
    geo = np.zeros(n)
    for i in range(1, n):
        geo[i] = geo[parent[i]] + L[i]
    out = np.zeros(n, int)
    for i in nodes:
        a = i
        while parent[a] > 0 and geo[i] - geo[a] < clump_m:
            a = parent[a]
        out[i] = a
    return out


def dist_to_tip(pos, parent):
    n = len(pos)
    L = np.zeros(n)
    L[1:] = np.linalg.norm(pos[1:] - pos[parent[1:]], axis=1)
    has = np.zeros(n, bool)
    has[parent[parent >= 0]] = True
    d = np.where(has, np.inf, 0.0)
    for i in range(n - 1, 0, -1):
        d[parent[i]] = min(d[parent[i]], d[i] + L[i])
    return d


def _poisson_centres(Q: np.ndarray, spacing: float, rng, zscale: float = 1.0) -> np.ndarray:
    """Greedy Poisson-disc subset of the points Q (no two closer than spacing; z stretched
    by zscale first, so masses can be flatter than they are wide)."""
    if len(Q) == 0:
        return np.zeros((0, 3))
    S = Q * np.array([1.0, 1.0, zscale])
    order = rng.permutation(len(S))
    cell = spacing / math.sqrt(3)
    grid: dict = {}
    keep = []
    for i in order:
        k = tuple(np.floor(S[i] / cell).astype(int))
        ok = True
        for dx in (-2, -1, 0, 1, 2):
            for dy in (-2, -1, 0, 1, 2):
                for dz in (-2, -1, 0, 1, 2):
                    j = grid.get((k[0] + dx, k[1] + dy, k[2] + dz))
                    if j is not None and np.sum((S[j] - S[i]) ** 2) < spacing * spacing:
                        ok = False
                        break
                if not ok:
                    break
            if not ok:
                break
        if ok:
            grid[k] = i
            keep.append(i)
    return Q[np.sort(np.asarray(keep, int))]


def leaf_cards(pos, parent, r, env: Envelope, form: str, card_m: float, lam: float, shoot_m: float, rng,
               n_variants: int = 8, interior_keep: float = 0.3, cb_margin: float = 0.3, conifer: bool = False,
               clump_m: float = 2.0, clump: float = 0.7, gap_share: float = 0.2, mass_sigma: float = 0.5,
               limb_sigma: float = 0.3) -> tuple[foliage.Cards, dict]:
    """Cards along the last shoot_m of every twig: a golden-angle spiral round the shoot with
    jitter, lam cards per leafy node on average; thinned where the crown is dark inside;
    three shade levels by openness (sky rays through the kept cards, as arborama.trees.foliage) and
    depth in the crown.

    Foliage masses (what makes a crown read as a tree: masses of leaves with gaps
    and dark hollows between them, not an even speckle). Twigs of different branches
    interleave in space, so masses are made in space, not by branch:
      * mass centres: a Poisson-disc subset of the leafy nodes, clump_m apart (flattened
        1.3 x in height for broadleaves, 1.8 x for conifers: masses wider than tall);
      * a card's weight falls off with its distance from the nearest centre
        (exp(-(d / 0.5 clump_m)^4): a flat-topped mass with a soft edge), so cards midway
        between centres mostly go and the sky shows through there;
      * each mass's density is lognormal (mass_sigma) and gap_share of the masses are
        dropped (0.08), making the larger holes; limbs (ancestors 2.5 clump_m back) vary
        again (limb_sigma);
      * inside a mass, leaves gather towards its outer, upper side; deep inside the crown a
        share (interior_keep) of the cards stays, in the darkest level.
    The card tuning (build_tree) then sets the overall density for the sky-through target:
    with the same sky through the crown, the masses are denser and the gaps bigger."""
    dtt = dist_to_tip(pos, parent)
    leafy = np.flatnonzero((dtt <= shoot_m) & (np.arange(len(pos)) > 0) & (pos[:, 2] >= env.cb - cb_margin)
                           & (r <= max(0.03, 3 * r.min())))
    if len(leafy) == 0:
        return foliage.Cards(np.zeros((0, 3)), np.zeros((0, 3)), np.zeros(0), np.zeros(0), np.zeros(0, int),
                             np.zeros(0, int), np.zeros(0, bool), np.zeros(0)), {"cards": 0, "leafy_nodes": 0}
    t = _unit(pos[leafy] - pos[parent[leafy]])
    seg = np.linalg.norm(pos[leafy] - pos[parent[leafy]], axis=1)
    # tips carry more leaves than the shoot behind them
    w = np.where(dtt[leafy] < 1e-6, 1.6, 1.0)
    ncard = rng.poisson(lam * w)
    idx = np.repeat(np.arange(len(leafy)), ncard)
    if len(idx) == 0:
        idx = np.arange(len(leafy))
    j = np.concatenate([np.arange(c) for c in ncard]) if ncard.sum() else np.zeros(len(idx), int)
    T = t[idx]
    a = np.where(np.abs(T[:, 0:1]) < 0.9, np.array([[1.0, 0, 0]]), np.array([[0, 1.0, 0]]))
    e1 = _unit(np.cross(T, a))
    e2 = np.cross(T, e1)
    phi = (leafy[idx] * 3 + j) * GOLDEN + rng.normal(0, 0.35, len(idx))
    radial = np.cos(phi)[:, None] * e1 + np.sin(phi)[:, None] * e2
    P = (pos[leafy][idx] + radial * (card_m * rng.uniform(0.15, 0.45, len(idx)))[:, None]
         - T * (seg[idx] * rng.uniform(0, 1, len(idx)))[:, None])
    up = np.array([0, 0, 1.0])
    rnd = _unit(rng.normal(0, 1, (len(idx), 3)))
    # facing: outward from the crown axis, up, and a random tilt, as arborama.trees.foliage
    out = P - np.r_[np.median(pos[leafy, :2], axis=0), 0]
    out[:, 2] = 0.35 * (P[:, 2] - np.median(pos[leafy, 2]))
    out = _unit(out)
    if conifer:
        nrm = 0.35 * out + 0.45 * up + 0.4 * rnd
    else:
        nrm = 0.55 * out + 0.25 * up + 0.45 * rnd
    nrm = _unit(nrm)
    # light: openness to the upper sky through the crown's own leaves
    occ = crown_mod.Occupancy(P, cell=max(0.4, card_m), min_pts=2)
    openv = crown_mod.ambient(occ, P)
    depth = env.depth(P)
    deep = depth > np.clip(0.25 * env.r.max(), 0.8, 2.5)
    keep_p = np.clip(0.2 + 1.2 * openv, 0, 1)
    keep_p = np.where(deep, keep_p * interior_keep / 0.5, keep_p)
    # foliage masses in space (see the docstring); centres do not depend on lam, so the
    # card tuning's tries share them
    crng = np.random.default_rng(len(pos) * 7919 + 13)
    zsc = 1.8 if conifer else 1.3
    centres = _poisson_centres(pos[leafy], clump_m, crng, zscale=zsc)
    from scipy.spatial import cKDTree as _KD
    sc = np.array([1.0, 1.0, zsc])
    dist, near = _KD(centres * sc).query(P * sc)
    mass_w = np.exp(-(dist / (0.5 * clump_m)) ** 4)
    md = np.exp(crng.normal(0, mass_sigma, len(centres)))
    # no dropped masses at the crown base (the lowest 15% of the crown): the inventory's
    # crown base is a measured edge
    low = centres[:, 2] < env.cb + 0.15 * (env.H - env.cb)
    gap = (crng.random(len(centres)) < gap_share) & ~low
    md[gap] = 0.08
    unit_of = _branch_units(pos, parent, leafy, 2.5 * clump_m)
    lu, inv_l = np.unique(unit_of[leafy[idx]], return_inverse=True)
    ld = np.exp(crng.normal(0, limb_sigma, len(lu)))[inv_l]
    axis = np.r_[np.median(pos[leafy, :2], axis=0), 0]
    o = centres - axis
    o[:, 2] = 0
    o = _unit(_unit(o) + np.array([0, 0, 0.8]))
    side = np.einsum("ij,ij->i", _unit(P - centres[near]), o[near])
    keep_p = keep_p * (1 - clump + clump * (0.5 + 0.5 * side)) * (0.04 + 0.96 * mass_w) * md[near] * ld
    keep = rng.random(len(P)) < np.clip(keep_p, 0, 1)
    P, nrm, openv = P[keep], nrm[keep], openv[keep]
    if len(P):
        # light through the leaves that stay (the masses shade their own insides)
        occ2 = crown_mod.Occupancy(P, cell=max(0.4, card_m), min_pts=2)
        openv = crown_mod.ambient(occ2, P)
    dep = np.clip(env.depth(P) / max(float(np.percentile(env.r, 75)), 0.5), 0, 1) if len(P) else np.zeros(0)
    zrel = (P[:, 2] - P[:, 2].min()) / max(np.ptp(P[:, 2]), 1e-6) if len(P) else np.zeros(0)
    light = np.clip(0.6 * openv + 0.2 * zrel + 0.2 * (1 - dep), 0, 1)
    q = np.quantile(light, [0.38, 0.72]) if len(light) > 10 else np.array([0.38, 0.72])
    shade = np.digitize(light, q).astype(int)
    groups = np.array_split(np.arange(n_variants), 3)
    var = np.array([rng.choice(groups[s]) for s in shade], int) if len(P) else np.zeros(0, int)
    roll = rng.uniform(0, 2 * np.pi, len(P))
    scale = card_m * rng.uniform(0.85, 1.15, len(P))
    cards = foliage.Cards(P, nrm, roll, scale, var, shade, np.zeros(len(P), bool), openv)
    return cards, {"leafy_nodes": int(len(leafy)), "cards_before_thinning": int(len(idx)), "cards": int(len(P)),
                   "cards_per_leafy_node": round(lam, 3), "shoot_m": round(shoot_m, 2), "card_m": round(card_m, 3),
                   "shade_level_counts": np.bincount(shade, minlength=3).tolist(),
                   "clumping": {"mass_spacing_m": round(clump_m, 2), "masses": int(len(centres)),
                                "dropped_masses": int(gap.sum()), "gap_share": gap_share, "mass_sigma": mass_sigma,
                                "limbs": int(len(lu)), "limb_sigma": limb_sigma, "interior_keep": interior_keep,
                                "flatten": zsc}}


# ------------------------------------------------------------------ atlas

def srgb_to_lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


def tint_ratio(photo, ref, strength: float = 0.6, lum_range=(0.8, 1.25), chroma_range=(0.93, 1.07)):
    """Linear ratio of a tree's ortho crown colour to its atlas group's median (the camera's
    colour cancels in the ratio), softened (power strength); brightness and hue are clamped
    apart: brightness 0.8-1.25, the per-channel hue shift 0.93-1.07, so a crown seen with
    bark or shadow in it cannot turn the leaves brown."""
    if photo is None or ref is None:
        return None
    r = (srgb_to_lin(photo) / np.maximum(srgb_to_lin(ref), 1e-4)) ** strength
    wy = np.array([0.2126, 0.7152, 0.0722])
    lum = float(np.dot(r, wy))
    chroma = np.clip(r / max(lum, 1e-6), *chroma_range)
    return np.clip(lum, *lum_range) * chroma


def tinted_atlas(atlas: np.ndarray, ratio) -> np.ndarray:
    if ratio is None:
        return atlas
    rgb = srgb_to_lin(atlas[..., :3].astype(np.float32) / 255) * np.asarray(ratio)[None, None, :]
    out = atlas.copy()
    out[..., :3] = (lin_to_srgb(rgb) * 255 + 0.5).astype(np.uint8)
    return out


def atlas_check(a: np.ndarray) -> dict:
    from . import leaflib
    c = leaflib.atlas_check(a)
    return {"check_cyan_grey_black_fraction": c["cyan_grey_black"], "check_median_hue_deg": c["median_hue_deg"],
            "check_opaque_fraction": c["opaque"], "pass": c["pass"]}


def load_atlas(path: str | None) -> np.ndarray:
    if path and os.path.isfile(path):
        return np.asarray(Image.open(path).convert("RGBA"))
    raise FileNotFoundError(f"leaf atlas {path}")


# ------------------------------------------------------------------ checks

def top_iou(ref_pts: np.ndarray, model_pts: np.ndarray, model_r: np.ndarray, px: float = 0.25, close_m: float = 0.75):
    """Crown silhouette from above: model (cards as discs of their opaque area, wood nodes)
    against the airborne returns' footprint; both closed by close_m and hole-filled."""
    from scipy import ndimage
    lo = np.minimum(ref_pts[:, :2].min(0), model_pts[:, :2].min(0)) - 2
    hi = np.maximum(ref_pts[:, :2].max(0), model_pts[:, :2].max(0)) + 2
    shp = np.ceil((hi - lo) / px).astype(int) + 1
    it = max(1, int(round(close_m / px / 2)))
    g = metrics._raster(ref_pts[:, :2], lo, shp, px)
    g = ndimage.binary_fill_holes(ndimage.binary_closing(g, iterations=it))
    m = np.zeros(shp, bool)
    k = ((model_pts[:, :2] - lo) / px).astype(int)
    rp = np.round(model_r / px).astype(int)
    for ri in np.unique(rp):
        base = k[rp == ri]
        for dx in range(-ri, ri + 1):
            for dy in range(-ri, ri + 1):
                if dx * dx + dy * dy <= ri * ri + ri:
                    m[np.clip(base[:, 0] + dx, 0, shp[0] - 1), np.clip(base[:, 1] + dy, 0, shp[1] - 1)] = True
    m = ndimage.binary_fill_holes(ndimage.binary_closing(m, iterations=it))
    inter, union = (g & m).sum(), (g | m).sum()
    return float(inter / max(union, 1)), {"ref_area_m2": round(float(g.sum() * px * px), 2),
                                          "model_area_m2": round(float(m.sum() * px * px), 2)}, (g, m, lo, px)


def sector_radius_check(env: Envelope, P: np.ndarray, tol_m: float = 1.0) -> dict:
    """Model leaf-card radius (95th percentile) per band and sector against the airborne
    returns' radius where they measured it."""
    if len(P) == 0:
        return {"value": None, "pass": False}
    b = np.clip(((P[:, 2] - env.cb) / env.dz).astype(int), 0, env.nb - 1)
    ok = (P[:, 2] >= env.cb) & (P[:, 2] <= env.H)
    rel = P[:, :2] - env.cen[b]
    rad = np.hypot(*rel.T)
    sec = ((np.arctan2(rel[:, 0], rel[:, 1]) % (2 * np.pi)) / (2 * np.pi) * env.ns).astype(int) % env.ns
    diffs = []
    for k, s_ in zip(*np.nonzero(np.isfinite(env.r_measured))):
        m = ok & (b == k) & (sec == s_)
        if m.sum() >= 3:
            diffs.append(float(np.percentile(rad[m], 95) - env.r_measured[k, s_]))
    if not diffs:
        return {"value": None, "pass": False, "why": "no measured band-sector holds model leaves"}
    d = np.asarray(diffs)
    med = float(np.median(np.abs(d)))
    return {"value": round(med, 2), "median_abs_diff_m": round(med, 2),
            "p90_abs_diff_m": round(float(np.percentile(np.abs(d), 90)), 2), "bias_m": round(float(np.median(d)), 2),
            "band_sectors": int(len(d)), "pass": med <= tol_m}


def run_checks(spec: Spec, env: Envelope, region, cards, smult, opaque, wm, sk, r, ainfo, sky_target, sky_model,
               attract_air):
    ref = attract_air if len(attract_air) >= 30 else region
    checks = metrics.evaluate(region, ref, cards, smult, opaque, wm, sk, r, ainfo, sky_target, sky_model)
    # The crown width check per 1 m band (metrics.evaluate) compares whole-band widths; airborne
    # returns see each band only from above and often from one side, so for procedural
    # trees it is kept for information only, and the pass/fail check compares radii sector
    # by sector where the returns measured them (>= 3 returns in the band-sector).
    cw = checks.pop("crown_width_diff_m")
    cw.pop("pass", None)
    checks["crown_width_diff_m_info"] = {k: v for k, v in cw.items() if k != "bands"}
    checks["crown_radius_sectors"] = sector_radius_check(env, cards.pos)
    card_r = np.sqrt((cards.scale * smult) ** 2 * opaque * 0.6 / np.pi)
    mp = np.vstack([cards.pos, sk.pos])
    mr = np.r_[card_r, r]
    iou, areas, rasters = top_iou(ref, mp, mr)
    checks["envelope_iou_top"] = {"value": round(iou, 3), **areas,
                                  "reference": "airborne returns" if ref is attract_air else "envelope sample",
                                  "pass": iou >= 0.7}
    top = float(max((cards.pos[:, 2] + 0.5 * cards.scale * smult).max() if len(cards.pos) else 0,
                    wm.positions[:, 2].max()))
    err = top - spec.height
    checks["height_error_m"] = {"model_top_m": round(top, 2), "target_m": round(spec.height, 2),
                                "value": round(err, 2), "pass": abs(err) <= max(0.5, 0.05 * spec.height)}
    low = float(np.percentile(cards.pos[:, 2], 1)) if len(cards.pos) > 20 else None
    checks["crown_base_m"] = {"model_p01_m": None if low is None else round(low, 2),
                              "target_m": round(spec.crown_base, 2),
                              "value": None if low is None else round(low - spec.crown_base, 2),
                              "pass": low is not None and abs(low - spec.crown_base) <= max(1.0, 0.1 * spec.height)}
    checks["passed"] = int(sum(1 for v in checks.values() if isinstance(v, dict) and v.get("pass")))
    checks["of"] = int(sum(1 for v in checks.values() if isinstance(v, dict) and "pass" in v))
    checks["failed"] = [k for k, v in checks.items() if isinstance(v, dict) and "pass" in v and not v["pass"]]
    return checks, rasters


# ------------------------------------------------------------------ the tree

def mass_spacing(spec: Spec, arch_name: str) -> float:
    """Spacing of foliage masses (m): broadleaf crowns in masses of 1.2-3.2 m, conifers in
    smaller sprays and tiers of 0.8-2 m."""
    if arch_name == "excurrent":
        return float(np.clip(0.07 * spec.height, 0.8, 2.0))
    return float(np.clip(0.13 * spec.height, 1.2, 3.2))


def size_params(spec: Spec, env: Envelope):
    H = spec.height
    D = float(np.clip(0.08 + 0.008 * H, 0.12, 0.32))
    V = env.volume()
    n_target = int(np.clip(V * 12.0, 2000, 30000))
    spacing = (V / max(n_target, 1)) ** (1 / 3)
    dk = float(max(1.5 * D, 0.6 * spacing))
    # a short reach keeps growth at the crown's edge: with a long one, nodes near the base
    # see the whole crown and send long parallel shoots out of one place (a broom)
    di = float(np.clip(5.5 * D, 0.9, 2.2))
    return D, dk, di, n_target, spacing


def build_attractors(spec: Spec, env: Envelope, n_target: int, rng, conifer: bool = False, arch: dict | None = None):
    A = spec.pts[(spec.pts[:, 2] >= env.cb) & (spec.pts[:, 2] <= spec.height + 0.3)] if len(spec.pts) else np.zeros((0, 3))
    A = A[env.inside(A, margin=0.4)] if len(A) else A
    # thin dense returns to one per 0.25 m voxel
    if len(A):
        key = np.floor(A / 0.25).astype(np.int64)
        _, first = np.unique(key, axis=0, return_index=True)
        A = A[np.sort(first)]
    A = A + rng.normal(0, 0.05, A.shape)
    n_fill = max(int(n_target - 0.6 * len(A)), int(0.35 * n_target))
    Fill = env.sample(int(n_fill * 1.6), rng)
    # leaves live in the outer shell: the deep interior keeps a thinner fill (enough to
    # guide growth through it); conifers keep even less inside
    shell = float(np.clip(0.3 * spec.crown_radius, 1.0, 2.5))
    keep_deep = 0.2 if conifer else 0.4
    dep = env.depth(Fill)
    Fill = Fill[(dep <= shell) | (rng.random(len(Fill)) < keep_deep)][:n_fill]
    if arch and arch.get("tiers"):
        # tiered conifers (Araucaria): foliage in flat plates at the whorls, open between
        wsp = whorl_spacing(spec.height, arch)
        def plate(Q):
            ph = (Q[:, 2] - (env.cb + 0.3 * wsp) + 0.25 * wsp) % wsp
            return ph < 0.5 * wsp
        A = A[plate(A)] if len(A) else A
        Fill = Fill[plate(Fill)]
    if spec.outline is not None and len(Fill):
        ring = spec.outline
        cen = ring.mean(0)
        grown = cen + (ring - cen) * (1 + 0.6 / max(np.sqrt(np.abs(_ring_area(ring)) / np.pi), 0.5))
        Fill = Fill[points_in_ring(Fill[:, 0], Fill[:, 1], grown)]
    return np.vstack([A, Fill]), A, Fill


def points_in_ring(x, y, ring) -> np.ndarray:
    """Even-odd point-in-polygon test for many points against one ring (n, 2)."""
    x = np.asarray(x, float)
    y = np.asarray(y, float)
    inside = np.zeros(len(x), bool)
    xr, yr = ring[:, 0], ring[:, 1]
    xj, yj = np.roll(xr, 1), np.roll(yr, 1)
    for a, b, c, d in zip(xr, yr, xj, yj):
        cross = (b > y) != (d > y)
        with np.errstate(divide="ignore", invalid="ignore"):
            xi = (c - a) * (y - b) / (d - b) + a
        inside ^= cross & (x < xi)
    return inside


def _ring_area(r):
    x, y = r[:, 0], r[:, 1]
    return 0.5 * float(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))


def build_tree(spec: Spec, out_dir: str, bark=None, log=print, render_debug: bool = True,
               shared_dir: str | None = None, parts: dict | None = None) -> dict:
    """Model one tree into out_dir (lod0.glb, lod1.glb, skeleton.json, stats.json, evidence.json). With shared_dir,
    the bark and leaf textures are written once there (untinted) and referenced by the GLBs; the tree's own leaf
    colour then rides in each card's colour."""
    t0 = time.time()
    os.makedirs(out_dir, exist_ok=True)
    rng = np.random.default_rng(spec.seed)
    if spec.form == "palm" or (spec.genus in PALM_GENERA) or (spec.genus in CABBAGE_GENERA):
        return build_palm_like(spec, out_dir, log=log, parts=parts)
    arch_name, arch = arch_for(spec)
    r_cap = float(max(1.3 * spec.crown_radius, 1.0))
    if len(spec.pts) >= 25:
        r_cap = float(max(r_cap, min(np.percentile(np.hypot(spec.pts[:, 0], spec.pts[:, 1]), 98) * 1.05,
                                     1.6 * spec.crown_radius)))
    env = Envelope(spec.pts, spec.height, spec.crown_base, r_cap,
                   "conifer" if arch_name == "excurrent" else spec.form, spec.crown_radius)
    D, dk, di, n_target, spacing = size_params(spec, env)
    attract, air, fill = build_attractors(spec, env, n_target, rng, conifer=arch_name == "excurrent", arch=arch)
    pos0, par0, grow0 = initial_structure(spec, env, arch_name, arch, attract, D, rng)
    g = colonise(pos0, par0, grow0, attract, D, di, dk, rng, tropism=(0, 0, arch["tropism"]),
                 inertia=arch["inertia"], max_children=3,
                 early_tropism=0.0 if arch_name == "excurrent" else 0.35, early_iters=int(np.clip(4 / D, 12, 30)))
    log(f"[{spec.key}] {arch_name}: {len(attract)} attractors ({len(air)} airborne), {g.info['nodes']} nodes, "
        f"{g.info['iterations']} steps, reached {g.info['attractors_reached_share']:.2f}")
    sk = skel_mod.Skeleton(g.pos, g.parent, np.zeros(len(g.pos)), np.ones(len(g.pos), int), np.zeros(0, int), D)
    keep_fixed = g.built.copy()
    before = sk.pos.copy()
    skel_mod.smooth(sk, 2, alpha=0.45)
    sk.pos[keep_fixed] = before[keep_fixed]
    # nothing below the ground except the root
    sk.pos[1:, 2] = np.maximum(sk.pos[1:, 2], -0.05)
    multi = spec.stems > 1
    r, rinfo = pipe_radii(sk.pos, sk.parent, spec.dbh, multi)
    # bark
    if bark is None:
        from .. import library
        bark = library.bark_for(library.load(), spec.genus, spec.form, seed=spec.seed % 9973)
    balb, bnrm, binfo = bark
    tile_m = float(np.clip(0.25 + spec.dbh * 0.8, 0.3, 1.2))
    tile_v = tile_m * binfo.get("aspect_h_over_w", 2.0)
    # leaves
    atlas0 = load_atlas(spec.atlas_path)
    ratio = tint_ratio(spec.photo_colour, spec.tint_ref)
    atlas = tinted_atlas(atlas0, ratio)
    ainfo = atlas_check(atlas)
    opaque = float(max(ainfo["check_opaque_fraction"], 0.15))
    # cards: ~0.3 m on a 5 m tree, up to 0.75 m on the biggest (a card is a cluster of leaves)
    card_m = float(np.clip(0.22 + 0.014 * spec.height, 0.3, 0.75))
    card_m *= 0.7 if arch_name == "excurrent" else 0.85 if spec.form == "kauri" else 1.0
    shoot_m = float(np.clip(0.06 * spec.height, 0.5, 1.2)) if arch_name != "excurrent" else \
        float(np.clip(0.07 * spec.height, 1.0, 2.5))
    sky_target = float(np.clip(spec.transparency, *SKY_RANGE))
    region = np.vstack([air, env.sample(min(30000, max(6000, len(fill))), rng)])
    dtt = dist_to_tip(sk.pos, sk.parent)
    n_leafy = max(1, int(((dtt <= shoot_m) & (sk.pos[:, 2] >= env.cb - 0.3)).sum()))
    side_area = 2 * np.percentile(env.r, 75) * (spec.height - env.cb) * 0.85
    need = side_area * (1 - sky_target) / max(card_m ** 2 * opaque * 0.55, 1e-3) * 2.2
    # foliage masses keep about a third of the candidate cards (leaf_cards), hence x3
    lam0 = float(np.clip(3.0 * need / n_leafy, 0.5, 18.0))
    tries = []
    best = None
    for dens in (1.0, 1.5, 2.2, 3.2, 4.5, 6.5, 9.0, 0.7, 0.5):
        cards, cinfo = leaf_cards(sk.pos, sk.parent, r, env, spec.form, card_m, lam0 * dens, shoot_m,
                                  np.random.default_rng(spec.seed + 1), conifer=arch_name == "excurrent",
                                  clump_m=mass_spacing(spec, arch_name))
        if len(cards.pos) == 0:
            continue
        smult, cover = foliage.tune_scale_textured(cards, atlas[..., 3], (4, 2), region, 1 - sky_target,
                                                   lo=0.7, hi=1.3)
        tries.append({"density": dens, "cards": int(len(cards.pos)), "scale": round(smult, 3),
                      "sky_through": round(1 - cover, 3)})
        score = abs((1 - cover) - sky_target)
        if best is None or score < best[0] - 1e-6:
            best = (score, cards, cinfo, smult, cover, dens)
        if dens >= 1.0 and cover < 1 - sky_target - 0.03:
            continue            # too sparse: more cards
        if dens == 1.0 and smult <= 0.7 + 1e-6 and cover > 1 - sky_target + 0.04:
            continue            # too dense even with the smallest cards: try fewer
        if score <= 0.03:
            break
        if dens < 1.0 and score <= 0.05:
            break
    if best is None:
        raise ValueError(f"{spec.key}: no leaf cards could be placed ({g.info.get('nodes')} nodes, "
                         f"{g.info.get('attractors_reached_share')} of the attractors reached)")
    _, cards, cinfo, smult, cover, dens = best
    cards.scale = cards.scale * smult
    cinfo.update({"scale_multiplier": round(smult, 3), "density_multiplier": dens, "tries": tries,
                  "sky_through_target": round(sky_target, 3), "sky_through_model": round(1 - cover, 3)})
    # wood mesh: thin twigs hidden inside the leaves are not meshed
    occ = crown_mod.Occupancy(cards.pos, cell=0.6, min_pts=1) if len(cards.pos) else None
    hide_r = float(np.clip(0.0025 * spec.height, 0.008, 0.03))
    wm = minfo = None
    budget = int(np.clip(2500 * spec.height, 20_000, 80_000))
    qs = np.quantile(r, [0.0, 0.3, 0.5, 0.62, 0.72, 0.8, 0.86, 0.9, 0.93, 0.95])
    for rmin in [max(float(r.min()), float(q)) for q in qs]:
        wm, minfo = mesh_mod.wood_mesh(sk, r, tile_m=tile_m, tile_v_m=tile_v, hide_radius=hide_r,
                                       hidden=occ.lookup if occ else None, min_radius_mesh=rmin, step_scale=2.5)
        if wm.triangles <= budget:
            break
    minfo["budget_triangles"] = budget
    minfo["min_radius_meshed_m"] = rmin
    air_all = spec.pts[(spec.pts[:, 2] >= env.cb) & env.inside(spec.pts, margin=0.4)] if len(spec.pts) else air
    checks, rasters = run_checks(spec, env, region, cards, 1.0, opaque, wm, sk, r, ainfo, sky_target, 1 - cover,
                                 air_all)
    evidence = make_evidence(spec, arch_name, g.info, rinfo, binfo, ratio, cinfo, checks, env)
    from .gltf import write_glb
    glb = os.path.join(out_dir, "lod0.glb")
    extras = {"tree_id": spec.key, "kind": _kind(spec, arch_name), "species": spec.species, "genus": spec.genus,
              "class": spec.cls, "evidence": evidence["summary"]}
    shared = _shared_textures(shared_dir, out_dir, spec, binfo, balb, bnrm, atlas0) if shared_dir else None
    size = write_glb(glb, spec.key, wm, balb, tile_m, cards, atlas, (4, 2), extras=extras, bark_normal=bnrm,
                     seed=spec.seed, shared=shared, tint=ratio if shared else None)
    stats = {
        "tree_id": spec.key, "key": spec.key, "kind": _kind(spec, arch_name), "class": spec.cls,
        "species": spec.species, "genus": spec.genus, "form": spec.form, "architecture": arch_name,
        "height_inventory_m": spec.height if spec.inventory.get("height_m") else None,
        "height_target_m": round(spec.height, 2), "height_source": {k: spec.basis["height"].get(k) for k in ("status", "basis")},
        "dbh_inventory_cm": round(spec.dbh * 100, 1) if spec.basis["dbh"]["status"] == "measured" else None,
        "dbh_model_cm": round(spec.dbh * 100, 1), "dbh_source": {k: spec.basis["dbh"].get(k) for k in ("status", "basis")},
        "stems_inventory": spec.stems if spec.basis["stems"]["status"] == "measured" else None, "procedural": True,
        "envelope": {"bands": env.nb, "sectors": env.ns, "measured_bands": env.measured_bands,
                     "volume_m3": round(env.volume(), 1), "max_radius_m": round(float(env.r.max()), 2),
                     "crown_base_m": round(env.cb, 2), "returns": int(len(spec.pts)),
                     "attractors_airborne": int(len(air)), "attractors_fill": int(len(fill)),
                     "fill_spacing_m": round(spacing, 3)},
        "colonisation": g.info, "radii": rinfo, "bark_texture": binfo, "wood_mesh": minfo,
        "foliage": {**cinfo, "atlas": {"file": os.path.basename(spec.atlas_path or ""), "patches": 8,
                                       "evidence": spec.atlas_evidence,
                                       **{k: spec.atlas_meta.get(k) for k in ("id", "licence", "source", "basis")},
                                       "tint_ratio_linear": None if ratio is None else [round(float(x), 3) for x in ratio],
                                       **ainfo}},
        "checks": checks,
        "triangles": {"wood": wm.triangles, "leaf_cards": 2 * len(cards.pos), "total": wm.triangles + 2 * len(cards.pos)},
        "leaf_cards": int(len(cards.pos)), "glb_bytes": size, "seconds": round(time.time() - t0, 1),
    }
    if os.environ.get("ARBORAMA_PACK", "1") != "0":
        from .glbpack import pack
        size = pack(glb)["after"]
    stats["lod1"] = write_lod1(os.path.join(out_dir, "lod1.glb"), spec, sk, r, cards, balb, bnrm, tile_m, tile_v,
                               atlas, extras, shared=shared, tint=ratio if shared else None)
    if shared:
        stats["shared_textures"] = shared
    _write_json(os.path.join(out_dir, "evidence.json"), evidence)
    write_skeleton(os.path.join(out_dir, "skeleton.json"), sk.pos, sk.parent, r)
    # last: the trees stage takes a tree with its stats.json as finished
    _write_json(os.path.join(out_dir, "stats.json"), stats)
    if render_debug:
        debug_views(os.path.join(out_dir, "debug.png"), spec, env, attract, air, sk, r, cards, rasters, checks)
    log(f"[{spec.key}] {len(cards.pos)} cards, wood {wm.triangles} tris, checks {checks['passed']}/{checks['of']} "
        f"failed {checks['failed']} ({stats['seconds']} s)")
    if parts is not None:           # the model itself, for measures over it (arborama.uncertainty)
        parts.update({"skeleton": sk, "radii": r, "cards": cards, "opaque": opaque, "env": env})
    return stats


LOD1_CARD_SHARE = 0.25
LOD1_MIN_RADIUS_M = 0.08
LOD1_ATLAS_SCALE = 0.5


def _shared_textures(shared_dir, out_dir, spec, binfo, balb, bnrm, atlas0) -> dict:
    """Write the tree's bark and (untinted) leaf atlas once into shared_dir, keyed by their source; return URIs
    relative to out_dir. Several workers may race to write one file: each writes a private temporary file and
    renames it into place, so a reader never sees half a file."""
    os.makedirs(shared_dir, exist_ok=True)
    bkey = binfo.get("id") or "proc_{}_{}".format(binfo.get("style", "x"), "".join(
        f"{int(round(255 * float(c))):02x}" for c in binfo.get("colour_srgb", (0.4, 0.4, 0.4))))
    akey = spec.atlas_meta.get("id") or os.path.splitext(os.path.basename(spec.atlas_path or "atlas"))[0]
    out = {}
    for name, arr in ((f"bark_{bkey}.png", balb), (f"bark_{bkey}_normal.png", bnrm), (f"leaves_{akey}.png", atlas0)):
        if arr is None:
            continue
        f = os.path.join(shared_dir, name)
        if not os.path.exists(f):
            tmp = f"{f}.{os.getpid()}.partial.png"
            Image.fromarray(arr).save(tmp, optimize=True)
            os.replace(tmp, f)
        out[{"b": "bark", "l": "atlas"}[name[0]] if not name.endswith("_normal.png") else "bark_normal"] = \
            os.path.relpath(f, out_dir).replace(os.sep, "/")
    return out


def write_lod1(path, spec: Spec, sk, r, cards, balb, bnrm, tile_m, tile_v, atlas, extras, shared=None,
               tint=None) -> dict:
    """A light copy of the same tree for distant views: the wood meshed only where the branch radius is at least
    LOD1_MIN_RADIUS_M, and a random LOD1_CARD_SHARE of the leaf cards, each enlarged so the crown keeps about the
    same cover (area x 1/share); the radius threshold rises until the wood fits a budget of 3,000 + 150 x height
    triangles. Same frame, same materials; a drawing simplification, not new evidence."""
    from .gltf import write_glb
    budget = int(3000 + 150 * spec.height)
    top = 0.6 * float(r.max())          # the trunk always stays
    for rmin in (LOD1_MIN_RADIUS_M, 0.12, 0.18, 0.25, 0.35, 0.5):
        wm1, _ = mesh_mod.wood_mesh(sk, r, tile_m=tile_m, tile_v_m=tile_v, min_radius_mesh=min(rmin, top),
                                    step_scale=4.0)
        if wm1.triangles <= budget:
            break
    rng = np.random.default_rng(spec.seed + 2)
    keep = rng.random(len(cards.pos)) < LOD1_CARD_SHARE
    c1 = foliage.Cards(cards.pos[keep], cards.normal[keep], cards.roll[keep],
                       cards.scale[keep] / math.sqrt(LOD1_CARD_SHARE), cards.variant[keep],
                       None if cards.shade is None else cards.shade[keep],
                       cards.inferred[keep] if cards.inferred is not None else None,
                       cards.openness[keep] if getattr(cards, "openness", None) is not None else None)
    ex = dict(extras or {})
    ex["lod"] = 1
    from PIL import Image
    h, w = atlas.shape[:2]
    small = np.asarray(Image.fromarray(atlas, "RGBA").resize((int(w * LOD1_ATLAS_SCALE), int(h * LOD1_ATLAS_SCALE)),
                                                              Image.LANCZOS))
    bh, bw = balb.shape[:2]
    bsmall = np.asarray(Image.fromarray(balb).resize((max(32, bw // 4), max(32, bh // 4)), Image.LANCZOS))
    sh = {k: v for k, v in (shared or {}).items() if k != "bark_normal"}
    size = write_glb(path, spec.key, wm1, bsmall, tile_m, c1, small, (4, 2), extras=ex, bark_normal=None,
                     seed=spec.seed, shared=sh, tint=tint)
    if os.environ.get("ARBORAMA_PACK", "1") != "0":
        from .glbpack import pack
        size = pack(path)["after"]
    return {"file": "lod1.glb", "bytes": size, "wood_triangles": wm1.triangles, "leaf_cards": int(keep.sum())}


def _kind(spec: Spec, arch_name: str) -> str:
    if spec.form == "palm":
        return "palm"
    if arch_name == "excurrent":
        return "conifer"
    if spec.stems > 1:
        return "multistem"
    return "big" if spec.height >= 18 else "broadleaf"


# ------------------------------------------------------------------ palms and cabbage trees

def _ringed_bark(colour, size=(256, 256), rings: int = 10, seed: int = 0):
    rng = np.random.default_rng(seed)
    from scipy import ndimage
    W, Hh = size
    yy = np.arange(Hh)[:, None] / Hh * rings
    ring = np.exp(-((yy - np.round(yy)) ** 2) / 0.004)
    hgt = 0.6 - 0.35 * ring + 0.05 * ndimage.gaussian_filter(rng.random((Hh, W)), 2, mode="wrap")
    hgt = np.broadcast_to(hgt, (Hh, W))
    base = np.asarray(colour, float)
    rgb = np.clip(base[None, None, :] * (0.7 + 0.5 * hgt)[..., None], 0, 1)
    return (rgb * 255).astype(np.uint8), np.clip(hgt, 0, 1)


def _strap_atlas(colour, rows: int = 4, size=(256, 64)):
    """Strap leaves (cabbage tree): a full-width blade with a midrib and parallel veins;
    rows by age as palm.frond_atlas."""
    W, Hh = size
    tints = [np.array([0.95, 1.06, 0.9]), np.array([1.0, 1.0, 1.0]), np.array([1.04, 1.0, 0.86]),
             np.array([1.15, 1.0, 0.72])]
    out = np.zeros((Hh * rows, W, 4), np.float32)
    yy, xx = np.mgrid[0:Hh, 0:W]
    acr = np.abs(yy - Hh / 2) / (Hh / 2)
    for k in range(rows):
        base = np.clip(np.asarray(colour) * tints[k], 0, 1)
        vein = 0.92 + 0.08 * np.cos(acr * 18 * np.pi)
        rib = np.where(acr < 0.08, 1.12, 1.0)
        rgb = base[None, None, :] * (vein * rib)[..., None] * (0.85 + 0.2 * (xx / W))[..., None]
        out[k * Hh:(k + 1) * Hh] = np.dstack([np.clip(rgb, 0, 1), np.ones((Hh, W))])
    return (out * 255).astype(np.uint8)


def frond_colour(spec: Spec):
    if spec.photo_colour:
        col = np.asarray(spec.photo_colour, float)
        col = col * np.clip(0.42 / max(col.mean(), 1e-3), 0.8, 2.0)
        return np.clip(col, 0, 1), {"status": "estimated", "basis": "the crown's lit colour in the orthophoto, "
                                                                     "brought to a sunlit mid level"}
    return np.array([0.45, 0.55, 0.24]), {"status": "guessed", "basis": "default sunlit palm green"}


def _mesh_cards(mesh) -> foliage.Cards:
    """A leaf mesh as cards, one a triangle (its centre, its normal, an edge whose square is its area), so the
    measures of arborama.quantities read fronds and strap leaves as they read a broadleaf crown's cards."""
    T = np.asarray(mesh.positions, float)[np.asarray(mesh.faces, int)]
    c = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    a2 = np.linalg.norm(c, axis=1)
    k = a2 > 1e-12
    n = int(k.sum())
    return foliage.Cards(T[k].mean(axis=1), c[k] / a2[k][:, None], np.zeros(n), np.sqrt(0.5 * a2[k]),
                         np.zeros(n, int), np.zeros(n, int), np.zeros(n, bool), np.ones(n))


def build_palm_like(spec: Spec, out_dir: str, log=print, parts: dict | None = None) -> dict:
    """Palms and cabbage trees: a template fitted to the height and spread. The stem is built at the spec's stem
    diameter (measured, or estimated from the allometry, or an uncertainty member's draw), as other trees are."""
    from ..quantities import stem_at
    from .gltf import write_glb
    t0 = time.time()
    os.makedirs(out_dir, exist_ok=True)
    rng = np.random.default_rng(spec.seed)
    cabbage = (spec.genus in CABBAGE_GENERA) or (spec.genus is None and spec.crown_radius < 2.2 and spec.height < 9)
    H, R = spec.height, spec.crown_radius
    ldir = _lean_dir(spec.trunk_lean_deg, spec.lean_bearing_deg)
    col, cbasis = frond_colour(spec)
    B = dict(spec.basis)
    nodes, parents = [np.array([0.0, 0.0, -0.12])], [-1]
    extra = []
    if cabbage:
        th = float(np.clip(spec.trunk_height, 0.8, 0.6 * H))
        top = ldir * th / ldir[2]
        for p in _chain(nodes[0], top, 0.3):
            nodes.append(p)
            parents.append(len(nodes) - 2)
        fork = len(nodes) - 1
        k = int(np.clip(round(2 + R * 1.3 + rng.normal(0, 0.5)), 2, 9))
        heads = []
        A = spec.pts[spec.pts[:, 2] > H * 0.6] if len(spec.pts) >= 20 else np.zeros((0, 3))
        for q in range(k):
            if len(A) >= k:
                hp = A[rng.integers(len(A))].copy()
                hp[2] = min(hp[2], H - 0.5)
            else:
                ph = q * GOLDEN
                rr = R * 0.6 * math.sqrt((q + 0.5) / k)
                hp = np.array([rr * math.sin(ph), rr * math.cos(ph), H - 0.6 - rng.uniform(0, 0.25 * (H - th))])
            mid = 0.5 * (nodes[fork] + hp) + np.r_[0, 0, 0.15 * (hp[2] - nodes[fork][2])]
            last = fork
            for p in np.vstack([_chain(nodes[fork], mid, 0.3), _chain(mid, hp, 0.3)]):
                nodes.append(p)
                parents.append(last)
                last = len(nodes) - 1
            heads.append(last)
        P = np.asarray(nodes)
        par = np.asarray(parents)
        # branches at least 8 cm thick, unless that would thicken the stem where its diameter is set (1.4 m)
        r, rinfo = pipe_radii(P, par, spec.dbh, spec.stems > 1, r_min=CABBAGE_BRANCH_MIN_RADIUS_M)
        curves, ages = [], []
        for h in heads:
            C = P[h]
            n = 46
            for q in range(n):
                a = q / (n - 1)
                el = 75 - 115 * a + rng.normal(0, 6)
                L = 0.75 * rng.uniform(0.85, 1.1) * (0.6 + 0.4 * math.sin(math.pi * min(1, 0.3 + a)))
                curves.append(palm._frond_points(C + np.r_[0, 0, -0.25 * a], q * GOLDEN, el, L, 15 * a, n=6))
                ages.append(a)
        fm = palm.frond_mesh_v2(curves, ages, width_m=0.07, fold_deg=12)
        fatlas = _strap_atlas(col)
        sk = skel_mod.Skeleton(P, par, np.zeros(len(P)), np.ones(len(P), int), np.zeros(0, int), 0.3)
        bark_alb, hgt = textures.procedural_bark((0.45, 0.42, 0.37), size=(256, 256), style="furrowed", seed=3)
        bark_n = textures.normal_map(hgt)
        tile = 0.4
        wm, minfo = mesh_mod.wood_mesh(sk, r, tile_m=tile, tile_v_m=tile)
        extra.append(("fronds", fm, fatlas, {"alpha_cutoff": 0.45, "double": True, "rough": 0.6}))
        arch_name = "cabbage_tree"
        binfo = {"source": "procedural", "style": "furrowed", "evidence": "guessed",
                 "basis": "procedural corky bark in a general cabbage-tree colour (not measured)"}
        finfo = {"heads": len(heads), "leaves": len(curves)}
        top_z = float(max(fm.positions[:, 2].max(), wm.positions[:, 2].max()))
        reach = float(np.percentile(np.hypot(fm.positions[:, 0], fm.positions[:, 1]), 95))
        dbh_model = stem_at(P, par, r, 1.4, spec.stems > 1)[1]
        dbh_part = dict(B["dbh"])
        wood = (P, par, r)
    else:
        if spec.genus in PALM_GENERA:
            pg = PALM_GENERA[spec.genus]
        elif H >= 10 and R >= 3:
            pg = PALM_GENERA["Phoenix"]     # a big palm crown: Canary Island date palm form
        else:
            pg = PALM_GENERA["_generic"]
        # An inventory's crown height for a palm often counts much of the stem, so the
        # crown depth comes from the frond length instead: young fronds rise ~0.8 L above the crown centre, old ones hang
        # ~0.6 L below it.
        Lp = pg["prior"]
        crown_h = 1.4 * Lp
        r0 = spec.dbh / 2
        dbh_part = dict(B["dbh"])
        if dbh_part.get("status") != "measured":
            dbh_part["basis"] = (f"{dbh_part['basis']}; a fit to trees with branched crowns, which palm stems do not "
                                 "follow (no palm fit is used)")
            dbh_part["template_value"] = round(2 * pg["r0"], 3)     # a usual stem for this palm; not used
        k = int(min(max(spec.stems, 1), 4))
        if k > 1:
            r0 = r0 / math.sqrt(k) * 1.15
            dbh_part["built_value"] = round(2 * r0, 3)
            dbh_part["built_limit"] = (f"a clump of {k} stems shares the diameter: each stem is built at "
                                       f"1.15 / sqrt({k}) of it")
        if pg["bark"] == "ringed":
            bark_alb, hgt = _ringed_bark(pg["stem_colour"], seed=1)
        else:
            bark_alb, hgt = textures.procedural_bark(pg["stem_colour"], size=(256, 256),
                                                     style="diamond" if pg["bark"] == "diamond" else "furrowed", seed=1)
        bark_n = textures.normal_map(hgt, strength=4.0)
        tile = 2 * np.pi * r0 / 4
        fatlas = palm.frond_atlas(col)
        stems_m, fr_m, pine_m, shaft_m, all_curves, axes = [], [], [], [], [], []
        finfo = {"stems": k}
        for q in range(k):
            Hq = H * (1.0, 0.86, 0.74, 0.63)[q]
            if k == 1:
                base, dq = np.zeros(2), ldir
            else:
                # a clump: stems round a small circle, each leaning outward 5-12 degrees
                ang = q * 2 * np.pi / k + spec.seed % 7
                out = np.array([math.sin(ang), math.cos(ang)])
                base = 0.25 * min(R, 1.5) * out
                dq = _unit(np.r_[math.tan(math.radians(5 + 7 * q / max(k - 1, 1))) * out, 1.0])
            zc = float(np.clip(Hq - 0.8 * Lp, 1.0, Hq - 0.5))
            C = np.r_[base + dq[:2] / dq[2] * zc, zc]
            Rq = R if k == 1 else R * (0.75, 0.6, 0.55, 0.5)[q]
            curves, ages, fi = palm.template_fronds(C, Hq, crown_h, 2 * Rq, n=max(8, pg["fronds"] // (1 if k == 1 else 2)),
                                                    stem_r=r0, seed=(spec.seed + q) % 9973,
                                                    length_bounds=pg["length"], length_prior=pg["prior"])
            if q == 0:
                finfo.update(fi)
            fr_m.append(palm.frond_mesh_v2(curves, ages, width_m=pg["width"], seed=q))
            stems_m.append(palm.straight_stem_mesh(base, dq, r0, zc - 0.5, tile, tile))
            if pg.get("pineapple"):
                pine_m.append(palm.leaf_base_mesh(C, dq, r0, zc - 1.5, zc + 0.35, tile_m=tile * 0.6))
            if pg.get("crownshaft"):
                shaft_m.append(palm.leaf_base_mesh(C, dq, r0 * 0.95, zc - 1.6, zc + 0.1, tile_m=tile))
            all_curves += list(curves)
            axes.append((base, dq, zc, len(curves)))
        wm = mesh_mod.merge(stems_m)
        fm = mesh_mod.merge(fr_m)
        if pine_m:
            pc = np.clip(np.asarray(pg["stem_colour"]) * np.array([1.05, 0.95, 0.8]), 0, 1)
            pa, ph = textures.procedural_bark(pc, size=(256, 256), style="diamond", seed=2)
            extra.append(("leaf_bases", mesh_mod.merge(pine_m), pa, {"mirror": True, "normal": textures.normal_map(ph, 6.0),
                                                                     "alpha_cutoff": None, "double": False, "rough": 0.95}))
        if shaft_m:
            ca = np.full((64, 64, 3), (np.asarray(pg["crownshaft"]) * 255).astype(np.uint8), np.uint8)
            extra.append(("crownshaft", mesh_mod.merge(shaft_m), ca, {"alpha_cutoff": None, "double": False, "rough": 0.5}))
        extra.append(("fronds", fm, fatlas, {"alpha_cutoff": 0.45, "double": True, "rough": 0.6}))
        # skeleton: stems from the root, fronds from each stem top
        P, par = [np.array([[0.0, 0.0, -0.12]])], [np.array([-1])]
        off = 1
        ci = 0
        stem_idx = [0]
        for base, dq, zc, nc in axes:
            n_ax = 12
            zz = np.linspace(0, zc, n_ax)
            axis = np.c_[base[0] + zz * dq[0] / dq[2], base[1] + zz * dq[1] / dq[2], zz]
            P.append(axis)
            par.append(np.r_[0, off + np.arange(n_ax - 1)])
            stem_idx += list(range(off, off + n_ax))
            top = off + n_ax - 1
            off += n_ax
            for cc in all_curves[ci:ci + nc]:
                P.append(cc)
                par.append(np.r_[top, off + np.arange(len(cc) - 1)])
                off += len(cc)
            ci += nc
        P = np.vstack(P)
        par = np.concatenate(par)
        r = np.full(len(P), 0.03)
        r[stem_idx] = r0
        rinfo = {"stem_radius_m": round(r0, 3)}
        minfo = {"triangles": wm.triangles}
        arch_name = "palm_template"
        binfo = {"source": "procedural", "style": pg["bark"], "evidence": "guessed",
                 "basis": f"procedural {pg['bark']} palm stem in a general colour (not measured)"}
        top_z = float(max(fm.positions[:, 2].max(), wm.positions[:, 2].max()))
        reach = float(np.percentile(np.hypot(fm.positions[:, 0], fm.positions[:, 1]), 95))
        dbh_model = 2 * r0
        # the stems alone: fronds are leaves, not wood, in the measures over the model
        si = np.asarray(stem_idx)
        wood = (P[si], np.where(par[si] < 0, -1, np.searchsorted(si, np.maximum(par[si], 0))), r[si])
    glb = os.path.join(out_dir, "lod0.glb")
    B["dbh"] = dbh_part
    ev_sum = {"geometry": "guessed", "position": B["position"]["status"], "height": B["height"]["status"],
              "spread": B["crown_radius"]["status"], "crown_base": B["crown_base"]["status"],
              "dbh": B["dbh"]["status"], "envelope": B["envelope"]["status"], "branching": "guessed",
              "leaves": "guessed", "leaf_colour": cbasis["status"]}
    ev_sum["how_we_know"] = (("Cabbage-tree form" if cabbage else "Palm form") + " drawn from a template fitted to "
                             + ("its inventory height and stems" if spec.inventory else
                                "this crown's airborne LiDAR height") + "; fronds and leaves are not measured.")
    size = write_glb(glb, spec.key, wm, bark_alb, tile, None, None, None,
                     extras={"tree_id": spec.key, "kind": "palm", "species": spec.species, "genus": spec.genus,
                             "class": spec.cls, "evidence": ev_sum},
                     bark_normal=bark_n, extra_meshes=extra)
    err = top_z - H
    checks = {
        "height_error_m": {"model_top_m": round(top_z, 2), "target_m": round(H, 2), "value": round(err, 2),
                           "pass": abs(err) <= max(0.5, 0.05 * H)},
        "crown_radius_m": {"model_p95_m": round(reach, 2), "target_m": round(R, 2), "value": round(reach - R, 2),
                           "pass": abs(reach - R) <= max(0.6, 0.25 * R)},
        "base_gap_m": {"value": round(float(wm.positions[:, 2].min()), 3),
                       "pass": float(wm.positions[:, 2].min()) <= 0.05},
    }
    if len(spec.pts) >= 30:
        mp = np.vstack([fm.positions, wm.positions])
        iou, areas, _ = top_iou(spec.pts, mp, np.full(len(mp), 0.15))
        checks["envelope_iou_top"] = {"value": round(iou, 3), **areas, "reference": "airborne returns",
                                      "pass": iou >= 0.6}
    checks["passed"] = sum(1 for v in checks.values() if isinstance(v, dict) and v.get("pass"))
    checks["of"] = sum(1 for v in checks.values() if isinstance(v, dict) and "pass" in v)
    checks["failed"] = [k for k, v in checks.items() if isinstance(v, dict) and "pass" in v and not v["pass"]]
    ev_parts = dict(B)
    ev_parts["architecture"] = _p("guessed", "cabbage-tree form: a branched stem with tufts of strap leaves"
                               if cabbage else f"palm template (arborama.trees.palm) fitted to the height, crown height and "
                                               f"spread; {spec.genus or 'generic'} frond count and length")
    ev_parts["bark"] = _p(binfo["evidence"], binfo["basis"])
    ev_parts["leaf_colour"] = _p(cbasis["status"], cbasis["basis"])
    ev_parts["leaf_texture"] = _p("guessed", "procedural strap leaves" if cabbage else "procedural frond texture")
    evidence = {"schema": SCHEMA_EVIDENCE, "key": spec.key, "class": spec.cls, "summary": ev_sum, "parts": ev_parts,
                "checks": {k: v for k, v in checks.items()}, "check_reference": CHECK_REFERENCE}
    stats = {"tree_id": spec.key, "key": spec.key, "kind": "palm", "class": spec.cls, "species": spec.species,
             "genus": spec.genus, "form": spec.form, "architecture": arch_name, "procedural": True,
             "height_inventory_m": H if spec.inventory.get("height_m") else None,
             "height_model_m": round(top_z, 2),
             "dbh_inventory_cm": round(spec.dbh * 100, 1) if B["dbh"]["status"] == "measured" else None,
             "dbh_model_cm": round(dbh_model * 100, 1), "dbh_source": {"status": B["dbh"]["status"],
                                                                         "basis": B["dbh"]["basis"]},
             "stems_inventory": spec.stems if spec.basis["stems"]["status"] == "measured" else None,
             "fronds": finfo, "radii": rinfo, "wood_mesh": minfo, "bark_texture": binfo,
             "foliage": {"atlas": {"patches": 0, "source": "procedural"}, "colour_srgb": [round(float(x), 3) for x in col]},
             # no side-outline check for template palms (no side reference); the top view is
             # checks.envelope_iou_top. outline_iou is kept, empty, for readers that look it up
             "checks": {**checks, "outline_iou": {"value": None, "note": "not computed for template palms; "
                                                                         "see envelope_iou_top (top view)"}},
             "triangles": {"wood": wm.triangles, "fronds": sum(e[1].triangles for e in extra),
                           "total": wm.triangles + sum(e[1].triangles for e in extra)},
             "leaf_cards": 0, "glb_bytes": size, "seconds": round(time.time() - t0, 1)}
    _write_json(os.path.join(out_dir, "evidence.json"), evidence)
    write_skeleton(os.path.join(out_dir, "skeleton.json"), P, par, r)
    # last: the trees stage takes a tree with its stats.json as finished
    _write_json(os.path.join(out_dir, "stats.json"), stats)
    log(f"[{spec.key}] {arch_name}: checks {checks['passed']}/{checks['of']} failed {checks['failed']}")
    if parts is not None:           # the model itself, for measures over it (arborama.uncertainty)
        wp, wpar, wr = wood
        # the crown is a template, not grown into the envelope, so every band-sector is of class 'profile'
        env = Envelope(spec.pts, H, spec.crown_base, float(max(1.3 * R, 1.0)), spec.form, R)
        env.cls[:] = 0
        parts.update({"skeleton": skel_mod.Skeleton(wp, wpar, np.zeros(len(wp)), np.ones(len(wp), int),
                                                    np.zeros(0, int), 0.3),
                      "radii": wr, "cards": _mesh_cards(fm), "env": env,
                      "opaque": float((fatlas[..., 3] > 0.45 * 255).mean())})     # the GLB's alpha cutoff
    return stats


# ------------------------------------------------------------------ evidence, output

def make_evidence(spec: Spec, arch_name, ginfo, rinfo, binfo, ratio, cinfo, checks, env) -> dict:
    parts = dict(spec.basis)
    parts["architecture"] = _p("guessed", f"{arch_name} form for {spec.genus or spec.form.replace('_', ' ')} "
                                          "(arborama.trees.procedural ARCH)")
    parts["branching"] = _p("guessed", "space colonisation (Runions et al. 2007) towards the airborne returns and "
                                       "an interior fill of the envelope", **{k: ginfo[k] for k in (
                                           "attractors", "attractors_reached_share", "nodes")})
    parts["wood_radii"] = _p("estimated", "pipe model (exponent 2) from the tips, scaled to the DBH at 1.4 m",
                             rule=rinfo.get("dbh_rule"))
    parts["bark"] = _p("estimated" if binfo.get("source") == "photo" else
                       ("guessed" if binfo.get("evidence") == "guessed" else "estimated"), binfo.get("basis", ""),
                       evidence=binfo.get("evidence"))
    parts["leaf_texture"] = _p(spec.atlas_evidence if spec.atlas_evidence in ("measured", "estimated") else "guessed",
                               spec.atlas_basis or "leaf library")
    parts["leaf_colour"] = (_p("estimated", "orthophoto crown colour relative to the median of the trees sharing "
                                            "this leaf atlas (linear ratio, softened; brightness clamped 0.8-1.25, hue 0.93-1.07)",
                               ratio=[round(float(x), 3) for x in ratio])
                            if ratio is not None else
                            _p(spec.atlas_colour_evidence if spec.atlas_colour_evidence in ("measured", "estimated")
                               else "guessed", "the leaf atlas's own colour (" + (spec.atlas_basis or "leaf library")
                               + "), no ortho tint"))
    parts["foliage_density"] = foliage_density_part(spec.basis["transparency"], cinfo["sky_through_target"],
                                                    cinfo["sky_through_model"])
    parts["twigs"] = _p("guessed", "twig ends of the colonisation; leaves along the last "
                                   f"{cinfo.get('shoot_m', 0)} m of each twig")
    errors = {"height_m": checks["height_error_m"]["value"], "envelope_iou_top": checks["envelope_iou_top"]["value"],
              "outline_iou_side": checks["outline_iou"]["value"],
              "crown_radius_sectors_median_abs_m": checks["crown_radius_sectors"].get("value"),
              "sky_through": round(cinfo["sky_through_model"] - cinfo["sky_through_target"], 3)}
    summary = {"geometry": "guessed", "position": spec.basis["position"]["status"],
               "height": spec.basis["height"]["status"], "spread": spec.basis["crown_radius"]["status"],
               "crown_base": spec.basis["crown_base"]["status"],
               "dbh": spec.basis["dbh"]["status"], "envelope": spec.basis["envelope"]["status"],
               "branching": "guessed", "leaves": parts["leaf_texture"]["status"],
               "leaf_colour": parts["leaf_colour"]["status"],
               "foliage_density": parts["foliage_density"]["status"]}
    summary["how_we_know"] = how_line(spec, summary)
    return {"schema": SCHEMA_EVIDENCE, "key": spec.key, "class": spec.cls, "summary": summary, "parts": parts,
            "errors": errors, "checks": {"passed": checks["passed"], "of": checks["of"], "failed": checks["failed"]},
            "check_reference": CHECK_REFERENCE}


def foliage_density_part(transparency: dict, target: float, model: float) -> dict:
    """Evidence for the leaf density: the transparency's own status when the cards were tuned
    to it, 'estimated' when the target had to be moved into the tuning range."""
    want = transparency.get("value")
    moved = want is not None and abs(float(want) - float(target)) > 1e-3
    status = transparency.get("status", "guessed")
    if moved and status == "measured":
        status = "estimated"
    basis = ("cards sized and thinned so the sky seen through the crown from the side matches the transparency "
             "target")
    if moved:
        basis += (f"; the {transparency.get('status')} transparency {want:.2f} is outside the "
                  f"{SKY_RANGE[0]:.2f}-{SKY_RANGE[1]:.2f} the cards are tuned to, so the target is {target:.2f}")
    return _p(status, basis, target=round(float(target), 3), model=round(float(model), 3),
              transparency=None if want is None else round(float(want), 3))


def how_line(spec: Spec, summary: dict) -> str:
    """The one-line account a viewer shows, written from the evidence summary."""
    lidar = spec.sources.get("lidar", "airborne LiDAR")
    if summary.get("envelope") == "guessed":
        shape = ("Shape drawn by a growth model from its height, crown base and spread and a growth-form outline: "
                 f"too few {lidar} returns to trace this crown.")
    else:
        shape = f"Shape drawn by a growth model inside this crown's own {lidar} returns."
    if spec.inventory:
        return shape + f" Sized by its {spec.sources.get('inventory', 'inventory record')}. Branches are not measured."
    return shape + " Trunk position and size are estimated; branches are not measured."


def _write_json(path, obj):
    tmp = path + ".partial"
    with open(tmp, "w") as f:
        json.dump(obj, f, indent=1, default=lambda o: o.item() if hasattr(o, "item") else str(o))
    os.replace(tmp, path)


def _write_json_compact(path, obj):
    tmp = path + ".partial"
    with open(tmp, "w") as f:
        json.dump(obj, f, separators=(",", ":"))
    os.replace(tmp, path)


def write_skeleton(path, pos, parent, r):
    _write_json_compact(path, {"pos_local_m": np.round(pos, 3).tolist(), "parent": np.asarray(parent).tolist(),
                       "radius_m": np.round(r, 4).tolist(), "frame": FRAME})


def debug_views(path, spec, env, attract, air, sk, r, cards, rasters, checks, size=420):
    """Three panels: side view (attractors grey, airborne black, skeleton brown by radius,
    cards green), top view of the footprint comparison (airborne only light, model only
    dark, both mid), and a text line."""
    from PIL import ImageDraw
    panels = []
    P = np.vstack([attract, sk.pos, cards.pos]) if len(cards.pos) else np.vstack([attract, sk.pos])
    lo = np.r_[P[:, 0].min(), P[:, 2].min()]
    span = max(np.ptp(P[:, 0]), np.ptp(P[:, 2])) * 1.05 + 1e-6

    def uv(Q):
        return (((Q[:, 0] - lo[0]) / span) * (size - 1)).astype(int), (size - 1 - ((Q[:, 2] - lo[1]) / span) * (size - 1)).astype(int)
    im = Image.new("RGB", (size, size), "white")
    a = np.asarray(im).copy()
    u, v = uv(attract)
    ok = (u >= 0) & (u < size) & (v >= 0) & (v < size)
    a[v[ok], u[ok]] = (200, 200, 200)
    if len(air):
        u, v = uv(air)
        ok = (u >= 0) & (u < size) & (v >= 0) & (v < size)
        a[v[ok], u[ok]] = (60, 60, 60)
    im = Image.fromarray(a)
    d = ImageDraw.Draw(im)
    su, sv = uv(sk.pos)
    for i in range(1, len(sk.pos)):
        p = sk.parent[i]
        w = max(1, int(round(r[i] / span * size * 2)))
        d.line([(su[p], sv[p]), (su[i], sv[i])], fill=(120, 80, 40), width=w)
    if len(cards.pos):
        cu, cv = uv(cards.pos)
        for x, y in zip(cu[::3], cv[::3]):
            d.point((x, y), fill=(40, 140, 70))
    panels.append(im)
    g, m, _, _ = rasters
    top = np.full(g.shape + (3,), 255, np.uint8)
    top[g & ~m] = (110, 170, 230)      # returns only: light blue
    top[m & ~g] = (230, 160, 40)       # model only: orange
    top[g & m] = (90, 90, 90)          # both: grey
    ti = Image.fromarray(np.flipud(np.transpose(top, (1, 0, 2)))).resize((size, size), Image.NEAREST)
    panels.append(ti)
    out = Image.new("RGB", (2 * size, size + 40), "white")
    out.paste(panels[0], (0, 0))
    out.paste(panels[1], (size, 0))
    dd = ImageDraw.Draw(out)
    dd.text((6, size + 4), f"{spec.key} {spec.genus or spec.form} H {spec.height:.1f} m  checks {checks['passed']}/"
                           f"{checks['of']}  top IoU {checks['envelope_iou_top']['value']}", fill=(0, 0, 0))
    dd.text((6, size + 20), "top view: grey both, blue returns only, orange model only", fill=(0, 0, 0))
    out.save(path)
