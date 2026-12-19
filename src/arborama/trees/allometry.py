# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Allometry for trees whose stem was not measured.

DBH. Model of Jucker et al. (2017), "Allometric equations for integrating remote sensing imagery into forest
monitoring programmes", Global Change Biology 23: 177-190, doi:10.1111/gcb.13388:

    D = a * (H * CD) ** b * exp(s**2 / 2)

D stem diameter at breast height (cm), H total height (m), CD crown diameter (m), s the residual standard error
of the log-log fit (exp(s^2/2) corrects the bias of taking the log fit back to centimetres; Baskerville 1972).
The coefficients below are the paper's published fits (JUCKER: its global equation, and its separate
angiosperm and gymnosperm fits for some regions), not fitted to any local inventory. A scene with an inventory can fit its own coefficients
with `fit()` and pass them in; every tree says which coefficients it used.

Other defaults per group (crown base as a share of height, trunk height to the first fork as a share of the
crown base, foliage transparency) are stated defaults (the crown base from the USDA Urban Tree Database), labelled
'guessed' wherever a tree uses them. They apply only
when the airborne returns cannot give the value (a crown with very few returns).
"""
from __future__ import annotations

import math

import numpy as np

GROUPS = ("broadleaf", "conifer", "palm")

# Jucker et al. 2017. "global" is the paper's Eqn 6, one equation for all trees: D = 0.557 (H x CD)^0.809
# exp(0.056^2 / 2), where 0.056 is the residual standard error of the fit to binned data (the paper also gives
# 0.45, the spread of individual trees about it, for error bars). The other presets are the paper's separate
# angiosperm and gymnosperm fits for one biogeographic region and forest type (Supporting Information, Table S4);
# they keep the global s, whose correction factor is close to 1 either way.
JUCKER = {
    "global": {"broadleaf": (0.557, 0.809), "conifer": (0.557, 0.809),
               "label": "global equation (Eqn 6)"},
    "australasia_temperate_mixed": {"broadleaf": (0.769, 0.811), "conifer": (0.603, 0.891),
                                    "label": "Australasia, temperate mixed forests (Table S4)"},
    "nearctic_temperate_mixed": {"broadleaf": (0.367, 0.887), "conifer": (0.861, 0.755),
                                 "label": "Nearctic, temperate mixed forests (Table S4)"},
    "palearctic_temperate_mixed": {"broadleaf": (0.694, 0.730), "conifer": (1.004, 0.730),
                                   "label": "Palearctic, temperate mixed forests (Table S4)"},
}
# Not Jucker et al.: the same model form fitted to open urban data, the USDA Forest Service Urban Tree Database
# (McPherson, van Doorn and Peper 2016, RDS-2016-0005, doi:10.2737/RDS-2016-0005; single-stem trees with DBH > 2 cm, height > 1.5 m and crown
# diameter > 0.5 m; broadleaf n = 12,132, conifer n = 1,263). Reproduce with tools/fit_utd_allometry.py.
UTD_URBAN = {"broadleaf": (1.7596, 0.6501, 0.3159), "conifer": (2.5770, 0.6040, 0.3242)}
UTD_CITE = ("USDA Urban Tree Database (McPherson, van Doorn and Peper 2016, RDS-2016-0005, "
            "doi:10.2737/RDS-2016-0005), "
            "Jucker et al. 2017 model form fitted by Arborama")
JUCKER_S = 0.056
JUCKER_S_TREES = 0.45
CITE = "Jucker et al. 2017, Global Change Biology 23:177-190, doi:10.1111/gcb.13388"
# Live crown ratio: medians of the USDA Forest Service Urban Tree Database (McPherson, van Doorn and Peper 2016,
# RDS-2016-0005, doi:10.2737/RDS-2016-0005; 12,576 broadleaf and 1,319 conifer street trees): 0.75 and 0.83, so a crown base at 0.25 and 0.17
# of the height. Street trees are pruned for clearance, so these crown bases run high for park trees.
UTD = ("median live crown ratio of the USDA Urban Tree Database (McPherson, van Doorn and Peper 2016, RDS-2016-0005, "
       "doi:10.2737/RDS-2016-0005)")
DEFAULTS = {
    "broadleaf": {"crown_base_share": 0.25, "crown_base_source": UTD,
                  "trunk_share_of_base": 0.8, "transparency": 0.25,
                  "transparency_source": "stated default within the 0.10-0.35 range the leaf tuning uses"},
    "conifer": {"crown_base_share": 0.17, "crown_base_source": UTD,
                "trunk_share_of_base": 0.9, "transparency": 0.22,
                "transparency_source": "stated default within the 0.10-0.35 range the leaf tuning uses"},
    "palm": {"crown_base_share": 0.6, "crown_base_source": "stated default (palm stems), not measured",
             "trunk_share_of_base": 1.0, "transparency": 0.3, "transparency_source": "stated default"},
}


def group_of(form: str | None) -> str:
    if form in ("conifer", "kauri"):
        return "conifer"
    if form == "palm":
        return "palm"
    return "broadleaf"


def params(preset: str = "global") -> dict:
    """Parameters per group for a Jucker et al. (2017) preset (JUCKER keys). Palms use the broadleaf DBH fit only
    as a fallback (the palm template sets its own stem)."""
    if preset == "usda_utd_urban":
        out = {}
        for g in GROUPS:
            a, b, s = UTD_URBAN["conifer" if g == "conifer" else "broadleaf"]
            out[g] = {"a": a, "b": b, "s": 0.0, "s_trees": s, "source": UTD_CITE, "preset": preset, **DEFAULTS[g]}
        return out
    if preset not in JUCKER:
        raise KeyError(f"allometry preset {preset!r}; known: {', '.join(list(JUCKER) + ['usda_utd_urban'])}")
    j = JUCKER[preset]
    out = {}
    for g in GROUPS:
        a, b = j["conifer" if g == "conifer" else "broadleaf"]
        grp = "gymnosperm" if g == "conifer" else "angiosperm"
        src = f"{CITE}, {j['label']}" + ("" if preset == "global" else f", {grp} fit")
        out[g] = {"a": a, "b": b, "s": JUCKER_S, "s_trees": JUCKER_S_TREES, "source": src, "preset": preset,
                  **DEFAULTS[g]}
    return out


def dbh_cm(prm: dict, form: str | None, height: float, crown_diameter: float) -> float:
    p = prm.get(group_of(form)) or params()[group_of(form)]
    return float(p["a"] * (height * crown_diameter) ** p["b"] * math.exp(p["s"] ** 2 / 2))


def _num(v):
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def fit(records: list[dict], min_trees: int = 12, source: str = "fitted to the scene's inventory", preset: str = "global") -> dict:
    """Fit a and b per group to an inventory the user supplies (records: form, height, crown_diameter, dbh_cm,
    stems). Single-stem trees only. Groups with fewer than min_trees records keep the published values."""
    out = params(preset)
    for g in GROUPS:
        good = [r for r in records if group_of(r.get("form")) == g and r.get("stems") in (None, 1, 1.0)
                and all((_num(r.get(k)) or 0) > 0 for k in ("height", "crown_diameter", "dbh_cm"))]
        if len(good) < min_trees:
            continue
        x = np.log([r["height"] * r["crown_diameter"] for r in good])
        y = np.log([r["dbh_cm"] for r in good])
        b, a_log = np.polyfit(x, y, 1)
        res = y - (a_log + b * x)
        s = float(np.sqrt((res ** 2).sum() / max(len(good) - 2, 1)))
        out[g].update({"a": float(np.exp(a_log)), "b": float(b), "s": s, "n": len(good),
                       "source": f"{source} (Jucker et al. 2017 form), n = {len(good)}"})
    return out
