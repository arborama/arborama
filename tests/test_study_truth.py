# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The truth-table scripts on small made-up inputs. Nothing is fetched."""
from __future__ import annotations

import datetime as dt
import gzip
import io
import json
import math
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "study" / "truth"))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "study"))
import christchurch as ch  # noqa: E402
import remotezip  # noqa: E402
import virtual  # noqa: E402
import weiser  # noqa: E402


class Served(remotezip.Remote):
    """A Remote whose 'server' is a bytes object, counting requests."""

    def __init__(self, data, block):
        self.data, self.size, self.pos, self.block, self.cache, self.asked = data, len(data), 0, block, {}, 0

    def _open(self, rng):
        self.asked += 1
        a, b = rng.split("=")[1].split("-")
        return io.BytesIO(self.data[int(a):int(b) + 1])


def test_a_zip_is_read_by_ranges_and_a_member_in_one():
    g, buf = np.random.default_rng(0), io.BytesIO()
    want = {f"d/{i}.bin": g.bytes(int(n)) for i, n in enumerate((10, 5000, 40000, 3))}
    with zipfile.ZipFile(buf, "w") as z:
        for k, v in want.items():
            z.writestr(k, v)
    s = Served(buf.getvalue(), 1000)
    z = zipfile.ZipFile(s)
    assert {i.filename: z.read(i) for i in z.infolist()} == want
    big = Served(g.bytes(9_000_001), 1 << 23)
    big.streams = 4                                                        # one range, four requests, the same bytes
    assert big._range(5, 9_000_000) == big.data[5:] and big.asked == 4
    s = Served(buf.getvalue(), 1000)
    z = zipfile.ZipFile(s)
    big = z.getinfo("d/2.bin")
    n = s.asked
    s.member(big)
    assert z.read(big) == want["d/2.bin"] and s.asked == n + 1


def _csv(rows):
    k = ("branchID,branchOrder,posInBranch,start_x,start_y,start_z,axis_x,axis_y,axis_z,length,radius").split(",")
    return "\n".join([",".join(k)] + [",".join(str(v) for v in r) for r in rows])


def test_a_treeml_model_gives_its_truths(tmp_path):
    post = [(1, 0, i + 1, 5, 5, -6 + i, 0, 0, 1, 1, 0.2) for i in range(8)]
    text = _csv([*post, (2, 1, 1, 5, 5, 0, 1, 0, 0, 2, 0.03)])
    q = virtual.treeml_qsm(text)
    q, changed = virtual.check(q)
    assert set(changed.values()) == {0}
    p = tmp_path / "q.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("a.csv", text)
    row, cells = virtual.one(({"id": "a", "group": "development", "third": "middle", "height_m": 8, "lai": 2.0},
                              "TreeML", "treeml", (p, "a.csv")))
    assert row["height_wood_m"] == pytest.approx(8) and row["dbh_cm"] == pytest.approx(40)
    assert row["wood_volume_5cm_m3"] == pytest.approx(math.pi * (0.04 * 8 + 0.0009 * 2))
    assert row["crown_base_wood_m"] == pytest.approx(6, abs=0.03) and row["counted_cells_wood"] == (np.array(cells["n"]) >= 10).sum()
    # a loose piece called order 0 is not stem, and a cylinder of no length is left out; the volume counts the piece
    more = virtual.one(({"id": "a", "group": "", "third": "", "height_m": 8, "lai": 2.0}, "TreeML", "treeml", _zip(tmp_path, _csv(
        [*post, (3, 0, 1, 5, 5, 1, 0, 0, 1, 1, 0.1), (2, 1, 1, 5, 5, 0, 1, 0, 0, 0, 0.03)]))))[0]
    assert (more["detached_pieces"], more["cylinders_without_length"], more["cylinders"]) == (1, 1, 9)
    assert more["wood_volume_5cm_m3"] == pytest.approx(math.pi * (0.04 * 8 + 0.01)) and "problem" not in more
    for bad in ([*post[1:]], [(1, 1, 1, *post[0][3:]), *post[1:]]):
        assert "problem" in virtual.one(({"id": "a", "group": "", "third": "", "height_m": 8, "lai": 2.0}, "TreeML",
                                         "treeml", _zip(tmp_path, _csv(bad))))[0]


def _zip(folder, text):
    p = folder / "bad.zip"
    with zipfile.ZipFile(p, "w") as z:
        z.writestr("a.csv", text)
    return p, "a.csv"


