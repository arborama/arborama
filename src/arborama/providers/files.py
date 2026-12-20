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

from . import Provider, Source, files_stub


class Files(Provider):
    name = "files"
    has_ortho = True

    def check(self, scene, role):
        spec = getattr(scene, role)
        miss = [k for k in ("path", "licence", "attribution") if not spec.get(k)]
        if miss:
            raise ValueError(f"[{role}] provider 'files' needs {', '.join(miss)} (every source is credited)")
        if not Path(os.path.expanduser(spec["path"])).exists():
            raise FileNotFoundError(f"[{role}] path {spec['path']} not found")

    def init_lines(self, role, bbox_lonlat, opts):
        if role == "ortho":
            return files_stub("your own orthophoto")
        out = files_stub("your own LAZ/LAS files")
        out[2] = ("path", opts.get("lidar") or "", "a LAZ/LAS file or a folder of them (any CRS)")
        out += [("vegetation_classes", [3, 4, 5], "[] when the cloud has no vegetation class (Arborama classifies)"),
                (None, 'vertical_crs = ""   # SET THIS: the heights\' datum (an EPSG code), or 3D Tiles sit off the '
                       "globe")]
        return out

    def _link(self, spec, dest: Path, exts):
        if not spec.get("path"):
            raise ValueError("provider 'files' needs path")
        src = Path(os.path.expanduser(spec["path"]))
        if not src.exists():
            raise FileNotFoundError(f"{src} not found")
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
        return Source(role=role, provider=self.name, dataset=spec.get("title") or spec["path"],
                      title=spec.get("title") or Path(spec["path"]).name, licence=spec["licence"],
                      licence_url=spec.get("licence_url", ""), attribution=spec["attribution"],
                      captured=spec.get("captured", ""), files=files)

    def lidar(self, scene, dest: Path, log=print) -> Source:
        return self._source("lidar", scene.lidar, self._link(scene.lidar, dest, {".laz", ".las"}))

    def ortho(self, scene, dest: Path, log=print) -> Source:
        return self._source("ortho", scene.ortho, self._link(scene.ortho, dest, {".tif", ".tiff"}))
