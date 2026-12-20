# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""United States: USGS 3D Elevation Program (3DEP) LiDAR point clouds through the USGS National Map's TNM Access API
(https://tnmaccess.nationalmap.gov/api/v1/products), and USDA NAIP orthophotos through the Microsoft Planetary
Computer's STAC API (https://planetarycomputer.microsoft.com/api/stac/v1, collection "naip"). No key is needed for
either: the Planetary Computer hands out an anonymous, short-lived read token, and only the scene's window of each
NAIP image is read (the images are Cloud Optimised GeoTIFFs).

Licence: US federal works, public domain. Credit as USGS asks: "Map services and data available from U.S.
Geological Survey, National Geospatial Program." NAIP: USDA Farm Production and Conservation Business Center.

LiDAR: TNM lists every survey (project) that covers the box. The newest project is used (by publication date) unless
[lidar] project names one (a substring of its name, e.g. "NY_New_York_CMGP_SANDY_LiDAR_15"). Many 3DEP projects
classify only ground (2) and leave vegetation unclassified (1): the default `vegetation_classes = "auto"` uses classes 3-5 when the
survey has them and Arborama's own rule when not. LAZ tiles come in the project's own CRS (usually UTM on NAD83(2011)),
reprojected on reading; `init` sets the scene's CRS to the box's NAD83(2011) UTM zone. Heights are NAVD88
(EPSG:5703) in the conterminous US and Alaska.

Photo: the newest NAIP year whose images cover the box (most of it with data; neighbouring states' images
overlap at borders) unless [ortho] year is given. NAIP is 0.3-1 m, coarse for leaf colour.
Status: experimental; a scene has been built with it.
"""
from __future__ import annotations

import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

from . import USER_AGENT, Provider, Source, _no_query, download, http_get

TNM = "https://tnmaccess.nationalmap.gov/api/v1/products"
CREDIT = "Map services and data available from U.S. Geological Survey, National Geospatial Program."
PC_STAC = "https://planetarycomputer.microsoft.com/api/stac/v1"
PC_TOKEN = "https://planetarycomputer.microsoft.com/api/sas/v1/token/naip"


def tnm_products(dataset: str, bbox_lonlat, max_items: int = 200) -> list[dict]:
    q = urllib.parse.urlencode({"datasets": dataset, "bbox": ",".join(f"{v:.6f}" for v in bbox_lonlat),
                                "max": max_items, "outputFormat": "JSON"})
    return json.loads(http_get(f"{TNM}?{q}")).get("items", [])


def project_of(item: dict) -> str:
    """The 3DEP project of a TNM point-cloud item, from its download path (.../Projects/<project>/...) or its
    title ("USGS Lidar Point Cloud <project> <tile>")."""
    m = re.search(r"/Projects/([^/]+)/", item.get("downloadURL", ""))
    if m:
        return m.group(1)
    parts = item.get("title", "").split()
    return parts[4] if len(parts) >= 6 and parts[:4] == ["USGS", "Lidar", "Point", "Cloud"] else item.get("title", "")


def choose_project(items: list[dict], want: str | None = None) -> tuple[str, list[dict], list[str]]:
    """(project, its items, every project found). The newest project by publication date unless want names one
    (a substring of the project name): one survey per scene, never a mix of years."""
    by = {}
    for i in items:
        by.setdefault(project_of(i), []).append(i)
    names = sorted(by, key=lambda p: max(i.get("publicationDate", "") for i in by[p]), reverse=True)
    if want:
        hit = [p for p in names if want in p]
        if not hit:
            raise RuntimeError(f"[lidar] project {want!r} not found here; projects covering the box: "
                               f"{', '.join(names) or 'none'}")
        return hit[0], by[hit[0]], names
    if not names:
        raise RuntimeError("no 3DEP point cloud tiles meet the bbox")
    return names[0], by[names[0]], names


def utm_nad83_2011(lon: float, lat: float) -> str:
    """NAD83(2011) / UTM zone of a point: EPSG:6330-6348 (zones 1N-19N), 6328 and 6329 (59N, 60N)."""
    zone = int((lon + 180) // 6) + 1
    if 1 <= zone <= 19:
        return f"EPSG:{6329 + zone}"
    if zone in (59, 60):
        return f"EPSG:{6328 + zone - 59}"
    return "EPSG:5070"


class USGS(Provider):
    name = "usgs"
    default_crs = "EPSG:5070"
    default_timezone = "America/New_York"
    vegetation_classes = "auto"
    vertical_crs = "EPSG:5703"
    vertical_note = "NAVD88 height (conterminous US and Alaska; elsewhere check the project's metadata)"

    def crs_for(self, bbox_lonlat) -> str:
        return utm_nad83_2011((bbox_lonlat[0] + bbox_lonlat[2]) / 2, (bbox_lonlat[1] + bbox_lonlat[3]) / 2)

    def timezone_for(self, bbox_lonlat) -> str:
        """A rough US time zone from the box's longitude (and Alaska and Hawaii by latitude); check it in
        scene.toml, as state lines do not follow meridians."""
        lon, lat = (bbox_lonlat[0] + bbox_lonlat[2]) / 2, (bbox_lonlat[1] + bbox_lonlat[3]) / 2
        if lat < 23 and lon < -150:
            return "Pacific/Honolulu"
        if lat > 51 and lon < -130:
            return "America/Anchorage"
        for edge, tz in ((-87.5, "America/New_York"), (-101.5, "America/Chicago"), (-114.5, "America/Denver")):
            if lon > edge:
                return tz
        return "America/Los_Angeles"

    def init_lines(self, role, bbox_lonlat, opts):
        if role == "lidar":
            out = [("provider", self.name, None)]
            out.append(("project", opts["lidar"], "a 3DEP project (docs/providers.md)") if opts.get("lidar") else
                       (None, 'project = ""   # optional: a 3DEP project name (default: the newest covering the box); '
                              "`arborama find` lists them"))
            out += [l for l in super().init_lines(role, bbox_lonlat, opts) if l[0] in ("vegetation_classes",
                                                                                         "vertical_crs")]
            return out
        return [("provider", self.name, None),
                (None, "year = 2022   # optional: one NAIP year (default: the newest that covers the box)")]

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
        items = [i for i in items if i.get("downloadURL", "").lower().endswith((".laz", ".las"))]
        want = scene.lidar.get("project") or scene.lidar.get("dataset")
        proj, items, names = choose_project(items, want)
        if len(names) > 1:
            log(f"USGS 3DEP: {len(names)} projects cover the box ({', '.join(names)}); using {proj}"
                + ("" if want else " (the newest; set [lidar] project to choose)"))
        log(f"USGS 3DEP {proj}: {len(items)} tiles")
        files = [download(i["downloadURL"], dest / Path(i["downloadURL"]).name, log=log) for i in items]
        pub = max(i.get("publicationDate", "") for i in items)
        return Source(role="lidar", provider=self.name, dataset=proj, title=f"USGS 3DEP LiDAR point cloud {proj}",
                      licence="Public domain (US federal work)",
                      licence_url="https://www.usgs.gov/information-policies-and-instructions/copyrights-and-credits",
                      attribution=f"USGS 3D Elevation Program LiDAR, project {proj}. {CREDIT}", url=TNM,
                      captured="", files=files, notes=f"published {pub}" if pub else "")

    def ortho(self, scene, dest: Path, log=print) -> Source:
        x0, y0, x1, y1 = scene.bbox_working()
        box = (x0 - 30, y0 - 30, x1 + 30, y1 + 30)
        ll = self._bbox_ll(scene)
        body = {"collections": ["naip"], "bbox": [float(v) for v in ll], "limit": 100,
                "sortby": [{"field": "properties.datetime", "direction": "desc"}]}
        feats = _post_json(f"{PC_STAC}/search", body).get("features", [])
        year = str(scene.ortho.get("year") or "")
        groups = naip_groups(feats, year)
        if not groups:
            raise RuntimeError(f"no NAIP images{' for ' + year if year else ''} meet the bbox (Planetary Computer)")
        token = json.loads(http_get(PC_TOKEN))["token"]
        tried = []
        for key, group in groups:
            files = []
            for f in group:
                href = f["assets"]["image"]["href"]
                out = dest / f"{f['id']}.tif"
                files.append(read_window(f"{href}?{token}", scene.crs, box, out, log=log) | {"url": href})
            cov = coverage([dest / r["file"] for r in files], scene.crs, (x0, y0, x1, y1))
            tried.append(f"{key[0]} {key[1]} ({cov:.0%})")
            if cov >= 0.95:
                break
            for r in files:                      # this year's images leave the box mostly blank: try the next
                (dest / r["file"]).unlink(missing_ok=True)
        else:
            raise RuntimeError(f"no NAIP year covers the box with data: {', '.join(tried)}")
        yr, state = key
        log(f"NAIP {yr} ({state}): {len(files)} images, cropped to the scene")
        return Source(role="ortho", provider=self.name, dataset=f"NAIP {yr}", title=f"USDA NAIP orthophoto ({yr})",
                      licence="Public domain (US federal work)", licence_url="https://naip-usdaonline.hub.arcgis.com/",
                      attribution=f"USDA Farm Production and Conservation Business Center, National Agriculture "
                                  f"Imagery Program (NAIP) {yr}; accessed through the Microsoft Planetary Computer",
                      url=f"{PC_STAC}/collections/naip", captured=str(yr), files=files)


def naip_groups(feats: list[dict], year: str = "") -> list[tuple[tuple, list[dict]]]:
    """NAIP items grouped by (year, state), newest first (a state's images of a year are one flight season)."""
    by = {}
    for f in feats:
        p = f.get("properties", {})
        y = str(p.get("naip:year") or p.get("datetime", "")[:4])
        if year and y != year:
            continue
        by.setdefault((y, p.get("naip:state", f.get("id", "")[:2])), []).append(f)
    return sorted(by.items(), key=lambda kv: (kv[0][0], max(f["properties"].get("datetime", "") for f in kv[1])),
                  reverse=True)


def _post_json(url: str, body: dict) -> dict:
    req = urllib.request.Request(url, data=json.dumps(body).encode(), method="POST",
                                 headers={"Content-Type": "application/json", "User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=120) as r:
        return json.loads(r.read())


def read_window(src: str, crs: str, box, out: Path, log=print) -> dict:
    """Read the part of a (Cloud Optimised) GeoTIFF that covers box (in crs) and write it as a GeoTIFF (RGB, the
    image's own CRS and cell). src may be a signed URL (never logged) or a local path. Cached: an existing out is
    kept."""
    import rasterio
    from rasterio.warp import transform_bounds
    from rasterio.windows import Window, from_bounds
    out = Path(out)
    if out.exists():
        return {"file": out.name, "bytes": out.stat().st_size, "cached": True}
    out.parent.mkdir(parents=True, exist_ok=True)
    env = {"GDAL_DISABLE_READDIR_ON_OPEN": "EMPTY_DIR", "GDAL_HTTP_MAX_RETRY": "4", "GDAL_HTTP_RETRY_DELAY": "2",
           "CPL_VSIL_CURL_ALLOWED_EXTENSIONS": ".tif,.tiff"}
    with rasterio.Env(**env), rasterio.open(src) as d:
        b = transform_bounds(crs, d.crs, *box, densify_pts=21)
        w = from_bounds(*b, transform=d.transform).round_offsets().round_lengths()
        w = w.intersection(Window(0, 0, d.width, d.height))
        rgb = d.read([1, 2, 3], window=w)
        prof = {"driver": "GTiff", "width": int(w.width), "height": int(w.height), "count": 3, "dtype": rgb.dtype,
                "crs": d.crs, "transform": d.window_transform(w), "compress": "deflate", "tiled": True,
                "photometric": "RGB"}
    tmp = out.with_suffix(".tif.partial")
    with rasterio.open(tmp, "w", **prof) as o:
        o.write(rgb)
    tmp.replace(out)
    log(f"  {out.name}: {int(w.width)} x {int(w.height)} px from {_no_query(src)}")
    return {"file": out.name, "bytes": out.stat().st_size, "cached": False}


def coverage(tifs, crs: str, box, n: int = 24) -> float:
    """Share of an n x n grid of points over box (in crs) that has image data (not all-zero) in any of the tifs."""
    import numpy as np
    import rasterio
    from pyproj import Transformer
    x0, y0, x1, y1 = box
    f = (np.arange(n) + 0.5) / n                         # cell centres, so the box's own edges are not sampled
    gx, gy = np.meshgrid(x0 + f * (x1 - x0), y0 + f * (y1 - y0))
    hit = np.zeros(gx.size, bool)
    for p in tifs:
        with rasterio.open(p) as d:
            t = Transformer.from_crs(crs, d.crs, always_xy=True)
            xs, ys = t.transform(gx.ravel(), gy.ravel())
            a = d.read()
            r, c = rasterio.transform.rowcol(d.transform, xs, ys)
            r, c = np.asarray(r), np.asarray(c)
            ok = (r >= 0) & (r < d.height) & (c >= 0) & (c < d.width)
            v = np.zeros(gx.size, bool)
            v[ok] = a[:, r[ok], c[ok]].any(0)
            hit |= v
    return float(hit.mean())