def test_weiser_tables_are_read_by_source_and_leaf_state(tmp_path):
    d = tmp_path / "KA09" / "single_trees" / "FagSyl_KA09_1"
    d.mkdir(parents=True)
    (d / "a_general.txt").write_text("Species\tLat\tLon\tE\tN\tH\nFagus sylvatica\t49\t8\t100.5\t200.25\t150\n")
    (d / "a_metrics.txt").write_text(
        "Source\tDate\tCanopy condition\tHeight [m]\tCrown base height [m]\tDiameter at breast height (DBH) [cm]\n"
        "FI\t2019\t\t21\t5\t30\nTLS\t2019\tleaf-on\t\t4.5\t31\nTLS\t2020\tleaf-on\t\t4.7\t33\nULS\t2019\tleaf-on\t20\t\t\n"
        "ULS\t2020\tleaf-off\t25\t\t\n")
    for n in ("x_ALS-on.laz", "x_TLS-on.laz", "x_ULS-off.laz"):
        (d / n).write_bytes(b"")
    t, = weiser.trees(tmp_path, "KA09")
    assert t["xyz"] == [100.5, 200.25, 150] and t["als"] and t["tls"] and not t["uls"]
    assert weiser.metric(t, "TLS", "Diameter at breast height") == (32, 2) and weiser.metric(t, "TLS", "Height") == (None, 0)
    assert weiser.metric(t, "ULS", "Height") == (20, 1) and weiser.metric(t, "FI", "Height") == (21, 1)


def test_christchurch_rules():
    assert [ch.dbh_cm(v) for v in (None, 0, 0.01, 0.0100000001, 3.01, 45)] == [None] * 6
    assert ch.dbh_cm(0.45) == pytest.approx(45) and ch.dbh_cm(3) == 300
    assert ch.MIDDLE == dt.date(2024, 12, 30) and ch.day(86400000) == dt.date(1970, 1, 2)
    assert ch.day(-86400000) == dt.date(1969, 12, 31)
    assert ch.allocate([500, 300, 200], 10).tolist() == [5, 3, 2] and ch.allocate([1, 1, 1], 2).sum() == 2
    ring = [[0, 0], [10, 0], [10, 10], [0, 10], [0, 0]]
    hole = [[4, 4], [6, 4], [6, 6], [4, 6], [4, 4]]
    G = {"features": [{"geometry": {"type": "Polygon", "coordinates": [ring, hole]}}]}
    assert ch.inside(np.array([[1, 1], [5, 5], [11, 1.0]]), G).tolist() == [True, False, False]


def test_the_christchurch_sample(tmp_path, monkeypatch):
    g = np.random.default_rng(1)
    ms = int((dt.datetime(2024, 6, 1) - dt.datetime(1970, 1, 1)).total_seconds() * 1000)
    rows = []
    for i in range(3000):
        rows.append({"attributes": {
            "TreeID": i, "ServiceStatus": "Defects Liability" if i % 100 == 51 else "Current" if i % 10 else "Removed", "ObservationDate": ms if i % 7 else 0,
            "Height": float(g.integers(1, 26)), "CrownSpread": 6.0, "DiameterAtBreastHeight": 0.3,
            "LocationCertainty": "Survey Accurate" if i % 50 == 1 else "Approximate"},
            "geometry": {"x": 1570000.0 + i, "y": 5180000.0}})
    p = tmp_path / "s.jsonl.gz"
    with gzip.open(p, "wt") as f:
        f.writelines(json.dumps(r) + "\n" for r in rows)
    box = [[1569000, 5179000], [1572500, 5179000], [1572500, 5181000], [1569000, 5181000], [1569000, 5179000]]
    (tmp_path / "a.json").write_text(json.dumps({"features": [{"geometry": {"type": "Polygon", "coordinates": [box]}}]}))
    monkeypatch.setattr(ch, "SAMPLE", 500)
    monkeypatch.setattr(sys, "argv", ["x", str(p), str(tmp_path / "a.json"), str(tmp_path / "o")])
    ch.main()
    d = json.loads((tmp_path / "o" / "christchurch.json").read_text())
    import csv
    T = list(csv.DictReader(open(tmp_path / "o" / "christchurch_stems.csv")))
    assert len(T) == d["counts"]["enter_the_matching"] and all(int(t["id"]) % 10 and int(t["id"]) < 2500 + 1 for t in T)
    s = [t for t in T if t["scored"] == "1"]
    assert sum(t["in_sample"] == "1" for t in T) == 500 and all(float(t["height_m"]) >= 5 and int(t["id"]) % 7 for t in s)
    tall = [t for t in T if float(t["height_m"]) >= 5 and int(t["id"]) % 7 and t["survey_accurate"] == "1"]
    assert tall and all(t["scored"] == "1" for t in tall) and len(s) == d["counts"]["scored"] >= 500
    dl = {r["attributes"]["TreeID"] for r in rows if r["attributes"]["ServiceStatus"] == "Defects Liability" and
          r["attributes"]["Height"] >= 5 and r["attributes"]["TreeID"] % 7 and r["attributes"]["TreeID"] <= 2500}
    got = [t for t in T if t["status"] != "Current"]                                # only the scored ones enter, none is sampled
    assert dl and {int(t["id"]) for t in got} == dl and all(t["scored"] == "1" and t["in_sample"] == "0" for t in got)


