# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Local files: LAZ/LAS and orthophoto GeoTIFFs you already have, with the licence and credit you give.

    [lidar]
    provider = "files"
    path = "~/data/lidar"                  # a folder of .laz/.las (any CRS; reprojected to the scene's)
    title = "City LiDAR 2023"
    licence = "CC BY 4.0"
    licence_url = "https://creativecommons.org/licenses/by/4.0/"
    attribution = "City LiDAR 2023: Example City Council, CC BY 4.0"
    vegetation_classes = [3, 4, 5]         # [] when the cloud has no vegetation class (Arborama then classifies)

    [ortho]
    provider = "files"
    path = "~/data/ortho"                  # GeoTIFF(s); any CRS
    ...same licence keys
"""
from __future__ import annotations

import os
from pathlib import Path

from . import Provider, Source


class Files(Provider):
    name = "files"

    def _link(self, spec, dest: Path, exts):
        src = Path(os.path.expanduser(spec["path"]))
        files = [src] if src.is_file() else sorted(p for p in src.iterdir() if p.suffix.lower() in exts)
        if not files:
            raise FileNotFoundError(f"no {exts} files in {src}")
        dest.mkdir(parents=True, exist_ok=True)
        out = []
        for f in files:
            d = dest / f.name
            if not d.exists():
                try:
                    os.symlink(f.resolve(), d)
                except OSError:
                    import shutil
                    shutil.copy2(f, d)
            out.append({"file": f.name, "path": str(f), "bytes": f.stat().st_size})
        return out

    def _source(self, role, spec, files):
        for k in ("licence", "attribution"):
            if not spec.get(k):
                raise ValueError(f"[{role}] provider 'files' needs {k} (every source is credited)")
        return Source(role=role, provider=self.name, dataset=spec.get("title", spec["path"]),
                      title=spec.get("title", Path(spec["path"]).name), licence=spec["licence"],
                      licence_url=spec.get("licence_url", ""), attribution=spec["attribution"],
                      captured=spec.get("captured", ""), files=files)

    def lidar(self, scene, dest: Path, log=print) -> Source:
        return self._source("lidar", scene.lidar, self._link(scene.lidar, dest, {".laz", ".las"}))

    def ortho(self, scene, dest: Path, log=print) -> Source:
        return self._source("ortho", scene.ortho, self._link(scene.ortho, dest, {".tif", ".tiff"}))
