# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Development-only two-pass stem placement. Neither input is a surveyed stem."""

import copy
import numpy as np


def retain_diameter(display, predictor):
    """Use the original allometric estimate while displaying an experimental height."""
    if predictor.basis["dbh"]["status"] != "estimated" or display.basis["dbh"]["status"] != "estimated":
        raise ValueError("Trials must not override observed diameters")
    if predictor.form != display.form or predictor.crown_radius != display.crown_radius:
        raise ValueError("Keep the form and crown radius fixed")
    display.dbh = predictor.dbh
    display.estimates["dbh"] = predictor.estimates["dbh"]
    display.basis["dbh"] = copy.deepcopy(predictor.basis["dbh"])
    display.basis["dbh"]["predictor_height_m"] = predictor.estimates["height"]


def root_for_section(target_xy, offset_xy, fallback_xy):
    """Translate the base so a supported target describes the 1.3 m section. Flat terrain only."""
    anchor = np.asarray(target_xy if target_xy is not None else fallback_xy, float)
    offset = np.asarray(offset_xy, float)
    if anchor.shape != (2,) or offset.shape != (2,) or not np.isfinite([anchor, offset]).all():
        raise ValueError("Need finite horizontal coordinates in metres")
    if target_xy is None:
        return anchor, "centroid fallback"
    return anchor - offset, "estimated low-return centre at 1.3 m"
