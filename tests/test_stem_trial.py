# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from stem_trial import retain_diameter, root_for_section  # noqa: E402


def test_section_offset_and_abstention():
    target, delta = [2, 3], [.13, -.05]
    corrected, _ = root_for_section(target, delta, [0, 0])
    np.testing.assert_allclose(corrected + delta, target)
    fallback, why = root_for_section(None, delta, [0, 0])
    np.testing.assert_array_equal(fallback, [0, 0])
    assert "fallback" in why
    with pytest.raises(ValueError):
        root_for_section(target, [0, np.inf], [0, 0])


def test_keep_predictors_separate():
    def make(height, dbh):
        return SimpleNamespace(dbh=dbh, form="broadleaf", crown_radius=2,
                               estimates=dict(height=height, dbh=dbh), basis=dict(dbh=dict(status="estimated")))
    display, predictor = make(15, .28), make(14, .26)
    retain_diameter(display, predictor)
    assert display.estimates == {"height": 15, "dbh": .26}
    assert display.dbh == .26 and display.basis["dbh"]["predictor_height_m"] == 14
    assert "predictor_height_m" not in predictor.basis["dbh"]
    display.basis["dbh"]["status"] = "measured"
    with pytest.raises(ValueError):
        retain_diameter(display, predictor)
    with pytest.raises(ValueError):
        retain_diameter(make(14, .28), display)
    predictor.crown_radius = 9
    with pytest.raises(ValueError):
        retain_diameter(make(14, .28), predictor)
