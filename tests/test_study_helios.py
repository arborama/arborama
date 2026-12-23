# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The HELIOS++ input files and the survey noise of the study's simulations. HELIOS++ itself is not run here."""
from __future__ import annotations

import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "study" / "helios"))
import scene as sim  # noqa: E402

PRESET = {"height_m": 2500, "speed_m_s": 166, "pulse_hz": 1500000, "scan_hz": 300, "scan_angle_deg": 20,
          "strip_spacing_m": 570,
          "scanner": {"optics": "rotating", "beam_divergence_rad": 0.00023, "pulse_length_ns": 4, "max_returns": 7},
          "noise": {"platform_xy_sd_m": 0.2, "platform_z_sd_m": 0.03, "range_sd_m": 0.03, "strip_sd_m": 0.08}}
QSM = {"start": np.array([[5, 5, 1], [5, 5, 3.0]]), "axis": np.array([[0, 0, 2.0], [1, 0, 1]]),
       "length": np.array([2.0, 1.0]), "radius": np.array([0.2, 0.1])}


def _leaves(n=500):
    g = np.random.default_rng(0)
    c = np.c_[5 + g.uniform(-2, 2, (n, 2)), g.uniform(4, 9, n)]
    e = g.normal(size=(n, 2, 3)) * 0.05
    return np.stack([c, c + e[:, 0], c + e[:, 1]], 1).reshape(-1, 3), np.arange(3 * n).reshape(-1, 3)


def _area(v, f):
    T = v[f]
    return 0.5 * np.linalg.norm(np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0]), axis=1)


def test_cylinder_mesh_is_closed_and_faces_out():
    v, f = sim.cylinder_mesh([[0, 0, 0], [1, 2, 3]], [[0, 0, 2], [4, 2, 3]], [0.5, 0.1], sides=64)
    T = v[f]
    vol = np.einsum("ij,ij->i", T[:, 0], np.cross(T[:, 1], T[:, 2])).sum() / 6     # signed: positive when it faces out
    assert vol == pytest.approx(math.pi * (0.25 * 2 + 0.01 * 3), rel=0.002)
    edges = {}
    for a, b, c in f:
        for e in ((a, b), (b, c), (c, a)):
            edges[e] = edges.get(e, 0) + 1
    assert all(n == 1 and (b, a) in edges for (a, b), n in edges.items())


def test_the_leaf_grid_keeps_every_square_metre_of_leaf():
    v, f = _leaves()
    lo, shape, cell, lad = sim.leaf_area_grid(v, f)
    assert (lad * 0.125).sum() == pytest.approx(_area(v, f).sum()) and (cell >= 0).all() and (cell < shape).all()
    assert (np.mod(lo, 0.5) == 0).all()


def test_the_voxel_file_holds_the_extinction_of_the_leaves(tmp_path):
    """Read back by the loader's rules (2 header lines, then i j k density ...): a ray's gap fraction through a voxel is
    exp(-density x path), which for spherical leaf angles must be exp(-0.5 LAD path)."""
    sim.write_vox(tmp_path / "a.vox", np.array([-1.0, 0, 2]), np.array([3, 2, 1]), np.array([[0, 0, 0], [2, 1, 0]]), [2.0, 0.4])
    L = (tmp_path / "a.vox").read_text().splitlines()
    spec = [x for x in L if x.startswith("#")]
    body = [x for x in L if not x.startswith("#")]
    assert body[0] == "VOXEL SPACE" and body[1].startswith("i j k PadBVTotal")
    assert spec == ["#min_corner: -1.000000 0.000000 2.000000", "#max_corner: 0.500000 1.000000 2.500000",
                    "#split: 3 2 1", "#res: 0.500000"]
    rows = [x.split() for x in body[2:]]
    assert [len(r) for r in rows] == [16, 16] and len(body[1].split()) == 16
    assert [float(r[3]) for r in rows] == [1.0, 0.2]


