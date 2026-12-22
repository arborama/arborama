# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The check every output passes before it is scored (section 9, rule 3; section 3's settings).

One wrong file refuses the whole cell: check_cell raises Refused with every problem it found, and nothing is scored."""
from __future__ import annotations

import re

SCHEMA = "arborama.tree-uncertainty/2"
SETTINGS = {"crown_base_rule": "p5", "allometry": "global"}


class Refused(ValueError):
    """Outputs that were not made by the tagged code at the study's settings."""


def problems(doc: dict, expect: dict) -> list[str]:
    """What is wrong with one tree's uncertainty file. expect holds
      version, source_hash   the tagged version and the first 16 hex digits of its source hash
      arm, seed, dbh_height_m, trunk_height_m, unit, segments
      library                the texture library's version
      inputs                 the scene's work-file fingerprints, as recorded when the scene was built
      given_sha256           with given segments, the segment file's recorded sha256
    and every one of them must be there: a value the caller forgot is a refusal, not a pass."""
    need = ["version", "source_hash", "arm", "seed", "dbh_height_m", "trunk_height_m", "unit", "segments", "library",
            "inputs"] + (["given_sha256"] if expect.get("segments") == "given" else [])
    missing = [k for k in need if expect.get(k) is None]
    if missing:
        return [f"the check was not told {', '.join(missing)}"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(expect["version"])) or not re.fullmatch(r"[0-9a-f]{16}",
                                                                                       str(expect["source_hash"])):
        return ["the expected version must be a release (x.y.z) and the source hash 16 hex digits"]
    out = []
    run = doc.get("run")
    if doc.get("schema") != SCHEMA or not isinstance(run, dict):
        return [f"not an {SCHEMA} file with a run record"]

    def same(name, got, want):
        if type(got) is bool or type(want) is bool:
            ok = got is want
        else:
            ok = got == want
        if not ok:
            out.append(f"{name} is {got!r}, not {want!r}")

    same("arborama", run.get("arborama"), f"{expect['version']}+src.{expect['source_hash']}")
    for k, v in SETTINGS.items():
        same(k, run.get(k), v)
    same("crown_params.stem_rule", (run.get("crown_params") or {}).get("stem_rule"), "top")
    same("members", run.get("members"), 32)
    same("surfaces", run.get("surfaces"), True)
    for k in ("arm", "seed", "dbh_height_m", "trunk_height_m", "unit", "segments", "library"):
        same(k, run.get(k), expect[k])
    same("the file's arm", doc.get("arm"), expect["arm"])
    if run.get("inputs") != expect["inputs"]:
        a, b = run.get("inputs") or {}, expect["inputs"]
        out.append("inputs differ: " + ", ".join(sorted(k for k in {*a, *b} if a.get(k) != b.get(k))))
    if expect["segments"] == "given":
        same("the given segment's sha256", (doc.get("given_segment") or {}).get("sha256"), expect["given_sha256"])
    rows = doc.get("members") or []
    if sorted(r.get("member", -1) for r in rows) != list(range(32)):
        out.append("the members are not numbered 0 to 31 once each")
    good = sum(1 for r in rows if "scored" in r and "failed" not in r and "error" not in r)
    if good != doc.get("members_built") or len(rows) - good != doc.get("members_failed"):
        out.append("the member counts do not match the members")
    return out


def check_cell(files: dict, expect) -> None:
    """files: tree id -> its uncertainty document. expect: one dict for all, or a function of the tree id. Raises
    Refused, naming every problem in every file, unless all pass."""
    bad = {}
    for name, doc in files.items():
        p = problems(doc, expect(name) if callable(expect) else expect)
        if p:
            bad[name] = p
    if not files:
        raise Refused("no files to score")
    if bad:
        raise Refused(f"{len(bad)} of {len(files)} files refused; the cell is not scored\n"
                      + "\n".join(f"  {n}: {'; '.join(p)}" for n, p in sorted(bad.items())))