def test_treeml_clouds_are_turned_thinned_and_read_in_blocks():
    import hashlib

    import treeml_clouds as tc
    from pyproj import Transformer
    from arborama.quantities import voxel_thin
    g = np.random.default_rng(0)
    p = g.uniform(-3, 3, (5000, 3))
    text = "".join(f"{a:.6f} {b:.6f} {c:.6f} {9.0:.1f}\n" for a, b, c in p).encode()
    for size in (97, 5000, 1 << 20):
        sha = hashlib.sha256()
        q = np.concatenate(list(tc.numbers(io.BytesIO(text), sha, size)))
        assert np.abs(q - p).max() < 1e-6 and sha.hexdigest() == hashlib.sha256(text).hexdigest()
    assert len(np.concatenate(list(tc.numbers(io.BytesIO(text.rstrip(b"\n")), hashlib.sha256(), 500)))) == 5000
    five = b"".join(b"%d.5 2 3 9 2.0\n" % i for i in range(5000))                    # some projects carry a fifth column
    assert np.array_equal(np.concatenate(list(tc.numbers(io.BytesIO(five), hashlib.sha256(), 700)))[:, 0], np.arange(5000) + 0.5)
    six = b"".join(b"%d.5 2 3 9 2.0 7\n" % i for i in range(300))
    assert np.concatenate(list(tc.numbers(io.BytesIO(six), hashlib.sha256()))).shape == (300, 3)
    for bad in (five + b"1 2 3 4\n", b"1 2 3 4\n1 2 x 4\n", b"1 2 3\n"):
        with pytest.raises(ValueError):
            list(tc.numbers(io.BytesIO(bad), hashlib.sha256()))
    # a stream thinned in pieces is the cloud thinned at once
    t = tc.Thin(0.5)
    for a in np.array_split(p, 57):
        t.add(a)
    got, want = t.done() + t.o, p[voxel_thin(p, 0.5)]
    assert got[np.lexsort(got.T)] == pytest.approx(want[np.lexsort(want.T)])
    # a local east-north-up frame at a known place comes out as grid offsets, turned by the convergence
    lon, lat, h = 11.56, 48.15, 515.0
    o = np.array(Transformer.from_crs("EPSG:4979", "EPSG:4978", always_xy=True).transform(lon, lat, h))
    a, b = math.radians(lon), math.radians(lat)
    R = np.array([[-math.sin(a), -math.sin(b) * math.cos(a), math.cos(b) * math.cos(a)],
                  [math.cos(a), -math.sin(b) * math.sin(a), math.cos(b) * math.sin(a)], [0, math.cos(b), math.sin(b)]])
    m = np.block([[R, o[:, None]], [np.zeros((1, 3)), np.ones((1, 1))]])
    e = tc.to_grid(np.array([[0, 0, 0], [0, 10, 0], [0, 0, 7.0]]), m)
    x, y = Transformer.from_crs("EPSG:4258", "EPSG:25832", always_xy=True).transform(lon, lat)
    assert e[0] == pytest.approx([x, y, h], abs=1e-3) and e[2] - e[0] == pytest.approx([0, 0, 7], abs=1e-3)
    turn = math.degrees(math.atan2(*(e[1] - e[0])[:2]))
    assert np.hypot(*(e[1] - e[0])[:2]) == pytest.approx(10, abs=0.01) and turn == pytest.approx(
        -math.degrees(math.atan(math.tan(math.radians(lon - 9)) * math.sin(b))), abs=0.01)


def test_a_cut_answer_is_asked_for_again(monkeypatch):
    from http.client import IncompleteRead
    r, tries = remotezip.Remote.__new__(remotezip.Remote), []
    r.pos, r.block, r.cache, r.size = 0, 10, {}, 100

    class Answer:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self):
            tries.append(1)
            if len(tries) < 3:
                raise IncompleteRead(b"abc", 7)
            return bytes(range(10))

    r._open = lambda rng: Answer()
    monkeypatch.setattr(remotezip.time, "sleep", lambda s: None)
    assert r.read(4) == bytes(range(4)) and len(tries) == 3


