# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""United States: USGS 3D Elevation Program (3DEP) LiDAR point clouds and USDA NAIP orthophotos, through the
USGS National Map's TNM Access API (https://tnmaccess.nationalmap.gov/api/v1/products), no key needed.

Licence: US federal works, public domain. Credit as USGS asks: "Map services and data available from U.S.
Geological Survey, National Geospatial Program." NAIP: USDA Farm Production and Conservation Business Center.

Snags (state them in your scene): many 3DEP projects classify only ground (2) and leave vegetation unclassified
(1), so set `vegetation_classes = []` in [lidar] and Arborama's simple classifier runs; NAIP is 0.3-1 m, too coarse
for leaf colour detail; LAZ tiles come in the project's own CRS (often UTM), reprojected on reading.
Status: experimental; the listing is tested, a full scene has not been built yet.
"""
from __future__ import annotations

import json
import urllib.parse
from pathlib import Path

from . import Provider, Source, download, http_get

TNM = "https://tnmaccess.nationalmap.gov/api/v1/products"
CREDIT = "Map services and data available from U.S. Geological Survey, National Geospatial Program."


def tnm_products(dataset: str, bbox_lonlat, max_items: int = 200) -> list[dict]:
    q = urllib.parse.urlencode({"datasets": dataset, "bbox": ",".join(f"{v:.6f}" for v in bbox_lonlat),
                                "max": max_items, "outputFormat": "JSON"})
    return json.loads(http_get(f"{TNM}?{q}")).get("items", [])


class USGS(Provider):
    name = "usgs"
    default_crs = "EPSG:5070"
    default_timezone = "America/New_York"

    def _bbox_ll(self, scene):
        if scene.bbox_crs == "EPSG:4326":
            return scene.bbox
        from pyproj import Transformer
        t = Transformer.from_crs(scene.crs, "EPSG:4326", always_xy=True)
        x0, y0, x1, y1 = scene.bbox_working()
        a, b = t.transform(x0, y0)
        c, d = t.transform(x1, y1)
        return (min(a, c), min(b, d), max(a, c), max(b, d))

    def lidar(self, scene, dest: Path, log=print) -> Source:
        items = tnm_products("Lidar Point Cloud (LPC)", self._bbox_ll(scene))
        want = scene.lidar.get("project")
        if want:
            items = [i for i in items if want in (i.get("title", "") + i.get("downloadURL", ""))]
        items = [i for i in items if i.get("downloadURL", "").lower().endswith((".laz", ".las"))]
        if not items:
            raise RuntimeError("no 3DEP point cloud tiles meet the bbox")
        log(f"USGS 3DEP: {len(items)} tiles")
        files = [download(i["downloadURL"], dest / Path(i["downloadURL"]).name, log=log) for i in items]
        titles = sorted({i.get("title", "").split(" ")[0] for i in items})
        return Source(role="lidar", provider=self.name, dataset=", ".join(titles), title="USGS 3DEP LiDAR point cloud",
                      licence="Public domain (US federal work)", licence_url="https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits",
                      attribution=f"USGS 3D Elevation Program LiDAR. {CREDIT}", url=TNM, files=files)

    def ortho(self, scene, dest: Path, log=print) -> Source:
        items = tnm_products("USDA National Agriculture Imagery Program (NAIP)", self._bbox_ll(scene))
        items = [i for i in items if i.get("downloadURL", "").lower().endswith((".tif", ".jp2", ".zip"))]
        if not items:
            raise RuntimeError("no NAIP images meet the bbox")
        files = [download(i["downloadURL"], dest / Path(i["downloadURL"]).name, log=log) for i in items[:12]]
        return Source(role="ortho", provider=self.name, dataset="NAIP", title="USDA NAIP orthophoto",
                      licence="Public domain (US federal work)", licence_url="https://naip-usdaonline.hub.arcgis.com/",
                      attribution="USDA National Agriculture Imagery Program (NAIP), via the USGS National Map",
                      url=TNM, files=files)
