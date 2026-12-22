# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The check every output passes before it is scored (section 9, rule 3; section 3's settings).

One wrong file refuses the whole cell: check_cell raises Refused with every problem it found, and nothing is scored."""
from __future__ import annotations

import hashlib
import io
import re
from pathlib import Path

import numpy as np

from arborama.uncertainty import SCHEMA, SCORED, growth_key

SETTINGS = {"crown_base_rule": "p5", "allometry": "global"}


class Refused(ValueError):
    """Outputs that were not made by the tagged code at the study's settings."""


def _finite(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool) and abs(x) < 1e9        # not NaN, not infinite


# what a tree can be: a value outside is a wrong file or a unit error, not an estimate
RANGE = {"height_m": (0, 150), "crown_base_m": (0, 150), "crown_radius_m": (0, 60), "dbh_cm": (0, 2000),
         "wood_volume_5cm_m3": (0, 5000), "shadow_day_m2h": (0, 1e6)}


def _envelope_ok(e) -> bool:
    """Whether a member's envelope record is whole: the scoring code reads each cell's class from it."""
    try:
        b, n = e["bands"], e["sectors"]
        return (type(b) is int and type(n) is int and b > 0 and n > 0
                and all(_finite(e[k]) for k in ("crown_base_m", "top_m", "band_m", "ground_z_m"))
                and abs(e["crown_base_m"] + b * e["band_m"] - e["top_m"]) < 0.01 and e["band_m"] > 0
                and len(e["class"]) == b and all(len(c) == n and set(c) <= set("pbm") for c in e["class"])
                and len(e["centres_m"]) == b and all(_finite(x) and _finite(y) for x, y in e["centres_m"])
                and len(e["stem_xy_m"]) == 2 and all(map(_finite, e["stem_xy_m"])))
    except (KeyError, TypeError, ValueError):
        return False


def _member_problems(r, key: str, seed: int, arm: str) -> str | None:
    """What is wrong with one member's record. A member that failed to build is allowed, and counted as failed."""
    if not isinstance(r, dict) or type(r.get("member")) is not int:
        return "a member without a whole number"
    k = r["member"]
    if "failed" in r or "error" in r:
        return None
    if r.get("growth_key") != growth_key(key, k, seed):
        return f"member {k} was grown as {r.get('growth_key')!r}: another tree's, another seed's or another member's"
    if isinstance(r.get("resample"), dict) != (arm == "M"):
        return f"member {k} is not one of arm {arm}: arm M's members, and only they, carry a record of their draw"
    s, lab = r.get("scored"), r.get("labels")
    if not isinstance(s, dict) or not isinstance(lab, dict):
        return f"member {k} has no scored values or labels"
    if not _envelope_ok(r.get("envelope")):
        return f"member {k} has no whole envelope record"
    for q in SCORED:
        v = s.get(q)
        ok = (isinstance(v, list) and len(v) == 2 and all(map(_finite, v)) if q == "trunk_xy_m" else
              _finite(v) and RANGE[q][0] <= v <= RANGE[q][1])
        if not ok:
            return f"member {k}: {q} is {v!r}"
        if lab.get(q) not in ("measured", "estimated", "guessed"):
            return f"member {k}: {q} has the label {lab.get(q)!r}"
    f = r.get("surfaces_file")
    if (not isinstance(f, dict) or f.get("name") != f"m{k:02d}.npz"
            or not re.fullmatch(r"[0-9a-f]{64}", str(f.get("sha256")))):
        return f"member {k} does not name its surfaces file"
    return None


