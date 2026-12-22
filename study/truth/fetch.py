#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Fetch one source's files in resumable pieces and pin them.

    python fetch.py JOB.json [--streams 4]          (JOB.json from sources.py)

Each file is read in 32 MB ranges, a few at a time, and a piece is kept only when it is whole. The finished file must have
the published size and checksum where the source gives them. Its URL, size, Last-Modified, MD5, sha256, licence and time go
into manifest.jsonl beside it. An HTML answer (a login page) stops the job."""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path

PIECE = 32 << 20
AGENT = {"User-Agent": "research-download/1.0"}


def ask(url, rng):
    return urllib.request.urlopen(urllib.request.Request(url, headers={**AGENT, "Range": rng}), timeout=90)


def head(url):
    for k in range(10):
        try:
            with ask(url, "bytes=0-0") as u:
                if "text/html" in u.headers.get("Content-Type", ""):
                    raise SystemExit(f"{url}: a web page, not a file (login?)")
                if u.status != 206:
                    raise SystemExit(f"{url}: no byte ranges")
                return int(u.headers["Content-Range"].split("/")[1]), u.headers.get("Last-Modified")
        except (OSError, HTTPException) as e:
            print("retry", e, flush=True)
            time.sleep(15 * (k + 1))
    raise SystemExit(f"gave up on {url}")


def piece(url, path, a, b):
    if path.exists() and path.stat().st_size == b - a:
        return
    for k in range(60):
        try:
            with ask(url, f"bytes={a}-{b - 1}") as u:
                data = u.read()
            if len(data) == b - a:
                path.write_bytes(data)
                return
        except (OSError, HTTPException):
            pass
        time.sleep(min(120, 5 * (k + 1)))
    raise RuntimeError(f"gave up on bytes {a}-{b}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("job", type=Path)
    ap.add_argument("--streams", type=int, default=4)
    a = ap.parse_args()
    job = json.loads(a.job.read_text())
    out = Path(job["folder"])
    out.mkdir(parents=True, exist_ok=True)
    man = out / "manifest.jsonl"
    have = {json.loads(r)["file"] for r in open(man)} if man.exists() else set()
    for f in job["files"]:
        if f["name"] in have:
            continue
        size, modified = head(f["url"])
        if f.get("size") and size != f["size"]:
            raise SystemExit(f"{f['name']}: {size} bytes, published {f['size']}")
        tmp = out / (f["name"] + ".pieces")
        tmp.mkdir(exist_ok=True)
        spans = [(i, min(size, i + PIECE)) for i in range(0, size, PIECE)]
        paths = [tmp / f"{i:06d}" for i in range(len(spans))]
        t = time.time()
        with ThreadPoolExecutor(a.streams) as ex:
            for n, _ in enumerate(ex.map(lambda x: piece(f["url"], x[0], *x[1]), zip(paths, spans)), 1):
                if n % 25 == 0:
                    print(f["name"], f"{n}/{len(spans)} pieces, {time.time() - t:.0f} s", flush=True)
        md5, sha, dest = hashlib.md5(), hashlib.sha256(), out / f["name"]
        with open(dest, "wb") as w:
            for p in paths:
                data = p.read_bytes()
                md5.update(data)
                sha.update(data)
                w.write(data)
        if dest.stat().st_size != size or any(
                f.get(k) and f[k] != h.hexdigest() for k, h in (("md5", md5), ("sha256", sha))):
            raise SystemExit(f"{f['name']}: wrong size or checksum, pieces kept in {tmp.name}")
        with open(man, "a") as w:
            w.write(json.dumps({
                "file": f["name"], "url": f["url"], "size": size, "last_modified": modified, "md5": md5.hexdigest(),
                "checksum_published": bool(f.get("md5") or f.get("sha256")), "sha256": sha.hexdigest(), "licence": job["licence"],
                "source": job["source"],
                "fetched_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}) + "\n")
        for p in paths:
            p.unlink()
        tmp.rmdir()
        print("ok", f["name"], size, flush=True)
    print("JOBDONE", flush=True)


if __name__ == "__main__":
    main()
