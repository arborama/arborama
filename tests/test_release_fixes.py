# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Heights on the globe, credits in the exports, vegetation defaults, LAZ coordinate systems, tangents, clamped
allometry draws and the render time (the fixes in 0.1.1)."""
from __future__ import annotations

import dataclasses
import io
import json
import math
import sys
from pathlib import Path

import numpy as np
import pytest

from arborama import cli, config


def _with(scene, **lidar):
    return dataclasses.replace(scene, lidar={**scene.lidar, **lidar})


# ------------------------------------------------------------------ geoid and exports

def test_network_switched_on_through_pyproj(monkeypatch):
    import pyproj.network
    from arborama import export
    seen = []
    monkeypatch.setattr(pyproj.network, "set_network_enabled", lambda on=True: seen.append(on))
    monkeypatch.delenv("PROJ_NETWORK", raising=False)
    export._network_on()
    assert seen == [True]
    monkeypatch.setenv("PROJ_NETWORK", "OFF")
    export._network_on()
    assert seen == [True]                      # PROJ_NETWORK=OFF is respected


def test_no_geoid_grid_means_no_tileset(synthetic_scene, monkeypatch):
    import pyproj
    import pyproj.network
    from arborama import export
    grid = "nz_linz_nzgeoid2016.tif"
    if any((Path(d) / grid).exists() for d in (pyproj.datadir.get_data_dir(), pyproj.datadir.get_user_data_dir())):
        pytest.skip("the geoid grid is installed locally")
    monkeypatch.setenv("PROJ_NETWORK", "OFF")
    was = pyproj.network.is_network_enabled()
    pyproj.network.set_network_enabled(False)
    try:
        with pytest.raises(export.GeoidError):
            export.to_ellipsoid("EPSG:2193", "EPSG:7839", 1_750_000, 5_430_000, 20.0)
    finally:
        pyproj.network.set_network_enabled(was)


def test_export_refuses_when_geoid_fails(synthetic_scene, monkeypatch, capsys):
    from arborama import export

    def fail(*a, **kw):
        raise export.GeoidError("PROJ could not take EPSG:7839 heights to the ellipsoid")

    monkeypatch.setattr(export, "to_ellipsoid", fail)
    sc = _with(synthetic_scene, vertical_crs="EPSG:7839")
    ts = sc.path("out", "tileset.json")
    ts.unlink(missing_ok=True)
    with pytest.raises(export.GeoidError, match="No tileset written"):
        export.export_3dtiles(sc, log=lambda *a: None)
    assert not ts.exists()


def test_export_warns_without_vertical_datum(synthetic_scene):
    from arborama import export
    logs = []
    export.export_3dtiles(synthetic_scene, log=logs.append)       # files provider, no vertical_crs
    assert any("no vertical datum" in m for m in logs)


def test_vertical_datum_defaults_per_provider(synthetic_scene):
    from arborama import export
    assert export.vertical_crs(synthetic_scene) is None
    for prov, v in (("linz", "EPSG:7839"), ("ahn", "EPSG:5709"), ("uk_ea", "EPSG:5701"), ("usgs", "EPSG:5703")):
        assert export.vertical_crs(_with(synthetic_scene, provider=prov)) == v
    assert export.vertical_crs(_with(synthetic_scene, provider="ahn", vertical_crs="EPSG:9999")) == "EPSG:9999"


def test_tileset_credits_textures_and_grid(synthetic_scene, monkeypatch):
    from arborama import export
    grids = [{"name": "nz_linz_nzgeoid2016.tif", "url": "https://cdn.proj.org/nz_linz_nzgeoid2016.tif",
              "open_license": True}]
    monkeypatch.setattr(export, "to_ellipsoid", lambda crs, v, x, y, z: (174.0, -41.0, z + 13.0, grids))
    p = export.export_3dtiles(_with(synthetic_scene, vertical_crs="EPSG:7839"), log=lambda *a: None)
    ex = json.loads(p.read_text())["asset"]["extras"]
    roles = [s["role"] for s in ex["sources"]]
    assert roles[:2] == ["lidar", "ortho"] and "datum_grid" in roles
    g = next(s for s in ex["sources"] if s["role"] == "datum_grid")
    assert "Land Information New Zealand" in g["attribution"] and g["licence"] == "CC BY 4.0"
    m = json.loads(synthetic_scene.path("out", "manifest.json").read_text())
    assert ex["textures"] == m["textures"] and ex["textures"]
    assert ex["frame"]["geoid_applied"] and ex["frame"]["ellipsoidal_m"] == m["origin"][2] + 13.0


def test_cityjson_translate_extension_and_credits(synthetic_scene):
    from arborama import export
    p = export.export_cityjson(synthetic_scene, log=lambda *a: None)
    d = json.loads(p.read_text())
    V = np.array(d["vertices"])
    tr = np.array(d["transform"]["translate"])
    assert V.min() >= 0 and V.max() < 2 ** 31 and tr[0] > 1_700_000     # translate is the data's lower corner
    assert np.allclose(V.min(0) * 0.01 + tr, d["metadata"]["geographicalExtent"][:3], atol=0.011)
    assert d["extensions"]["Arborama"]["url"].endswith("schemas/arborama.ext.json")
    ext = json.loads((Path(__file__).resolve().parents[1] / "schemas" / "arborama.ext.json").read_text())
    assert ext["type"] == "CityJSONExtension" and "+arborama" in ext["extraRootProperties"]
    assert d["+arborama"]["textures"] and d["+arborama"]["sources"]
    for k in ext["extraRootProperties"]["+arborama"]["required"]:
        assert k in d["+arborama"]


# ------------------------------------------------------------------ vegetation

def test_top_owner_empty_input():
    from arborama import lidar
    g = lidar.top_owner(np.zeros(0), np.zeros(0), np.zeros(0), np.zeros(0, np.int32), (0, 0, 3, 3), 0.3)
    assert g.shape == (10, 10) and (g == -1).all()


def test_vegetation_classes_from_provider(synthetic_scene):
    from arborama import build
    assert build.vegetation_classes(synthetic_scene) == (3, 4, 5)
    assert build.vegetation_classes(_with(synthetic_scene, provider="ahn")) == ()
    assert build.vegetation_classes(_with(synthetic_scene, provider="usgs")) == "auto"
    assert build.vegetation_classes(_with(synthetic_scene, provider="ahn", vegetation_classes=[4, 5])) == (4, 5)
    with pytest.raises(ValueError):
        build.vegetation_classes(_with(synthetic_scene, vegetation_classes="most"))


def _ground_and_unclassified(path, crs=2193, x0=1_750_000.0, y0=5_430_000.0, user_crs_name=None):
    import laspy
    rng = np.random.default_rng(3)
    n, m = 40_000, 6_000
    x = np.r_[x0 + rng.random(n) * 80, x0 + 30 + rng.random(m) * 6]
    y = np.r_[y0 + rng.random(n) * 80, y0 + 30 + rng.random(m) * 6]
    z = np.r_[np.full(n, 10.0), 12 + rng.random(m) * 8]
    cls = np.r_[np.full(n, 2), np.ones(m)].astype(np.uint8)
    nr = np.r_[np.ones(n), rng.integers(1, 4, m)].astype(np.uint8)
    h = laspy.LasHeader(point_format=6, version="1.4")
    h.scales, h.offsets = [0.001] * 3, [x0, y0, 0]
    if user_crs_name:
        from laspy.vlrs.known import GeoAsciiParamsVlr
        v = GeoAsciiParamsVlr()
        v.strings = [f"{user_crs_name}|NAVD88 - Geoid12A (Meters)|"]
        h.vlrs.append(v)
    elif crs:
        from pyproj import CRS
        h.add_crs(CRS.from_epsg(crs))
    d = laspy.LasData(h)
    d.x, d.y, d.z = x, y, z
    d.classification, d.number_of_returns = cls, nr
    d.return_number = np.minimum(nr, 1).astype(np.uint8)
    d.write(str(path))


def _files_scene(tmp_path, lidar_extra="", crs="EPSG:2193", bbox=(1_750_010, 5_430_010, 1_750_070, 5_430_070)):
    s = tmp_path / "scene"
    s.mkdir()
    (s / "scene.toml").write_text(f'''name = "t"
bbox = [{", ".join(map(str, bbox))}]
bbox_crs = "{crs}"
crs = "{crs}"

[lidar]
provider = "files"
path = "{tmp_path / 'laz'}"
licence = "CC0 1.0"
attribution = "test data"
{lidar_extra}
''')
    return s


def test_no_vegetation_class_gives_a_clear_error(tmp_path, capsys):
    (tmp_path / "laz").mkdir()
    _ground_and_unclassified(tmp_path / "laz" / "a.laz")
    s = _files_scene(tmp_path)
    cli.main(["fetch", str(s)])
    with pytest.raises(SystemExit):
        cli.main(["build", str(s), "--stage", "surfaces"])
    err = capsys.readouterr().err
    assert "no vegetation returns" in err and "vegetation_classes = []" in err and "Traceback" not in err


def test_auto_vegetation_falls_back_to_the_rule(tmp_path):
    from arborama import build
    (tmp_path / "laz").mkdir()
    _ground_and_unclassified(tmp_path / "laz" / "a.laz")
    s = _files_scene(tmp_path, 'vegetation_classes = "auto"')
    cli.main(["fetch", str(s)])
    sc = config.load(s)
    build.stage_surfaces(sc, log=lambda *a: None)
    g = json.loads(sc.path("work", "grid.json").read_text())
    assert g["veg_returns"] > 1000 and "Arborama's rule" in g["vegetation"]


def test_laz_crs_from_geoascii_name(tmp_path):
    from arborama import lidar
    (tmp_path / "laz").mkdir()
    _ground_and_unclassified(tmp_path / "laz" / "a.laz", crs=None, x0=586_500.0, y0=4_513_500.0,
                             user_crs_name="NAD_1983_2011_UTM_Zone_18N")
    (p, b, tr), = lidar.laz_files(tmp_path / "laz", "EPSG:5070")
    assert tr is not None and 1_800_000 < b[0] < 1_900_000         # reprojected to Conus Albers


def test_laz_without_crs_outside_box_stops_clearly(tmp_path):
    from arborama import lidar
    (tmp_path / "laz").mkdir()
    _ground_and_unclassified(tmp_path / "laz" / "a.laz", crs=None, x0=586_500.0, y0=4_513_500.0)
    with pytest.raises(ValueError, match=r"a\.laz.*\[lidar\] crs"):
        lidar.laz_files(tmp_path / "laz", "EPSG:5070", box=(1_827_000, 2_185_000, 1_828_000, 2_186_000))
    (p, b, tr), = lidar.laz_files(tmp_path / "laz", "EPSG:5070", source_crs="EPSG:6347")
    assert tr is not None and 1_800_000 < b[0] < 1_900_000


# ------------------------------------------------------------------ tangents

def _tangent_glb(tmp_path):
    from arborama.trees import gltf
    rng = np.random.default_rng(1)
    # a cylinder with u around and v up, so the tangent runs around it
    k, r = 24, 0.5
    a = np.repeat(np.linspace(0, 2 * np.pi, k, endpoint=False), 2)
    zz = np.tile([0.0, 3.0], k)
    V = np.c_[r * np.cos(a), r * np.sin(a), zz]
    N = np.c_[np.cos(a), np.sin(a), np.zeros(len(a))]
    U = np.c_[np.repeat(np.arange(k) / k, 2) * 4, zz / 3]
    F = []
    for i in range(k - 1):
        b = 2 * i
        F += [[b, b + 2, b + 1], [b + 1, b + 2, b + 3]]
    g = gltf.GLB()
    nt = g.image(np.full((8, 8, 3), 128, np.uint8), "n")
    m = g.material("bark", None, normal_tex=nt)
    plain = g.material("plain", None)
    me = g.mesh("wood", gltf.to_gltf(V), gltf.to_gltf(N), U.astype(np.float32), np.array(F, np.uint32), m)
    me2 = g.mesh("other", gltf.to_gltf(V), gltf.to_gltf(N), U.astype(np.float32), np.array(F, np.uint32), plain)
    g.save(str(tmp_path / "t.glb"), [g.node("w", me), g.node("o", me2)])
    return tmp_path / "t.glb", gltf.to_gltf(N), rng


def test_normal_mapped_meshes_have_tangents(tmp_path):
    from arborama.trees import glbpack
    f, N, _ = _tangent_glb(tmp_path)
    d, b = glbpack._read(str(f))
    at = d["meshes"][0]["primitives"][0]["attributes"]
    assert "TANGENT" not in d["meshes"][1]["primitives"][0]["attributes"]     # no normal map, no tangents
    T = glbpack._accessor(d, b, at["TANGENT"])
    assert T.shape == (len(N), 4) and np.allclose(np.linalg.norm(T[:, :3], axis=1), 1, atol=1e-5)
    assert set(np.unique(T[:, 3])) <= {-1.0, 1.0}
    assert np.abs((T[:, :3] * N).sum(1)).max() < 1e-5                           # orthogonal to the normal
    glbpack.pack(str(f), str(tmp_path / "p.glb"))
    d2, b2 = glbpack._read(str(tmp_path / "p.glb"))
    T2 = glbpack._accessor(d2, b2, d2["meshes"][0]["primitives"][0]["attributes"]["TANGENT"])
    s = np.array(d2["nodes"][0]["scale"])
    back = T2[:, :3] * s                                                        # as a viewer sees it
    back /= np.linalg.norm(back, axis=1, keepdims=True)
    assert np.allclose(back, T[:, :3], atol=1e-4) and np.array_equal(T2[:, 3], T[:, 3])


def test_tree_lod0_wood_has_tangents(synthetic_scene):
    from arborama.trees import glbpack
    d = next(synthetic_scene.path("out", "trees", "x").parent.iterdir())
    doc, _ = glbpack._read(str(d / "lod0.glb"))
    for mesh in doc["meshes"]:
        for p in mesh["primitives"]:
            if "normalTexture" in doc["materials"][p["material"]]:
                assert "TANGENT" in p["attributes"], mesh["name"]


# ------------------------------------------------------------------ allometry clamps

def _tree_inputs(scene):
    from arborama import build, library
    from arborama.trees import allometry
    w = scene.path("work", "x").parent
    c = json.loads((w / "crowns.json").read_text())["crowns"][0]
    xyz = np.load(w / "crown_xyz.npy")
    st = np.load(w / "crown_starts.npy")
    lib = library.load()
    c["atlas"] = library.atlas_for(lib, None, c["form"], c["key"])
    return c, np.asarray(xyz[st[c["id"]]:st[c["id"] + 1]], float), allometry.params("global"), \
        build.scene_sources(scene), lib


def test_make_spec_keeps_an_allometric_dbh_and_limits_a_recorded_one(synthetic_scene, monkeypatch):
    """An allometric stem diameter is built as estimated (no 5 cm to 3 m hold); a recorded one outside that range is
    taken as a recording error: the stem is built at the limit, the record stays the value, the evidence says so."""
    from arborama.trees import allometry, procedural
    c, P, allom, sources, _ = _tree_inputs(synthetic_scene)
    monkeypatch.setattr(allometry, "dbh_cm", lambda *a, **kw: 500.0)
    spec = procedural.make_spec(c, P, None, allom, sources=sources)
    assert spec.dbh == 5.0 and spec.estimates["dbh"] == 5.0 and "built_value" not in spec.basis["dbh"]
    spec = procedural.make_spec(c, P, {"dbh_cm": 500.0}, allom, sources=sources)
    assert spec.dbh == 3.0 and spec.basis["dbh"]["value"] == 5.0 and spec.basis["dbh"]["built_value"] == 3.0
    assert "recording error" in spec.basis["dbh"]["built_limit"]


def test_uncertainty_does_not_truncate_large_draws(synthetic_scene, monkeypatch):
    from arborama import uncertainty
    from arborama.trees import allometry
    c, P, allom, sources, lib = _tree_inputs(synthetic_scene)
    monkeypatch.setattr(allometry, "dbh_cm", lambda *a, **kw: 100.0)

    class Rng:                                   # a draw in the allometry's upper tail: 1 m x exp(1.2) = 3.32 m
        def normal(self, mu, sd):
            return 1.2

        def uniform(self, a, b):
            return (a + b) / 2

    r = uncertainty.member(c, P, allom, sources, None, lib, 0, Rng())
    assert "dbh_clamped" not in r and r["dbh_cm"] == pytest.approx(100 * math.exp(1.2), abs=0.06)


# ------------------------------------------------------------------ render time and output

def test_default_render_time_by_hemisphere(synthetic_scene):
    assert config.default_when(-41) == "2027-01-20T13:00" and config.default_when(52) == "2027-07-20T13:00"
    assert config.render_when(synthetic_scene) == "2027-01-20T13:00"       # no [render] in the test scene
    sc = dataclasses.replace(synthetic_scene, raw={**synthetic_scene.raw, "render": {"when": "2027-03-01T09:00"}})
    assert config.render_when(sc) == "2027-03-01T09:00"
    m = json.loads(synthetic_scene.path("out", "manifest.json").read_text())
    assert m["render_when"] == "2027-01-20T13:00"
    app = (Path(__file__).resolve().parents[1] / "viewer" / "app.mjs").read_text()
    assert "M.render_when" in app and "'2027-01-20T16:30'" not in app


def test_cli_output_is_line_buffered(tmp_path, monkeypatch):
    out = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
    monkeypatch.setattr(sys, "stdout", out)
    cli.main(["init", str(tmp_path / "s"), "--bbox=4.89,52.35,4.90,52.36", "--provider", "ahn"])
    assert out.line_buffering


def test_runtime_errors_are_one_line(tmp_path, capsys):
    s = _files_scene(tmp_path)
    (tmp_path / "laz").mkdir()
    with pytest.raises(SystemExit) as e:
        cli.main(["build", str(s), "--stage", "surfaces"])
    assert e.value.code == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and "no LiDAR files" in err[0]