def problems(doc, expect: dict, key: str | None = None) -> list[str]:
    """What is wrong with one tree's uncertainty file. key: the crown the tree was matched to, or the given segment's
    name. expect holds
      version, source_hash   the tagged version and the first 16 hex digits of its source hash
      arm, seed, dbh_height_m, trunk_height_m, unit, segments
      crown_params           every crown setting of the scene; stem_rule must be 'top'
      library                the texture library's version
      inputs                 the scene's work-file fingerprints, as recorded when the scene was built
      given_sha256           with given segments, the segment file's recorded sha256
    and every one of them must be there: a value the caller forgot is a refusal, not a pass."""
    need = ["version", "source_hash", "arm", "seed", "dbh_height_m", "trunk_height_m", "unit", "segments",
            "crown_params", "library"] + ([] if expect.get("inputs") else ["inputs"]) + (["given_sha256"] if expect.get("segments") == "given" else [])
    missing = [k for k in need if expect.get(k) is None] + (["the crown's key"] if not key else [])
    if missing:
        return [f"the check was not told {', '.join(missing)}"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", str(expect["version"])) or not re.fullmatch(r"[0-9a-f]{16}",
                                                                                       str(expect["source_hash"])):
        return ["the expected version must be a release (x.y.z) and the source hash 16 hex digits"]
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("run"), dict):
        return [f"not an {SCHEMA} file with a run record"]
    run, out = doc["run"], []

    def same(name, got, want):
        # a number is not a yes or no, and a text is not a number
        if isinstance(got, bool) != isinstance(want, bool) or got != want:
            out.append(f"{name} is {got!r}, not {want!r}")

    same("key", doc.get("key"), key)
    same("arborama", run.get("arborama"), f"{expect['version']}+src.{expect['source_hash']}")
    for k, v in SETTINGS.items():
        same(k, run.get(k), v)
    same("crown_params", run.get("crown_params"), expect["crown_params"])
    if not isinstance(run.get("crown_params"), dict) or run["crown_params"].get("stem_rule") != "top":
        out.append("crown_params.stem_rule is not 'top'")
    same("members", run.get("members"), 32)
    same("surfaces", run.get("surfaces"), True)
    for k in ("arm", "seed", "dbh_height_m", "trunk_height_m", "unit", "segments", "library"):
        same(k, run.get(k), expect[k])
    same("the file's arm", doc.get("arm"), expect["arm"])
    if not isinstance(run.get("inputs"), dict):
        out.append("no record of the scene's input files")
    elif run["inputs"] != expect["inputs"]:
        a, b = run["inputs"], expect["inputs"]
        out.append("inputs differ: " + ", ".join(sorted(k for k in {*a, *b} if a.get(k) != b.get(k))))
    if expect["segments"] == "given":
        seg = doc.get("given_segment")
        same("the given segment's sha256", seg.get("sha256") if isinstance(seg, dict) else None, expect["given_sha256"])
    rows = doc.get("members")
    if not isinstance(rows, list):
        return out + ["no list of members"]
    bad = [p for p in (_member_problems(r, key, expect["seed"], expect["arm"]) for r in rows) if p]
    if bad:
        return out + bad[:3] + ([f"and {len(bad) - 3} more members"] if len(bad) > 3 else [])
    if sorted(r["member"] for r in rows) != list(range(32)):
        out.append("the members are not numbered 0 to 31 once each")
    good = sum(1 for r in rows if "failed" not in r and "error" not in r)
    if good != doc.get("members_built") or len(rows) - good != doc.get("members_failed"):
        out.append("the member counts do not match the members")
    return out


def check_cell(files: dict, expect, keys: dict) -> None:
    """files: tree id -> its uncertainty document. expect: one dict for all, or a function of the tree id. keys: tree
    id -> the key of the crown it was matched to. Raises Refused, naming the problems of every file, unless all pass."""
    if not files:
        raise Refused("no files to score")
    bad = {}
    for name, doc in files.items():
        p = problems(doc, expect(name) if callable(expect) else expect, keys.get(name))
        if p:
            bad[name] = p
    if bad:
        raise Refused(f"{len(bad)} of {len(files)} files refused; the cell is not scored\n"
                      + "\n".join(f"  {n}: {'; '.join(p)}" for n, p in sorted(bad.items())))


def read_surfaces(path, member: dict) -> dict:
    """One member's exported surfaces, refused unless the file is the one its record names."""
    if not Path(path).is_file():
        raise Refused(f"no surfaces file {Path(path).name} for member {member['member']}")
    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != member["surfaces_file"]["sha256"]:
        raise Refused(f"{Path(path).name} is not the file member {member['member']} was written with")
    with np.load(io.BytesIO(raw)) as z:
        return {k: z[k] for k in z.files}
