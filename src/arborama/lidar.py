# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Reading classified airborne LiDAR and making the scene's surfaces.

Classes follow ASPRS LAS 1.4: 2 ground, 3/4/5 low/medium/high vegetation, 6 building, 7 low noise, 18 high noise.
Ground and canopy grids are row 0 south, cell centres at x0 + (c + 0.5) cell (the same convention everywhere in
Arborama). The ground grid, the bilinear sampler, the top-owner raster and the canopy colour statistics are
ported from the author's earlier tree code (docs/PORTING.md).
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np
from scipy import ndimage

GROUND = 2
VEG = (3, 4, 5)
BUILDING = 6
NOISE = (7, 18)


def file_crs(header):
    """The horizontal CRS of a LAS/LAZ header: its GeoKeys or WKT, or else a name in its GeoTIFF ASCII parameters
    (3DEP tiles often carry user-defined GeoKeys whose only readable trace is a name such as
    'NAD_1983_2011_UTM_Zone_18N'). None when nothing parses."""
    from pyproj import CRS
    try:
        crs = header.parse_crs()
    except Exception:  # noqa: BLE001  (malformed keys: try the names below)
        crs = None
    if crs is not None:
        return crs.sub_crs_list[0] if crs.is_compound else crs
    for v in header.vlrs:
        if type(v).__name__ != "GeoAsciiParamsVlr":
            continue
        for text in v.strings:
            for part in str(text).split("|"):
                name = part.split("=", 1)[-1].strip()
                if not name or len(name) < 6:
                    continue
                try:
                    c = CRS.from_user_input(name)
                except Exception:  # noqa: BLE001
                    continue
                if c.is_projected:
                    return c
    return None


def laz_files(folder: Path, target_crs: str | None = None, source_crs: str | None = None,
              box=None) -> list[tuple[Path, tuple, object]]:
    """(path, (x0, y0, x1, y1) in the target CRS, transformer or None) for every LAZ/LAS file in folder. Files in
    another horizontal CRS are reprojected on reading (heights are kept as they are: check the vertical datum).
    source_crs ([lidar] crs) overrides the files' own CRS. A file whose CRS cannot be read and whose bounds miss
    box (the scene's working box) stops the build with its name and bounds: it is almost surely in another CRS."""
    import laspy
    from pyproj import CRS, Transformer
    out = []
    tgt = CRS.from_user_input(target_crs) if target_crs else None
    forced = CRS.from_user_input(source_crs) if source_crs else None
    for p in sorted(Path(folder).glob("*")):
        if p.suffix.lower() not in (".laz", ".las") or p.name.startswith("._"):
            continue
        with laspy.open(p) as r:
            h = r.header
            b = (h.mins[0], h.mins[1], h.maxs[0], h.maxs[1])
            crs = forced or file_crs(h)
        tr = None
        if tgt is not None and crs is not None:
            if not crs.equals(tgt) and (crs.to_epsg() is None or crs.to_epsg() != tgt.to_epsg()):
                tr = Transformer.from_crs(crs, tgt, always_xy=True)
                xs, ys = tr.transform([b[0], b[2], b[0], b[2]], [b[1], b[1], b[3], b[3]])
                b = (min(xs), min(ys), max(xs), max(ys))
        elif crs is None and box is not None and (b[2] < box[0] or b[0] > box[2] or b[3] < box[1] or b[1] > box[3]):
            raise ValueError(f"{p.name}: no readable coordinate system, and its bounds ({b[0]:.0f}, {b[1]:.0f}, "
                             f"{b[2]:.0f}, {b[3]:.0f}) miss the scene's box in {target_crs} ({box[0]:.0f}, "
                             f"{box[1]:.0f}, {box[2]:.0f}, {box[3]:.0f}); set [lidar] crs to the files' CRS (an EPSG "
                             "code), or the scene's crs to it")
        out.append((p, b, tr))
    return out


