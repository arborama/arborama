# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""`arborama serve`: the web viewer for one scene.

`--build-only` writes a self-contained static folder (<data>/viewer/): the viewer's files plus the scene's
manifest, terrain, buildings, shared textures and every tree's LOD0 and LOD1 GLB (hard links where the file system
allows), ready for any static web host. Without it, the viewer is served on 127.0.0.1 straight from the repository
and the scene's out folder, with a local render API behind the
viewer's "Render this view in Cycles" button: the button sends the current camera and time, Blender builds the
scene from the same manifest and Cycles renders it (one job at a time).
"""
from __future__ import annotations

import json
import os
import shutil
import threading
import time
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .config import REPO, repo_folder

VIEWER = REPO / "viewer"
TREE_FILES = ("lod0.glb", "lod1.glb")


def _link(src: Path, dst: Path):
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists():
        if dst.stat().st_size == src.stat().st_size and dst.stat().st_mtime >= src.stat().st_mtime:
            return
        dst.unlink()
    try:
        os.link(src, dst)
    except OSError:
        shutil.copy2(src, dst)


def build_folder(scene, log=print) -> Path:
    out = scene.path("out", "x").parent
    dest = scene.path("viewer", "x").parent
    for p in repo_folder(VIEWER).rglob("*"):
        if p.is_file():
            _link(p, dest / p.relative_to(VIEWER))
    for name in ("LICENSE", "NOTICE"):      # the MIT notice (and NOTICE) travel with the copy
        if (REPO / name).is_file():
            _link(REPO / name, dest / name)
    data = dest / "data"
    m = json.loads((out / "manifest.json").read_text())
    files = [out / "manifest.json"] + [out / t["file"] for t in m["terrain"]["tiles"]]
    files += sorted((out / "textures").glob("*.png"))
    if m.get("buildings", {}).get("file"):
        files.append(out / m["buildings"]["file"])
    for t in m["trees"]:
        d = (out / t["model"]).parent
        files += [d / f for f in TREE_FILES if (d / f).exists()]
    total = 0
    for f in files:
        _link(f, data / f.relative_to(out))
        total += f.stat().st_size
    info = {"files": len(files), "bytes": total, "built": time.strftime("%Y-%m-%dT%H:%M:%S")}
    (dest / "viewer_build.json").write_text(json.dumps(info, indent=1))
    log(f"viewer folder {dest}: {len(files)} data files, {total / 1e6:.0f} MB")
    return dest


class _Jobs:
    def __init__(self, scene):
        self.scene, self.jobs, self.lock, self.q = scene, {}, threading.Lock(), []
        threading.Thread(target=self._run, daemon=True).start()

    def submit(self, job: dict) -> str:
        jid = uuid.uuid4().hex[:10]
        allowed = {k: job[k] for k in ("camera", "when", "size", "samples") if k in job}
        allowed["name"] = f"web-{jid}"
        with self.lock:
            self.jobs[jid] = {"state": "queued", "job": allowed}
            self.q.append(jid)
        return jid

    def _run(self):
        from . import render
        while True:
            with self.lock:
                jid = self.q.pop(0) if self.q else None
            if not jid:
                time.sleep(0.5)
                continue
            j = self.jobs[jid]
            j["state"] = "rendering"
            t0 = time.time()
            try:
                d = self.scene.path("out", "renders", f"web-{jid}", "job.json")
                d.write_text(json.dumps(j["job"]))
                j["png"] = str(render.run(self.scene, d, blender=os.environ.get("ARBORAMA_BLENDER"), log=lambda *a: None))
                j["state"] = "done"
            except Exception as e:
                j["state"], j["error"] = "failed", str(e)[-400:]
            j["seconds"] = round(time.time() - t0)


def serve(scene, port: int = 8765, build_only: bool = False):
    if build_only:
        return build_folder(scene)
    out = scene.path("out", "x").parent
    if not (out / "manifest.json").exists():
        raise FileNotFoundError("no manifest: run `arborama build` first")
    repo_folder(VIEWER)
    jobs = _Jobs(scene)

    class H(SimpleHTTPRequestHandler):
        # the viewer's files straight from the repository, the scene's data straight from its out folder
        def __init__(self, *a, **kw):
            super().__init__(*a, directory=str(VIEWER), **kw)

        def translate_path(self, path):
            p = path.split("?", 1)[0].split("#", 1)[0]
            if p.startswith("/data/"):
                rel = Path(p[len("/data/"):])
                if ".." in rel.parts:
                    return str(VIEWER / "__denied__")
                return str(out / rel)
            return super().translate_path(path)

        def log_message(self, *a):
            pass

        def end_headers(self):
            # the viewer's own files change while a scene is worked on: always revalidate
            if not self.path.startswith("/data/trees/"):
                self.send_header("Cache-Control", "no-cache")
            super().end_headers()

        def _json(self, obj, code=200):
            b = json.dumps(obj).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(b)))
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path == "/api/ping":
                return self._json({"ok": True})
            if self.path.startswith("/api/render/"):
                parts = self.path.split("?")[0].split("/")
                j = jobs.jobs.get(parts[3]) if len(parts) > 3 else None
                if not j:
                    return self._json({"error": "no such job"}, 404)
                if len(parts) == 4:
                    return self._json({k: v for k, v in j.items() if k in ("state", "error", "seconds")})
                name = {"png": "render.png", "evidence.csv": "evidence.csv"}.get(parts[4])
                if not name or j.get("state") != "done":
                    return self._json({"error": "not ready"}, 404)
                f = Path(j["png"]).parent / name
                b = f.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "image/png" if name.endswith("png") else "text/csv")
                self.send_header("Content-Length", str(len(b)))
                self.end_headers()
                self.wfile.write(b)
                return
            return super().do_GET()

        def do_POST(self):
            if self.path != "/api/render":
                return self._json({"error": "not found"}, 404)
            n = int(self.headers.get("Content-Length") or 0)
            if n > 100_000:
                return self._json({"error": "too large"}, 413)
            try:
                job = json.loads(self.rfile.read(n))
            except ValueError:
                return self._json({"error": "bad json"}, 400)
            return self._json({"id": jobs.submit(job)})

    httpd = ThreadingHTTPServer(("127.0.0.1", port), H)
    print(f"Arborama viewer: http://127.0.0.1:{port}/  (Ctrl-C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    return out
