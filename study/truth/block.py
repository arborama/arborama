#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Draw the Auckland block of the shade breakdown (section 7.5, reading T17). The rule was written before the draw; see the record for the order of the two.

    PYTHONPATH=study:src python study/truth/block.py FOLDER [--fetch]

A block is a Stats NZ meshblock of 2026 on land, of 1 to 5 hectares, in one of the five local boards of the Auckland isthmus, that lies
wholly inside LINZ's capture area of Auckland Part 1 2024. The candidates, sorted by code, are put in random order by
numpy's default_rng(20261220). The first in that order is the block. If Arborama's crown stage finds fewer than 20 crowns in it, the next is
taken, and so on; the breakdown needs trees. Nothing else may pass a block over. Writes block.json beside this script: the counts, the first
ten codes in order and the sha256 of both sources. FOLDER keeps the sources (CC BY 4.0: Stats NZ; Toitū Te Whenua LINZ)."""
from __future__ import annotations

import hashlib
import json
import sys
import urllib.parse
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from christchurch import inside  # noqa: E402

SEED, AREA_HA, FEWEST_CROWNS = 20261220, (1.0, 5.0), 20
BOARDS = ("07610", "07612", "07613", "07614", "07615")          # Stats NZ codes of 2026: the isthmus
MESHBLOCKS = ("https://services2.arcgis.com/vKb0s8tBIA3bdocZ/arcgis/rest/services/Meshblock_Higher_Geographies_2026/"
              "FeatureServer/0/query")
CAPTURE = "https://nz-elevation.s3.ap-southeast-2.amazonaws.com/auckland/auckland-part-1_2024/dem_1m/2193/capture-area.geojson"


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "research-download/1.0"}), timeout=60) as u:
        return u.read()


def fetch(folder: Path):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "capture-area.geojson").write_bytes(get(CAPTURE))
    where = "TALB2026_V1_00 IN (" + ",".join(f"'{b}'" for b in BOARDS) + ")"
    out = []
    while True:
        q = urllib.parse.urlencode({"where": where, "outFields": "MB2026_V1_00,TALB2026_V1_00,LANDWATER_NAME,LAND_AREA_SQ_KM,AREA_SQ_KM",
                                    "outSR": 2193, "orderByFields": "MB2026_V1_00", "resultOffset": len(out), "resultRecordCount": 500,
                                    "geometryPrecision": 2, "f": "json"})
        d = json.loads(get(f"{MESHBLOCKS}?{q}"))
        if "error" in d:
            raise SystemExit(d["error"])
        out += d["features"]
        if not d["features"]:
            break
    count = json.loads(get(f"{MESHBLOCKS}?" + urllib.parse.urlencode({"where": where, "returnCountOnly": "true", "f": "json"})))["count"]
    codes = [f["attributes"]["MB2026_V1_00"] for f in out]
    if len(codes) != count or len(set(codes)) != count:
        raise SystemExit(f"{len(codes)} meshblocks read, {count} in the layer")
    (folder / "meshblocks.json").write_text(json.dumps(out, sort_keys=True))


def outline(ring, step=10.0):
    """A ring's corners, and points every 10 m or closer along its sides."""
    p = np.asarray(ring, float)
    return np.concatenate([a + (b - a) * np.linspace(0, 1, max(2, int(np.hypot(*(b - a)) / step) + 2))[:-1, None] for a, b in zip(p, p[1:])])


def area_ha(rings) -> float:
    a = 0.0
    for r in rings:
        x, y = np.asarray(r, float).T - np.asarray(r[0], float)[:, None]
        a += 0.5 * float((x[1:] * y[:-1] - x[:-1] * y[1:]).sum())        # Esri rings: outer clockwise and positive, holes negative
    return a / 1e4


def candidates(features, capture) -> list[str]:
    from pyproj import Transformer
    c = np.ravel(capture["features"][0]["geometry"]["coordinates"][0][0])[0]
    to = Transformer.from_crs("EPSG:2193", "EPSG:4326", always_xy=True).transform if abs(c) <= 180 else None
    out = []
    for f in features:
        a = f["attributes"]
        if a["TALB2026_V1_00"] not in BOARDS or a["LANDWATER_NAME"] != "Mainland" or not f.get("geometry"):
            continue
        rings = f["geometry"]["rings"]
        if not AREA_HA[0] <= area_ha(rings) <= AREA_HA[1]:
            continue
        p = np.concatenate([outline(r) for r in rings])
        if inside(np.c_[to(*p.T)] if to else p, capture).all():
            out.append(a["MB2026_V1_00"])
    return sorted(out)


def draw(codes) -> list[str]:
    return [codes[i] for i in np.random.default_rng(SEED).permutation(len(codes))]


def main():
    folder = Path(sys.argv[1])
    if "--fetch" in sys.argv:
        fetch(folder)
    F, C = json.loads((folder / "meshblocks.json").read_text()), json.loads((folder / "capture-area.geojson").read_text())
    C = C if "features" in C else {"features": [C]}
    codes = candidates(F, C)
    order, by = draw(codes), {f["attributes"]["MB2026_V1_00"]: f for f in F}
    doc = {"rule": "docs/calibration/A0_DECISIONS.md, T17", "seed": SEED, "meshblocks_on_the_isthmus": len(F), "candidates": len(codes),
           "candidates_sha256": hashlib.sha256("\n".join(codes).encode()).hexdigest(),
           "order": [{"meshblock_2026": k, "local_board": by[k]["attributes"]["TALB2026_V1_00"],
                      "hectares": round(area_ha(by[k]["geometry"]["rings"]), 2)} for k in order[:10]],
           "sources": {p: hashlib.sha256((folder / p).read_bytes()).hexdigest() for p in ("meshblocks.json", "capture-area.geojson")},
           "credit": "Stats NZ, Meshblock Higher Geographies 2026, CC BY 4.0; Toitū Te Whenua LINZ, Auckland Part 1 LiDAR 2024, CC BY 4.0"}
    (Path(__file__).with_name("block.json")).write_text(json.dumps(doc, indent=1, ensure_ascii=False) + "\n")
    print(json.dumps(doc, indent=1, ensure_ascii=False))


if __name__ == "__main__":
    main()