@pytest.mark.parametrize("foliage", ["F1", "F2", "F2-grid", "W"])
def test_a_written_scene(tmp_path, foliage):
    v, f = _leaves()
    m = sim.write("LINZ-mid", foliage, tmp_path / "s", QSM, (v, f), "t1", PRESET)
    d = tmp_path / "s" / "data"
    parts = [(p.get("id"), p.find("filter").get("type"), p.find("filter/param").get("value")) for p in
             ET.parse(d / "scene.xml").iter("part")]
    leaf = {"F1": [("3", "objloader", "data/leaves.obj")], "F2": [("3", "objloader", "data/leaves.obj")],
            "F2-grid": [("3", "detailedvoxels", "data/leaves.vox")], "W": []}
    assert parts == [("1", "objloader", "data/ground.obj"), ("2", "objloader", "data/wood.obj")] + leaf[foliage]
    assert all((tmp_path / "s" / p[2]).is_file() for p in parts) and set(m["sha256"]) == {p.name for p in d.iterdir()}
    s = ET.parse(d / "scanner.xml").find("scanner")
    assert float(s.get("beamDivergence_rad")) == 0.00023 and s.get("maxNOR") == "7" and s.get("pulseFreqs_Hz") == "1500000"
    legs = list(ET.parse(d / "survey.xml").iter("leg"))
    ys = [float(x.find("platformSettings").get("y")) for x in legs[::2]]
    assert len(legs) == 6 and ys == m["strip_y_m"] and np.diff(ys) == pytest.approx([570, 570])
    half = 2500 * math.tan(math.radians(20))
    assert max(abs(y) for y in ys) + 30 <= half                          # every strip sees the whole plane
    w = np.array([[float(x) for x in r.split()[1:]] for r in (d / "wood.obj").read_text().splitlines() if r[0] == "v"])
    assert w[:32, :2].mean(0) == pytest.approx([0, 0], abs=1e-6) and w[:, 2].min() == 0       # the base is the origin
    if foliage == "F1":
        assert (d / "leaves.obj").read_text().count("\nf ") == 2 * len(f)
        assert m["leaf_area_m2"] == pytest.approx(_area(v, f).sum())
    again = sim.write("LINZ-mid", foliage, tmp_path / "r", QSM, (v, f), "t1", PRESET)
    assert again == m and sim.write("LINZ-mid", foliage, tmp_path / "o", QSM, (v, f), "t2", PRESET)["strip_y_m"] != ys


def test_scattered_leaves_keep_each_voxel_s_area():
    v, f = _leaves()
    V, F = sim.scattered_leaves(v, f, np.random.default_rng(1))
    lo, shape, cell, lad = sim.leaf_area_grid(v, f)
    lo2, shape2, cell2, lad2 = sim.leaf_area_grid(V, F)
    assert np.array_equal(cell + (lo / 0.5).round().astype(int), cell2 + (lo2 / 0.5).round().astype(int))
    assert lad2 == pytest.approx(lad)
    # spherical: |n . d| averages 0.5 in any direction
    big = sim.scattered_leaves(*_leaves(4000), np.random.default_rng(2))
    T = big[0][big[1]]
    n = np.cross(T[:, 1] - T[:, 0], T[:, 2] - T[:, 0])
    n /= np.linalg.norm(n, axis=1)[:, None]
    assert np.abs(n).mean(0) == pytest.approx([0.5] * 3, abs=0.02)


def test_foliage_changes_only_the_leaves(tmp_path):
    v, f = _leaves()
    a, b = (sim.write("LINZ-mid", k, tmp_path / k, QSM, (v, f), "t1", PRESET) for k in ("F1", "F2"))
    same = {k for k in a["sha256"] if a["sha256"][k] == b["sha256"].get(k)}
    assert same == {"wood.obj", "ground.obj", "scanner.xml", "survey.xml", "scene.xml"} and a["helios_seed"] == b["helios_seed"]


def _strip(y, n=4000):
    """Rows as HELIOS++ writes them: pulses of two returns, the first on the tree and the second on the ground."""
    g = np.random.default_rng(1)
    x, yy = g.uniform(-30, 30, (2, n))
    rows = []
    for k in range(2):
        rows.append(np.c_[x, yy, np.full(n, 5.0 * (1 - k)), np.ones((n, 2)), np.full(n, k + 1), np.full(n, 2),
                          np.arange(n), np.full(n, 3 - 2 * k), np.zeros(n), 1000 + y + np.arange(n) * 1e-6])
    a = np.concatenate(rows)
    return a[np.lexsort((a[:, 5], a[:, 7]))]


def _track(y, speed=0.0):
    t = np.linspace(1000 + y - 1, 1000 + y + 1, 401)
    return np.c_[speed * (t - 1000 - y), np.full(401, y), np.full(401, 2500.0), t, np.zeros((401, 3))]


def test_the_ray_starts_where_the_scanner_was():
    p = sim.platform_at(_track(0.0, 100.0), np.array([999.5, 1000.25]))
    assert p == pytest.approx(np.array([[-50, 0, 2500], [25, 0, 2500]]))
    with pytest.raises(ValueError, match="trajectory"):
        sim.platform_at(_track(0.0), np.array([1002.0]))


def test_survey_noise_has_the_stated_size():
    a, y = _strip(300.0), _track(300.0)
    xyz, rev, angle, s = sim.noisy_strip(a, y, PRESET, np.random.default_rng(0))
    e = xyz - a[:, :3] - s["offset_m"]
    assert e.std(0) == pytest.approx([0.2, math.hypot(0.2, 0), math.hypot(0.03, 0.03)], rel=0.05)
    # the platform error is the pulse's and the range error the return's: two returns of a pulse differ along the ray
    d = e[1::2] - e[::2]
    assert np.abs(d[:, 0]).max() < 0.005 and d[:, 2].std() == pytest.approx(0.03 * math.sqrt(2), rel=0.05)
    assert angle.mean() == pytest.approx(math.degrees(math.atan2(-300, 2500)), abs=0.1)
    b = a.copy()
    b[0, 6] = 3
    with pytest.raises(ValueError, match="whole pulses"):
        sim.noisy_strip(b, y, PRESET, np.random.default_rng(0))


