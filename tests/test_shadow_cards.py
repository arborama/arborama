# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""One-day shadow: a leaf card shadows its own opaque area, also when it is smaller than a raster cell."""
from __future__ import annotations

import math

import numpy as np
import pytest

from arborama import quantities as Q
from arborama.trees.foliage import Cards


def _cards(P, scale):
    n = len(P)
    return Cards(np.asarray(P, float), np.tile([0, 0, 1.0], (n, 1)), np.zeros(n), np.full(n, float(scale)),
                 np.zeros(n, int), None, None, None)


@pytest.mark.parametrize("scale", [0.1, 0.4, 3.0])
def test_scattered_cards_shadow_their_own_area(scale):
    g = np.random.default_rng(0)
    n, side = 4000, 400.0
    P = np.c_[g.uniform(0, side, (n, 2)), g.uniform(3, 9, n)]
    twig = np.array([[0, 0, 0], [0, 0, 1e-3]]), np.array([-1, 0]), np.array([1e-6, 1e-6])
    area = scale ** 2 * 0.5
    want = side ** 2 * (1 - math.exp(-n * area / side ** 2))
    got = [Q.shadow_mask(_cards(P, scale), 0.5, *twig, d)[0].sum() * 0.0625 for d in Q.sun_directions(51.8)[::4]]
    assert np.mean(got) == pytest.approx(want, rel=0.06 if scale == 0.1 else 0.03)
