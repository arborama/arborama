# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""England: Environment Agency National LIDAR Programme point clouds (Open Government Licence v3.0), found with the
Defra survey search (POST https://environment.data.gov.uk/tiles/collections/survey/search with a
GeoJSON polygon, Content-Type application/geo+json) and downloaded as 5 km zip tiles (about 100 million points and
about 450 MB each, so even a small scene downloads a whole tile). Points carry ground, vegetation and building
classes. Credit: "(c) Environment Agency copyright and/or database right <year>. All rights reserved." (as the Open
Government Licence asks), with the product and survey year.

The newest survey of each tile is used unless [lidar] year is given. The LAZ is streamed out of the zip and the zip
is then deleted (set [lidar] keep_zip = true to keep it); a small record beside the LAZ stops a second fetch
downloading it again.

The Environment Agency's aerial photography is not openly licensed, and neither is Ordnance Survey's: give an
orthophoto you may use with the 'files' provider ([ortho] provider = "files").
Status: experimental; a scene has been built with it (with a 'files' photo).
"""
from __future__ import annotations

import json
import os
import shutil
import urllib.request
import zipfile
from pathlib import Path

from . import USER_AGENT, Provider, Source, download

SEARCH = "https://environment.data.gov.uk/tiles/collections/survey/search"


class UKEA(Provider):
    name = "uk_ea"
    default_crs = "EPSG:27700"
    default_timezone = "Europe/London"
    default_dataset = "national_lidar_programme_point_cloud"
    vertical_crs = "EPSG:5701"              # ODN height (Ordnance Datum Newlyn)
    vertical_note = "ODN height"
    has_ortho = False

    def init_lines(self, role, bbox_lonlat, opts):
        out = super().init_lines(role, bbox_lonlat, opts)
        if role == "lidar":
            out.insert(2, (None, "year = 2023   # optional: one survey year (default: the newest survey of each tile)"))
        return out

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
        want = scene.lidar.get("dataset") or self.default_dataset
        products = sorted({r.get("product", {}).get("id", "") for r in res} - {""})
        res = [r for r in res if r.get("product", {}).get("id") == want]
        year = str(scene.lidar.get("year") or "")
        latest = {}
        for r in res:          # the newest survey of each tile unless [lidar] year is given
            tile = r["tile"]["id"]
            if year and r["year"]["id"] != year:
                continue
            if tile not in latest or r["year"]["id"] > latest[tile]["year"]["id"]:
                latest[tile] = r
        res = list(latest.values())
        if not res:
            raise RuntimeError(f"no {want} tiles{' for ' + year if year else ''} meet the bbox; products found "
                               f"here: {', '.join(products) or 'none'}")
        files, years = [], set()
        for r in res:
            years.add(r["year"]["id"])
            files.append(self._fetch_tile(r, dest, scene.lidar.get("keep_zip", False), log))
        ys = ", ".join(sorted(years))
        title = r.get("product", {}).get("label") or "National LIDAR Programme point cloud"
        return Source(role="lidar", provider=self.name, dataset=want,
                      title=f"Environment Agency {title} ({ys})", captured=ys,
                      licence="Open Government Licence v3.0",
                      licence_url="https://www.nationalarchives.gov.uk/doc/open-government-licence/version/3/",
                      attribution=f"Environment Agency {title} ({ys}): (c) Environment Agency copyright and/or "
                                  f"database right {max(years)}. All rights reserved.",
                      url=SEARCH, files=files)

    @staticmethod
    def _fetch_tile(r, dest: Path, keep_zip: bool, log) -> dict:
        """Download one tile's zip and stream its LAZ out (never the whole file in memory); the zip is deleted
        unless keep_zip. <label>.zip.json records the download so a later fetch reuses the LAZ."""
        uri = r.get("uri") or r.get("url")
        z = dest / f"{r['label']}.zip"
        rec_file = dest / f"{r['label']}.zip.json"
        if rec_file.exists() and not z.exists():
            rec = json.loads(rec_file.read_text())
            if all((dest / n).exists() for n in rec.get("extracted", [])):
                return {**rec, "cached": True}
        rec = download(uri, z, log=log)
        names = []
        with zipfile.ZipFile(z) as zf:
            for n in zf.namelist():
                if not n.lower().endswith((".laz", ".las")):
                    continue
                out = dest / Path(n).name
                names.append(out.name)
                if out.exists() and out.stat().st_size == zf.getinfo(n).file_size:
                    continue
                tmp = out.with_suffix(out.suffix + ".partial")
                with zf.open(n) as fi, open(tmp, "wb") as fo:
                    shutil.copyfileobj(fi, fo, 1 << 20)
                os.replace(tmp, out)
        rec = {**rec, "extracted": names}
        rec_file.write_text(json.dumps(rec, indent=1))
        if not keep_zip:
            z.unlink()
        return rec
