# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Scene configuration: scene.toml.

A scene is a folder holding scene.toml plus everything built for it. The file names a bounding box, the
working CRS, the providers and their datasets, and build options. Example (examples/wellington-botanic-garden):

    name = "wellington-botanic-garden"
    title = "Wellington Botanic Garden"
    bbox = [174.7655, -41.2850, 174.7710, -41.2800]   # lon/lat (EPSG:4326) unless bbox_crs is given
    crs = "EPSG:2193"                                  # working frame (metres)
    timezone = "Pacific/Auckland"

    [lidar]
    provider = "linz"
    dataset = "NZ19_Wellington"
    doi = "..."                                        # optional: the dataset's DOI, added to its credit

    [ortho]
    provider = "linz"
    collection = "wellington/wellington_2021_0.075m/rgb/2193"

Large inputs and outputs go under `data_dir` (default: the scene folder), so a scene folder can sit in git
while its data sits on a big drive.
"""
from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def repo_folder(path: Path) -> Path:
    """A folder that sits beside src/ in a clone of the repository (viewer/, library/, blender/). They are not
    in the wheel, so Arborama runs from an editable install of a clone."""
    if not path.is_dir():
        raise FileNotFoundError(f"arborama: {path.name} not found; install Arborama from a clone with "
                                "pip install -e . (see README)")
    return path


DEFAULTS = {
    "crs": "EPSG:2193",
    "bbox_crs": "EPSG:4326",
    "timezone": "UTC",
    "build": {
        "dem_cell_m": 0.5,
        "chm_cell_m": 0.5,
        "min_tree_height_m": 3.0,
        "min_crown_area_m2": 4.0,
        "workers": 4,
        "drape_cell_m": 0.15,
        "tree_limit": 0,
    },
}


@dataclass
class Scene:
    root: Path
    name: str
    title: str
    bbox: tuple                      # in bbox_crs
    bbox_crs: str
    crs: str
    timezone: str
    lidar: dict
    ortho: dict
    buildings: dict = field(default_factory=dict)
    inventory: dict = field(default_factory=dict)
    build: dict = field(default_factory=dict)
    data_dir: Path | None = None
    raw: dict = field(default_factory=dict)

    @property
    def data(self) -> Path:
        return self.data_dir or self.root

    def path(self, *parts) -> Path:
        p = self.data.joinpath(*parts)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def bbox_working(self) -> tuple:
        """(x0, y0, x1, y1) in the working CRS (the envelope of the bbox's transformed corners and edges)."""
        if self.bbox_crs == self.crs:
            return tuple(map(float, self.bbox))
        from pyproj import Transformer
        t = Transformer.from_crs(self.bbox_crs, self.crs, always_xy=True)
        x0, y0, x1, y1 = self.bbox
        xs, ys = [], []
        for i in range(11):
            for x, y in ((x0 + (x1 - x0) * i / 10, y0), (x0 + (x1 - x0) * i / 10, y1),
                         (x0, y0 + (y1 - y0) * i / 10), (x1, y0 + (y1 - y0) * i / 10)):
                a, b = t.transform(x, y)
                xs.append(a)
                ys.append(b)
        return (min(xs), min(ys), max(xs), max(ys))

    def centre_lonlat(self) -> tuple:
        from pyproj import Transformer
        x0, y0, x1, y1 = self.bbox_working()
        t = Transformer.from_crs(self.crs, "EPSG:4326", always_xy=True)
        return t.transform((x0 + x1) / 2, (y0 + y1) / 2)


def load(path: str | os.PathLike) -> Scene:
    p = Path(path)
    if p.is_dir():
        p = p / "scene.toml"
    with open(p, "rb") as f:
        raw = tomllib.load(f)
    build = dict(DEFAULTS["build"])
    build.update(raw.get("build", {}))
    data_dir = raw.get("data_dir") or os.environ.get("ARBORAMA_DATA")
    if data_dir:
        data_dir = Path(os.path.expanduser(str(data_dir)))
        if not data_dir.is_absolute():
            data_dir = (p.parent / data_dir).resolve()
        if os.environ.get("ARBORAMA_DATA") and not raw.get("data_dir"):
            data_dir = data_dir / raw["name"]
    if "bbox" not in raw or len(raw["bbox"]) != 4:
        raise ValueError(f"{p}: bbox = [x0, y0, x1, y1] is required")
    return Scene(root=p.parent.resolve(), name=raw["name"], title=raw.get("title", raw["name"]),
                 bbox=tuple(raw["bbox"]), bbox_crs=raw.get("bbox_crs", DEFAULTS["bbox_crs"]),
                 crs=raw.get("crs", DEFAULTS["crs"]), timezone=raw.get("timezone", DEFAULTS["timezone"]),
                 lidar=raw.get("lidar", {}), ortho=raw.get("ortho", {}), buildings=raw.get("buildings", {}),
                 inventory=raw.get("inventory", {}), build=build, data_dir=data_dir, raw=raw)


def write_template(path: Path, name: str, bbox, provider: str, **kw) -> Path:
    """A starting scene.toml for `arborama init`."""
    from .providers import get
    get(provider)                       # an unknown provider stops here, before any folder is made
    if len(bbox) != 4:
        raise ValueError("--bbox needs four numbers: lon0,lat0,lon1,lat1")
    path.mkdir(parents=True, exist_ok=True)
    f = path / "scene.toml"
    if f.exists():
        raise FileExistsError(f"{f} already exists")
    lines = [f'name = "{name}"', f'title = "{kw.get("title", name)}"',
             f"bbox = [{', '.join(repr(float(v)) for v in bbox)}]", f'bbox_crs = "{kw.get("bbox_crs", "EPSG:4326")}"']
    from .providers import get
    prov = get(provider)
    lines += [f'crs = "{prov.default_crs}"', f'timezone = "{prov.default_timezone}"', "",
              "[lidar]", f'provider = "{provider}"', f'dataset = "{kw.get("lidar_dataset", "")}"   # provider dataset name: see docs/providers.md',
              '# doi = ""   # optional (linz): the OpenTopography dataset DOI, added to its credit', "",
              "[ortho]", f'provider = "{provider}"', f'collection = "{kw.get("ortho_collection", "")}"', "",
              "[build]", "workers = 4", ""]
    f.write_text("\n".join(lines))
    return f
