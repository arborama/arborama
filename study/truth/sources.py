#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Write the download lists for fetch.py from the public records of each source. No account is used.

    python study/truth/sources.py OUT          writes OUT/{wytham,treeml,weiser}.json"""
import json
import sys
import urllib.request
from pathlib import Path

PLOTS = "KA09 BR04 KA10 KA11 BR06 BR07 SP02 BR08 BR03 BR01 BR05 BR02".split()          # smallest first


def get(url):
    r = urllib.request.Request(url, headers={"User-Agent": "research-download/1.0"})
    with urllib.request.urlopen(r, timeout=60) as u:
        return json.load(u)


def main():
    out = Path(sys.argv[1])
    src = out / "src"
    rec = "https://zenodo.org/api/records/7307956"
    files = {f["key"]: f for f in get(rec)["files"]}
    jobs = {"wytham": dict(
        licence="CC BY 4.0", source="Calders et al. 2022, doi:10.5281/zenodo.7307956",
        files=[dict(name=k, url=f"{rec}/files/{k}/content", size=files[k]["size"], md5=files[k]["checksum"][4:])
               for k in ("analysis_and_figures.zip", "DATA_clouds_ply.zip", "DATA_QSM_opt.zip")])}
    fs = []
    for a in (23943078, 23943069, 23943072, 23943066, 23943063, 23943195):          # the clouds: treeml_clouds.py
        d = get(f"https://api.figshare.com/v2/articles/{a}")
        if d["license"]["name"] != "CC0":
            raise SystemExit(f"{a}: licence is now {d['license']['name']}")
        fs += [dict(name=f["name"], url=f["download_url"], size=f["size"], md5=f.get("computed_md5")) for f in d["files"]]
    jobs["treeml"] = dict(licence="CC0 1.0", source="Yazdi et al. 2024, doi:10.6084/m9.figshare.c.6788358", files=fs)
    jobs["weiser"] = dict(
        licence="CC BY-SA 4.0", source="Weiser et al. 2022, doi:10.1594/PANGAEA.942856 (version 2)",
        files=[dict(name=f"{p}.zip", url=f"https://download.pangaea.de/dataset/942856/files/{p}.zip") for p in PLOTS])
    for k, v in jobs.items():
        (out / f"{k}.json").write_text(json.dumps({"folder": str(src / k), **v}, indent=1))
        print(k, len(v["files"]), "files", round(sum(f.get("size", 0) for f in v["files"]) / 1e9, 1), "GB with known size")


if __name__ == "__main__":
    main()
