# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""virtual_report.py refuses a set of scores that is not whole, and counts split trees as missed."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "study"))
pytest.importorskip("scipy")
import virtual_report as v  # noqa: E402
from scenes import role  # noqa: E402


def scores(d, n=200):
    for w in [f"{s}_{x}" for s in v.POOLED for x in v.SOURCES] + v.SINGLE:
        p, f, arm, src = w.split("_")
        doc = {"name": w, "role": role(p, f), "arm": arm, "leaf_on": f != "W", "real": False, "replicates": 1,
               "scored_trees_in_the_truth": n, "matching": {f"{p}/{f}/{src}{i}": {} for i in range(n)}}
        (d / f"{w}.json").write_text(json.dumps(doc))
        for e in (".cases", ".csv"):
            (d / f"{w}{e}").write_text("")


def test_a_whole_set_is_copied(tmp_path):
    (tmp_path / "in").mkdir()
    scores(tmp_path / "in")
    v.gather(tmp_path / "in", tmp_path / "out", False)
    assert len(list((tmp_path / "out").iterdir())) == 62 * 3
    assert len(v.POOLED) == 30 and len(set(v.POOLED)) == 30


@pytest.mark.parametrize("break_it", ["gone", "extra", "short", "arm", "other trees"])
def test_anything_else_is_refused(tmp_path, break_it):
    d = tmp_path / "in"
    d.mkdir()
    scores(d)
    p = d / "LINZ-mid_F1_M_Wytham.json"
    doc = json.loads(p.read_text())
    if break_it == "gone":
        p.unlink()
    elif break_it == "extra":
        (d / "LINZ-mid_F1_M.json").write_text("{}")
    else:
        if break_it == "short":
            doc["scored_trees_in_the_truth"] = 199
        elif break_it == "arm":
            doc["arm"] = "G"
        else:
            doc["matching"] = {f"LINZ-mid/F1/x{i}": {} for i in range(200)}
        p.write_text(json.dumps(doc))
    with pytest.raises(SystemExit):
        v.gather(d, tmp_path / "out", False)


def test_split_and_lost_trees_count_as_missed():
    from calib_study.recalibrate import Case
    x = np.arange(32.0)
    cases = [Case(str(i), [x], [15.0], "Wytham", {}) for i in range(8)]                       # all eight are covered
    d = {"matching": {f"a/b/{i}": {"crowns": 2 if i < 3 else 1} for i in range(8)}, "quantities": {"height_m": {"lost_trees": 2}}}
    r = v.as_misses(d, cases, "height_m")
    assert r["split_trees"] == 3 and r["n"] == 10 and r["coverage"] == pytest.approx(0.5)
