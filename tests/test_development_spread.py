# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
import json
from pathlib import Path
import sys

import pytest

from arborama import uncertainty as u

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from development_spread import report  # noqa: E402


def test_paired_development_gate(tmp_path):
    roster = []
    path = tmp_path / "roster.json"
    for i in range(5):
        row = {"id": str(i), "split": "development", "preset": "LINZ-mid", "foliage": "F1"}
        for arm in "GM":
            row[arm] = f"{i}-{arm}.json"
            run = u.run_record(dict(arm=arm, members=32, unit="pulse", segments="own",
                                    dbh_height_m=1.3, trunk_height_m=1.3, inputs={"scene": str(i)}))
            members = []
            for k in range(32):
                values = dict.fromkeys(u.SCORED, 1.0)
                values.update(height_m=10 + (k if arm == "M" else 0), trunk_xy_m=[0, 0], dbh_cm=k+1)
                cells = {q: {"bands": 0} for q in u.ENVELOPE_SETS}
                members.append({"member": k, "scored": values, "envelope_cells": cells})
            doc = dict(schema=u.SCHEMA, key="t00001", full_data={}, run=run, arm=arm, members_built=32,
                       members_failed=0, members=members)
            (tmp_path / row[arm]).write_text(json.dumps(doc))
        roster.append(row)
    path.write_text(json.dumps(roster))
    result = report(path)
    assert not result["arms"]["G"]["quantities"]["height_m"]["scored"]
    assert result["arms"]["M"]["quantities"]["height_m"]["scored"]
    assert str(tmp_path) not in json.dumps(result)
    roster[0]["M"], roster[1]["M"] = roster[1]["M"], roster[0]["M"]
    path.write_text(json.dumps(roster))
    with pytest.raises(ValueError, match="unpaired"):
        report(path)
    path.write_text(json.dumps(roster[:4]))
    with pytest.raises(ValueError, match="five"):
        report(path)
