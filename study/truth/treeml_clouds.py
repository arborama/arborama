#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""TreeML's point clouds, read out of the 60 GB archive over the network and kept thinned (section 7.3).

    PYTHONPATH=study:src python study/truth/treeml_clouds.py trees|buildings MATRICES.zip OUT [PART/PARTS [back]]

Each cloud is turned from its project's frame to EPSG:25832 (east, grid north, height) with the project's published matrix,
and then thinned: trees to one point per 0.05 m voxel, the point nearest its centre (section 3); buildings to one per
0.25 m, for the registration check G1 only. The "other" clouds are not read. OUT/<name>.npz holds the points relative to
an origin on the voxel grid, the raw point count and the raw cloud's highest point. OUT/manifest*.jsonl holds each raw
file's sha256 and CRC."""
from __future__ import annotations

import datetime
import hashlib
import json
import os
import sys
import urllib.request
import zipfile
from pathlib import Path

import numpy as np

ARTICLE, INNER = 23947230, {"trees": "Dataset_tree.zip", "buildings": "Dataset_building_other.zip"}
VOXEL = {"trees": 0.05, "buildings": 0.25}


def matrices(path):
    out = {}
    with zipfile.ZipFile(path) as z:
        for n in z.namelist():
            if n.endswith(".dat"):
                m = np.array([[float(v) for v in r.split()] for r in z.read(n).decode().splitlines() if r.strip()])
                if m.shape != (4, 4) or not np.allclose(m[:3, :3] @ m[:3, :3].T, np.eye(3), atol=1e-6):
                    raise ValueError(f"{n} is not a rigid transform")
                out[Path(n).stem] = m
    return out


def to_grid(xyz, m):
    """Project frame -> geocentric (the matrix) -> longitude, latitude, height -> EPSG:25832."""
    from pyproj import Transformer
    g = xyz @ m[:3, :3].T + m[:3, 3]
    lon, lat, h = Transformer.from_crs("EPSG:4978", "EPSG:4979", always_xy=True).transform(*g.T)
    e, n = Transformer.from_crs("EPSG:4258", "EPSG:25832", always_xy=True).transform(lon, lat)
    return np.c_[e, n, h]


class Thin:
    """One point per voxel, the one nearest the voxel's centre, over a stream of points."""

    def __init__(self, size):
        self.size, self.o, self.P, self.new, self.n = size, None, np.zeros((0, 3)), [], 0

    def add(self, p):
        if self.o is None:
            self.o = np.floor(p.min(0) / self.size) * self.size - 1000 * self.size
        self.new.append(self._pick(p - self.o))
        self.n += len(p)
        if len(self.new) > 20:
            self.done()

    def _pick(self, p):
        from arborama.quantities import voxel_thin
        return p[voxel_thin(p, self.size)]

    def done(self):
        self.P = self._pick(np.concatenate([self.P, *self.new]))
        self.new = []
        return self.P


def numbers(f, sha, size=1 << 24):
    """x y z from a text stream, a block at a time. A file's rows are x y z intensity, in some projects with one or more
    columns after them. munich.py checks each cloud's foot against the authors' stem."""
    rest, width = b"", None
    while True:
        b = f.read(size)
        sha.update(b)
        cut = b.rfind(b"\n") + 1 if b else 0
        text = rest + b[:cut] if b else rest
        rest = b[cut:] if cut else (rest + b if b else b"")
        if not cut and b:
            continue
        if text.strip():
            width = width or len(text.split(b"\n", 1)[0].split())
            a, rows = np.fromstring(text, sep=" "), text.count(b"\n") + (not text.endswith(b"\n"))
            if not 4 <= width <= 9 or len(a) != width * rows:
                raise ValueError(f"{len(a)} numbers in {rows} rows of {width}")
            yield a.reshape(-1, width)[:, :3]
        if not b:
            return


def main():
    from remotezip import Remote
    from weiser_ground import Member
    kind, mats, out = sys.argv[1], matrices(sys.argv[2]), Path(sys.argv[3])
    part, parts = (int(v) for v in (sys.argv[4] if len(sys.argv) > 4 else "0/1").split("/"))
    out.mkdir(parents=True, exist_ok=True)
    r = urllib.request.Request(f"https://api.figshare.com/v2/articles/{ARTICLE}", headers={"User-Agent": "research-download/1.0"})
    with urllib.request.urlopen(r, timeout=60) as u:
        f, = json.load(u)["files"]
    outer = zipfile.ZipFile(Remote(f["download_url"])).getinfo(INNER[kind])
    z = zipfile.ZipFile(Member(f["download_url"], outer, streams=5))
    items = [i for i in z.infolist() if i.filename.endswith(".txt") and (kind == "trees" or i.filename.endswith("_building.txt"))]
    items = items[part::parts][::-1 if sys.argv[5:] == ["back"] else 1]          # a second worker may start at the end
    man = out / f"manifest_{part}of{parts}.jsonl"
    for i in items:
        name = Path(i.filename).stem
        if (out / f"{name}.npz").exists():
            continue
        m, sha, thin, top, rows = mats[i.filename.split("/")[1]], hashlib.sha256(), Thin(VOXEL[kind]), -np.inf, 0
        with z.open(i) as h:
            for p in numbers(h, sha):
                q = to_grid(p, m)
                top, rows = max(top, q[:, 2].max()), rows + len(q)
                thin.add(q)
        tmp = out / f"{name}.{os.getpid()}.part.npz"
        np.savez_compressed(tmp, xyz=np.float32(thin.done()), origin=thin.o, raw_points=rows, raw_top=top)
        tmp.rename(out / f"{name}.npz")
        with open(man, "a") as w:
            w.write(json.dumps({
                "file": f"{name}.npz", "archive": f"Dataset_pointcloud.zip/{INNER[kind]}", "member": i.filename,
                "archive_md5_published": f["computed_md5"], "raw_size": i.file_size, "raw_crc32": f"{i.CRC:08x}",
                "raw_sha256": sha.hexdigest(), "raw_points": rows, "licence": "CC0 1.0",
                "source": "Yazdi et al. 2024, doi:10.6084/m9.figshare.c.6788358",
                "changed": f"turned to EPSG:25832, one point per {VOXEL[kind]} m voxel",
                "fetched_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}) + "\n")
        print(name, rows, "points,", len(thin.P), "kept", flush=True)
    print("JOBDONE", flush=True)


if __name__ == "__main__":
    main()