def pulse_keep(gps_time: np.ndarray, keep: float, seed: int = 0) -> np.ndarray:
    """Thinning by pulse: every return of a pulse shares its GPS time, so hashing the time keeps or drops whole
    pulses (as a sparser survey would see them), reproducibly. keep: share of pulses kept (0-1]."""
    if keep >= 1:
        return np.ones(len(gps_time), bool)
    h = np.frombuffer(np.asarray(gps_time, np.float64).tobytes(), np.uint64)
    h = (h ^ np.uint64(seed * 0x9E3779B97F4A7C15 & 0xFFFFFFFFFFFFFFFF)) * np.uint64(0xBF58476D1CE4E5B9)
    h ^= h >> np.uint64(31)
    return (h % np.uint64(1_000_000)).astype(np.float64) < keep * 1_000_000


def read_points(files, box, classes=None, chunk: int = 4_000_000, fields=("x", "y", "z", "cls", "rn", "nr"),
                keep: float = 1.0):
    """All points of the given classes inside box (working-CRS coordinates) from the files, as a dict of arrays.
    keep < 1 thins the cloud by whole pulses (pulse_keep), for testing how sparse a survey can be."""
    import laspy
    x0, y0, x1, y1 = box
    parts = {k: [] for k in fields}
    for item in files:
        path, (a, b, c, d) = item[0], item[1]
        tr = item[2] if len(item) > 2 else None
        if c < x0 or a > x1 or d < y0 or b > y1:
            continue
        with laspy.open(path) as r:
            for ch in r.chunk_iterator(chunk):
                cls = np.asarray(ch.classification)
                dims = set(ch.point_format.dimension_names)
                m = np.isin(cls, classes) if classes is not None else np.ones(len(cls), bool)
                if hasattr(ch, "withheld"):
                    m &= ~np.asarray(ch.withheld, bool)
                if keep < 1:
                    m &= pulse_keep(np.asarray(ch.gps_time), keep)
                if not m.any():
                    continue
                x = np.asarray(ch.x)[m]
                y = np.asarray(ch.y)[m]
                if tr is not None:
                    x, y = tr.transform(x, y)
                    x, y = np.asarray(x), np.asarray(y)
                k = (x >= x0) & (x <= x1) & (y >= y0) & (y <= y1)
                if not k.any():
                    continue
                src = {"x": lambda: x[k], "y": lambda: y[k], "z": lambda: np.asarray(ch.z)[m][k],
                       "cls": lambda: cls[m][k].astype(np.uint8),
                       "rn": lambda: np.asarray(ch.return_number)[m][k].astype(np.uint8),
                       "nr": lambda: np.asarray(ch.number_of_returns)[m][k].astype(np.uint8),
                       "intensity": lambda: np.asarray(ch.intensity)[m][k].astype(np.uint16),
                       # GPS time (NaN where the point format has none) and point source ID (flight strip):
                       # arm M of `arborama uncertainty` resamples whole pulses or strips
                       "gps": lambda: (np.asarray(ch.gps_time, np.float64)[m][k] if "gps_time" in dims
                                       else np.full(int(k.sum()), np.nan)),
                       "psid": lambda: np.asarray(ch.point_source_id)[m][k].astype(np.uint16)}
                for f in fields:
                    parts[f].append(src[f]())
    return {k: (np.concatenate(v) if v else np.zeros(0)) for k, v in parts.items()}


