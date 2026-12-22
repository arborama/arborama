#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""List the Bavarian tiles the Munich track needs, with the state survey's own sha256 (section 7.3).

    python bavaria.py TREEML_CSV OUT.json FOLDER

Airborne points (Laserdaten), 1 m terrain (DGM1) and LoD2 buildings, for every 1 km (buildings: 2 km) tile within 60 m
of a TreeML tree. Tiles are named by the lower left corner in EPSG:25832, in km."""
import csv
import json
import sys
import urllib.request
import xml.etree.ElementTree as ET

from pyproj import Transformer

META = "https://geodaten.bayern.de/odd/a/{0}/meta/metalink/09162.meta4"
KINDS = {"laser": ("laser", 1), "dgm1": ("dgm/dgm1", 1), "lod2": ("lod2/citygml", 2)}
CREDIT = ("Geobasisdaten: Bayerische Vermessungsverwaltung – www.geodaten.bayern.de (Daten verändert), "
          "Lizenz: CC BY 4.0")


def metalink(url):
    r = urllib.request.Request(url, headers={"User-Agent": "research-download/1.0"})
    with urllib.request.urlopen(r, timeout=60) as u:
        root = ET.fromstring(u.read())
    ns = {"m": "urn:ietf:params:xml:ns:metalink"}
    return {f.get("name"): {"name": f.get("name"), "url": f.find("m:url", ns).text, "size": int(f.find("m:size", ns).text),
                            "sha256": f.find("m:hash", ns).text} for f in root.findall("m:file", ns)}


def main():
    csv_path, out, folder = sys.argv[1:4]
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        ll = [(float(r["location.longitude"]), float(r["location.latitude"])) for r in csv.DictReader(f)]
    E, N = Transformer.from_crs("EPSG:4326", "EPSG:25832", always_xy=True).transform(*zip(*ll))
    files = []
    for kind, (path, km) in KINDS.items():
        have = metalink(META.format(path))
        step = 1000 * km
        want = {(int((e + a) // step * km), int((n + b) // step * km)) for e, n in zip(E, N) for a in (-60, 60)
                for b in (-60, 60)}
        names = {f"{e}_{n}": (e, n) for e, n in want}
        got = [v for k, v in have.items() if k.rsplit(".", 1)[0].removeprefix("32") in names]
        print(kind, len(want), "tiles wanted,", len(got), "listed", round(sum(g["size"] for g in got) / 1e9, 2), "GB",
              sorted(set(names) - {g["name"].rsplit(".", 1)[0].removeprefix("32") for g in got}))
        files += [{**g, "name": f"{kind}_{g['name']}"} for g in got]
    json.dump({"folder": folder, "licence": "CC BY 4.0", "source": CREDIT, "files": files}, open(out, "w"), indent=1,
              ensure_ascii=False)


if __name__ == "__main__":
    main()
