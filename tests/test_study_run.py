# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The virtual track's batch runner."""
from __future__ import annotations

import json
import sys
from pathlib import Path

import numpy as np
import pytest

STUDY = Path(__file__).resolve().parents[1] / "study"
sys.path.insert(0, str(STUDY))
import run_virtual as rv  # noqa: E402


def test_the_groups_are_the_frozen_draw():
    dev, conf = rv.drawn("development"), rv.drawn("confirmatory")
    assert len(dev) == 60 and len(conf) == 400 and not set(dev) & set(conf) and {s for s, _ in conf} == {"Wytham", "TreeML"}


def test_confirmatory_trees_wait_for_the_tag(monkeypatch):
    import track
    monkeypatch.setattr(track, "released", lambda: "no tag")
    rv.allowed("development")
    with pytest.raises(SystemExit):
        rv.allowed("confirmatory")


def test_thinning_keeps_whole_pulses_at_six_a_square_metre(tmp_path):
    import laspy
    g = np.random.default_rng(3)
    n = np.repeat(np.arange(1, 25001), g.integers(1, 4, 25000))
    h = laspy.LasHeader(point_format=6, version="1.4")
    h.scales = [0.001] * 3
    a = laspy.LasData(h)
    a.x, a.y, a.z = g.uniform(-30, 30, len(n)), g.uniform(-30, 30, len(n)), g.uniform(0, 9, len(n))
    a.gps_time = n * 1e-5
    a.classification = np.where(np.arange(len(n)) % 2, 5, 2).astype(np.uint8)
    a.write(tmp_path / "a.las")
    f = rv.thin_cloud(tmp_path / "a.las", tmp_path / "o" / "scan.las")
    b = laspy.read(tmp_path / "o" / "scan.las")
    assert len(b) / 3600 == pytest.approx(6, rel=0.02) and f["returns_kept"] == len(b)
    size = dict(zip(*np.unique(np.asarray(a.gps_time), return_counts=True)))
    assert all(size[t] == k for t, k in zip(*np.unique(np.asarray(b.gps_time), return_counts=True)))
    assert rv.thin_cloud(tmp_path / "a.las", tmp_path / "p" / "scan.las")["las_sha256"] == f["las_sha256"]
    assert not (tmp_path / "o" / "part.las").exists()


def test_parts_hold_every_scene_once(tmp_path):
    p = tmp_path / "c.json"
    p.write_text(json.dumps({"name": "c", "scenes": [{"folder": str(i)} for i in range(11)]}))
    from types import SimpleNamespace
    rv.parts(SimpleNamespace(cell=p, n=6))
    rv.parts(SimpleNamespace(cell=p, n=4))
    assert len(list(tmp_path.glob("c.part*.json"))) == 4                          # the older, finer split is gone
    got = [s["folder"] for k in range(4) for s in json.loads((tmp_path / f"c.part{k}.json").read_text())["scenes"]]
    assert sorted(got, key=int) == [str(i) for i in range(11)]


def test_a_cell_short_of_a_cloud_is_refused_and_groups_keep_apart(tmp_path, monkeypatch):
    import csv

    import scenes
    (tmp_path / "t" / "virtual").mkdir(parents=True)
    k = ["id", "source", "group", "height_wood_m", "crown_base_wood_m", "crown_radius_wood_m", "dbh_cm", "wood_volume_5cm_m3", "stem_x_from_foot_m",
         "stem_y_from_foot_m", "problem"]
    rows = [["a", "Wytham", "development", 9, 2, 3, 30, 1, 0, 0, ""], ["b", "TreeML", "development", 8, 2, 3, 30, 1, 0, 0, ""],
            ["c", "TreeML", "confirmatory", 8, 2, 3, 30, 1, 0, 0, ""]]
    with open(tmp_path / "t" / "virtual" / "virtual_truth_wood.csv", "w", newline="") as f:
        csv.writer(f).writerows([k, *rows])
    (tmp_path / "t" / "virtual" / "virtual_cells_wood.json").write_text(json.dumps({r[0]: {"n": [[1]], "r": [[0]]} for r in rows}))

    def cloud(t):
        d = tmp_path / "r" / "LINZ-mid" / "W" / t / "raw" / "lidar"
        d.mkdir(parents=True)
        (d / "scan.las").write_bytes(t.encode())

    def run(*more):
        monkeypatch.setattr(sys, "argv", ["x", "virtual", str(tmp_path / "t"), str(tmp_path / "r"), "LINZ-mid", "W", "M", *more])
        scenes.main()
    cloud("a")
    with pytest.raises(SystemExit, match="1 of 2 clouds"):
        run()
    assert not list((tmp_path / "r").glob("*.json"))
    run("--some")                                                                   # for tests on a few development trees
    assert [p.name for p in (tmp_path / "r").glob("*.json")] == ["LINZ-mid_W_M_Wytham_development.json"]
    with pytest.raises(SystemExit):
        run("--some", "--confirmatory")
    cloud("b"), cloud("c")
    run(), run("--confirmatory")
    assert {p.name for p in (tmp_path / "r").glob("*.json")} == {
        "LINZ-mid_W_M_Wytham_development.json", "LINZ-mid_W_M_TreeML_development.json", "LINZ-mid_W_M_TreeML.json"}


