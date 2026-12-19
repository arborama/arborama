# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""England: Environment Agency National LIDAR Programme point clouds (Open Government Licence v3.0), found with the
Defra survey search (POST https://environment.data.gov.uk/tiles/collections/survey/search with a
GeoJSON polygon, Content-Type application/geo+json) and downloaded as 5 km zip tiles (about 100 million points
each). Points carry ground and vegetation classes. Credit: "(c) Environment Agency copyright and/or database right
<year>. All rights reserved." (as the Open Government Licence asks).

The Environment Agency's aerial photography is not openly licensed, and neither is Ordnance Survey's: give an
orthophoto you may use with the 'files' provider ([ortho] provider = "files").
Status: experimental; the search is tested, a full scene has not been built yet.
"""
from __future__ import annotations

import json
import urllib.request
import zipfile
from pathlib import Path

from . import USER_AGENT, Provider, Source, download

SEARCH = "https://environment.data.gov.uk/tiles/collections/survey/search"


class UKEA(Provider):
    name = "uk_ea"
    default_crs = "EPSG:27700"
    default_timezone = "Europe/London"

    def search(self, bbox_lonlat) -> list[dict]:
        x0, y0, x1, y1 = bbox_lonlat
        geo = {"type": "Polygon", "coordinates": [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]}
        req = urllib.request.Request(SEARCH, data=json.dumps(geo).encode(), method="POST",
                                     headers={"Content-Type": "application/geo+json", "User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=120) as r:
            doc = json.loads(r.read())
        return doc.get("results", doc if isinstance(doc, list) else [])

    def lidar(self, scene, dest: Path, log=print) -> Source:
        from pyproj import Transformer
        x0, y0, x1, y1 = scene.bbox_working()
        t = Transformer.from_crs(scene.crs, "EPSG:4326", always_xy=True)
        a, b = t.transform(x0, y0)
        c, d = t.transform(x1, y1)
        res = self.search((a, b, c, d))
        want = scene.lidar.get("dataset", "national_lidar_programme_point_cloud")
        res = [r for r in res if r.get("product", {}).get("id") == want]
        latest = {}
        for r in res:          # the newest survey of each tile unless [lidar] year is given
            t = r["tile"]["id"]
            if scene.lidar.get("year") and r["year"]["id"] != str(scene.lidar["year"]):
                continue
            if t not in latest or r["year"]["id"] > latest[t]["year"]["id"]:
                latest[t] = r
        res = list(latest.values())
        if not res:
            raise RuntimeError("no National LIDAR Programme point cloud tiles meet the bbox")
        files = []
        for r in res:
            uri = r.get("uri") or r.get("url")
            z = dest / f"{r['label']}.zip"
            files.append(download(uri, z, log=log))
            with zipfile.ZipFile(z) as zf:
                for n in zf.namelist():
                    if n.lower().endswith((".laz", ".las")) and not (dest / Path(n).name).exists():
                        with zf.open(n) as fi, open(dest / Path(n).name, "wb") as fo:
                            fo.write(fi.read())
        return Source(role="lidar", provider=self.name, dataset=want, title="Environment Agency National LIDAR Programme",
                      licence="Open Government Licence v3.0",
                      licence_url="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
                      attribution="(c) Environment Agency copyright and/or database right. All rights reserved.",
                      url=SEARCH, files=files)