def classify_vegetation(x, y, hag, cls, rn, nr, box, cell: float = 1.0, rough_m: float = 0.5,
                        building_xy=None, building_buffer_m: float = 1.5):
    """For clouds without vegetation classes (AHN, many 3DEP projects): a simple rule, labelled estimated wherever
    used. Unclassified (1) or never-classified (0) points more than 0.5 m above the ground are vegetation when they
    are one of several returns of a pulse (foliage splits a pulse; roofs, cars and walls mostly do not), or when the
    heights in their 1 m cell spread by more than rough_m (a rough canopy, not a flat surface), and they are not within
    building_buffer_m of a building return (facades and roof edges are rough too). Returns a bool mask."""
    cand = np.isin(cls, (0, 1)) & (hag > 0.5)
    multi = (nr > 1) | (rn > 1)
    shape = grid_shape(box, cell)
    r, c, ok = cell_index(x, y, box, cell, shape)
    k = r * shape[1] + c
    sel = cand & ok
    n = np.bincount(k[sel], minlength=shape[0] * shape[1]).astype(float)
    s1 = np.bincount(k[sel], weights=hag[sel], minlength=shape[0] * shape[1])
    s2 = np.bincount(k[sel], weights=hag[sel] ** 2, minlength=shape[0] * shape[1])
    sd = np.sqrt(np.maximum(s2 / np.maximum(n, 1) - (s1 / np.maximum(n, 1)) ** 2, 0))
    rough = np.zeros(len(x), bool)
    rough[ok] = sd[k[ok]] > rough_m
    veg = cand & (multi | rough)
    if building_xy is not None and len(building_xy[0]):
        # facades, roof edges and dormers left unclassified next to the survey's building class look rough and split
        # pulses too: drop candidates within building_buffer_m of a building return
        bc = 0.5
        shp = grid_shape(box, bc)
        br, bcc, bok = cell_index(building_xy[0], building_xy[1], box, bc, shp)
        bm = np.zeros(shp, bool)
        bm[br[bok], bcc[bok]] = True
        k = max(1, int(round(building_buffer_m / bc)))
        bm = ndimage.binary_dilation(bm, iterations=k)
        pr, pc, pok = cell_index(x, y, box, bc, shp)
        near = np.zeros(len(x), bool)
        near[pok] = bm[pr[pok], pc[pok]]
        veg &= ~near
    return veg


def grid_shape(box, cell):
    x0, y0, x1, y1 = box
    return int(math.ceil((y1 - y0) / cell)), int(math.ceil((x1 - x0) / cell))


def cell_index(x, y, box, cell, shape):
    ny, nx = shape
    c = np.floor((x - box[0]) / cell).astype(np.int64)
    r = np.floor((y - box[1]) / cell).astype(np.int64)
    ok = (c >= 0) & (c < nx) & (r >= 0) & (r < ny)
    return r, c, ok


def ground_grid(x, y, z, box, cell: float = 1.0):
    """Mean ground height per cell, holes filled by normalised Gaussian smoothing at growing widths, then by the
    nearest filled cell. Returns (grid float32, mask of cells that had returns)."""
    shape = grid_shape(box, cell)
    ny, nx = shape
    r, c, ok = cell_index(x, y, box, cell, shape)
    k = r[ok] * nx + c[ok]
    s = np.bincount(k, weights=z[ok], minlength=nx * ny).reshape(shape)
    n = np.bincount(k, minlength=nx * ny).reshape(shape)
    have = n > 0
    g = np.where(have, s / np.maximum(n, 1), 0.0)
    out = g.copy()
    filled = have.copy()
    for sig in (1.5, 3, 6, 12, 24):
        if filled.all():
            break
        w = ndimage.gaussian_filter(have.astype(float), sig)
        v = ndimage.gaussian_filter(np.where(have, g, 0.0), sig)
        fill = (~filled) & (w > 0.05)
        out[fill] = v[fill] / w[fill]
        filled |= fill
    if not filled.all() and filled.any():
        _, (iy, ix) = ndimage.distance_transform_edt(~filled, return_indices=True)
        out = out[iy, ix]
    return out.astype(np.float32), have


def bilinear(grid, x0, y0, cell, x, y):
    """Bilinear sample of a row-0-south grid; edge cells are clamped (no NaN at the border)."""
    ny, nx = grid.shape
    c = np.clip((np.asarray(x, float) - x0) / cell - 0.5, 0, nx - 1.0001)
    r = np.clip((np.asarray(y, float) - y0) / cell - 0.5, 0, ny - 1.0001)
    c0 = np.floor(c).astype(np.int64)
    r0 = np.floor(r).astype(np.int64)
    fc, fr = c - c0, r - r0
    v00 = grid[r0, c0]
    v01 = grid[r0, c0 + 1]
    v10 = grid[r0 + 1, c0]
    v11 = grid[r0 + 1, c0 + 1]
    return v00 * (1 - fc) * (1 - fr) + v01 * fc * (1 - fr) + v10 * (1 - fc) * fr + v11 * fc * fr


