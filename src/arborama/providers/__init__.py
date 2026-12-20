# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Open-data providers. Each adapter lists, downloads and credits classified airborne LiDAR and an
orthophoto for a bounding box. Every file it fetches is recorded in the scene's sources.json with its
URL, size, licence and attribution, so `arborama credits` can write the credit text for every source used."""
from __future__ import annotations

import hashlib
import json
import os
import time
import urllib.request
from urllib.parse import urlsplit
from dataclasses import dataclass, field
from pathlib import Path

USER_AGENT = "arborama/0.1"

try:  # use the operating system's certificate store (corporate proxies, macOS keychain), when available
    import truststore
    truststore.inject_into_ssl()
except ImportError:  # pragma: no cover
    pass


@dataclass
class Source:
    """One dataset used by a scene."""
    role: str                 # lidar | ortho | buildings | inventory | texture
    provider: str
    dataset: str
    title: str
    licence: str
    licence_url: str
    attribution: str
    url: str = ""
    captured: str = ""
    files: list = field(default_factory=list)
    notes: str = ""
    doi: str = ""             # the dataset's DOI (bare, 10.xxxx/...), when the scene names one


VEG = (3, 4, 5)       # ASPRS low, medium and high vegetation


class Provider:
    """One open-data source. The class attributes are the defaults `arborama init` writes into scene.toml and the
    build falls back to when scene.toml leaves a key out (an empty string counts as left out)."""
    name = "base"
    default_crs = "EPSG:4326"
    default_timezone = "UTC"
    default_dataset: str | None = None      # [lidar] dataset when none is given
    vegetation_classes: tuple | str = VEG   # the survey's vegetation classes; () none (Arborama classifies); "auto"
    vertical_crs: str | None = None         # the heights' datum (places 3D Tiles on the ellipsoid)
    vertical_note = ""                      # a comment for init, when the datum depends on the place
    has_ortho = True                        # False: init writes a 'files' [ortho] block to fill in
    uses_dataset = True                     # False: the provider has one product (no [lidar] dataset)

    def crs_for(self, bbox_lonlat) -> str:
        """The working CRS init writes for a box (metres)."""
        return self.default_crs

    def timezone_for(self, bbox_lonlat) -> str:
        """The time zone init writes for a box (sets the sun for renders and the viewer)."""
        return self.default_timezone

    def check(self, scene, role: str) -> None:
        """Stop before any download when scene.toml lacks something this provider needs (raise ValueError)."""

    def init_lines(self, role: str, bbox_lonlat, opts: dict) -> list:
        """Lines for `arborama init`: (key, value, comment) or (None, comment) for a comment line."""
        if role == "lidar":
            out = [("provider", self.name, None)]
            ds = opts.get("lidar") or self.default_dataset
            if self.uses_dataset:
                out.append(("dataset", ds, "see docs/providers.md") if ds else
                           (None, 'dataset = ""   # this provider\'s dataset name: see docs/providers.md'))
            vc = self.vegetation_classes
            out.append(("vegetation_classes", vc if isinstance(vc, str) else list(vc),
                        "[] when the survey has no vegetation class (Arborama then classifies)" if vc == VEG else
                        "auto: the survey's classes 3-5 if it has them, else Arborama classifies" if vc == "auto" else
                        "the survey has no vegetation class: Arborama classifies"))
            if self.vertical_crs:
                out.append(("vertical_crs", self.vertical_crs, self.vertical_note or "the heights' datum"))
            else:
                out.append((None, 'vertical_crs = ""   # SET THIS: the heights\' datum (an EPSG code), or 3D Tiles sit '
                                  "tens of metres off the globe"))
            return out
        if self.has_ortho:
            out = [("provider", self.name, None)]
            if opts.get("ortho"):
                out.append(("collection", opts["ortho"], "see docs/providers.md"))
            return out
        return files_stub(f"{self.name} has no open orthophoto: give your own GeoTIFFs (docs/providers.md)")

    def lidar(self, scene, dest: Path) -> Source:
        raise NotImplementedError(f"{self.name}: no LiDAR adapter")

    def ortho(self, scene, dest: Path) -> Source:
        raise NotImplementedError(f"{self.name}: no orthophoto adapter; use [ortho] provider = \"files\"")


def files_stub(why: str) -> list:
    """An [ortho] block for the 'files' provider, to be filled in."""
    return [(None, why), ("provider", "files", None),
            ("path", "", "a GeoTIFF or a folder of them (any CRS)"), ("title", "", None),
            ("licence", "", "required: every source is credited"), ("licence_url", "", None),
            ("attribution", "", "required: the credit line the licence asks for")]


class UnknownProvider(ValueError, KeyError):
    """A provider name Arborama does not know (a ValueError for the command line, a KeyError for lookups)."""
    __str__ = Exception.__str__


def get(name: str) -> Provider:
    from . import ahn, denmark, files, linz, uk_ea, usgs
    reg = {p.name: p for p in (linz.LINZ(), usgs.USGS(), ahn.AHN(), uk_ea.UKEA(), denmark.Denmark(), files.Files())}
    if name not in reg:
        raise UnknownProvider(f"unknown provider {name!r}; known: {', '.join(sorted(reg))}")
    return reg[name]


def http_get(url: str, timeout: float = 120, headers: dict | None = None) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except OSError:
            if attempt == 4:
                raise
            time.sleep(2 * (attempt + 1))
    raise RuntimeError("unreachable")


def http_json(url: str, **kw):
    return json.loads(http_get(url, **kw))


def _no_query(url: str) -> str:
    """url without its query string, for logs and errors (a provider's API key can ride in the query)."""
    return urlsplit(url)._replace(query="").geturl()


def download(url: str, dest: Path, size: int | None = None, log=print) -> dict:
    """Download url to dest (atomic, skipped when dest exists with the expected size). Returns a file record."""
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.exists() and (size is None or dest.stat().st_size == size):
        return {"file": dest.name, "url": url, "bytes": dest.stat().st_size, "cached": True}
    tmp = dest.with_suffix(dest.suffix + ".partial")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    t0 = time.time()
    for attempt in range(5):
        try:
            h = hashlib.sha256()
            with urllib.request.urlopen(req, timeout=300) as r, open(tmp, "wb") as f:
                while True:
                    b = r.read(1 << 20)
                    if not b:
                        break
                    f.write(b)
                    h.update(b)
            break
        except OSError as e:
            if attempt == 4:
                raise
            log(f"  retry {_no_query(url)}: {e}")
            time.sleep(3 * (attempt + 1))
    got = tmp.stat().st_size
    if size is not None and got != size:
        raise IOError(f"{_no_query(url)}: {got} bytes, expected {size}")
    os.replace(tmp, dest)
    log(f"  {dest.name}: {got / 1e6:.1f} MB in {time.time() - t0:.0f} s")
    return {"file": dest.name, "url": url, "bytes": got, "sha256": h.hexdigest(), "cached": False}


def write_sources(path: Path, sources: list[Source]) -> None:
    doc = {"schema": "arborama.sources/1",
           "sources": [{k: v for k, v in s.__dict__.items() if k != "doi" or v} for s in sources]}
    old = {}
    if path.exists():
        old = {(s["role"]): s for s in json.loads(path.read_text()).get("sources", [])}
    for s in doc["sources"]:
        old[s["role"]] = s
    doc["sources"] = list(old.values())
    tmp = path.with_suffix(".partial")
    tmp.write_text(json.dumps(doc, indent=1))
    os.replace(tmp, path)
