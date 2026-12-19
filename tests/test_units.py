# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
import math

import numpy as np
import pytest


def test_linz_tile_bounds():
    from arborama.providers import linz
    # header bounds of CL2_BQ31_2019_1000_1934.laz (LINZ Wellington City 2019-20)
    assert linz.tile_bounds("CL2_BQ31_2019_1000_1934.laz") == (1747840.0, 5428320.0, 1748320.0, 5429040.0)
    assert linz.tile_bounds("BP31_500_097091.json") is not None
    assert linz.sheet_of(1747975, 5428432) == "BQ31"
    t = linz.tiles_for_bbox(1747712, 5427826, 1748401, 5428756, 1000)
    assert ("BQ31", "1934") in t and len(t) == 6


def test_jucker_global_equation():
    from arborama.trees import allometry
    p = allometry.params("global")
    assert allometry.dbh_cm(p, "broadleaf", 10, 10) == pytest.approx(0.557 * 100 ** 0.809 * math.exp(0.056 ** 2 / 2))
    q = allometry.params("australasia_temperate_mixed")
    assert (q["conifer"]["a"], q["conifer"]["b"]) == (0.603, 0.891)
    with pytest.raises(KeyError):
        allometry.params("nowhere")


def test_crowns_split_two_bumps():
    from arborama import crowns
    yy, xx = np.mgrid[0:120, 0:120] * 0.5
    chm = 15 * np.exp(-((xx - 20) ** 2 + (yy - 30) ** 2) / 30) + 12 * np.exp(-((xx - 40) ** 2 + (yy - 30) ** 2) / 30)
    lab, table = crowns.segment(chm.astype(np.float32), 0.5, 3.0, 4.0)
    assert len(table) == 2
    assert sorted(round(t["height"]) for t in table) == [12, 15]


def test_vegetation_classifier():
    from arborama import lidar
    rng = np.random.default_rng(0)
    n = 4000
    # a flat roof (single returns, 6 m) and a rough canopy (multi returns)
    x = np.r_[rng.random(n) * 10, 20 + rng.random(n) * 10]
    y = rng.random(2 * n) * 10
    hag = np.r_[np.full(n, 6.0), 2 + rng.random(n) * 8]
    cls = np.ones(2 * n, np.uint8)
    nr = np.r_[np.ones(n), rng.integers(1, 4, n)]
    rn = np.ones(2 * n)
    v = lidar.classify_vegetation(x, y, hag, cls, rn, nr, (0, 0, 30, 10))
    assert v[:n].mean() < 0.05 and v[n:].mean() > 0.9


def test_sun_position_noon_summer_wellington():
    import importlib.util
    from pathlib import Path
    p = Path(__file__).resolve().parents[1] / "blender" / "arborama_blender" / "sun.py"
    spec = importlib.util.spec_from_file_location("sun", p)
    sun = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sun)
    s = sun.sun_for("2026-12-21T13:20", -41.28, 174.77, tz="Pacific/Auckland")
    assert 70 < s["elevation"] < 73          # solar noon near the solstice: 90 - 41.28 + 23.44
    assert abs(((s["azimuth_true"] + 180) % 360) - 180) < 10      # due north


def test_grid_convergence_matches_pyproj_sign():
    from arborama.outputs import grid_convergence
    # NZTM: east of the central meridian (173 E) in the southern hemisphere true north lies east of grid north
    assert 1.0 < grid_convergence("EPSG:2193", 174.767, -41.282) < 1.3


def test_drawn_atlas_layout():
    from arborama.trees import drawn_atlas
    a = drawn_atlas.draw_atlas("broadleaf", (0.3, 0.4, 0.2), seed=1)
    assert a.shape == (512, 1024, 4) and (a[..., 3] > 127).mean() > 0.15


def test_cli_help(capsys):
    from arborama import cli
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    for c in ("fetch", "build", "render", "serve"):
        assert c in out


def test_crown_merge_by_saddle():
    from arborama import crowns
    yy, xx = np.mgrid[0:120, 0:120] * 0.5
    # one broad crown with two bumps on top (a rough canopy model splits it) and a separate tree
    chm = 14 * np.exp(-((xx - 25) ** 2 + (yy - 30) ** 2) / 200) + 2 * np.exp(-((xx - 18) ** 2 + (yy - 30) ** 2) / 2) \
        + 2 * np.exp(-((xx - 32) ** 2 + (yy - 30) ** 2) / 2) + 12 * np.exp(-((xx - 50) ** 2 + (yy - 30) ** 2) / 20)
    _, split = crowns.segment(chm.astype(np.float32), 0.5, 3.0, 4.0)
    _, merged = crowns.segment(chm.astype(np.float32), 0.5, 3.0, 4.0, merge_drop_m=2.5)
    assert len(split) == 4 and len(merged) == 2
