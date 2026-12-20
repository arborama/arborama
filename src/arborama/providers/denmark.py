# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Denmark: the national elevation model's point cloud (DHM Punktsky) from Datafordeler, CC BY 4.0 since May 2024.

A free Datafordeler account and API key are needed (set DATAFORDELER_API_KEY); without one the service answers
401. Tiles are 1 km LAZ in EPSG:25832, delivered as one zip. Orthophotos (spring orthophoto, 12.5 cm) come from
the same agency under the same licence; give them with the 'files' provider for now.
Status: written from the service documentation; not tested (no key), and the point classes and the exact credit
line are unverified.
"""
from __future__ import annotations

import os
import urllib.parse
import zipfile
from pathlib import Path

from . import Provider, Source, download

URL = "https://api.datafordeler.dk/FileDownloads/GetPointCloudMultipleFiles"


class Denmark(Provider):
    name = "denmark"
    default_crs = "EPSG:25832"
    default_timezone = "Europe/Copenhagen"
    vertical_crs = "EPSG:5799"              # DVR90 height
    vertical_note = "DVR90 height"
    has_ortho = False                       # the spring orthophoto: give it with 'files' for now
    uses_dataset = False

    def check(self, scene, role):
        if role == "lidar" and not os.environ.get("DATAFORDELER_API_KEY"):
            raise ValueError("set DATAFORDELER_API_KEY (a free Datafordeler account) to download DHM point clouds")

    def lidar(self, scene, dest: Path, log=print) -> Source:
        key = os.environ.get("DATAFORDELER_API_KEY")
        if not key:
            raise ValueError("set DATAFORDELER_API_KEY (a free Datafordeler account) to download DHM point clouds")
        x0, y0, x1, y1 = scene.bbox_working()
        q = urllib.parse.urlencode({"minx": int(x0), "miny": int(y0), "maxx": int(x1) + 1, "maxy": int(y1) + 1,
                                    "register": "dhm", "version": 1, "datasetname": "punktsky", "apiKey": key})
        z = dest / "dhm_punktsky.zip"
        rec = download(f"{URL}?{q}", z, log=log)
        rec["url"] = URL
        with zipfile.ZipFile(z) as zf:
            zf.extractall(dest)
        return Source(role="lidar", provider=self.name, dataset="DHM Punktsky", title="DHM point cloud",
                      licence="CC BY 4.0", licence_url="https://creativecommons.org/licenses/by/4.0/",
                      attribution="Contains data from the Danish Agency for Climate Data (DHM Punktsky), CC BY 4.0",
                      url=URL, files=[rec], notes="credit line unverified")
