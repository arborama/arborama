# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Resumable stages. Each stage writes STATUS.txt and a stage record (inputs' hashes, outputs, timing) under
<data>/status/; a stage is skipped when its record exists and its inputs' hashes are unchanged."""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path


def file_hash(p: Path, chunk: int = 1 << 20) -> str:
    """Hash of a file's size, mtime and first and last MB (fast for large rasters; enough to see a change)."""
    p = Path(p)
    st = p.stat()
    h = hashlib.sha256(f"{st.st_size}:{int(st.st_mtime)}".encode())
    with open(p, "rb") as f:
        h.update(f.read(chunk))
        if st.st_size > chunk:
            f.seek(max(0, st.st_size - chunk))
            h.update(f.read(chunk))
    return h.hexdigest()[:16]


def inputs_hash(paths, extra=None) -> str:
    h = hashlib.sha256(json.dumps(extra or {}, sort_keys=True, default=str).encode())
    for p in sorted(map(str, paths)):
        h.update(p.encode())
        h.update(file_hash(Path(p)).encode() if Path(p).exists() else b"missing")
    return h.hexdigest()[:16]


class Stage:
    def __init__(self, scene, name: str, inputs=(), params=None, force: bool = False, log=print):
        self.scene, self.name, self.log, self.force = scene, name, log, force
        self.dir = scene.path("status", "x").parent
        self.record = self.dir / f"{name}.json"
        self.inputs = list(inputs)
        self.params = params or {}
        self.key = inputs_hash(self.inputs, self.params)
        self.t0 = time.time()

    def done(self) -> bool:
        if self.force or not self.record.exists():
            return False
        r = json.loads(self.record.read_text())
        ok = r.get("inputs_hash") == self.key and all(Path(o).exists() for o in r.get("outputs", []))
        if ok:
            self.log(f"[{self.name}] up to date ({r.get('finished')})")
        return ok

    def status(self, line: str):
        (self.dir / "STATUS.txt").write_text(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {self.name}: {line}\n")
        self.log(f"[{self.name}] {line}")

    def finish(self, outputs, **info):
        rec = {"stage": self.name, "inputs_hash": self.key, "inputs": [str(p) for p in self.inputs],
               "params": self.params, "outputs": [str(o) for o in outputs],
               "seconds": round(time.time() - self.t0, 1), "finished": time.strftime("%Y-%m-%dT%H:%M:%S"), **info}
        tmp = self.record.with_suffix(".partial")
        tmp.write_text(json.dumps(rec, indent=1, default=str))
        os.replace(tmp, self.record)
        self.status(f"done in {rec['seconds']} s")
