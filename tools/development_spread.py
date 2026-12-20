#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Combine five paired development runs for the section 5 spread gate.

Usage: python tools/development_spread.py roster.json > spread.json

The roster is a JSON array of five objects. Each gives a unique reference
"id", "split" = "development", "preset" = "LINZ-mid", "foliage" = "F1",
and "G" and "M" paths to that tree's member JSONs relative to the roster.
The roster declares the simulation provenance. Verify it against the frozen
selection and flight records separately. Never put input paths in the report.
"""
import hashlib
import json
from pathlib import Path
import sys

from arborama import uncertainty as u


def report(path):
    data = path.read_bytes()
    roster = json.loads(data)
    if len(roster) != 5 or len({r["id"] for r in roster}) != 5:
        raise ValueError("expected five distinct development tree IDs")
    arms = {"G": [], "M": []}
    fingerprints = {}
    settings = None
    for row in roster:
        name = row["id"]
        if (row["split"], row["preset"], row["foliage"]) != ("development", "LINZ-mid", "F1"):
            raise ValueError("only development trees under LINZ-mid F1")
        pair = None
        fingerprints[name] = {}
        for arm, docs in arms.items():
            raw = (path.parent / row[arm]).read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            if any(d.get(arm) == digest for d in fingerprints.values()):
                raise ValueError("same tree file used twice")
            fingerprints[name][arm] = digest
            tree = json.loads(raw)
            run = tree["run"]
            if (tree["schema"] != u.SCHEMA or tree["arm"] != arm or run["arm"] != arm
                    or run["members"] != 32 or run["unit"] != "pulse" or run["segments"] != "own"
                    or run["dbh_height_m"] != 1.3 or run["trunk_height_m"] != 1.3
                    or run["arborama"] != u.run_record({})["arborama"]):
                raise ValueError(f"wrong build or study settings for {name} {arm}")
            common = {k: v for k, v in run.items() if k != "arm"}
            identity = (tree["key"], tree["full_data"], common)
            if pair is not None and pair != identity:
                raise ValueError(f"unpaired arms for {name}")
            pair = identity
            options = {k: v for k, v in common.items() if k != "inputs"}
            if settings is not None and settings != options:
                raise ValueError("different settings across development trees")
            settings = options
            rows = tree["members"]
            if sorted(r["member"] for r in rows) != list(range(32)):
                raise ValueError("missing or duplicate member numbers")
            ok = [r for r in rows if "failed" not in r and "error" not in r]
            if len(ok) != tree["members_built"] or 32 - len(ok) != tree["members_failed"]:
                raise ValueError("inconsistent member counts")
            counts = u.member_counts(u.summarise(ok), len(ok), 32)
            docs.append({"key": name, "spread": u.spreads(ok), **counts})
    return {"roster_sha256": hashlib.sha256(data).hexdigest(), "member_files_sha256": fingerprints,
            "settings": settings, "arms": {arm: u.spread_gate(docs) for arm, docs in arms.items()}}


if __name__ == "__main__":
    print(json.dumps(report(Path(sys.argv[1])), indent=2, allow_nan=False))
