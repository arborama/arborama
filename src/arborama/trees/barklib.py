# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Procedural bark by genus or growth form.

A tiling bark texture (arborama.trees.textures.procedural_bark: furrowed, smooth or diamond pattern) in a
general bark colour for the genus (GENUS_GUESS) or growth form (FORM_GUESS). The colours are general
descriptions of each genus's mature bark, not measurements, and every tree that uses one says so: evidence
'guessed'. Photo bark from the CC0 library (arborama.library.bark_for) takes precedence when installed.
"""
from __future__ import annotations

from . import textures

# Pattern by genus for procedural bark (textures.procedural_bark styles). Colours are
# general descriptions of each genus's mature bark, sRGB 0-1: guessed, not measured.
GENUS_GUESS = {
    "Quercus": ((0.36, 0.33, 0.29), "furrowed"), "Ulmus": ((0.36, 0.32, 0.27), "furrowed"),
    "Fraxinus": ((0.42, 0.40, 0.36), "furrowed"), "Pinus": ((0.33, 0.27, 0.22), "furrowed"),
    "Sequoia": ((0.42, 0.27, 0.19), "furrowed"), "Sequoiadendron": ((0.45, 0.28, 0.19), "furrowed"),
    "Metasequoia": ((0.45, 0.32, 0.24), "furrowed"), "Taxodium": ((0.45, 0.33, 0.25), "furrowed"),
    "Podocarpus": ((0.43, 0.31, 0.25), "furrowed"), "Dacrycarpus": ((0.40, 0.33, 0.28), "smooth"),
    "Dacrydium": ((0.40, 0.33, 0.29), "smooth"), "Araucaria": ((0.38, 0.33, 0.29), "furrowed"),
    "Agathis": ((0.50, 0.49, 0.46), "smooth"), "Platanus": ((0.55, 0.52, 0.44), "smooth"),
    "Betula": ((0.72, 0.71, 0.68), "smooth"), "Eucalyptus": ((0.62, 0.58, 0.50), "smooth"),
    "Melaleuca": ((0.62, 0.58, 0.50), "smooth"), "Lophostemon": ((0.45, 0.38, 0.30), "furrowed"),
    "Metrosideros": ((0.40, 0.35, 0.31), "furrowed"), "Vitex": ((0.47, 0.44, 0.40), "smooth"),
    "Prunus": ((0.38, 0.28, 0.25), "smooth"), "Acer": ((0.45, 0.43, 0.39), "smooth"),
    "Magnolia": ((0.47, 0.45, 0.41), "smooth"), "Populus": ((0.48, 0.47, 0.43), "furrowed"),
    "Ficus": ((0.52, 0.50, 0.46), "smooth"), "Alectryon": ((0.40, 0.37, 0.33), "smooth"),
    "Corynocarpus": ((0.45, 0.43, 0.39), "smooth"), "Syzygium": ((0.42, 0.37, 0.33), "smooth"),
    "Beilschmiedia": ((0.38, 0.34, 0.30), "smooth"), "Schinus": ((0.38, 0.33, 0.29), "furrowed"),
    "Pittosporum": ((0.42, 0.42, 0.40), "smooth"), "Gleditsia": ((0.33, 0.30, 0.27), "furrowed"),
    "Melia": ((0.40, 0.36, 0.32), "furrowed"), "Liquidambar": ((0.38, 0.34, 0.30), "furrowed"),
    "Tilia": ((0.40, 0.37, 0.33), "furrowed"), "Cupressus": ((0.42, 0.33, 0.27), "furrowed"),
}
FORM_GUESS = {
    "evergreen_broadleaf": ((0.42, 0.38, 0.33), "smooth"),
    "deciduous_broadleaf": ((0.38, 0.35, 0.31), "furrowed"),
    "conifer": ((0.40, 0.31, 0.25), "furrowed"),
    "kauri": ((0.50, 0.49, 0.46), "smooth"),
    "palm": ((0.50, 0.44, 0.37), "diamond"),
    "broadleaf": ((0.42, 0.38, 0.33), "smooth"),
    "unknown": ((0.42, 0.38, 0.33), "smooth"),
}


def choose(lib: dict | None, lib_dir: str | None, genus: str | None, form: str, seed: int = 0):
    """(albedo RGB uint8, normal RGB uint8, info) for a tree. lib and lib_dir are unused (kept for callers)."""
    if genus in GENUS_GUESS:
        (col, style), ev = GENUS_GUESS[genus], "guessed"
        basis = f"procedural {style} bark in a general {genus} bark colour (not measured)"
    else:
        (col, style), ev = FORM_GUESS.get(form, FORM_GUESS["unknown"]), "guessed"
        basis = f"procedural {style} bark in a general {form.replace('_', ' ')} bark colour (not measured)"
    alb, hgt = textures.procedural_bark(col, style=style, seed=seed)
    return alb, textures.normal_map(hgt), {"source": "procedural", "style": style, "genus": genus,
                                           "colour_srgb": [round(float(x), 3) for x in col], "evidence": ev,
                                           "basis": basis, "aspect_h_over_w": round(alb.shape[0] / alb.shape[1], 3)}