def test_gate_g2_needs_a_vegetation_return_over_2_m_inside_the_crown():
    import munich
    g = np.stack(np.meshgrid(np.arange(100, 104, 0.1), np.arange(200, 204, 0.1)), -1).reshape(-1, 2)     # a 4 m square crown
    ground = np.c_[np.random.default_rng(0).uniform(-3, 3, (50, 2)) + [102, 202], np.full(50, 10.0), np.full(50, 2)]
    for x, z, c, want in ((102, 13, 20, 1), (102, 11.9, 20, 0), (106, 13, 20, 0), (102, 13, 6, 0)):
        n, base = munich.g2(g, np.vstack([ground, [[x, 202, z, c]]]), np.array([102, 202]), 99.0)
        assert n == want and base == 10
    assert munich.g2(g, np.zeros((0, 4)), np.array([102, 202]), 99.0) == (0, 99.0)


def test_compressed_scans_are_unpacked_first(monkeypatch, tmp_path):
    import weiser_ground as wg
    b, data = io.BytesIO(), bytes(range(256)) * 200_000
    with zipfile.ZipFile(b, "w") as z:
        z.writestr("a.laz", data, zipfile.ZIP_DEFLATED)
        z.writestr("b.laz", data, zipfile.ZIP_STORED)
    b = b.getvalue()
    monkeypatch.setattr(wg, "Remote", lambda url, block=1 << 20, streams=1: Served(b, block))
    for i in zipfile.ZipFile(io.BytesIO(b)).infolist():
        f, copy = wg.scan("", i, tmp_path / "parts")
        assert f.read() == data and (copy is None) == (i.filename == "b.laz")


def test_gate_g1_finds_a_known_offset_both_ways(tmp_path):
    import registration as rg
    g, true = np.random.default_rng(1), np.array([0.52, -0.31])
    stems = g.uniform(0, 300, (120, 2))
    a = g.uniform(0, 2 * np.pi, (120, 6))
    hits = (stems[:, None] + true + 0.15 * np.stack([np.cos(a), np.sin(a)], -1) + g.normal(0, 0.05, (120, 6, 2)))[::2]    # half are hit
    H, n = rg.stem_density(stems, np.vstack([hits.reshape(-1, 2), g.uniform(-5, 305, (15000, 2))]))                    # and clutter
    assert np.allclose(rg.peak(H), true, atol=0.08) and n > 60
    ring = [(0, 0), (30, 4), (26, 24), (-3, 18), (0, 0)]
    xml = "".join("<bldg:WallSurface><gml:posList srsDimension='3'>%s</gml:posList></bldg:WallSurface>" % " ".join(
        f"{x} {y} {z}" for (x, y), z in ((p, 0), (q, 0), (q, 9), (p, 9), (p, 0))) for p, q in zip(ring, ring[1:]))
    (tmp_path / "t.gml").write_text(xml)
    W = rg.walls(tmp_path / "t.gml")
    assert len(W) == 4
    P = []
    for p, q in zip(ring[:2], ring[1:3]):                                           # the scanner saw two of the four sides
        t = g.uniform(0, 1, (40000, 1))
        P.append(np.c_[np.array(p) + t * np.subtract(q, p) - true + g.normal(0, 0.02, (40000, 2)), g.uniform(0, 9, 40000)])
    f = rg.fronts(np.vstack(P))
    assert np.allclose(rg.fit([(f, W, rg.wall_tree(W))]), true, atol=0.03)
    low = np.c_[g.uniform(0, 30, (500, 2)), g.uniform(0, 0.4, 500)]                  # a flat patch is not a front
    assert len(rg.fronts(low)) == 0


def test_ground_filter_finds_the_ground_and_keeps_the_points_in_order():
    import shutil

    import laspy
    if not shutil.which("pdal"):
        pytest.skip("PDAL is not installed")
    from weiser_classify import SMRF, ground
    assert SMRF == {"type": "filters.smrf", "cell": 1.0, "slope": 0.15, "scalar": 1.25, "threshold": 0.5, "window": 18.0,
                    "cut": 0.0, "returns": "last, only"}                # as entered in A0_DECISIONS.md before the first run
    r = np.random.default_rng(1)
    n = 20000
    x, y = r.uniform(0, 60, n), r.uniform(0, 60, n)
    crown = np.hypot(x - 30, y - 30) < 5
    up = crown & (r.random(n) < 0.7)
    z = 0.05 * x + np.where(up, r.uniform(8, 15, n), 0)
    h = laspy.LasHeader(point_format=6, version="1.4")
    h.scales, h.offsets = [0.001] * 3, [465000, 5428000, 0]
    a = laspy.LasData(h)
    a.x, a.y, a.z = x + 465000, y + 5428000, z
    a.return_number = a.number_of_returns = np.ones(n, np.uint8)
    g = ground(a)
    assert g[~up].mean() > 0.99 and not g[up].any()


