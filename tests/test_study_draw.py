# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The frozen draw of reference trees (section 7.1)."""
from __future__ import annotations

import collections
import hashlib
import json
import sys
from pathlib import Path

import pytest

STUDY = Path(__file__).resolve().parents[1] / "study"
sys.path.insert(0, str(STUDY / "truth"))
import draw  # noqa: E402

DOC = json.loads((STUDY / "truth" / "draw.json").read_text())


def test_the_frozen_draw_has_the_registered_shape():
    assert DOC["seed"] == 20261220 and [DOC["sources"][s]["eligible"] for s in ("Wytham", "TreeML")] == [588, 3746]
    for name, s in DOC["sources"].items():
        t = s["trees"]
        assert len(t) == len({x["id"] for x in t}) == 230
        n = collections.Counter((x["third"], x["group"]) for x in t)
        assert [n[k, "confirmatory"] for k in ("tallest", "middle", "lowest")] == [67, 67, 66]
        assert all(n[k, "development"] == 10 for k in ("tallest", "middle", "lowest"))
        assert all((x["rank"] <= 10) == (x["group"] == "development") for x in t)
        h = {k: [x["height_m"] for x in t if x["third"] == k] for k in ("tallest", "middle", "lowest")}
        assert min(h["tallest"]) >= max(h["middle"]) and min(h["middle"]) >= max(h["lowest"])
        lo, hi = draw.LAI[name]
        assert all(lo <= x["lai"] <= hi for x in t)
    # the five development trees already used come from this draw: first ranks, tallest, middle, lowest in turn
    w = {(x["third"], x["rank"]): x["id"] for x in DOC["sources"]["Wytham"]["trees"]}
    assert [w["tallest", 1], w["middle", 1], w["lowest", 1], w["tallest", 2], w["middle", 2]] == [
        "927e", "416a", "1390b", "1179", "727"]


def test_the_models_list_is_the_one_drawn_from():
    p = STUDY / "truth" / "treeml_models.txt"
    assert hashlib.sha256(p.read_bytes()).hexdigest() == DOC["inputs"][p.name]
    names = set(p.read_text().split())
    assert len(names) == 3746 and all(x["id"] in names for x in DOC["sources"]["TreeML"]["trees"])


def test_the_rule_on_a_small_pool():
    pool = [(float(i), f"t{i:04d}") for i in range(1000)]
    a = draw.draw(pool[::-1])
    assert a == draw.draw(pool) and len(a) == 230                    # the order of the table does not matter
    assert {x["third"] for x in a if x["height_m"] >= 667} == {"tallest"}
    with pytest.raises(ValueError):
        draw.draw(pool + [(3.0, "t0000")])
