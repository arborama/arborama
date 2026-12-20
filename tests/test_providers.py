# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Providers and `arborama init`, offline: every network call is replaced by a stand-in."""
from __future__ import annotations

import io
import json
import tomllib
import zipfile
from pathlib import Path

import numpy as np
import pytest

from arborama import cli, config

BOX_NL = "4.8945,52.3537,4.89744,52.3555"


def _init(tmp_path, provider, *extra, bbox=BOX_NL):
    scene = tmp_path / provider
    cli.main(["init", str(scene), f"--bbox={bbox}", "--provider", provider, *extra])
    return scene, tomllib.loads((scene / "scene.toml").read_text())


@pytest.mark.parametrize("provider,dataset,veg,vcrs,ortho", [
    ("ahn", "AHN5", [], "EPSG:5709", "ahn"),
    ("uk_ea", "national_lidar_programme_point_cloud", [3, 4, 5], "EPSG:5701", "files"),
    ("denmark", None, [3, 4, 5], "EPSG:5799", "files"),
])
def test_init_writes_provider_defaults(tmp_path, provider, dataset, veg, vcrs, ortho):
    _, t = _init(tmp_path, provider)
    assert t["lidar"].get("dataset") == dataset
    assert t["lidar"]["vegetation_classes"] == veg and t["lidar"]["vertical_crs"] == vcrs
    assert t["ortho"]["provider"] == ortho
    assert t["render"]["when"] == "2027-07-20T13:00"          # northern summer, early afternoon


def test_init_usgs_utm_zone_timezone_and_auto(tmp_path):
    from pyproj import CRS
    _, t = _init(tmp_path, "usgs", bbox="-73.97019,40.7761,-73.96781,40.7779")
    assert t["crs"] == "EPSG:6347" and "18N" in CRS(t["crs"]).name
    assert t["timezone"] == "America/New_York"
    assert t["lidar"]["vegetation_classes"] == "auto" and t["lidar"]["vertical_crs"] == "EPSG:5703"
    assert "project" not in t["lidar"] and t["ortho"]["provider"] == "usgs"


def test_utm_zones_match_pyproj():
    from pyproj import CRS
    from arborama.providers.usgs import utm_nad83_2011
    for lon, zone in ((-122.4, 10), (-104.9, 13), (-73.97, 18), (-67.0, 19), (172.0, 59), (178.0, 60)):
        assert f"UTM zone {zone}N" in CRS(utm_nad83_2011(lon, 40)).name


def test_empty_strings_count_as_unset(tmp_path):
    scene, _ = _init(tmp_path, "uk_ea")
    sc = config.load(scene)
    assert "path" not in sc.ortho and "licence" not in sc.ortho         # the 'files' stub's blanks
    (scene / "scene.toml").write_text((scene / "scene.toml").read_text()
                                      .replace('dataset = "national_lidar_programme_point_cloud"', 'dataset = ""'))
    assert "dataset" not in config.load(scene).lidar


def test_ahn_empty_dataset_uses_ahn5(tmp_path, monkeypatch):
    import urllib.error
    from arborama.providers import ahn
    scene, _ = _init(tmp_path, "ahn")
    (scene / "scene.toml").write_text((scene / "scene.toml").read_text().replace('dataset = "AHN5"', 'dataset = ""'))
    urls = []

    def fake_download(url, dest, log=print):
        urls.append(url)
        raise urllib.error.HTTPError(url, 404, "none", {}, None)

    monkeypatch.setattr(ahn, "download", fake_download)
    src = ahn.AHN().lidar(config.load(scene), tmp_path / "raw", log=lambda *a: None)
    assert urls and all("/AHN5_KM/01_LAZ/AHN5_C_" in u for u in urls) and src.dataset == "AHN5"


def test_fetch_checks_before_downloading(tmp_path, capsys):
    scene, _ = _init(tmp_path, "uk_ea")
    with pytest.raises(SystemExit) as e:
        cli.main(["fetch", str(scene)])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert "[ortho] provider 'files' needs path, licence, attribution" in err
    assert not (scene / "raw").exists()                            # nothing downloaded


