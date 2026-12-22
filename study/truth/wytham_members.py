#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Fetch single Wytham tree models (TreeQSM .mat) out of the 39 GB archive by byte ranges.

    python wytham_members.py OUT draw          run 1 of the 230 drawn trees: the reference trees
    python wytham_members.py OUT spread        all 10 runs of every eligible tree: the noise in the reference (section 7)

The archive numbers the runs 0 to 9. "Run 1" is the file numbered 1, as in the LeafGen test.
Each member's CRC is checked and its sha256 goes into OUT/manifest.jsonl."""
import csv
import datetime
import hashlib
import io
import json
import re
import sys
import threading
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from remotezip import Remote

HERE = Path(__file__).resolve().parent
URL = "https://zenodo.org/api/records/7307956/files/DATA_QSM_opt.zip/content"
NAME = re.compile(r"DATA_QSM_opt/wytham_winter_(\w+)-.*-(\d+)\.mat$")


def eligible(archive: Path):
    with zipfile.ZipFile(archive) as z, z.open("analysis_and_figures/trees_summary.csv") as f:
        return {r["TLS_ID"] for r in csv.DictReader(io.TextIOWrapper(f))
                if r["Dead"] == "N" and not r["code"] and float(r["DBH_TLS_[m]"]) >= 0.1}


def main():
    out, what = Path(sys.argv[1]), sys.argv[2]
    out.mkdir(parents=True, exist_ok=True)
    drawn = [t["id"] for t in json.loads((HERE / "draw.json").read_text())["sources"]["Wytham"]["trees"]]
    want = {(t, 1) for t in drawn}
    if what == "spread":
        want = {(t, r) for t in eligible(Path(sys.argv[3])) for r in range(10)}
    man, lock, local = out / "manifest.jsonl", threading.Lock(), threading.local()
    have = {json.loads(r)["file"] for r in open(man)} if man.exists() else set()
    items = {}
    for i in zipfile.ZipFile(Remote(URL)).infolist():
        m = NAME.match(i.filename)
        if m and (m[1], int(m[2])) in want:
            if (m[1], int(m[2])) in items:
                raise SystemExit(f"two models for {m[1]} run {m[2]}")
            items[m[1], int(m[2])] = i
    missing = want - set(items)
    print(len(items), "models found,", len(missing), "missing", sorted(missing)[:5], flush=True)

    def one(key):
        name = f"{key[0]}_run{key[1]:02d}.mat"
        if name in have:
            return
        if not hasattr(local, "z"):
            local.src = Remote(URL)
            local.z = zipfile.ZipFile(local.src)
        local.src.member(items[key])
        data = local.z.read(items[key])
        (out / name).write_bytes(data)
        with lock, open(man, "a") as w:
            w.write(json.dumps({
                "file": name, "archive": "DATA_QSM_opt.zip", "member": items[key].filename, "url": URL, "size": len(data),
                "crc32": f"{items[key].CRC:08x}", "sha256": hashlib.sha256(data).hexdigest(), "licence": "CC BY 4.0",
                "source": "Calders et al. 2022, doi:10.5281/zenodo.7307956",
                "fetched_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}) + "\n")

    with ThreadPoolExecutor(3 if what == "draw" else 8) as ex:
        for n, _ in enumerate(ex.map(one, sorted(items)), 1):
            if n % 20 == 0:
                print(n, "of", len(items), flush=True)
    print("JOBDONE", flush=True)


if __name__ == "__main__":
    main()
