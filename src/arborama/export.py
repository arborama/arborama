# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Exports for other tools: 3D Tiles 1.1 (Cesium, ArcGIS, deck.gl, Unreal via Cesium) and CityJSON 2.0
(city digital-twin tools).

3D Tiles: <out>/tileset.json over the files the build already made (no copies). The root tile carries the scene's
local frame to Earth-centred coordinates: east-north-up at the scene origin, turned by the grid convergence (the
local axes are grid east and grid north), with the origin's height taken to the ellipsoid through the scene's
vertical datum ([lidar] vertical_crs, else the provider's: EPSG:7839 NZVD2016 for linz, EPSG:5709 NAP for ahn,
EPSG:5701 ODN for uk_ea, EPSG:5703 NAVD88 for usgs). PROJ's network is switched on so PROJ can fetch the geoid grid
(PROJ_NETWORK=OFF keeps it off); if the grid cannot be applied the export stops rather than write a tileset tens of
metres off the globe. With no vertical datum at all it warns and uses the heights as they are. Terrain tiles and the
buildings are leaf tiles; trees sit in 160 m cells, each tree a tile with its LOD1 model refined to LOD0 close up.
The tileset's asset.extras credit every source: the LiDAR, the photo, the textures and the geoid grid.

CityJSON: every tree as a SolitaryVegetationObject with the CityGML attributes (height, crown and trunk diameter),
Arborama's evidence labels and model paths, and as geometry the convex hull of the tree's own airborne returns (LoD1,
a measured outline of the crown). Coordinates in the working CRS (heights in the survey's vertical datum), stored
as integers from `translate` (the data's lower corner) in centimetres. The credits and notes sit in a root
"+arborama" property, declared as the CityJSON Extension in schemas/arborama.ext.json.
"""
from __future__ import annotations

import json
import math
import os
from pathlib import Path

import numpy as np

from .build import _write_json

EXT_URL = "https://raw.githubusercontent.com/arborama/arborama/main/schemas/arborama.ext.json"
EXT_VERSION = "1.0"


def enu_to_ecef(lon: float, lat: float, h: float) -> np.ndarray:
    """4x4 matrix: east-north-up at (lon, lat, ellipsoidal h) to ECEF (WGS84)."""
    a, f = 6378137.0, 1 / 298.257223563
    e2 = f * (2 - f)
    lo, la = math.radians(lon), math.radians(lat)
    N = a / math.sqrt(1 - e2 * math.sin(la) ** 2)
    p = np.array([(N + h) * math.cos(la) * math.cos(lo), (N + h) * math.cos(la) * math.sin(lo),
                  (N * (1 - e2) + h) * math.sin(la)])
    e = np.array([-math.sin(lo), math.cos(lo), 0.0])
    n = np.array([-math.sin(la) * math.cos(lo), -math.sin(la) * math.sin(lo), math.cos(la)])
    u = np.array([math.cos(la) * math.cos(lo), math.cos(la) * math.sin(lo), math.sin(la)])
    M = np.eye(4)
    M[:3, 0], M[:3, 1], M[:3, 2], M[:3, 3] = e, n, u, p
    return M


def vertical_crs(scene) -> str | None:
    """[lidar] vertical_crs, else the provider's default; None when neither says."""
    v = scene.lidar.get("vertical_crs")
    if v:
        return str(v)
    from .providers import UnknownProvider, get
    try:
        return get(scene.lidar.get("provider", "linz")).vertical_crs
    except UnknownProvider:
        return None


class GeoidError(RuntimeError):
    pass


def _network_on():
    """Let PROJ fetch geoid grids (cdn.proj.org). pyproj reads PROJ_NETWORK only when it is first imported, so
    setting the variable here would be too late: switch the network on through pyproj itself, unless the user
    has said PROJ_NETWORK=OFF."""
    import pyproj.network
    if os.environ.get("PROJ_NETWORK", "").strip().upper() not in ("OFF", "0", "NO", "FALSE"):
        pyproj.network.set_network_enabled(True)


def to_ellipsoid(crs: str, vcrs: str, x: float, y: float, z: float):
    """(lon, lat, ellipsoidal height, grids used) of a point given in crs + vcrs. Raises GeoidError when PROJ can
    only give a 'ballpark' answer (the geoid grid is missing: no network, or PROJ_NETWORK=OFF)."""
    import math as _m
    from pyproj import CRS, Transformer
    from pyproj.exceptions import ProjError
    _network_on()
    try:
        src = CRS(f"{crs}+{vcrs.split(':')[1]}")
        t = Transformer.from_crs(src, CRS("EPSG:4979"), always_xy=True, allow_ballpark=False)
        lon, lat, h = t.transform(x, y, z)
    except ProjError as e:
        raise GeoidError(f"PROJ could not take {vcrs} heights to the ellipsoid ({e})") from None
    if not all(_m.isfinite(v) for v in (lon, lat, h)):
        raise GeoidError(f"PROJ could not take {vcrs} heights to the ellipsoid (the geoid grid is not available)")
    ops = list(t.operations or [])
    if not ops:          # PROJ chooses among several operations per point: find the one that gave this height
        from pyproj.transformer import TransformerGroup
        try:
            for cand in TransformerGroup(src, CRS("EPSG:4979"), always_xy=True, allow_ballpark=False).transformers[:16]:
                if abs(cand.transform(x, y, z)[2] - h) < 0.002:
                    ops = list(cand.operations or [])
                    break
        except ProjError:
            pass
    grids = [{"name": g.short_name, "url": g.url, "open_license": bool(g.open_license)}
             for op in ops for g in op.grids]
    return lon, lat, float(h), grids


GRID_CREDITS = {   # grid name prefix -> (producer, licence, licence URL), as PROJ-data's READMEs give them
    "nz_linz_": ("Toitū Te Whenua Land Information New Zealand", "CC BY 4.0",
                 "https://creativecommons.org/licenses/by/4.0/"),
    "us_noaa_": ("NOAA National Geodetic Survey", "Public domain (US federal work)", ""),
    "us_nga_": ("US National Geospatial-Intelligence Agency", "Public domain (US federal work)", ""),
    "uk_os_": ("Ordnance Survey", "BSD 2-Clause", "https://opensource.org/licenses/bsd-license.php"),
    "nl_nsgi_": ("Nederlandse Samenwerking Geodetische Infrastructuur (NSGI)", "CC BY 4.0",
                 "https://creativecommons.org/licenses/by/4.0/"),
}


def grid_sources(grids) -> list[dict]:
    """A credit record for each grid PROJ used to reach the ellipsoid (geoid models, datum shifts), in the
    manifest's source format."""
    out = []
    for g in grids:
        prod = next((v for k, v in GRID_CREDITS.items() if g["name"].startswith(k)), None)
        lic, url = (prod[1], prod[2]) if prod else ("see PROJ-data", "https://github.com/OSGeo/PROJ-data")
        who = prod[0] if prod else "its producer (named in PROJ-data)"
        out.append({"role": "datum_grid", "title": f"PROJ grid {g['name']}", "licence": lic, "licence_url": url,
                    "attribution": f"Height and datum grid {g['name']}: {who}; distributed by PROJ-data ({g['url']})",
                    "captured": ""})
    return out


def scene_frame(scene, origin, log=print) -> tuple[np.ndarray, dict]:
    """Local scene frame -> ECEF, and how the height was converted."""
    from pyproj import CRS, Transformer
    from .outputs import grid_convergence
    vcrs = vertical_crs(scene)
    grids = []
    if vcrs:
        try:
            lon, lat, h, grids = to_ellipsoid(scene.crs, vcrs, origin[0], origin[1], origin[2])
        except GeoidError as e:
            raise GeoidError(f"{e}. No tileset written: it would sit tens of metres off the globe. Check the network "
                             "(PROJ fetches the grid from cdn.proj.org), or install the grid with `projsync`") from None
    else:
        log("[3dtiles] warning: no vertical datum ([lidar] vertical_crs): heights are used as ellipsoidal, so the "
            "tileset may sit tens of metres off the globe; set vertical_crs to the survey's height datum")
        t = Transformer.from_crs(CRS(scene.crs), CRS("EPSG:4979"), always_xy=True)
        lon, lat, h = t.transform(origin[0], origin[1], origin[2])
    info = {"vertical_crs": vcrs, "orthometric_m": origin[2], "ellipsoidal_m": round(float(h), 3),
            "geoid_applied": bool(vcrs), "geoid_grids": [g["name"] for g in grids]}
    conv = grid_convergence(scene.crs, lon, lat)
    c = math.radians(conv)
    R = np.eye(4)
    R[:2, :2] = [[math.cos(c), -math.sin(c)], [math.sin(c), math.cos(c)]]   # grid axes -> east, north
    return enu_to_ecef(lon, lat, h) @ R, {**info, "grid_convergence_deg": round(conv, 4), "lonlat": [lon, lat],
                                          "_grids": grids}


def _box(cx, cy, cz, hx, hy, hz):
    return {"box": [cx, cy, cz, hx, 0, 0, 0, hy, 0, 0, 0, hz]}


def export_3dtiles(scene, cell: float = 160.0, log=print) -> Path:
    out = scene.path("out", "x").parent
    m = json.loads((out / "manifest.json").read_text())
    origin = m["origin"]
    M, info = scene_frame(scene, origin, log=log)
    geoid = grid_sources(info.pop("_grids"))
    children = []
    for t in m["terrain"]["tiles"]:
        x0, y0, x1, y1 = t["box"]
        children.append({"boundingVolume": _box((x0 + x1) / 2, (y0 + y1) / 2, 60, (x1 - x0) / 2, (y1 - y0) / 2, 200),
                         "geometricError": 0, "content": {"uri": t["file"]}})
    b = m.get("buildings") or {}
    x0, y0, x1, y1 = m["bbox_local"]
    if b.get("file"):
        children.append({"boundingVolume": _box((x0 + x1) / 2, (y0 + y1) / 2, 60, (x1 - x0) / 2 + 30,
                                                (y1 - y0) / 2 + 30, 200),
                         "geometricError": 0, "content": {"uri": b["file"]}})
    cells = {}
    for t in m["trees"]:
        cells.setdefault((int(t["x"] // cell), int(t["y"] // cell)), []).append(t)
    for (i, j), ts in sorted(cells.items()):
        kids = []
        for t in ts:
            h, r = float(t["height"]), float(t["crown_radius"]) + 1.0
            lod1 = t["model"].replace("lod0.glb", "lod1.glb")
            kids.append({"transform": [1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, t["x"], t["y"], t["z"], 1],
                         "boundingVolume": _box(0, 0, h / 2, r, r, h / 2 + 1),
                         "geometricError": round(max(0.3, r / 6), 2), "refine": "REPLACE",
                         "content": {"uri": lod1},
                         "children": [{"boundingVolume": _box(0, 0, h / 2, r, r, h / 2 + 1), "geometricError": 0,
                                       "content": {"uri": t["model"]}}]})
        zs = [t["z"] for t in ts]
        hmax = max(t["height"] for t in ts)
        children.append({"boundingVolume": _box((i + 0.5) * cell, (j + 0.5) * cell, (min(zs) + max(zs) + hmax) / 2,
                                                cell / 2 + 15, cell / 2 + 15, (max(zs) - min(zs) + hmax) / 2 + 5),
                         "geometricError": round(hmax, 1), "refine": "ADD", "children": kids})
    zc = float(np.median([t["z"] for t in m["trees"]])) if m["trees"] else 0.0
    ts = {"asset": {"version": "1.1", "generator": m["generator"],
                    "extras": {"scene": m["scene"], "frame": info, "sources": m["sources"] + geoid,
                               "textures": m.get("textures", []),
                               "evidence_labels": m["evidence_labels"], "not_an_inventory": m["not_an_inventory"]}},
          "geometricError": 2000,
          "root": {"transform": [float(v) for v in M.T.ravel()], "refine": "ADD", "geometricError": 500,
                   "boundingVolume": _box((x0 + x1) / 2, (y0 + y1) / 2, zc, (x1 - x0) / 2 + 40, (y1 - y0) / 2 + 40, 250),
                   "children": children}}
    _write_json(out / "tileset.json", ts)
    log(f"[3dtiles] {out / 'tileset.json'}: {len(m['trees'])} trees in {len(cells)} cells, "
        f"{len(m['terrain']['tiles'])} terrain tiles; height {info}")
    return out / "tileset.json"


def export_cityjson(scene, log=print) -> Path:
    from scipy.spatial import ConvexHull
    out = scene.path("out", "x").parent
    w = scene.path("work", "x").parent
    m = json.loads((out / "manifest.json").read_text())
    origin = np.array(m["origin"], float)
    crowns = {c["key"]: c for c in json.loads((w / "crowns.json").read_text())["crowns"]}
    xyz = np.load(w / "crown_xyz.npy", mmap_mode="r")
    starts = np.load(w / "crown_starts.npy")
    scale = 0.01
    pts, objs = [], {}
    for t in m["trees"]:
        c = crowns.get(t["key"])
        if c is None:
            continue
        P = np.asarray(xyz[starts[c["id"]]:starts[c["id"] + 1]], float)
        if len(P) < 8:
            continue
        P = np.vstack([P, [[t["x"], t["y"], t["z"]]]])           # the stem base closes the hull at the ground
        try:
            hull = ConvexHull(P)
        except Exception:  # noqa: BLE001
            continue
        cen = P[hull.vertices].mean(0)
        base = len(pts)
        idx = {v: base + k for k, v in enumerate(hull.vertices)}
        pts += [P[v] + origin for v in hull.vertices]
        faces = []
        for s, eq in zip(hull.simplices, hull.equations):
            a, b_, c_ = P[s]
            if np.dot(np.cross(b_ - a, c_ - a), a - cen) < 0:     # outward
                s = s[[0, 2, 1]]
            faces.append([[idx[int(v)] for v in s]])
        ev = {k: v for k, v in t["evidence"].items() if k != "how_we_know"}
        st_dbh = None
        try:
            st_dbh = json.loads((out / Path(t["model"]).parent / "stats.json").read_text()).get("dbh_model_cm")
        except (OSError, ValueError):
            pass
        objs[t["key"]] = {"type": "SolitaryVegetationObject",
                          "attributes": {"height": t["height"], "crownDiameter": round(2 * t["crown_radius"], 2),
                                         "trunkDiameter": None if st_dbh is None else round(st_dbh / 100, 3),
                                         "arborama:growthForm": t["form"], "arborama:evidence": ev,
                                         "arborama:howWeKnow": t["evidence"]["how_we_know"],
                                         "arborama:model": t["model"],
                                         "arborama:geometryBasis": "convex hull of the tree's own airborne returns "
                                                                   "and its stem base (measured outline)"},
                          "geometry": [{"type": "Solid", "lod": "1", "boundaries": [faces]}]}
    W = np.array(pts, float).reshape(-1, 3)
    translate = np.floor(W.min(0)) if len(W) else np.zeros(3)          # the data's lower corner, whole metres
    verts = np.round((W - translate) / scale).astype(np.int64).tolist()
    doc = {"type": "CityJSON", "version": "2.0",
           "transform": {"scale": [scale, scale, scale], "translate": [float(v) for v in translate]},
           "extensions": {"Arborama": {"url": EXT_URL, "version": EXT_VERSION}},
           "metadata": {"referenceSystem": f"https://www.opengis.net/def/crs/EPSG/0/{scene.crs.split(':')[1]}",
                        "title": f"{scene.title} (Arborama {m['generator'].split()[-1]})",
                        "geographicalExtent": None},
           "CityObjects": objs, "vertices": verts}
    if len(W):
        doc["metadata"]["geographicalExtent"] = [*W.min(0).round(2).tolist(), *W.max(0).round(2).tolist()]
    vcrs = vertical_crs(scene)
    doc["+arborama"] = {"sources": m["sources"], "textures": m.get("textures", []),
                        "not_an_inventory": m["not_an_inventory"],
                        "heights": f"orthometric, in the survey's vertical datum ({vcrs})" if vcrs else
                                   "orthometric, in the survey's vertical datum (not stated: set [lidar] vertical_crs)"}
    p = out / "scene.city.json"
    p.write_text(json.dumps(doc, separators=(",", ":")))
    log(f"[cityjson] {p}: {len(objs)} trees, {p.stat().st_size / 1e6:.1f} MB")
    return p