def test_scan_ground_counts_points_kept_under_a_neighbour(tmp_path):
    at = {"a": (0.0, 0.0), "b": (2.0, 0.0), "c": (50.0, 0.0), "d": (90.0, 0.0)}
    xyz = np.array([[0.2, 0, 5.0], [1.5, 0, 1.0], [2.9, 0, 9.0], [50, 1, 3.0], [92.5, 0, 0.0]])     # the second lies nearer b
    np.savez(tmp_path / "P.npz", xyz=xyz, tree=[0, 1, 1, 2, 3], ids=["a", "b", "c", "d"])
    g = weiser.scan_ground(tmp_path / "P.npz", at)
    assert g["a"] == pytest.approx(np.percentile([5.0, 1.0], 1)) and g["b"] == pytest.approx(np.percentile([5.0, 1.0, 9.0], 1))
    assert g["c"] == 3.0 and g["d"] is None


def test_the_ground_check_takes_scans_of_stems_that_are_not_scored(tmp_path, monkeypatch):
    import laspy
    import weiser_ground_check as wc
    (tmp_path / "scans").mkdir()
    np.savez(tmp_path / "scans" / "P.npz", xyz=np.array([[0, 0, 1.0], [30, 0, 2.0]]), tree=[0, 1], ids=["a", "b"])
    (tmp_path / "s.csv").write_text("id,x,y,scored\na,0,0,1\nb,30,0,0\nc,60,0,0\n")
    h = laspy.LasHeader(point_format=6, version="1.4")
    h.scales = [0.001] * 3
    a = laspy.LasData(h)
    a.x, a.y, a.z, a.classification = [0.5, 0.0, 30.0], [0.0, 1.0, 0.0], [1.2, 9.0, 5.0], [2, 1, 2]
    (tmp_path / "clouds" / "LINZ-mid").mkdir(parents=True)
    a.write(tmp_path / "clouds" / "LINZ-mid" / "P_r0.laz")
    monkeypatch.setattr(sys, "argv", ["x", *(str(tmp_path / p) for p in ("clouds", "scans", "s.csv", "o.json"))])
    wc.main()
    d = json.loads((tmp_path / "o.json").read_text())
    assert d["stems"] == 1 and d["LINZ-mid"]["stem_replicates"] == 1 and d["LINZ-mid"]["median_m"] == 0.2


def test_a_munich_dbh_counts_only_near_its_models(tmp_path):
    import munich
    import scenes
    assert munich.DBH_FACTOR == 1.25
    ok = [(40, 40), (50, 40), (32, 40)]
    no = [(50.1, 40), (31.9, 40), (float("inf"), 40), (0, 40), (40, None), (None, 40), (float("nan"), 40)]
    assert all(munich.dbh_usable(*v) for v in ok) and not any(munich.dbh_usable(*v) for v in no)
    r = {"height_m": "9", "crown_base_m": "2", "dbh_cm": "513.8", "dbh_scored": "0", "wood_volume_5cm_m3": "1", "x": "1", "y": "2",
         "als_ground_z": "499.6", "base_z": "500", "project": "p"}
    e = scenes.munich_truth(r, None, (0, 0), by_elevation=True)
    assert e["height_m"] == pytest.approx(9.4) and e["crown_base_m"] == pytest.approx(2.4) and e["ground_z"] == 499.6
    assert scenes.munich_truth(r, None, (0, 0))["dbh_cm"] is None                    # kept for everything else
    assert scenes.munich_truth(r, None, (0, 0))["height_m"] == 9 and scenes.munich_truth(r, None, (0, 0), True)["dbh_cm"] == 513.8
    assert scenes.munich_truth({**r, "dbh_scored": "1"}, None, (0, 0))["dbh_cm"] == 513.8
    assert scenes.munich_truth({**r, "dbh_cm": ""}, None, (0, 0), True)["dbh_cm"] is None          # no value: in neither
    s = [{"folder": "munich/p", "bbox": [0, 0, 1, 1], "stems": [], "trees": {}}]
    a, b = (json.loads(scenes.write_cell(tmp_path, {"name": n}, s, t).read_text())["scenes"][0]["truth"]
            for n, t in (("m", "truth.json"), ("m_registered_dbh", "truth_registered_dbh.json")))
    assert a != b and (tmp_path / a).is_file() and (tmp_path / b).is_file()
