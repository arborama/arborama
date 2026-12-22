#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Fetch from the Weiser et al. (2022) plot archives only what the study uses: the per-tree files and the plot ALS.

    python weiser_members.py OUT [PLOT ...]

Left out: the plot TLS and ULS clouds (weiser_ground.py reads the TLS ones for the ground at each stem) and the leaf-off
ULS trees. Each member's CRC is checked on reading, and its sha256 and source go into OUT/manifest.jsonl."""
import datetime
import hashlib
import json
import sys
import zipfile
from pathlib import Path

from remotezip import Remote
from sources import PLOTS

URL = "https://download.pangaea.de/dataset/942856/files/{}.zip"


def wanted(name: str) -> bool:
    parts = [p for p in name.split("/") if p]
    return not name.endswith("/") and "ULS-off" not in name and ("single_trees" in parts or "ALS" in parts)


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    man = out / "manifest.jsonl"
    have = {(r["archive"], r["member"]) for r in map(json.loads, open(man))} if man.exists() else set()
    for plot in sys.argv[2:] or PLOTS:
        src = Remote(URL.format(plot))
        z = zipfile.ZipFile(src)
        n = 0
        for i in z.infolist():
            if not wanted(i.filename) or (f"{plot}.zip", i.filename) in have:
                continue
            rel = i.filename.split("/")
            rel = Path(plot, *(rel[1:] if rel[0] in (plot, plot + ".zip") else rel))
            if ".." in rel.parts or rel.is_absolute():
                raise SystemExit("unsafe name in archive")
            src.member(i)
            data = z.read(i)                    # raises on a CRC mismatch
            p = out / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
            with open(man, "a") as w:
                w.write(json.dumps({
                    "file": str(rel), "archive": f"{plot}.zip", "member": i.filename, "url": URL.format(plot),
                    "size": len(data), "crc32": f"{i.CRC:08x}", "sha256": hashlib.sha256(data).hexdigest(),
                    "licence": "CC BY-SA 4.0", "source": "Weiser et al. 2022, doi:10.1594/PANGAEA.942856 (version 2)",
                    "fetched_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}) + "\n")
            n += 1
        print(plot, n, "members", flush=True)
    print("JOBDONE", flush=True)


if __name__ == "__main__":
    main()
