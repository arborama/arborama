# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""arborama: build 3D outdoor scenes from open airborne LiDAR and orthophotos.

Subcommands: find, init, fetch, build, render, serve, credits, library, uncertainty, export, repack.
"""
from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import __version__, config

STAGES = ("surfaces", "ortho", "crowns", "trees", "terrain", "buildings", "manifest")


def cmd_init(a):
    try:
        bbox = [float(v) for v in a.bbox.split(",")]
    except ValueError:
        raise ValueError("--bbox needs four numbers: lon0,lat0,lon1,lat1") from None
    f = config.write_template(Path(a.scene), Path(a.scene).name, bbox, a.provider,
                              lidar_dataset=a.lidar or "", ortho_collection=a.ortho or "", stac=a.stac or "",
                              log=lambda m: print(m, file=sys.stderr))
    print(f"wrote {f}; check [lidar] and [ortho], then `arborama fetch {a.scene}`")


def cmd_find(a):
    try:
        bbox = [float(v) for v in a.bbox.split(",")]
        assert len(bbox) == 4
    except (ValueError, AssertionError):
        raise ValueError("--bbox needs four numbers: lon0,lat0,lon1,lat1") from None
    if a.provider == "linz":
        from .providers import linz
        r = linz.find(bbox)
        print("LiDAR surveys over the box (OpenTopography; [lidar] dataset, doi, vertical_crs), newest first:")
        for s in r["surveys"]:
            print(f"  {s['dataset']:<20} {s['title']} ({' to '.join(s['dates'])})"
                  + (f", doi {s['doi']}" if s["doi"] else "")
                  + (f", vertical_crs EPSG:{s['vertical_epsg']}" if s["vertical_epsg"] else ""))
        print("LINZ elevation collections over the box ([lidar] stac, for the credit):")
        for d in r["elevation"]:
            print(f"  {d['path']:<58} {d['title']}")
        print("Aerial photos over the box ([ortho] collection), newest first:")
        for d in r["photos"]:
            print(f"  {d['path']:<58} {d['title']}")
        if not r["surveys"]:
            print("  (no surveys found: is the box in New Zealand, in lon,lat order?)")
    elif a.provider == "usgs":
        from .providers import usgs
        items = usgs.tnm_products("Lidar Point Cloud (LPC)", bbox)
        _, _, names = usgs.choose_project(items) if items else (None, None, [])
        print("3DEP point cloud projects over the box ([lidar] project), newest first:")
        for n in names:
            print(f"  {n}")
        print("Photos: NAIP, the newest year that covers the box ([ortho] year to choose one).")
    else:
        raise ValueError(f"find knows linz and usgs; for {a.provider} see docs/providers.md")


def cmd_fetch(a):
    from .providers import get, write_sources
    sc = config.load(a.scene)
    roles = [(role, get(getattr(sc, role).get("provider", "linz"))) for role in ("lidar", "ortho") if getattr(sc, role)]
    for role, prov in roles:        # stop before any download when scene.toml lacks something
        prov.check(sc, role)
    out = []
    for role, prov in roles:
        dest = sc.path("raw", role, "x").parent
        out.append(getattr(prov, role)(sc, dest))
    write_sources(sc.path("sources.json"), out)
    print(f"sources recorded in {sc.path('sources.json')}")


def cmd_build(a):
    from . import build, outputs
    sc = config.load(a.scene)
    want = STAGES if not a.stage else tuple(a.stage.split(","))
    fns = {"surfaces": build.stage_surfaces, "ortho": build.stage_ortho, "crowns": build.stage_crowns,
           "trees": lambda s, force=False: build.stage_trees(s, force=force, limit=a.limit, workers=a.workers,
                                                             keys_file=a.keys),
           "terrain": outputs.stage_terrain, "buildings": outputs.stage_buildings, "manifest": outputs.stage_manifest}
    for st in STAGES:
        if st in want:
            fns[st](sc, force=a.force)


def cmd_render(a):
    from . import render
    sc = config.load(a.scene)
    render.run(sc, a.job, blender=a.blender, out=a.out, samples=a.samples, size=a.size, device=a.device)


def cmd_serve(a):
    from . import viewer
    sc = config.load(a.scene)
    viewer.serve(sc, port=a.port, build_only=a.build_only)


def cmd_credits(a):
    from . import outputs
    sc = config.load(a.scene)
    print(outputs.credits_text(sc))
    for w in outputs.credit_warnings(sc):
        print(f"arborama: warning: {w}", file=sys.stderr)


def cmd_repack(a):
    from . import outputs
    outputs.repack(config.load(a.scene), workers=a.workers)


def cmd_export(a):
    from . import export
    sc = config.load(a.scene)
    for f in a.format.split(","):
        {"3dtiles": export.export_3dtiles, "cityjson": export.export_cityjson}[f](sc)


def cmd_uncertainty(a):
    from . import uncertainty
    sc = config.load(a.scene)
    out = uncertainty.ensemble(sc, members=a.members, limit=a.limit, keys_file=a.keys, workers=a.workers, arm=a.arm,
                               seed=a.seed, dbh_height_m=a.dbh_height_m, trunk_height_m=a.trunk_height_m,
                               unit=a.unit, segments=a.segments, surfaces=a.surfaces, given=a.given)
    print(f"written to {out}")


def cmd_library(a):
    from . import library
    built = library.fetch()
    print(f"{len(built)} textures built in {library.cache_dir()}")


def main(argv=None):
    p = argparse.ArgumentParser(prog="arborama", description=__doc__)
    p.add_argument("--version", action="version", version=f"arborama {__version__}")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("find", help="list the open LiDAR surveys and photos that cover a box (linz, usgs)")
    s.add_argument("--bbox", required=True, help="lon0,lat0,lon1,lat1")
    s.add_argument("--provider", default="linz", help="linz or usgs (default linz)")
    s.set_defaults(fn=cmd_find)
    s = sub.add_parser("init", help="write a scene.toml with the provider's defaults")
    s.add_argument("scene")
    s.add_argument("--bbox", required=True, help="lon0,lat0,lon1,lat1")
    s.add_argument("--provider", default="linz", help="linz, files, usgs, ahn, uk_ea or denmark (default linz)")
    s.add_argument("--lidar", help="the provider's LiDAR dataset name (see `arborama find` and docs/providers.md)")
    s.add_argument("--ortho", help="the provider's orthophoto collection (see `arborama find` and docs/providers.md)")
    s.add_argument("--stac", help="linz: the survey's LINZ elevation STAC path (found from --lidar when not given)")
    s.set_defaults(fn=cmd_init)
    s = sub.add_parser("fetch", help="download the scene's LiDAR and orthophoto (cached) and record their licences")
    s.add_argument("scene")
    s.set_defaults(fn=cmd_fetch)
    s = sub.add_parser("build", help="build the scene (resumable stages)")
    s.add_argument("scene")
    s.add_argument("--stage", help=f"comma-separated subset of {','.join(STAGES)}")
    s.add_argument("--force", action="store_true", help="rebuild the chosen stages even when up to date")
    s.add_argument("--limit", type=int, help="build only the N tallest trees (quick tests)")
    s.add_argument("--workers", type=int, help="parallel tree builds (default: the scene's [build] workers)")
    s.add_argument("--keys", help="file of tree keys (one a line, or a JSON list): build only these trees")
    s.set_defaults(fn=cmd_build)
    s = sub.add_parser("render", help="render a still in Blender Cycles from a job file")
    s.add_argument("scene")
    s.add_argument("job", nargs="?", help="job JSON (camera, time, size); default: the scene's overview")
    s.add_argument("--blender", default=os.environ.get("ARBORAMA_BLENDER"),
                   help="Blender executable (default: ARBORAMA_BLENDER, then blender on PATH, then the usual install)")
    s.add_argument("--out", help="output folder (default: out/renders/<job> in the scene)")
    s.add_argument("--samples", type=int, help="Cycles samples (default: the job's)")
    s.add_argument("--size", help="WxH")
    s.add_argument("--device", default="auto", choices=("auto", "cpu", "gpu"))
    s.set_defaults(fn=cmd_render)
    s = sub.add_parser("serve", help="build the web viewer and serve it on 127.0.0.1")
    s.add_argument("scene")
    s.add_argument("--port", type=int, default=8765, help="local port (default 8765)")
    s.add_argument("--build-only", action="store_true", help="write the viewer folder and stop")
    s.set_defaults(fn=cmd_serve)
    s = sub.add_parser("repack", help="quantise the GLB files of a built scene in place (smaller, same look)")
    s.add_argument("scene")
    s.add_argument("--workers", type=int, default=4, help="parallel repacks (default 4)")
    s.set_defaults(fn=cmd_repack)
    s = sub.add_parser("export", help="3D Tiles (tileset.json) and CityJSON for other tools")
    s.add_argument("scene")
    s.add_argument("--format", default="3dtiles,cityjson", help="3dtiles, cityjson or both, comma-separated (default both)")
    s.set_defaults(fn=cmd_export)
    s = sub.add_parser("uncertainty", help="error bars: rebuild trees N times, varying their guessed parts (arm G) "
                                           "or also resampling their airborne returns (arm M)")
    s.add_argument("scene")
    s.add_argument("--arm", default="G", choices=("G", "M"),
                   help="G: vary the guessed parts only (default, as in 0.1); M: also resample the airborne pulses "
                        "within 10 m of each crown and rebuild the crown from them")
    s.add_argument("--members", type=int, default=32, help="rebuilds per tree (default 32)")
    s.add_argument("--seed", type=int, default=0, help="seed of every member's random draws (default 0)")
    s.add_argument("--dbh-height-m", type=float, default=1.3,
                   help="height at which the model stem's diameter is reported in 'scored' (default 1.3)")
    s.add_argument("--trunk-height-m", type=float, default=1.3,
                   help="height of the model stem centre reported as the trunk position (default 1.3; 0: stem base)")
    s.add_argument("--unit", default="pulse", choices=("pulse", "strip"),
                   help="arm M: resample pulses (default) or whole flight strips (trees seen from 3 or more strips)")
    s.add_argument("--segments", default="own", choices=("own", "given"),
                   help="own (the scene's crowns; arm M rebuilds the segmentation, default) or given (trees from "
                        "supplied segments, --given; arm M resamples only the segment's pulses and skips "
                        "segmentation)")
    s.add_argument("--given", metavar="FOLDER",
                   help="with --segments given: a folder of given segments, one <key>.npz a tree (the tree's points, "
                        "or a mask over the scene's returns; see docs/options.md)")
    s.add_argument("--surfaces", action="store_true",
                   help="also write each member's leaf cards and wood cylinders (surfaces/<key>/mNN.npz)")
    s.add_argument("--limit", type=int, help="only the N tallest trees")
    s.add_argument("--keys", help="file of tree keys: only these trees")
    s.add_argument("--workers", type=int, help="parallel tree builds")
    s.set_defaults(fn=cmd_uncertainty)
    s = sub.add_parser("library", help="download the CC0 leaf and bark sources and build the textures (once)")
    s.set_defaults(fn=cmd_library)
    s = sub.add_parser("credits", help="credit text for every source the scene used")
    s.add_argument("scene")
    s.set_defaults(fn=cmd_credits)
    a = p.parse_args(argv)
    for stream in (sys.stdout, sys.stderr):  # progress shows as it happens, also when output goes to a file
        try:
            stream.reconfigure(line_buffering=True)
        except (AttributeError, ValueError):
            pass
    try:
        a.fn(a)
    except (ValueError, OSError, RuntimeError) as e:
        # OSError covers FileNotFoundError, FileExistsError and download errors; RuntimeError the build's own
        # stops ("no LiDAR files", "no vegetation returns", the geoid). ARBORAMA_DEBUG=1 shows the traceback.
        if os.environ.get("ARBORAMA_DEBUG"):
            raise
        print(f"arborama: error: {str(e).removeprefix('arborama: ')}", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
