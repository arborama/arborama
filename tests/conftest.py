# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""A small synthetic scene, made offline: a sloping ground, three trees of different shapes, one building and an
orthophoto, in EPSG:2193, read through the 'files' provider. Every test that needs a built scene shares it."""
from __future__ import annotations

import os
from pathlib import Path

import numpy as np
import pytest

X0, Y0 = 1_750_000.0, 5_430_000.0
SIZE = 120.0


def _ground(x, y):
    return 20.0 + 0.05 * (x - X0) + 0.02 * (y - Y0)


def make_laz(path: Path, seed: int = 1):
    import laspy
    rng = np.random.default_rng(seed)
    pts = []
    # ground, 8 points/m2
    n = int(SIZE * SIZE * 8)
    gx, gy = X0 + rng.random(n) * SIZE, Y0 + rng.random(n) * SIZE
    pts.append((gx, gy, _ground(gx, gy) + rng.normal(0, 0.03, n), np.full(n, 2), np.ones(n), np.ones(n)))
    # trees: (centre, height, crown base, radius, shape)
    for cx, cy, h, cb, r, shape in ((30, 40, 14, 3, 5, "dome"), (75, 35, 18, 2, 3.2, "cone"), (60, 85, 9, 2, 3.5, "dome")):
        m = int(h * r * r * 25)
        u = rng.random(m)
        z = cb + (h - cb) * u ** 0.8
        t = (z - cb) / (h - cb)
        rr = r * (np.sin(np.pi * (0.1 + 0.9 * t)) ** 0.6 if shape == "dome" else (1 - 0.9 * t))
        a = rng.random(m) * 2 * np.pi
        d = rr * np.sqrt(rng.uniform(0.6, 1.0, m))
        x, y = X0 + cx + d * np.sin(a), Y0 + cy + d * np.cos(a)
        g = _ground(x, y)
        cls = np.where(z > 5, 5, 4)
        nr = rng.integers(1, 4, m)
        pts.append((x, y, g + z, cls, np.minimum(nr, rng.integers(1, 4, m)), nr))
    # building 12 x 8 m, roof 7 m above the ground
    k = 12 * 8 * 10
    bx, by = X0 + 90 + rng.random(k) * 12, Y0 + 70 + rng.random(k) * 8
    pts.append((bx, by, _ground(X0 + 96, Y0 + 74) + 7 + rng.normal(0, 0.03, k), np.full(k, 6), np.ones(k), np.ones(k)))
    x, y, z, c, rn, nr = (np.concatenate(v) for v in zip(*pts))
    # pulses: tree returns in pairs, ground and roof returns one a pulse; three flight strips
    per = [np.arange(len(p[0])) // (2 if k in (1, 2, 3) else 1) for k, p in enumerate(pts)]
    offset = np.r_[0, np.cumsum([int(v.max()) + 1 for v in per])[:-1]]
    pulse = np.concatenate([v + o for v, o in zip(per, offset)])
    hdr = laspy.LasHeader(point_format=6, version="1.4")
    hdr.scales = [0.001, 0.001, 0.001]
    hdr.offsets = [X0, Y0, 0]
    from pyproj import CRS
    hdr.add_crs(CRS.from_epsg(2193))
    las = laspy.LasData(hdr)
    las.x, las.y, las.z = x, y, z
    las.classification = c.astype(np.uint8)
    las.return_number = rn.astype(np.uint8)
    las.number_of_returns = nr.astype(np.uint8)
    las.gps_time = 3.0e8 + pulse * 1e-5
    las.point_source_id = (1 + pulse % 3).astype(np.uint16)
    las.write(str(path))


def make_ortho(path: Path):
    import rasterio
    from rasterio.transform import from_origin
    cell = 0.25
    n = int(SIZE / cell)
    yy, xx = np.mgrid[0:n, 0:n]
    wx, wy = X0 + (xx + 0.5) * cell, Y0 + SIZE - (yy + 0.5) * cell
    rgb = np.zeros((3, n, n), np.uint8)
    rgb[0], rgb[1], rgb[2] = 120, 130, 100
    for cx, cy, r in ((30, 40, 5), (75, 35, 3.2), (60, 85, 3.5)):
        m = np.hypot(wx - X0 - cx, wy - Y0 - cy) < r
        rgb[0][m], rgb[1][m], rgb[2][m] = 70, 110, 50
    with rasterio.open(path, "w", driver="GTiff", width=n, height=n, count=3, dtype="uint8", crs="EPSG:2193",
                       transform=from_origin(X0, Y0 + SIZE, cell, cell)) as d:
        d.write(rgb)


@pytest.fixture(scope="session")
def synthetic_scene(tmp_path_factory):
    root = tmp_path_factory.mktemp("scene")
    src = root / "src"
    (src / "lidar").mkdir(parents=True)
    (src / "ortho").mkdir()
    make_laz(src / "lidar" / "synthetic.laz")
    make_ortho(src / "ortho" / "synthetic.tif")
    os.environ["ARBORAMA_LIBRARY"] = str(root / "library")
    os.environ.pop("ARBORAMA_DATA", None)
    s = root / "scene"
    s.mkdir()
    (s / "scene.toml").write_text(f'''name = "synthetic"
title = "Synthetic test scene"
bbox = [{X0 + 10}, {Y0 + 10}, {X0 + SIZE - 10}, {Y0 + SIZE - 10}]
bbox_crs = "EPSG:2193"
crs = "EPSG:2193"
timezone = "Pacific/Auckland"

[lidar]
provider = "files"
path = "{src / 'lidar'}"
title = "Synthetic LiDAR"
licence = "CC0 1.0"
attribution = "Synthetic test data made by the Arborama tests"

[ortho]
provider = "files"
path = "{src / 'ortho'}"
title = "Synthetic orthophoto"
licence = "CC0 1.0"
attribution = "Synthetic test data made by the Arborama tests"

[build]
workers = 2
drape_cell_m = 0.25
''')
    from arborama import cli
    cli.main(["fetch", str(s)])
    cli.main(["build", str(s)])
    from arborama import config
    return config.load(s)
