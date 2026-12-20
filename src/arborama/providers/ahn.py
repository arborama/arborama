# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Netherlands: Actueel Hoogtebestand Nederland (AHN) point clouds and the PDOK aerial photo (Luchtfoto).

LiDAR: AHN as 1 km COPC tiles, https://basisdata.nl/hwh-ahn/AHN5_KM/01_LAZ/AHN5_C_<x>_<y>.COPC.LAZ (EPSG:28992,
x and y the tile's lower-left corner in metres; AHN4_KM likewise). Licence: AHN1-4 CC0 1.0; AHN5 and AHN6
CC BY 4.0 (credit "AHN, Het Waterschapshuis"). AHN has NO vegetation class: vegetation sits in class 1
(unclassified), so Arborama's simple vegetation classifier runs (arborama.lidar.classify_vegetation).

Orthophoto: PDOK Luchtfoto RGB WMS (https://service.pdok.nl/hwh/luchtfotorgb/wms/v1_0, layer Actueel_orthoHR,
8 cm), CC BY 4.0, credit "Beeldmateriaal.nl". Fetched as GetMap tiles and written as GeoTIFFs.
Status: experimental; full scenes have been built with it (examples/vondelpark).
"""
from __future__ import annotations

import math
import urllib.error
from pathlib import Path

from . import Provider, Source, download, http_get

AHN_URL = "https://basisdata.nl/hwh-ahn/{v}_KM/01_LAZ/{v}_C_{x}_{y}.COPC.LAZ"
WMS = "https://service.pdok.nl/hwh/luchtfotorgb/wms/v1_0"
LIC = {"AHN4": ("CC0 1.0", "https://creativecommons.org/publicdomain/zero/1.0/"),
       "AHN5": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/"),
       "AHN6": ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")}


class AHN(Provider):
    name = "ahn"
    default_crs = "EPSG:28992"
    default_timezone = "Europe/Amsterdam"
    default_dataset = "AHN5"
    vegetation_classes: tuple = ()          # AHN has no vegetation class: Arborama classifies
    vertical_crs = "EPSG:5709"              # NAP height
    vertical_note = "NAP height"

    def init_lines(self, role, bbox_lonlat, opts):
        out = super().init_lines(role, bbox_lonlat, opts)
        if role == "lidar":
            out[1] = ("dataset", opts.get("lidar") or self.default_dataset, "AHN4 or AHN5 (docs/providers.md)")
            out.append((None, "AHN4 and AHN5 are flown leaf-off: examples/vondelpark/scene.toml also sets "
                              "[build] crown_merge_drop_m = 1.5"))
        return out

    def lidar(self, scene, dest: Path, log=print) -> Source:
        v = scene.lidar.get("dataset") or self.default_dataset
        x0, y0, x1, y1 = scene.bbox_working()
        files = []
        for x in range(int(math.floor((x0 - 25) / 1000)) * 1000, int(x1 + 25) + 1, 1000):
            for y in range(int(math.floor((y0 - 25) / 1000)) * 1000, int(y1 + 25) + 1, 1000):
                url = AHN_URL.format(v=v, x=x, y=y)
                try:
                    files.append(download(url, dest / Path(url).name, log=log))
                except urllib.error.HTTPError as e:
                    if e.code != 404:          # no tile there (sea, border): skip it
                        raise
                    log(f"  no tile {Path(url).name}")
        lic = LIC.get(v, LIC["AHN5"])
        return Source(role="lidar", provider=self.name, dataset=v, title=f"{v} point cloud", licence=lic[0],
                      licence_url=lic[1], attribution=f"{v}: Actueel Hoogtebestand Nederland, Het Waterschapshuis",
                      url="https://www.ahn.nl/", files=files, notes="no vegetation class: classified by Arborama")

    def ortho(self, scene, dest: Path, log=print, cell: float = 0.08, px: int = 2500) -> Source:
        import numpy as np
        import rasterio
        from rasterio.transform import from_origin
        from PIL import Image
        import io
        x0, y0, x1, y1 = scene.bbox_working()
        x0, y0, x1, y1 = x0 - 30, y0 - 30, x1 + 30, y1 + 30
        step = px * cell
        files = []
        dest.mkdir(parents=True, exist_ok=True)
        for tx in np.arange(x0, x1, step):
            for ty in np.arange(y0, y1, step):
                f = dest / f"luchtfoto_{int(tx)}_{int(ty)}.tif"
                if not f.exists():
                    q = (f"{WMS}?service=WMS&version=1.3.0&request=GetMap&layers=Actueel_orthoHR&styles=&crs=EPSG:28992"
                         f"&bbox={tx},{ty},{tx + step},{ty + step}&width={px}&height={px}&format=image/jpeg")
                    rgb = np.asarray(Image.open(io.BytesIO(http_get(q, timeout=300))).convert("RGB"))
                    with rasterio.open(f, "w", driver="GTiff", width=px, height=px, count=3, dtype="uint8",
                                       crs="EPSG:28992", transform=from_origin(tx, ty + step, cell, cell),
                                       compress="deflate") as d:
                        d.write(rgb.transpose(2, 0, 1))
                files.append({"file": f.name, "bytes": f.stat().st_size})
        return Source(role="ortho", provider=self.name, dataset="Actueel_orthoHR", title="PDOK Luchtfoto RGB (8 cm)",
                      licence="CC BY 4.0", licence_url="https://creativecommons.org/licenses/by/4.0/",
                      attribution="Luchtfoto: Beeldmateriaal.nl (via PDOK), CC BY 4.0", url=WMS, files=files)
