#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Content gate: refuses files that must never be in this repository.

Arborama is built only from open data. This file holds generic checks only: (1) data and media files of any
kind (point clouds, rasters, models, renders: they belong in a scene's data folder, never in git), (2) very
large files, (3) personal paths such as a home folder or a mounted drive, (4) private network addresses and
host:port pairs, and (5) public wording. It runs as a pre-commit hook (tools/install_hooks.sh, or
.pre-commit-config.yaml) and in CI.

Terms that are specific to one maintainer (closed data sources, machine names, address ranges) live in a
private list outside the repository: the file named by $ARBORAMA_DENYLIST, or else
~/.config/arborama/deny.txt. One term per line, matched as a case-insensitive substring of each file's text
and path; a line starting 're:' is a regular expression; blank lines and lines starting '#' are skipped.
Without the list the generic checks still run.

    python tools/check_content.py            # every tracked and untracked (not ignored) file
    python tools/check_content.py --staged   # what is about to be committed
    python tools/check_content.py FILE ...   # just these files (pre-commit passes them)
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_DENYLIST = Path.home() / ".config" / "arborama" / "deny.txt"
# a home folder or mounted drive: Users, home or Volumes at the root, then a name (not a URL path)
PATH_RE = re.compile(r"(?<![\w.:-])/(?:Users|home|Volumes)/[A-Za-z0-9._-]+/", re.IGNORECASE)
# private network addresses (RFC 1918) and any non-loopback address with a port
IP_RE = [
    re.compile(r"(?<![\d.])(?:10(?:\.\d{1,3}){3}|172\.(?:1[6-9]|2\d|3[01])(?:\.\d{1,3}){2}|192\.168(?:\.\d{1,3}){2})"
               r"(?!\.?\d)"),
    re.compile(r"(?<![\d.])(?!127\.|0\.0\.0\.0)\d{1,3}(?:\.\d{1,3}){3}:\d{2,5}(?!\d)"),
]
# public wording: "machine learning" where it is meant, never the two-letter abbreviation
WORDING_RE = re.compile(r"\bA\.?I\b")
WORDING_SKIP = ("viewer/vendor/",)
TEXT_EXT = {".py", ".mjs", ".js", ".css", ".html", ".md", ".toml", ".json", ".yml", ".yaml", ".txt", ".cfg", ".sh",
            ".csv", ".gitignore", ".cff", ""}
DATA_EXT = {".laz", ".las", ".copc", ".tif", ".tiff", ".png", ".jpg", ".jpeg", ".webp", ".exr", ".glb", ".gltf",
            ".bin", ".npz", ".npy", ".blend", ".zip", ".zst", ".gz", ".tar", ".ply", ".obj", ".fbx", ".usd", ".usdc",
            ".mp4", ".mov", ".sqlite", ".gpkg", ".shp", ".pmtiles", ".parquet", ".pdf", ".docx", ".xlsx"}
MAX_BYTES = 3_000_000


@dataclass
class DenyList:
    """Private terms. Entries are numbered by their line in the list so that output never repeats a term."""
    terms: list[tuple[int, str]] = field(default_factory=list)
    regexes: list[tuple[int, re.Pattern]] = field(default_factory=list)
    found: bool = False


def load_denylist(path: str | Path | None = None) -> DenyList:
    if path is None:
        path = os.environ.get("ARBORAMA_DENYLIST") or DEFAULT_DENYLIST
    p = Path(path).expanduser()
    if not p.is_file():
        return DenyList()
    deny = DenyList(found=True)
    for n, raw in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#"):
            continue
        if s.startswith("re:"):
            deny.regexes.append((n, re.compile(s[3:])))
        else:
            deny.terms.append((n, s.lower()))
    return deny


def files(staged: bool) -> list[str]:
    try:
        if staged:
            out = subprocess.run(["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR"], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout
        else:
            out = subprocess.run(["git", "ls-files", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                                 capture_output=True, text=True, check=True).stdout
    except (OSError, subprocess.CalledProcessError):
        if staged:
            sys.exit("content gate: --staged needs a git checkout")
        out = "\n".join(str(p.relative_to(ROOT)) for p in ROOT.rglob("*") if p.is_file()
                        and not any(part in (".git", ".venv", "__pycache__") or part.endswith(".egg-info")
                                    for part in p.relative_to(ROOT).parts))
    return [f for f in out.splitlines() if f and (ROOT / f).is_file()]


def _line(text: str, i: int) -> int:
    return text.count("\n", 0, i) + 1


def check(paths: list[str], root: Path = ROOT, deny: DenyList | None = None) -> list[str]:
    deny = load_denylist() if deny is None else deny
    bad = []
    for f in paths:
        p = root / f
        ext = p.suffix.lower() if p.name != ".gitignore" else ".gitignore"
        low_name = f.lower()
        for n, d in deny.terms:
            if d in low_name:
                bad.append(f"{f}: path matches private list entry {n}")
        if ext in DATA_EXT:
            bad.append(f"{f}: data or media file ({ext}); keep it in the scene's data folder, not in git")
            continue
        if ext not in TEXT_EXT and p.name not in ("LICENSE", "NOTICE"):
            bad.append(f"{f}: file type {ext or p.name!r} is not on the allow-list")
            continue
        if p.stat().st_size > MAX_BYTES:
            bad.append(f"{f}: {p.stat().st_size / 1e6:.1f} MB (limit {MAX_BYTES / 1e6:.0f} MB)")
        try:
            text = p.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            bad.append(f"{f}: not UTF-8 text")
            continue
        low = text.lower()
        for n, d in deny.terms:
            i = low.find(d)
            if i >= 0:
                bad.append(f"{f}:{_line(text, i)}: matches private list entry {n}")
        for n, rx in deny.regexes:
            m = rx.search(text)
            if m:
                bad.append(f"{f}:{_line(text, m.start())}: matches private list entry {n}")
        m = PATH_RE.search(text)
        if m:
            bad.append(f"{f}:{_line(text, m.start())}: personal path (home folder or mounted drive)")
        for rx in IP_RE:
            m = rx.search(text)
            if m:
                bad.append(f"{f}:{_line(text, m.start())}: network address of a private machine")
                break
        if not f.startswith(WORDING_SKIP):
            m = WORDING_RE.search(text)
            if m:
                bad.append(f"{f}:{_line(text, m.start())}: public wording: write 'machine learning'")
    return bad


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    deny = load_denylist()
    if deny.found:
        print(f"content gate: private list: {len(deny.terms) + len(deny.regexes)} entries")
    else:
        print("content gate: private list: not found, generic checks only")
    named = [f for f in argv if not f.startswith("--")]
    paths = [f for f in named if (ROOT / f).is_file()] if named else files("--staged" in argv)
    bad = check(paths, deny=deny)
    for b in bad:
        print("content gate:", b, file=sys.stderr)
    if bad:
        print(f"content gate: {len(bad)} problem(s); nothing from closed data, private paths or data files "
              "may enter this repository", file=sys.stderr)
        return 1
    print("content gate: ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