def test_the_cloud_is_las_14_with_whole_pulses(tmp_path):
    import laspy
    o = tmp_path / "s"
    m = sim.write("LINZ-mid", "W", o, QSM, None, "t1", PRESET)
    f = o / "out" / "scan" / "now"
    f.mkdir(parents=True)
    for i, y in enumerate(m["strip_y_m"]):
        np.savetxt(f / f"leg{2 * i:03d}_points.xyz", _strip(y), fmt="%.6f")
        np.savetxt(f / f"leg{2 * i:03d}_trajectory.txt", _track(y), fmt="%.6f")
    r = sim.cloud(o)
    las = laspy.read(o / "raw" / "lidar" / "scan.las")
    assert str(las.header.version) == "1.4" and las.header.point_format.id == 6 and len(las) == 24000
    assert set(las.classification) == {2, 5} and set(las.point_source_id) == {1, 2, 3}
    assert r["returns_per_m2"] == pytest.approx(24000 / 3600) and r["max_returns"] == 2
    assert len(np.unique(las.gps_time)) == 12000


def test_presets_are_complete():
    doc = json.loads((Path(sim.HERE) / "presets.json").read_text())
    assert set(doc["presets"]) == {"LINZ-mid", "LINZ-mid-6", "LINZ-low", "AHN4-like", "3DEP-like", "Bavaria-like"}
    assert isinstance(doc["frozen"], bool)
    for n, p in doc["presets"].items():
        assert "basis" in p or "thin_of" in p
        if "thin_of" in p:
            assert p == {**p, "thin_of": "LINZ-mid", "target_returns_per_m2": 6}
            with pytest.raises(ValueError):
                sim.load_preset(n)
        else:
            q = sim.load_preset(n)
            ys = [sim.strips(q, f"t{i}", n) for i in range(400)]
            assert np.abs(ys).max() + 30 <= q.get("usable_half_m", sim.swath_half(q))
            # three strips of first returns over the flat plane give the target density
            dens = np.array([sim.first_return_density(q, y).sum() for y in ys])
            assert dens.mean() == pytest.approx(q["target_returns_per_m2"], rel=0.06)
            assert dens.max() / dens.min() < 1.25


def test_a_preset_with_a_missing_value_is_refused(tmp_path):
    doc = json.loads((Path(sim.HERE) / "presets.json").read_text())
    doc["presets"]["LINZ-low"]["scanner"]["beam_divergence_rad"] = None
    (tmp_path / "p.json").write_text(json.dumps(doc))
    with pytest.raises(ValueError, match="draft"):
        sim.load_preset("LINZ-low", tmp_path / "p.json")


def test_a_circular_scan_flies_past_the_plane_and_is_denser_at_its_edge():
    p = {**PRESET, "scanner": {**PRESET["scanner"], "optics": "conic"}}
    r = sim.swath_half(p)
    legs = list(ET.fromstring(sim.survey_xml(p, [0.0]).split("\n", 1)[1]).iter("leg"))
    assert [float(x.find("platformSettings").get("x")) for x in legs] == [-45 - math.ceil(r), 45 + math.ceil(r)]
    assert sim.first_return_density(p, 0.99 * r) > 5 * sim.first_return_density(p, 0.0)
    # every pulse lands somewhere: the density summed across the swath is the pulses a metre flown
    a = np.linspace(-math.pi / 2, math.pi / 2, 100001)[1:-1]
    assert np.trapezoid(sim.first_return_density(p, r * np.sin(a)) * r * np.cos(a), a) == pytest.approx(
        p["pulse_hz"] / p["speed_m_s"], rel=1e-3)


@pytest.mark.parametrize("source, epsg", [("Wytham", 32630), ("TreeML", 32632)])
def test_the_cloud_command_stands_each_source_in_its_own_place(tmp_path, monkeypatch, source, epsg):
    sys.path.insert(0, str(Path(sim.HERE).parent / "truth"))
    from virtual import SCENE
    got = []
    monkeypatch.setattr(sim, "cloud", lambda out, centre, epsg: got.append((centre, epsg)) or {})
    sim.main(["cloud", str(tmp_path), "--source", source])
    assert got == [((*SCENE[source][:2], 0.0), epsg)] and SCENE[source][2] == epsg
    with pytest.raises(SystemExit):
        sim.main(["cloud", str(tmp_path)])                              # never a silent default
