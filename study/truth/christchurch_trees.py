#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Freeze one dated snapshot of Christchurch City Council's Tree (OpenData) layer (section 7.4).

    python christchurch_trees.py OUT

The layer changes daily, so its record count is read before and after, and the rows must match one of them. Keeps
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
    count = get(LAYER + "/query", where="1=1", returnCountOnly="true")["count"]
    # Tree ids can repeat, so each page starts at the last id again and the rows of it already held are left out
    rows, last, held, step = [], -1, [], min(2000, meta.get("maxRecordCount", 1000))
    while True:
        page = get(LAYER + "/query", where=f"{oid}>={last}", outFields="*", outSR=2193, orderByFields=oid,
                   resultRecordCount=step, returnGeometry="true")["features"]
        ids = [r["attributes"][oid] for r in page]
        if ids != sorted(ids) or ids and ids[0] < last:
            raise SystemExit("pages out of order")
        new = list(page)
        for r in held:
            if r in new:
                new.remove(r)
        if not new:
            break
        rows += new
        last = ids[-1]
        held = [r for r in rows[-step:] if r["attributes"][oid] == last]
        print(len(rows), "of", count, flush=True)
        time.sleep(0.1)
    after = get(LAYER + "/query", where="1=1", returnCountOnly="true")["count"]
    if len(rows) not in (count, after):
        (out / "incomplete.json").write_text(json.dumps(rows))
        raise SystemExit(f"{len(rows)} rows read, {count} before and {after} after: run again")
    p = out / f"ccc_tree_{now:%Y%m%dT%H%MZ}.jsonl.gz"
    with open(p, "wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=0) as z:
        for r in rows:
            z.write(json.dumps(r, separators=(",", ":"), sort_keys=True).encode() + b"\n")
    rec = {"file": p.name, "url": LAYER, "rows": len(rows),
           "repeated_ids": len(rows) - len({r["attributes"][oid] for r in rows}), "count_before": count, "count_after": after,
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
