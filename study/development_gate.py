#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The registered spread gate (section 5) from the five simulated development clouds.

    PYTHONPATH=study:src python study/development_gate.py RUN [--workers 4]

RUN holds a folder a tree, as study/helios/scene.py leaves it (raw/lidar/scan.las, flight.json). For each: the scene is
prepared, the crown nearest the tree's base is taken, and both arms are built with 32 members and seed 20261220. Then
tools/development_spread.py writes RUN/spread.json. The photo is a constant grey: colour plays no part in the scores."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

TREES = ("927e", "416a", "1390b", "1179", "727")
E, N = 616000, 5737000                               # where scene.py stands the trees (EPSG:32630)


def prepare(d: Path) -> str:
    import rasterio
    from arborama import build, config
    name = json.loads((d / "flight.json").read_text())["name"]
    if name != d.name or name not in TREES:
        raise ValueError(f"{d.name}: only the five development trees")
    (d / "scene.toml").write_text(f'name="virtual-{name}"\nbbox=[{E - 30},{N - 30},{E + 30},{N + 30}]\n'
                                  'bbox_crs="EPSG:32630"\ncrs="EPSG:32630"\n[lidar]\nprovider="virtual"\n'
                                  'vegetation_classes=[5]\n')
    (d / "sources.json").write_text(json.dumps({"sources": [
        {"role": "lidar", "title": "HELIOS++ development simulation"}, {"role": "ortho", "title": "constant colour"}]}))
    s = config.load(d)
    build.stage_surfaces(s, log=lambda *a: None)
    with rasterio.open(d / "work" / "ortho.tif", "w", driver="GTiff", width=400, height=400, count=3, dtype="uint8",
                       crs=s.crs, transform=rasterio.transform.from_origin(E - 100, N + 100, 0.5, 0.5)) as f:
        f.write(np.full((3, 400, 400), 110, np.uint8))
    build.stage_crowns(s, log=lambda *a: None)
    c = json.loads((d / "work" / "crowns.json").read_text())
    if not c["crowns"]:
        raise ValueError(f"{name}: no crown")
    far = [float(np.hypot(*(np.add(c["origin"][:2], x["seed"]) - [E, N]))) for x in c["crowns"]]
    i = int(np.argmin(far))
    (d / "key.txt").write_text(c["crowns"][i]["key"] + "\n")
    return f"{name}: {len(far)} crown(s), seed {far[i]:.2f} m from the base, {c['crowns'][i]['returns']} returns"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("run", type=Path)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--one", nargs=2, metavar=("TREE", "ARM"), help=argparse.SUPPRESS)
    a = ap.parse_args()
    if a.one:
        from arborama import config, uncertainty
        d, t = a.run / a.one[0], time.time()
        uncertainty.ensemble(config.load(d), arm=a.one[1], members=32, workers=1, seed=20261220, surfaces=True,
                             keys_file=d / "key.txt", log=lambda *x: None)
        print(*a.one, uncertainty.run_record({})["arborama"], f"{time.time() - t:.0f} s", flush=True)
        return
    from arborama import library
    for kind in ("broadleaf", "conifer"):
        library.atlas_for(library.load(), None, kind, "t00001")
    for t in TREES:
        print(prepare(a.run / t), flush=True)
    jobs = [(t, arm) for t in TREES for arm in "GM"]
    with ThreadPoolExecutor(a.workers) as ex:
        for r in ex.map(lambda j: subprocess.run([sys.executable, __file__, str(a.run), "--one", *j]).returncode, jobs):
            if r:
                raise SystemExit("an arm failed")
    roster = [{"id": t, "split": "development", "preset": "LINZ-mid", "foliage": "F1", **{
        arm: f"{t}/out/uncertainty/{'M/' if arm == 'M' else ''}{(a.run / t / 'key.txt').read_text().strip()}.json"
        for arm in "GM"}} for t in TREES]
    (a.run / "roster.json").write_text(json.dumps(roster, indent=1))
    tool = Path(__file__).resolve().parents[1] / "tools" / "development_spread.py"
    out = subprocess.run([sys.executable, tool, a.run / "roster.json"], check=True, capture_output=True, text=True).stdout
    (a.run / "spread.json").write_text(out)
    for arm, r in json.loads(out)["arms"].items():
        for q, v in r["quantities"].items():
            s = list(v["spread"].values())
            print(arm, f"{q:20s} {'scored' if v['scored'] else 'zero width or short of members':30s} {min(s):.4f} to {max(s):.4f}")


if __name__ == "__main__":
    main()
