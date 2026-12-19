# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""New Zealand: Toitū Te Whenua Land Information New Zealand (LINZ) open data, CC BY 4.0.

LiDAR. LINZ's classified point clouds (LAZ, classes 2 ground, 3/4/5 low/medium/high vegetation, 6 building)
are mirrored by OpenTopography in a public bucket (https://opentopography.s3.sdsc.edu/pc-bulk/<dataset>/),
readable without a key. Dataset names look like NZ19_Wellington (Wellington City 2019-20). The 2025 Wellington
survey and some others are on the LINZ Data Service only (it needs a free key; not wired here yet).
OpenTopography asks users to cite each dataset's DOI: give it as [lidar] doi in scene.toml and it goes into
the credit and sources.json.

Orthophotos. LINZ's aerial photos are Cloud Optimised GeoTIFFs in the public nz-imagery bucket with a STAC
catalogue (https://nz-imagery.s3.ap-southeast-2.amazonaws.com/<region>/<survey>/rgb/2193/collection.json).
The collection names its licensor (often a council), which goes into the credit line.

Tiles on both follow LINZ's NZTM2000 grid of Topo50 sheets (24 x 36 km), cut into 1:<scale> tiles
(1:1000 = 480 x 720 m, 1:500 = 240 x 360 m); a tile's bounds come from its name.
"""
from __future__ import annotations

import math
import re
from pathlib import Path

from . import Provider, Source, download, http_get, http_json

SHEET_CHARS = "ABCDEFGHJKLMNPQRSTUVWXYZ"
SHEET_W, SHEET_H = 24_000, 36_000
GRID_LEFT, GRID_TOP = 988_000, 6_234_000
TILE_SCALES = (500, 1000, 2000, 5000, 10000)
NAME_RE = re.compile(r"([A-Z]{2}\d{2})_(?:(\d{4})_)?(\d{3,5})_(\d{4,6})(?:\.|$)")
OT_BUCKET = "https://opentopography.s3.sdsc.edu/pc-bulk"
IMAGERY = "https://nz-imagery.s3.ap-southeast-2.amazonaws.com"
LICENCE = ("CC BY 4.0", "https://creativecommons.org/licenses/by/4.0/")


def sheet_origin(sheet: str) -> tuple[float, float]:
    row = SHEET_CHARS.index(sheet[0]) * 24 + SHEET_CHARS.index(sheet[1]) - 16
    return GRID_LEFT + int(sheet[2:]) * SHEET_W, GRID_TOP - row * SHEET_H


def sheet_of(x: float, y: float) -> str:
    col = math.floor((x - GRID_LEFT) / SHEET_W)
    row = math.floor((GRID_TOP - y) / SHEET_H) + 16
    return SHEET_CHARS[row // 24] + SHEET_CHARS[row % 24] + f"{col:02d}"


def tile_bounds(name: str):
    """(x0, y0, x1, y1) in EPSG:2193 from a LINZ tile name such as CL2_BQ31_2019_1000_1934.laz or
    BP31_500_097091.json; None when the name does not parse."""
    m = NAME_RE.search(Path(name).name)
    if not m:
        return None
    sheet, _year, scale, tid = m.groups()
    scale = int(scale)
    if scale not in TILE_SCALES:
        return None
    n = 50_000 // scale
    d = len(tid) // 2
    r, c = int(tid[:d]), int(tid[d:])
    if not (1 <= r <= n and 1 <= c <= n):
        return None
    left, top = sheet_origin(sheet)
    w, h = SHEET_W / n, SHEET_H / n
    x0 = left + (c - 1) * w
    y1 = top - (r - 1) * h
    return (x0, y1 - h, x0 + w, y1)


def tiles_for_bbox(x0, y0, x1, y1, scale: int) -> list[tuple[str, str]]:
    """(sheet, tile id) of every 1:scale tile meeting the box."""
    n = 50_000 // scale
    w, h = SHEET_W / n, SHEET_H / n
    out = []
    for sh in {sheet_of(x, y) for x in (x0, x1) for y in (y0, y1)} | {
            sheet_of(x, y) for x in _steps(x0, x1, SHEET_W) for y in _steps(y0, y1, SHEET_H)}:
        left, top = sheet_origin(sh)
        c0 = max(1, math.floor((x0 - left) / w) + 1)
        c1 = min(n, math.floor((x1 - left) / w) + 1)
        r0 = max(1, math.floor((top - y1) / h) + 1)
        r1 = min(n, math.floor((top - y0) / h) + 1)
        d = len(str(n)) if scale >= 1000 else 3
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                out.append((sh, f"{r:0{d}d}{c:0{d}d}"))
    return sorted(set(out))


def _steps(a, b, step):
    v = a
    while v < b:
        yield v
        v += step
    yield b


def _list_bucket(base: str, prefix: str) -> list[dict]:
    """S3 ListObjectsV2 over plain HTTPS (public buckets)."""
    out, token = [], None
    while True:
        url = f"{base}?list-type=2&prefix={prefix}" + (f"&continuation-token={_q(token)}" if token else "")
        x = http_get(url).decode()
        for k, s in re.findall(r"<Key>([^<]+)</Key>.*?<Size>(\d+)</Size>", x, re.S):
            out.append({"key": k, "size": int(s)})
        m = re.search(r"<NextContinuationToken>([^<]+)", x)
        if "<IsTruncated>true" not in x or not m:
            return out
        token = m.group(1)


def _q(s):
    from urllib.parse import quote
    return quote(s, safe="")


def _intersects(a, b) -> bool:
    return a[0] < b[2] and b[0] < a[2] and a[1] < b[3] and b[1] < a[3]


class LINZ(Provider):
    name = "linz"
    default_crs = "EPSG:2193"
    default_timezone = "Pacific/Auckland"

    def lidar(self, scene, dest: Path, log=print) -> Source:
        ds = scene.lidar.get("dataset")
        if not ds:
            raise ValueError("[lidar] dataset is required for linz (an OpenTopography pc-bulk name, e.g. NZ19_Wellington)")
        box = _pad(scene.bbox_working(), scene.lidar.get("pad_m", 30))
        found = []
        for sheet in sorted({sheet_of(x, y) for x in (box[0], box[2]) for y in (box[1], box[3])}):
            objs = []
            for cl in ("CL2", "CL3", "CL4", "CL1"):          # LINZ's point-cloud product prefixes vary by survey
                objs += _list_bucket(OT_BUCKET, f"{ds}/{cl}_{sheet}_")
            for o in objs:
                if o["key"].lower().endswith(".laz"):
                    b = tile_bounds(o["key"])
                    if b and _intersects(b, box):
                        found.append(o)
        if not found:
            raise RuntimeError(f"no {ds} LAZ tiles meet {box} (is the bbox inside the survey?)")
        log(f"LINZ LiDAR {ds}: {len(found)} tiles, {sum(o['size'] for o in found) / 1e6:.0f} MB")
        files = [download(f"{OT_BUCKET}/{o['key']}", dest / Path(o["key"]).name, o["size"], log=log) for o in found]
        meta = _stac_meta(scene.lidar.get("stac"))
        doi = _bare_doi(scene.lidar.get("doi"))
        credit = scene.lidar.get("attribution") or (
            f"{meta.get('title') or ds}: Toitū Te Whenua Land Information New Zealand"
            f"{' and ' + meta['licensor'] if meta.get('licensor') else ''}, licensed under CC BY 4.0; "
            "distributed by OpenTopography")
        if doi and doi not in credit:
            credit += f", https://doi.org/{doi}"
        return Source(role="lidar", provider=self.name, dataset=ds, title=meta.get("title") or ds,
                      licence=LICENCE[0], licence_url=LICENCE[1], attribution=credit,
                      url=f"{OT_BUCKET}/{ds}/", captured=meta.get("captured") or scene.lidar.get("captured", ""), files=files,
                      notes="classes 2 ground, 3/4/5 vegetation, 6 building", doi=doi)

    def ortho(self, scene, dest: Path, log=print) -> Source:
        coll = scene.ortho.get("collection")
        if not coll:
            raise ValueError("[ortho] collection is required for linz, e.g. wellington/wellington_2021_0.075m/rgb/2193")
        base = f"{IMAGERY}/{coll.strip('/')}"
        c = http_json(base + "/collection.json")
        box = _pad(scene.bbox_working(), 10)
        items = []
        for link in c.get("links", []):
            if link.get("rel") != "item":
                continue
            b = tile_bounds(link["href"])
            if b and _intersects(b, box):
                items.append(link["href"])
        if not items:
            raise RuntimeError(f"no {coll} tiles meet the bbox")
        tifs = []
        for href in items:
            it = http_json(f"{base}/{href.lstrip('./')}")
            a = next(v for k, v in it["assets"].items() if v.get("type", "").startswith("image/tiff"))
            url = a["href"] if a["href"].startswith("http") else f"{base}/{a['href'].lstrip('./')}"
            tifs.append(url)
        log(f"LINZ ortho {coll}: {len(tifs)} tiles")
        files = [download(u, dest / Path(u).name, log=log) for u in tifs]
        lic = [p["name"] for p in c.get("providers", []) if "licensor" in p.get("roles", [])]
        when = (c.get("extent", {}).get("temporal", {}).get("interval") or [[""]])[0][0][:10]
        return Source(role="ortho", provider=self.name, dataset=coll, title=c.get("title", coll),
                      licence=LICENCE[0], licence_url=LICENCE[1],
                      attribution=f"{c.get('title', coll)}: Toitū Te Whenua Land Information New Zealand"
                                  f"{' and ' + ', '.join(lic) if lic else ''}, licensed under CC BY 4.0",
                      url=base + "/collection.json", captured=when, files=files)


def _bare_doi(doi: str | None) -> str:
    """[lidar] doi as a bare DOI (10.xxxx/...), whether given bare, as doi:... or as a doi.org link."""
    d = (doi or "").strip()
    for prefix in ("https://doi.org/", "http://doi.org/", "https://dx.doi.org/", "doi:"):
        if d.lower().startswith(prefix):
            d = d[len(prefix):]
    return d


def _pad(b, m):
    return (b[0] - m, b[1] - m, b[2] + m, b[3] + m)


ELEVATION = "https://nz-elevation.s3.ap-southeast-2.amazonaws.com"


def _stac_meta(stac: str | None) -> dict:
    """Title, licensor and capture dates of a LiDAR survey from its LINZ elevation STAC collection
    ([lidar] stac = "wellington/wellington-city_2019-2020/dem_1m/2193"): the point cloud itself has no STAC
    record on the open buckets, but the DEM made from it names the same survey and licensor."""
    if not stac:
        return {}
    c = http_json(f"{ELEVATION}/{stac.strip('/')}/collection.json")
    lic = [p["name"] for p in c.get("providers", []) if "licensor" in p.get("roles", [])]
    iv = (c.get("extent", {}).get("temporal", {}).get("interval") or [["", ""]])[0]
    title = c.get("title", "").replace("1m DEM", "point cloud").replace("1m DSM", "point cloud")
    return {"title": title, "licensor": ", ".join(lic),
            "captured": "/".join(v[:10] for v in iv if v)}
