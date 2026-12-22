#!/usr/bin/env python3
# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The Christchurch check's reference table and scored set (section 7.4), from the frozen council snapshot.

    PYTHONPATH=study:src python study/truth/christchurch.py SNAPSHOT.jsonl.gz CAPTURE_AREA.geojson OUT

Every Current record inside the flight's capture area enters the matching (christchurch_stems.csv). The scored set
is a random sample of 2,000 of them at least 5 m tall, stratified by height class, plus every "Survey Accurate" one at
least 5 m tall. Observation dates must lie within two years of the flight's middle date, for both parts. A record that
the layer holds twice, alike in every field, counts once. A "Survey Accurate" tree with the status "Defects Liability" (alive, still the
planting contractor's) that meets the same date and height rules is scored and enters the matching too, but is never sampled
(reading T12). No other record that is not Current is used.

Two choices the text leaves open were settled as reading T11: the height classes (5 to under 8, 8 to 11, 11 to 14, 14 to 17,
17 to 20 and 20 m or more) and their shares (in proportion to their size, largest remainders)."""
from __future__ import annotations

import collections
import csv
import datetime as dt
import gzip
import hashlib
import json
import sys
from pathlib import Path

import numpy as np

SEED = 20261220
FLIGHT = (dt.date(2024, 12, 10), dt.date(2025, 1, 20))
MIDDLE = FLIGHT[0] + (FLIGHT[1] - FLIGHT[0]) / 2
CLASSES = (5, 8, 11, 14, 17, 20)
SAMPLE = 2000
LIVE = ("Current", "Defects Liability")                 # the second only for "Survey Accurate" trees (T12)


def day(ms):
    return None if ms is None else (dt.datetime(1970, 1, 1) + dt.timedelta(milliseconds=ms)).date()


def dbh_cm(v):
    """Recorded in metres. 0, 0.01, null and anything over 3 is dropped; the rest becomes centimetres."""
    return None if v is None or v <= 0.0101 or v > 3 else 100 * float(v)


def allocate(sizes, total):
    """Shares of total in proportion to sizes, by largest remainders, never more than a class holds."""
    q = np.asarray(sizes, float) * total / sum(sizes)
    n = np.floor(q).astype(int)
    for i in np.argsort(-(q - n), kind="stable")[:total - n.sum()]:
        n[i] += 1
    if (n > np.asarray(sizes)).any():
        raise ValueError("a class is smaller than its share")
    return n


def inside(xy, geojson):
    from arborama.trees.procedural import points_in_ring
    hit = np.zeros(len(xy), bool)
    for f in geojson["features"]:
        g = f["geometry"]
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            h = np.zeros(len(xy), bool)
            for ring in poly:                                   # holes: even-odd over all the rings
                h ^= points_in_ring(xy[:, 0], xy[:, 1], np.asarray(ring, float)[:, :2])
            hit |= h
    return hit


def main():
    snap, area, out = (Path(a) for a in sys.argv[1:4])
    out.mkdir(parents=True, exist_ok=True)
    R = [json.loads(x) for x in gzip.open(snap, "rt", encoding="utf-8")]
    n = collections.Counter(records=len(R))
    R = [r for r in R if r["attributes"]["ServiceStatus"] in LIVE and r.get("geometry")
         and np.isfinite([r["geometry"]["x"], r["geometry"]["y"]]).all()]
    n["current_with_a_place"] = sum(r["attributes"]["ServiceStatus"] == LIVE[0] for r in R)
    n["live_with_a_place"] = len(R)
    R = [json.loads(k) for k in dict.fromkeys(json.dumps(r, sort_keys=True) for r in R)]          # the same row twice is one tree
    n["repeated_rows_folded"] = n["live_with_a_place"] - len(R)
    if len({r["attributes"]["TreeID"] for r in R}) != len(R):
        raise SystemExit("one tree id, two different records")
    xy = np.array([[r["geometry"]["x"], r["geometry"]["y"]] for r in R])
    G = json.loads(area.read_text())
    G = G if "features" in G else {"features": [G]}
    if abs(np.ravel(G["features"][0]["geometry"]["coordinates"][0][0])[0]) <= 180:
        from pyproj import Transformer
        lon, lat = Transformer.from_crs("EPSG:2193", "EPSG:4326", always_xy=True).transform(*xy.T)
        ok = inside(np.c_[lon, lat], G)
    else:
        ok = inside(xy, G)
    rows = []
    for r, (x, y), k in zip(R, xy, ok):
        if not k:
            continue
        a = r["attributes"]
        seen = day(a["ObservationDate"])
        dated = seen is not None and abs((seen - MIDDLE).days) <= 730
        h, c = a["Height"], a["CrownSpread"]
        rows.append({"id": a["TreeID"], "x": x, "y": y, "height_m": h if h and h > 0 else None,
                     "crown_radius_m": c / 2 if c and c > 0 else None, "dbh_cm": dbh_cm(a["DiameterAtBreastHeight"]),
                     "observed": seen, "within_two_years": int(dated),
                     "survey_accurate": int((a["LocationCertainty"] or "").strip().lower() == "survey accurate"),
                     "status": a["ServiceStatus"]})
    ok = [r["within_two_years"] and (r["height_m"] or 0) >= CLASSES[0] for r in rows]
    extra = [r for r, k in zip(rows, ok) if k and r["status"] != LIVE[0] and r["survey_accurate"]]
    tall = [r for r, k in zip(rows, ok) if k and r["status"] == LIVE[0]]
    rows = [r for r in rows if r["status"] == LIVE[0]]
    n["current_inside_the_flight"], n["dated_and_5_m_or_taller"] = len(rows), len(tall)
    tall.sort(key=lambda r: r["id"])
    cls = np.digitize([r["height_m"] for r in tall], CLASSES) - 1
    sizes = [int((cls == i).sum()) for i in range(len(CLASSES))]
    g, sample = np.random.default_rng(SEED), set()
    for i, k in enumerate(allocate(sizes, SAMPLE)):
        sample |= set(g.permutation(np.flatnonzero(cls == i))[:k].tolist())
    for i, r in enumerate(tall):
        r["in_sample"] = int(i in sample)
        r["scored"] = int(r["in_sample"] or r["survey_accurate"])
    n["survey_accurate_current_5_m_or_taller_any_date"] = sum(r["survey_accurate"] and (r["height_m"] or 0) >= CLASSES[0] for r in rows)
    for r in extra:
        r["in_sample"], r["scored"] = 0, 1
    n["survey_accurate_current_scored"], n["survey_accurate_defects_liability_scored"] = sum(r["survey_accurate"] for r in tall), len(extra)
    rows, tall = rows + extra, tall + extra
    n["enter_the_matching"] = len(rows)
    n["scored"] = sum(r["scored"] for r in tall)
    for q in ("height_m", "crown_radius_m", "dbh_cm"):
        n["scored_with_" + q] = sum(1 for r in tall if r["scored"] and r[q] is not None)
    with open(out / "christchurch_stems.csv", "w", newline="") as f:
        w = csv.DictWriter(f, [*rows[0], "in_sample", "scored"], restval=0)
        w.writeheader()
        w.writerows(sorted(rows, key=lambda r: r["id"]))
    doc = {"snapshot": snap.name, "snapshot_sha256": hashlib.sha256(snap.read_bytes()).hexdigest(),
           "middle_of_flight": str(MIDDLE), "height_classes_m": CLASSES, "class_sizes": sizes,
           "class_shares": allocate(sizes, SAMPLE).tolist(), "counts": dict(n),
           "table_sha256": hashlib.sha256((out / "christchurch_stems.csv").read_bytes()).hexdigest()}
    (out / "christchurch.json").write_text(json.dumps(doc, indent=1))
    print(json.dumps(doc, indent=1))


if __name__ == "__main__":
    main()
