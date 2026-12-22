#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Freeze one dated snapshot of Christchurch City Council's Tree (OpenData) layer (section 7.4).

    python christchurch_trees.py OUT

The layer changes daily, so its record count and object ids are read before and after, and the pages must add up. Keeps
the raw pages in one gzip file of JSON lines, in object-id order, in NZTM (EPSG:2193)."""
import datetime
import gzip
import hashlib
import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

LAYER = "https://gis.ccc.govt.nz/server/rest/services/OpenData/Tree/FeatureServer/0"
ITEM = "https://www.arcgis.com/sharing/rest/content/items/0c557c04453e435ba1e50389db0ede90?f=json"


def get(url, **q):
    if q:
        url += "?" + urllib.parse.urlencode({**q, "f": "json"})
    for k in range(6):
        try:
            r = urllib.request.Request(url, headers={"User-Agent": "research-download/1.0"})
            with urllib.request.urlopen(r, timeout=90) as u:
                d = json.load(u)
            if "error" not in d:
                return d
            err = d["error"]
        except OSError as e:
            err = e
        time.sleep(5 * (k + 1))
    raise SystemExit(f"{url[:80]}: {err}")


def main():
    out = Path(sys.argv[1])
    out.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone.utc)
    meta, item = get(LAYER + "?f=json"), get(ITEM)
    oid = next(f["name"] for f in meta["fields"] if f["type"] == "esriFieldTypeOID")
    before = sorted(get(LAYER + "/query", where="1=1", returnIdsOnly="true")["objectIds"])
    rows, step = [], min(1000, meta.get("maxRecordCount", 1000))
    for i in range(0, len(before), step):
        a, b = before[i], before[min(i + step, len(before)) - 1]
        p = get(LAYER + "/query", where=f"{oid}>={a} AND {oid}<={b}", outFields="*", outSR=2193, orderByFields=oid,
                returnGeometry="true")
        if p.get("exceededTransferLimit"):
            raise SystemExit("a page was cut short")
        rows += p["features"]
        time.sleep(0.15)
    after = set(get(LAYER + "/query", where="1=1", returnIdsOnly="true")["objectIds"])
    ids = [r["attributes"][oid] for r in rows]
    if len(ids) != len(set(ids)) or set(ids) ^ set(before) and set(ids) ^ after:
        raise SystemExit("the layer changed while it was read: run again")
    p = out / f"ccc_tree_{now:%Y%m%dT%H%MZ}.jsonl.gz"
    with open(p, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as z:
        for r in rows:
            z.write(json.dumps(r, separators=(",", ":"), sort_keys=True).encode() + b"\n")
    rec = {"file": p.name, "url": LAYER, "rows": len(rows), "ids_changed_during_read": len(after ^ set(before)),
           "size": p.stat().st_size, "sha256": hashlib.sha256(p.read_bytes()).hexdigest(), "licence": "CC BY 4.0",
           "source": "Christchurch City Council, Tree (OpenData), CC BY 4.0, ArcGIS item "
                     "0c557c04453e435ba1e50389db0ede90", "licence_text": item.get("licenseInfo"),
           "item_modified": item.get("modified"), "fetched_utc": now.isoformat(timespec="seconds")}
    (out / "layer.json").write_text(json.dumps(meta, indent=1))
    with open(out / "manifest.jsonl", "a") as w:
        w.write(json.dumps(rec) + "\n")
    print(json.dumps({k: v for k, v in rec.items() if k != "licence_text"}, indent=1))


if __name__ == "__main__":
    main()
