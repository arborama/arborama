#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The ground at each Weiser stem (section 7.2): plot TLS points within 3 m of a stem that has a TLS cloud, read out of the
plot archives over the network without keeping the plot clouds (about 95 GB).

    python weiser_ground.py WEISER OUT [PLOT ...]

No terrain model is published with the data, so the registered rule is the 1st percentile height of the plot TLS points
within 2 m of the stem. 3 m is kept so that the rule can be repeated from the saved points. Writes OUT/PLOT.npz (x, y, z,
tree index, scan file) and a line a cloud in OUT/manifest.jsonl."""
import datetime
import io
import json
import sys
import time
import zipfile
from pathlib import Path

import laspy
import numpy as np
from remotezip import Remote
from scipy.spatial import cKDTree
from sources import PLOTS
from weiser import trees
from weiser_members import URL

KEEP_M = 3.0


class Member(io.RawIOBase):
    """A stored (uncompressed) zip member as a file of its own, read ahead in 16 MB blocks."""

    def __init__(self, url, info, streams=1):
        if info.compress_type != zipfile.ZIP_STORED:
            raise ValueError("compressed member")
        self.r = Remote(url, block=1 << 24, streams=streams)
        self.r.seek(info.header_offset + 26)
        n = int.from_bytes(self.r.read(2), "little") + int.from_bytes(self.r.read(2), "little")
        self.a, self.size, self.pos = info.header_offset + 30 + n, info.file_size, 0

    def seekable(self):
        return True

    def readable(self):
        return True

    def tell(self):
        return self.pos

    def seek(self, o, w=0):
        self.pos = o if w == 0 else self.pos + o if w == 1 else self.size + o
        return self.pos

    def read(self, n=-1):
        n = self.size - self.pos if n is None or n < 0 else min(n, self.size - self.pos)
        if len(self.r.cache) > 6:
            self.r.cache.clear()
        self.r.seek(self.a + self.pos)
        d = self.r.read(n) if n > 0 else b""
        self.pos += len(d)
        return d

    def readinto(self, b):
        d = self.read(len(b))
        b[:len(d)] = d
        return len(d)


def scan(url, info, folder):
    """The member to read, and the local copy to delete afterwards. A few members are compressed: those are unpacked first."""
    if info.compress_type == zipfile.ZIP_STORED:
        return Member(url, info), None
    folder.mkdir(exist_ok=True)
    p = folder / "unpacked.laz"
    with zipfile.ZipFile(Remote(url, block=1 << 24)) as z, z.open(info) as f, open(p, "wb") as w:          # checks the CRC
        while b := f.read(1 << 24):
            w.write(b)
            if len(z.fp.cache) > 6:
                z.fp.cache.clear()
    return open(p, "rb"), p


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for plot in sys.argv[3:] or PLOTS:
        if (out / f"{plot}.npz").exists():
            continue
        T = [t for t in trees(src, plot) if t["tls"]]
        xy = np.array([t["xyz"][:2] for t in T])
        tree = cKDTree(xy)
        keep, names = [], []
        for i in zipfile.ZipFile(Remote(URL.format(plot))).infolist():
            if "/TLS/" not in "/" + i.filename or not i.filename.endswith(".laz"):
                continue
            part = out / f"{plot}.parts" / (Path(i.filename).stem + ".npy")          # a stopped plot goes on from here
            if part.exists():
                keep.append(np.c_[np.load(part), np.full(len(np.load(part)), len(names))])
                names.append(i.filename)
                continue
            t0, seen, mine = time.time(), 0, []
            source, copy = scan(URL.format(plot), i, part.parent)
            with laspy.open(source) as f:
                total = f.header.point_count
                for c in f.chunk_iterator(2_000_000):
                    p = np.c_[c.x, c.y, c.z]
                    seen += len(p)
                    lo, hi = xy.min(0) - KEEP_M, xy.max(0) + KEEP_M
                    p = p[((p[:, :2] >= lo) & (p[:, :2] <= hi)).all(1)]
                    d, k = tree.query(p[:, :2], distance_upper_bound=KEEP_M)
                    ok = np.isfinite(d)
                    mine.append(np.c_[p[ok], k[ok]])
            if copy:
                copy.unlink()
            if seen != total:
                raise SystemExit(f"{i.filename}: {seen} of {total} points")
            mine = np.concatenate(mine)
            part.parent.mkdir(exist_ok=True)
            np.save(part.with_name("writing.npy"), mine)
            part.with_name("writing.npy").rename(part)
            keep.append(np.c_[mine, np.full(len(mine), len(names))])
            names.append(i.filename)
            with open(out / "manifest.jsonl", "a") as w:
                w.write(json.dumps({"archive": f"{plot}.zip", "member": i.filename, "url": URL.format(plot),
                                    "size": i.file_size, "crc32_in_archive": f"{i.CRC:08x}", "points": total,
                                    "licence": "CC BY-SA 4.0",
                                    "source": "Weiser et al. 2022, doi:10.1594/PANGAEA.942856 (version 2)",
                                    "fetched_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(
                                        timespec="seconds")}) + "\n")
            print(plot, i.filename, total, "points", f"{time.time() - t0:.0f} s", flush=True)
        a = np.concatenate(keep)
        np.savez_compressed(out / f"{plot}.npz", xyz=a[:, :3], tree=a[:, 3].astype(int), scan=a[:, 4].astype(int),
                            ids=np.array([t["id"] for t in T]), scans=np.array(names))
    print("JOBDONE", flush=True)


if __name__ == "__main__":
    main()
