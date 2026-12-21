# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
from pathlib import Path
import sys

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from flight_landmarks import landmarks  # noqa: E402


def test_isolated_returns():
    pts = np.zeros((30, 3))
    pts[:, 2] = np.r_[np.linspace(1, 3, 6), np.arange(4, 28)]
    pts[:, :2] = [12, -7]
    strip = 1 + np.arange(30) % 3
    r = landmarks(pts, strip, [13, -8])
    assert r["stem"]["low"] == [12, -7]
    assert r["height"]["strip_median"] == r["height"]["second"] == 26
    assert r["height"]["peak"] == 27
    assert r["height"]["p99"] == pytest.approx(26.71)
    for ids in [np.zeros(30), np.ones(30)]:
        r = landmarks(pts, ids, [13, -8])
        assert r["stem"]["low"] is None and r["height"]["strip_median"] is None
    pts[0, 0] += 6
    assert landmarks(pts, strip, [13, -8])["stem"]["low"] is None
    pts[0, 2] = 0
    assert landmarks(pts, strip, [13, -8])["stem"]["low"] is None
    with pytest.raises(ValueError):
        landmarks(pts[:8], strip[:8], [1, 2])
    pts[0, 2] = np.nan
    with pytest.raises(ValueError):
        landmarks(pts, strip, [1, 2])