def max_grid(x, y, v, box, cell, fill=np.nan):
    """Highest value per cell (NaN where empty)."""
    shape = grid_shape(box, cell)
    r, c, ok = cell_index(x, y, box, cell, shape)
    out = np.full(shape[0] * shape[1], -np.inf)
    np.maximum.at(out, r[ok] * shape[1] + c[ok], v[ok])
    out[~np.isfinite(out)] = fill
    return out.reshape(shape).astype(np.float32)


def canopy_height_model(x, y, hag, box, cell: float = 0.5, close_m: float = 1.0):
    """CHM: the highest vegetation return above ground per cell; single empty cells inside the canopy are filled by
    a grey closing (pits between returns, not real gaps), then a light Gaussian (sigma half a cell) evens the top."""
    return finish_chm(max_grid(x, y, hag, box, cell, fill=0.0), cell, close_m)


def finish_chm(chm, cell: float = 0.5, close_m: float = 1.0):
    """The canopy height model from a grid of the highest return per cell (0 where empty): canopy_height_model's
    pit filling and smoothing."""
    chm = np.maximum(chm, 0)
    k = max(1, int(round(close_m / cell)))
    closed = ndimage.grey_closing(chm, size=(k, k))
    pit = (chm == 0) & (ndimage.maximum_filter(chm, size=3) > 2.0)
    chm = np.where(pit, closed, chm)
    return ndimage.gaussian_filter(chm, 0.5).astype(np.float32)


def top_owner(px, py, pz, lab, box, cell: float = 0.3):
    """Owner of the highest return in each cell (row 0 south); -1 where no owned return is the top one."""
    shape = grid_shape(box, cell)
    r, c, ok = cell_index(px, py, box, cell, shape)
    k = (r * shape[1] + c)[ok]
    z = pz[ok]
    lb = lab[ok]
    grid = np.full(shape[0] * shape[1], -1, np.int32)
    if len(k) == 0:                       # no returns in the box: nothing owns any cell
        return grid.reshape(shape)
    order = np.lexsort((-z, k))
    ks = k[order]
    first = np.r_[True, ks[1:] != ks[:-1]]
    grid[ks[first]] = lb[order][first]
    return grid.reshape(shape)


def srgb_to_linear(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def canopy_colour(rgb: np.ndarray) -> dict:
    """Colour statistics of one crown's top-surface photo pixels (uint8 RGB, (n, 3)).

    Canopy pixels: not in deep shadow (luminance above the 15th percentile and > 0.06) and vegetation-coloured
    (excess green 2G - R - B > -0.02). The 'lit' colour is the mean of the brighter half of the canopy pixels,
    the one a viewer sees on the sunny side."""
    if len(rgb) == 0:
        return {"pixels": 0}
    f = rgb.astype(float) / 255
    lum = f @ np.array([0.2126, 0.7152, 0.0722])
    exg = 2 * f[:, 1] - f[:, 0] - f[:, 2]
    canopy = (lum > max(0.06, float(np.percentile(lum, 15)))) & (exg > -0.02)
    out = {"pixels": int(len(f)), "canopy_pixels": int(canopy.sum()), "canopy_share": round(float(canopy.mean()), 3)}
    if canopy.sum() < 10:
        return out
    c = f[canopy]
    lc = lum[canopy]
    lit = c[lc >= np.median(lc)]
    out.update({"mean_srgb": [round(float(v), 4) for v in c.mean(0)],
                "lit_mean_srgb": [round(float(v), 4) for v in lit.mean(0)],
                "luminance_mean": round(float(lc.mean()), 4),
                "excess_green_mean": round(float(exg[canopy].mean()), 4)})
    return out
