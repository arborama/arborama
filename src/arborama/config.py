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
    return Scene(root=p.parent.resolve(), name=raw["name"], title=raw.get("title") or raw["name"],
                 bbox=tuple(raw["bbox"]), bbox_crs=raw.get("bbox_crs") or DEFAULTS["bbox_crs"],
                 crs=raw.get("crs") or DEFAULTS["crs"], timezone=raw.get("timezone") or DEFAULTS["timezone"],
                 lidar=_set(raw.get("lidar")), ortho=_set(raw.get("ortho")), buildings=_set(raw.get("buildings")),
                 inventory=_set(raw.get("inventory")), build=build, data_dir=data_dir, raw=raw)


def _set(section) -> dict:
    """A scene.toml section without its empty strings: `key = ""` means the same as leaving the key out, so a
    provider's own default applies (`arborama init` writes empty strings as blanks to fill in)."""
    return {k: v for k, v in (section or {}).items() if not (isinstance(v, str) and not v.strip())}


def default_when(lat: float) -> str:
    """A render time for a scene with no [render] when: early afternoon in midsummer for the hemisphere (local
    time, near solar noon with daylight saving), so a new scene opens in full sun."""
    return "2027-01-20T13:00" if lat < 0 else "2027-07-20T13:00"


def render_when(scene) -> str:
    """[render] when, else default_when for the scene's latitude."""
    when = (scene.raw.get("render") or {}).get("when")
    if when:
        return str(when)
    try:
        lat = scene.centre_lonlat()[1]
    except Exception:  # noqa: BLE001  (a bad CRS is reported elsewhere)
        lat = -1.0
    return default_when(lat)


def _toml(v) -> str:
    import json
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, (list, tuple)):
        return "[" + ", ".join(_toml(x) for x in v) + "]"
    return json.dumps(str(v), ensure_ascii=False)


def _section(lines) -> list[str]:
    out = []
    for item in lines:
        if item[0] is None:
            out.append(f"# {item[1]}")
        else:
            k, v, note = item
            out.append(f"{k} = {_toml(v)}" + (f"   # {note}" if note else ""))
    return out


def write_template(path: Path, name: str, bbox, provider: str, **kw) -> Path:
    """A starting scene.toml for `arborama init`: the provider's own defaults (dataset, vegetation classes,
    vertical datum), its photo or a 'files' block to fill in, and a render time for the hemisphere."""
    from .providers import get
    prov = get(provider)                # an unknown provider stops here, before any folder is made
    if len(bbox) != 4:
        raise ValueError("--bbox needs four numbers: lon0,lat0,lon1,lat1")
    bbox_crs = kw.get("bbox_crs") or "EPSG:4326"
    f = path / "scene.toml"
    if f.exists():
        raise FileExistsError(f"{f} already exists")
    if bbox_crs == "EPSG:4326":
        ll = tuple(float(v) for v in bbox)
    else:
        from pyproj import Transformer
        t = Transformer.from_crs(bbox_crs, "EPSG:4326", always_xy=True)
        a, b = t.transform(bbox[0], bbox[1])
        c, d = t.transform(bbox[2], bbox[3])
        ll = (min(a, c), min(b, d), max(a, c), max(b, d))
    opts = {"lidar": kw.get("lidar_dataset") or "", "ortho": kw.get("ortho_collection") or "",
            "stac": kw.get("stac") or "", "log": kw.get("log", print)}
    lidar_lines = prov.init_lines("lidar", ll, opts)
    ortho_lines = prov.init_lines("ortho", ll, opts)
    lines = [f"name = {_toml(name)}", f"title = {_toml(kw.get('title') or name)}",
             f"bbox = [{', '.join(repr(float(v)) for v in bbox)}]", f"bbox_crs = {_toml(bbox_crs)}",
             f"crs = {_toml(prov.crs_for(ll))}", f"timezone = {_toml(prov.timezone_for(ll))}", "",
             "[lidar]", *_section(lidar_lines), "", "[ortho]", *_section(ortho_lines), "",
             "[build]", "workers = 4                     # parallel tree builds; about 1.2 GB of memory each", "",
             "[render]", f"when = {_toml(default_when((ll[1] + ll[3]) / 2))}   # local time: the viewer and "
             "`arborama render` start here", ""]
    path.mkdir(parents=True, exist_ok=True)
    f.write_text("\n".join(lines))
    return f
