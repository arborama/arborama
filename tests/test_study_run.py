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
    rv.parts(SimpleNamespace(cell=p, n=4))
    got = [s["folder"] for k in range(4) for s in json.loads((tmp_path / f"c.part{k}.json").read_text())["scenes"]]
    assert sorted(got, key=int) == [str(i) for i in range(11)]