def test_a_flight_with_other_settings_or_pulse_rate_is_not_accepted(tmp_path):
    p = json.loads((STUDY / "helios" / "presets.json").read_text())["presets"]["LINZ-mid"]
    d = tmp_path / "W" / "t"
    d.mkdir(parents=True)
    ys = [-250.0, 50.0, 350.0]
    filed = sum(rv.filed_pulses(p, y) for y in ys)

    def put(settings, share, name="t", returns=15.0):
        (d / "flight.json").write_text(json.dumps({"name": name, "preset": "LINZ-mid", "foliage": "W", "settings": settings, "strip_y_m": ys}))
        (d / "audit.json").write_text(json.dumps({"returns_per_m2": returns, "strips": [{"pulses": share * filed * 1200}] * 3}))
        return rv.settings(d, "LINZ-mid", "t")
    assert put(p, 1.013) is None and put(p, 1.013, returns=19.1) is None               # the leafiest tree: more returns, the same pulses
    assert "other settings" in put({**p, "speed_m_s": 1}, 1) and "other settings" in put(p, 1, "u")
    assert "pulses" in put(p, 0.66) and "pulses" in put(p, 1.2)


def test_a_changed_cloud_and_a_second_builder_are_refused(tmp_path):
    import hashlib

    import track
    (tmp_path / "raw" / "lidar").mkdir(parents=True)
    c = tmp_path / "raw" / "lidar" / "scan.las"
    c.write_bytes(b"one")
    (tmp_path / "audit.json").write_text(json.dumps({"las_sha256": hashlib.sha256(b"one").hexdigest()}))
    assert track.cloud_hashes(tmp_path) == {"scan.las": hashlib.sha256(b"one").hexdigest()}
    c.write_bytes(b"two")
    with pytest.raises(RuntimeError, match="audit"):
        track.cloud_hashes(tmp_path)
    with track.only_one(tmp_path), pytest.raises(RuntimeError, match="another process"):
        with track.only_one(tmp_path):
            pass
    p = tmp_path / "f.txt"
    track.put(p, "x")
    import os
    os.utime(p, (1, 1))
    track.put(p, "x")
    assert p.stat().st_mtime == 1
    track.put(p, "y")
    assert p.read_text() == "y" and p.stat().st_mtime > 1


def test_a_member_lost_to_the_machine_is_not_a_failed_member(tmp_path):
    import track
    u = tmp_path / "out" / "uncertainty" / "M"
    u.mkdir(parents=True)
    (tmp_path / "keys.txt").write_text("a\nb\nc\nd\n")
    for k, e in (("a", None), ("b", "OSError: [Errno 28] No space left on device"), ("c", "ValueError: no crown near the seed")):
        (u / f"{k}.json").write_text(json.dumps({"members": [{"member": 0}, {"member": 1, **({"error": e} if e else {})}]}))
    assert all(map(track.is_machine, ("NotADirectoryError: [Errno 20] Not a directory: 'x'", "PermissionError: x", "MemoryError: ", "TimeoutError: x",
                                      "Whatever: [Errno 5] Input/output error")))
    assert not any(map(track.is_machine, ("ValueError: no crown", "KeyError: 'x'", "IndexError: 3")))
    assert track.machine_faults({"arm": "M"}, {"dir": tmp_path}) == ["b", "d"]
    assert (u / "a.json").exists() and not (u / "b.json").exists() and (u / "c.json").exists()


def test_a_simulated_scene_has_one_cloud(tmp_path):
    import track
    (tmp_path / "raw" / "lidar").mkdir(parents=True)
    for n in ("scan.las", "other.las"):
        (tmp_path / "raw" / "lidar" / n).write_bytes(b"x")
    (tmp_path / "audit.json").write_text(json.dumps({"las_sha256": "x"}))
    with pytest.raises(RuntimeError, match="one cloud"):
        track.cloud_hashes(tmp_path)


def test_the_filed_pulse_rate_follows_the_mirror():
    P = json.loads((STUDY / "helios" / "presets.json").read_text())["presets"]
    for n in ("LINZ-mid", "LINZ-low", "AHN4-like", "3DEP-like", "Bavaria-like"):
        p = P[n]
        half = p["height_m"] * np.tan(np.radians(p["scan_angle_deg"]))
        y = np.arange(-half - 30, half + 30.1, 2.0)
        # summed over the swath, every pulse of a metre flown lands once
        assert sum(rv.filed_pulses(p, v) for v in y) * 2.0 == pytest.approx(p["pulse_hz"] / p["speed_m_s"], rel=0.01)
        assert rv.filed_pulses(p, 100) == pytest.approx(rv.filed_pulses(p, -100), rel=0.01)
    low, r = P["LINZ-low"], P["AHN4-like"]
    even = low["pulse_hz"] / low["speed_m_s"] / (2 * low["height_m"] * np.tan(np.radians(29)))
    assert rv.filed_pulses(low, 0) / even == pytest.approx(1.08, abs=0.03) and rv.filed_pulses(low, 1200) / even == pytest.approx(0.86, abs=0.03)
    assert rv.filed_pulses(low, 1299) / even > 1.15 > rv.filed_pulses(low, 1270) / even               # the swinging mirror turns at the edge
    edge = r["height_m"] * np.tan(np.radians(29)) - 31
    assert rv.filed_pulses(r, edge) < rv.filed_pulses(r, 0)                                          # a polygon does not