def test_denmark_without_key_stops_before_download(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("DATAFORDELER_API_KEY", raising=False)
    scene, _ = _init(tmp_path, "denmark")
    with pytest.raises(SystemExit):
        cli.main(["fetch", str(scene)])
    assert "DATAFORDELER_API_KEY" in capsys.readouterr().err


def test_linz_init_writes_stac_doi_and_datum(tmp_path, monkeypatch):
    from arborama.providers import linz
    monkeypatch.setattr(linz, "survey_info", lambda ds, bbox: {
        "doi": "10.5069/G9HH6H8T", "vertical_crs": "EPSG:7839", "vertical_name": "NZVD2016 height",
        "stac": "auckland/auckland-part-1_2024/dem_1m/2193"})
    _, t = _init(tmp_path, "linz", "--lidar", "NZ24_Auckland", "--ortho", "auckland/auckland_2024_0.075m/rgb/2193",
                 bbox="174.7721,-36.86035,174.7755,-36.85765")
    assert t["lidar"]["stac"] == "auckland/auckland-part-1_2024/dem_1m/2193"
    assert t["lidar"]["doi"] == "10.5069/G9HH6H8T" and t["lidar"]["vertical_crs"] == "EPSG:7839"
    assert t["ortho"]["collection"] == "auckland/auckland_2024_0.075m/rgb/2193"
    assert t["render"]["when"] == "2027-01-20T13:00"          # southern summer


def test_linz_init_offline_warns_about_the_licensor(tmp_path, monkeypatch, capsys):
    from arborama.providers import linz

    def offline(ds, bbox):
        raise OSError("no network")

    monkeypatch.setattr(linz, "survey_info", offline)
    _, t = _init(tmp_path, "linz", "--lidar", "NZ24_Auckland", bbox="174.7721,-36.86035,174.7755,-36.85765")
    assert "stac" not in t["lidar"] and t["lidar"]["vertical_crs"] == "EPSG:7839"
    assert "stac" in capsys.readouterr().err


def test_linz_init_stac_option_wins(tmp_path, monkeypatch):
    from arborama.providers import linz
    monkeypatch.setattr(linz, "survey_info", lambda ds, bbox: {"stac": "a/b_2020/dem_1m/2193"})
    _, t = _init(tmp_path, "linz", "--lidar", "NZ20_X", "--stac", "x/y_2019/dem_1m/2193",
                 bbox="174.7721,-36.86035,174.7755,-36.85765")
    assert t["lidar"]["stac"] == "x/y_2019/dem_1m/2193"


def test_linz_stac_choice_by_years_and_tiles(monkeypatch):
    from arborama.providers import linz
    cat = {"links": [{"rel": "child", "href": "./auckland/auckland-part-1_2024/dem_1m/2193/collection.json"},
                     {"rel": "child", "href": "./auckland/auckland-part-2_2024/dem_1m/2193/collection.json"},
                     {"rel": "child", "href": "./auckland/auckland-north_2016-2018/dem_1m/2193/collection.json"},
                     {"rel": "child", "href": "./auckland/auckland-part-1_2024/dsm_1m/2193/collection.json"}]}
    here = "_10000_".join(linz.tiles_for_bbox(1757000, 5918000, 1757001, 5918001, 10000)[0])
    cols = {"auckland/auckland-part-1_2024/dem_1m/2193": {"title": "Auckland Part 1 LiDAR 1m DEM (2024)",
                                                           "links": [{"rel": "item", "href": f"./{here}.json"}]},
            "auckland/auckland-part-2_2024/dem_1m/2193": {"title": "Auckland Part 2 LiDAR 1m DEM (2024)",
                                                           "links": [{"rel": "item", "href": "./AZ31_10000_0101.json"}]},
            "auckland/auckland-north_2016-2018/dem_1m/2193": {"title": "x", "links": []}}

    def fake_json(url, timeout=120):
        if url.endswith("/catalog.json"):
            return cat
        if "otCatalog" in url:
            return {"Datasets": [{"Dataset": {"alternateName": "NZ24_Auckland", "name": "Auckland Part 1, New Zealand 2024",
                                              "url": "https://doi.org/10.5069/G9HH6H8T",
                                              "temporalCoverage": "2024-04-30 / 2024-06-27",
                                              "spatialCoverage": {"additionalProperty": [
                                                  {"name": "EPSG (Vertical)", "value": "7839"}]}}}]}
        return cols[url.split(".com/", 1)[1].rsplit("/collection.json", 1)[0]]

    monkeypatch.setattr(linz, "http_json", fake_json)
    from pyproj import Transformer
    lon, lat = Transformer.from_crs("EPSG:2193", "EPSG:4326", always_xy=True).transform(1757000, 5918000)
    info = linz.survey_info("NZ24_Auckland", (lon - 0.001, lat - 0.001, lon + 0.001, lat + 0.001))
    assert info["stac"] == "auckland/auckland-part-1_2024/dem_1m/2193"
    assert info["doi"] == "10.5069/G9HH6H8T" and info["vertical_crs"] == "EPSG:7839"


def test_find_lists_linz_datasets(monkeypatch, capsys):
    from arborama.providers import linz
    monkeypatch.setattr(linz, "find", lambda bbox: {
        "surveys": [{"dataset": "NZ24_Auckland", "title": "Auckland Part 1, New Zealand 2024",
                     "dates": ["2024-04-30", "2024-06-27"], "doi": "10.5069/G9HH6H8T", "vertical_epsg": "7839"}],
        "elevation": [{"path": "auckland/auckland-part-1_2024/dem_1m/2193", "title": "Auckland Part 1 LiDAR 1m DEM"}],
        "photos": [{"path": "auckland/auckland_2024_0.075m/rgb/2193", "title": "Auckland 0.075m Urban Aerial Photos"}]})
    cli.main(["find", "--bbox=174.7721,-36.86035,174.7755,-36.85765"])
    out = capsys.readouterr().out
    for s in ("NZ24_Auckland", "10.5069/G9HH6H8T", "EPSG:7839", "auckland/auckland-part-1_2024/dem_1m/2193",
              "auckland/auckland_2024_0.075m/rgb/2193"):
        assert s in out


def test_linz_fetch_warns_without_stac_and_credits_say_so(tmp_path, monkeypatch, capsys):
    from arborama.providers import linz
    sc = config.Scene(root=tmp_path, name="s", title="s", bbox=(174.7721, -36.86035, 174.7755, -36.85765),
                      bbox_crs="EPSG:4326", crs="EPSG:2193", timezone="Pacific/Auckland",
                      lidar={"provider": "linz", "dataset": "NZ24_Auckland"}, ortho={})
    box = sc.bbox_working()
    sheet = linz.sheet_of(box[0], box[1])
    name = f"CL2_{sheet}_2024_1000_0101.laz"
    monkeypatch.setattr(linz, "_list_bucket", lambda base, prefix: [{"key": f"NZ24_Auckland/{name}", "size": 1}]
                        if "CL2" in prefix else [])
    monkeypatch.setattr(linz, "tile_bounds", lambda n: box)
    monkeypatch.setattr(linz, "download", lambda url, dest, size=None, log=print: {"file": Path(dest).name})

    def no_info(ds, bbox):
        raise OSError("offline")

    monkeypatch.setattr(linz, "survey_info", no_info)
    logs = []
    src = linz.LINZ().lidar(sc, tmp_path / "raw", log=logs.append)
    assert any("licensor" in m for m in logs) and "licensor not named" in src.notes
    from arborama import outputs
    from arborama.providers import write_sources
    write_sources(sc.path("sources.json"), [src])
    assert any("stac" in w for w in outputs.credit_warnings(sc))


def test_usgs_newest_project_unless_named():
    from arborama.providers import usgs

    def item(proj, tile, pub):
        return {"title": f"USGS Lidar Point Cloud {proj} {tile}", "publicationDate": pub,
                "downloadURL": f"https://x.example/LPC/Projects/{proj}/LAZ/USGS_LPC_{proj}_{tile}.laz"}

    items = [item("NY_Old_2014", "a", "2015-04-14"), item("NY_Old_2014", "b", "2015-04-14"),
             item("NY_New_2021", "a", "2022-06-01")]
    proj, chosen, names = usgs.choose_project(items)
    assert proj == "NY_New_2021" and len(chosen) == 1 and names == ["NY_New_2021", "NY_Old_2014"]
    proj, chosen, _ = usgs.choose_project(items, "Old_2014")
    assert proj == "NY_Old_2014" and len(chosen) == 2
    with pytest.raises(RuntimeError, match="NY_New_2021"):
        usgs.choose_project(items, "Nowhere")


def test_naip_groups_newest_year_first():
    from arborama.providers.usgs import naip_groups
    f = [{"id": "ny_a_2022", "properties": {"naip:year": "2022", "naip:state": "ny", "datetime": "2022-07-19"}},
         {"id": "nj_a_2025", "properties": {"naip:year": "2025", "naip:state": "nj", "datetime": "2025-07-04"}},
         {"id": "ny_a_2024", "properties": {"naip:year": "2024", "naip:state": "ny", "datetime": "2024-09-13"}}]
    assert [k for k, _ in naip_groups(f)] == [("2025", "nj"), ("2024", "ny"), ("2022", "ny")]
    assert [k for k, _ in naip_groups(f, "2024")] == [("2024", "ny")]


def _cog(path, crs="EPSG:26918", x0=586000.0, y0=4515000.0, n=400, cell=1.0, blank_left=False):
    import rasterio
    from rasterio.transform import from_origin
    a = np.full((4, n, n), 90, np.uint8)
    if blank_left:
        a[:, :, : n // 2] = 0
    with rasterio.open(path, "w", driver="GTiff", width=n, height=n, count=4, dtype="uint8", crs=crs,
                       transform=from_origin(x0, y0, cell, cell), tiled=True) as d:
        d.write(a)
    return path


def test_naip_window_read_and_coverage(tmp_path):
    from arborama.providers import usgs
    src = _cog(tmp_path / "big.tif")
    box = (586100.0, 4514700.0, 586200.0, 4514800.0)
    rec = usgs.read_window(str(src), "EPSG:26918", box, tmp_path / "out" / "crop.tif", log=lambda *a: None)
    import rasterio
    with rasterio.open(tmp_path / "out" / "crop.tif") as d:
        assert d.count == 3 and d.width == 100 and d.height == 100        # RGB only, the window only
        assert d.bounds.left == 586100 and d.bounds.top == 4514800
    assert rec["file"] == "crop.tif" and not rec["cached"]
    assert usgs.read_window(str(src), "EPSG:26918", box, tmp_path / "out" / "crop.tif")["cached"]
    assert usgs.coverage([tmp_path / "out" / "crop.tif"], "EPSG:26918", box) == 1.0
    half = _cog(tmp_path / "half.tif", blank_left=True)
    whole = (586000.0, 4514600.0, 586400.0, 4515000.0)
    assert 0.4 < usgs.coverage([half], "EPSG:26918", whole) < 0.6


def test_usgs_ortho_uses_planetary_computer(tmp_path, monkeypatch):
    from arborama.providers import usgs
    real_read = usgs.read_window
    big = _cog(tmp_path / "naip.tif", x0=586000.0, y0=4515000.0, n=1500)
    feats = [{"id": "ny_m_1_2024", "properties": {"naip:year": "2024", "naip:state": "ny", "datetime": "2024-09-13"},
              "assets": {"image": {"href": "https://naip.example/ny_m_1_2024.tif"}}}]
    calls = {}

    def fake_post(url, body):
        calls["search"] = (url, body)
        return {"features": feats}

    def fake_read(src, crs, box, out, log=print):
        calls["signed"] = src                      # the signed URL; read the local stand-in instead
        return real_read(str(big), crs, box, out, log=log)

    monkeypatch.setattr(usgs, "_post_json", fake_post)
    monkeypatch.setattr(usgs, "http_get", lambda url, **kw: json.dumps({"token": "sig=secret"}).encode())
    monkeypatch.setattr(usgs, "read_window", fake_read)
    sc = config.Scene(root=tmp_path, name="s", title="s", bbox=(586300, 4513900, 586500, 4514100),
                      bbox_crs="EPSG:26918", crs="EPSG:26918", timezone="America/New_York",
                      lidar={}, ortho={"provider": "usgs"})
    src = usgs.USGS().ortho(sc, tmp_path / "raw", log=lambda *a: None)
    assert calls["search"][1]["collections"] == ["naip"]
    assert calls["signed"] == "https://naip.example/ny_m_1_2024.tif?sig=secret"
    assert src.dataset == "NAIP 2024" and "Planetary Computer" in src.attribution
    assert all("secret" not in json.dumps(f) for f in src.files)        # the token never reaches sources.json


def test_uk_ea_streams_deletes_zip_and_credits_year(tmp_path, monkeypatch):
    from arborama.providers import uk_ea
    las = io.BytesIO()
    import laspy
    h = laspy.LasHeader(point_format=6, version="1.4")
    d = laspy.LasData(h)
    d.x, d.y, d.z = np.array([1.0, 2.0]), np.array([1.0, 2.0]), np.array([1.0, 2.0])
    d.write(las)
    calls = []

    def fake_download(url, dest, log=print):
        calls.append(url)
        with zipfile.ZipFile(dest, "w") as z:
            z.writestr("TL4555_P_12345_20230213/TL4555_P_12345_20230213.laz", las.getvalue())
        return {"file": Path(dest).name, "url": url, "bytes": Path(dest).stat().st_size}

    res = [{"product": {"id": "national_lidar_programme_point_cloud", "label": "National LIDAR Programme Point Cloud"},
            "tile": {"id": "TL4555"}, "year": {"id": y}, "label": f"TL4555_{y}", "uri": f"https://x.example/{y}.zip"}
           for y in ("2019", "2023")] + [{"product": {"id": "lidar_composite_dtm"}, "tile": {"id": "TL4555"},
                                          "year": {"id": "2022"}, "label": "dtm", "uri": "https://x.example/dtm.zip"}]
    monkeypatch.setattr(uk_ea.UKEA, "search", lambda self, bbox: res)
    monkeypatch.setattr(uk_ea, "download", fake_download)
    scene, _ = _init(tmp_path, "uk_ea", bbox="0.1235,52.2050,0.12643,52.2068")
    sc = config.load(scene)
    dest = tmp_path / "raw"
    dest.mkdir()
    src = uk_ea.UKEA().lidar(sc, dest, log=lambda *a: None)
    assert calls == ["https://x.example/2023.zip"]                         # the newest survey only
    assert (dest / "TL4555_P_12345_20230213.laz").exists() and not (dest / "TL4555_2023.zip").exists()
    assert "2023" in src.attribution and "National LIDAR Programme" in src.attribution
    uk_ea.UKEA().lidar(sc, dest, log=lambda *a: None)
    assert len(calls) == 1                                                 # the LAZ is reused, no new download


def test_linz_coarse_tile_names_parse():
    from arborama.providers import linz
    for scale in (2000, 5000, 10000):
        for sheet, tid in linz.tiles_for_bbox(1757000, 5918000, 1757001, 5918001, scale):
            assert len(tid) == 4
            b = linz.tile_bounds(f"{sheet}_{scale}_{tid}.json")
            assert b and b[0] <= 1757000 <= b[2] and b[1] <= 5918000 <= b[3]
