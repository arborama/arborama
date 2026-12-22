# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""Leaf and bark library.

Two kinds of texture, both free to redistribute:
  * photo textures from CC0 libraries (ambientCG leaf sets, Poly Haven bark), downloaded and cut into Arborama's
    atlas layout by `arborama library fetch`; every record keeps its source URL, author and licence, and the
    credits list every texture a build used;
  * drawn textures (arborama.trees.drawn_atlas), made by code at first use, released with Arborama under CC0.
    They are the fallback when no photo texture is installed, so a build never needs a download beyond the
    scene's own data.

The catalogue is library/library.json in the repository (CC0). Built atlases go to the cache folder
($ARBORAMA_LIBRARY, default ~/.cache/arborama/library), never into git.
"""
from __future__ import annotations

import json
import os
import uuid
from pathlib import Path

import numpy as np

from .config import REPO, repo_folder

REPO_LIBRARY = REPO / "library"
DEFAULT_GREEN = {"broadleaf": (0.32, 0.42, 0.20), "conifer": (0.24, 0.33, 0.17)}


def cache_dir() -> Path:
    d = Path(os.environ.get("ARBORAMA_LIBRARY") or Path.home() / ".cache" / "arborama" / "library")
    d.mkdir(parents=True, exist_ok=True)
    return d


def load() -> dict:
    p = repo_folder(REPO_LIBRARY) / "library.json"
    lib = json.loads(p.read_text()) if p.exists() else {"version": "none", "leaves": [], "bark": []}
    built = cache_dir() / "built.json"
    lib["built"] = json.loads(built.read_text()) if built.exists() else {}
    return lib


def _drawn(kind: str, colour) -> dict:
    from PIL import Image
    from .trees import drawn_atlas
    p = cache_dir() / f"drawn_{kind}.png"
    if not p.exists():
        a = drawn_atlas.draw_atlas(kind, colour, seed=7)
        # Different scenes can initialise the same atlas concurrently: each writes a file of its own name. (A
        # NamedTemporaryFile would leave the atlas readable by its owner only.)
        tmp = p.with_name(f"{p.stem}.{uuid.uuid4().hex}.partial.png")
        try:
            Image.fromarray(a).save(tmp, optimize=True)
            os.replace(tmp, p)
        finally:
            tmp.unlink(missing_ok=True)
    return {"path": str(p), "id": f"drawn_{kind}", "texture_evidence": "guessed", "colour_evidence": "guessed",
            "basis": f"drawn {drawn_atlas.TYPES[kind]['label']} leaf texture (Arborama, CC0)",
            "licence": "CC0-1.0", "source": "Arborama drawn_atlas"}


def atlas_for(lib: dict, genus: str | None, form: str, key: str | None = None) -> dict:
    """The leaf atlas for a tree: a built photo atlas for its growth form when installed, else a drawn one."""
    want = "conifer" if form in ("conifer", "kauri") else "broadleaf"
    cands = [rec for rec in lib.get("leaves", []) if want in rec.get("forms", [])
             and (lib.get("built", {}).get(rec["id"]) or {}).get("path")
             and Path(lib["built"][rec["id"]]["path"]).exists()]
    if cands:
        # no species is known: the atlas is picked by a hash of the tree's key (stable), and labelled guessed
        import zlib
        rec = cands[zlib.crc32((key or "").encode()) % len(cands)]
        b = lib["built"][rec["id"]]
        if True:
            return {"path": b["path"], "id": rec["id"], "texture_evidence": "guessed",
                    "colour_evidence": "guessed",
                    "basis": f"{rec['title']} ({rec['source']}, {rec['licence']}), not this tree's own leaves",
                    "licence": rec["licence"], "source": rec["url"]}
    from .trees import drawn_atlas
    kind = (drawn_atlas.genus_type(genus) or "needle_pine") if want == "conifer" else "broadleaf"
    return _drawn(kind, DEFAULT_GREEN[want])


def bark_for(lib: dict, genus: str | None, form: str, seed: int = 0):
    """(albedo, normal, info) for a tree: a built CC0 photo bark for its form when installed, else procedural."""
    from PIL import Image
    want = "conifer" if form in ("conifer", "kauri") else "broadleaf"
    for rec in lib.get("bark", []):
        b = lib.get("built", {}).get(rec["id"])
        if b and want in rec.get("forms", []) and Path(b["path"]).exists():
            alb = np.asarray(Image.open(b["path"]).convert("RGB"))
            nrm = np.asarray(Image.open(b["normal"]).convert("RGB")) if b.get("normal") else None
            return alb, nrm, {"source": rec["url"], "licence": rec["licence"], "id": rec["id"], "evidence": "guessed",
                              "basis": f"{rec['title']} ({rec['source']}, {rec['licence']}), not this tree's bark",
                              "aspect_h_over_w": round(alb.shape[0] / alb.shape[1], 3)}
    from .trees import barklib
    return barklib.choose(None, None, genus, form, seed=seed)


def used(scene_trees_dir: Path) -> list[dict]:
    """Texture records used by the built trees (from their stats.json), for the credits."""
    seen = {}
    for st in Path(scene_trees_dir).glob("*/stats.json"):
        s = json.loads(st.read_text())
        a = (s.get("foliage") or {}).get("atlas") or {}
        if a.get("id"):
            seen[a["id"]] = {k: a.get(k) for k in ("id", "licence", "source", "basis")}
        b = s.get("bark_texture") or {}
        if b.get("id"):
            seen[b["id"]] = {k: b.get(k) for k in ("id", "licence", "source", "basis")}
    cat = {r["id"]: r for r in load().get("leaves", []) + load().get("bark", [])}
    for k, v in seen.items():          # fill the source and licence from the catalogue where a tree did not record them
        if k in cat:
            v["source"] = v.get("source") if str(v.get("source", "")).startswith("http") else cat[k]["url"]
            if cat[k].get("inputs") and cat[k].get("source") == "ambientCG":
                v["source"] = " ".join(f"https://ambientcg.com/view?id={i}" for i in cat[k]["inputs"])
            v["licence"] = v.get("licence") or cat[k]["licence"]
    return list(seen.values())


# ------------------------------------------------------------------ fetching and building the photo library

ACG_GET = "https://ambientcg.com/get?file={id}_1K-JPG.zip"
PH_FILE = "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/1k/{a}/{a}_{m}_1k.jpg"


def leaf_sprites(zip_path: Path, max_side: int = 160) -> list:
    """The separate leaves of one ambientCG LeafSet (colour + opacity maps) as RGBA sprites, stem pointing down."""
    import io
    import zipfile
    from PIL import Image
    from scipy import ndimage
    with zipfile.ZipFile(zip_path) as z:
        names = z.namelist()
        col = Image.open(io.BytesIO(z.read(next(n for n in names if n.endswith("_Color.jpg"))))).convert("RGB")
        opa = Image.open(io.BytesIO(z.read(next(n for n in names if n.endswith("_Opacity.jpg"))))).convert("L")
    c = np.asarray(col)
    a = np.asarray(opa)
    lab, n = ndimage.label(a > 127)
    out = []
    for k, sl in enumerate(ndimage.find_objects(lab), 1):
        if sl is None:
            continue
        m = lab[sl] == k
        if m.sum() < 400:
            continue
        rgba = np.dstack([c[sl], np.where(m, a[sl], 0)]).astype(np.uint8)
        im = Image.fromarray(rgba, "RGBA")
        # long axis vertical (stem down is not known: the sprite is used at random rotation anyway)
        if im.width > im.height:
            im = im.rotate(90, expand=True)
        s = max_side / max(im.size)
        out.append(im.resize((max(4, int(im.width * s)), max(4, int(im.height * s))), Image.LANCZOS))
    return out


def sprite_atlas(sprites: list, conifer: bool, leaf_frac: tuple, seed: int = 0, grid=(4, 2), tile: int = 256):
    """An atlas of leaf-cluster tiles: drawn twigs (as arborama.trees.drawn_atlas) carrying photo leaf sprites.
    leaf_frac: (min, max) leaf length as a share of the tile edge. Tiles sorted dark to light (brightness 0.8-1.1)."""
    import math
    from PIL import Image, ImageDraw, ImageEnhance
    from .trees import drawn_atlas as da
    from .trees.leafclean import bleed_rgb
    rng = np.random.default_rng(seed)
    nx, ny = grid
    SS = 2
    S = tile * SS
    out = np.zeros((ny * tile, nx * tile, 4), np.uint8)
    levels = np.linspace(0.8, 1.1, nx * ny)
    for k in range(nx * ny):
        im = Image.new("RGBA", (S, S), (0, 0, 0, 0))
        dr = ImageDraw.Draw(im)
        for _ in range(int(rng.integers(5, 8)) if not conifer else int(rng.integers(6, 9))):
            p0 = np.array([rng.uniform(0.1, 0.9) * S, rng.uniform(0.6, 1.0) * S])
            P = da._curve(p0, -math.pi / 2 + rng.normal(0, 0.5), rng.uniform(0.45, 0.85) * S, rng.normal(0, 0.7), n=14)
            da._line(dr, P, da._col(da.TWIG, 1.0, rng, 0.05), 0.008 * S)
            for q in range(1, len(P) - 1):
                d = P[q + 1] - P[q]
                ang = math.degrees(math.atan2(d[1], d[0]))
                for side in ((-1, 1) if not conifer else (0,)):
                    sp = sprites[int(rng.integers(len(sprites)))]
                    L = rng.uniform(*leaf_frac) * S * (0.8 + 0.3 * q / len(P))
                    s = L / max(sp.size)
                    spr = sp.resize((max(2, int(sp.width * s)), max(2, int(sp.height * s))), Image.BILINEAR)
                    rot = -ang - 90 + (side * rng.uniform(35, 70) if side else rng.normal(0, 15))
                    spr = spr.rotate(rot, expand=True, resample=Image.BILINEAR)
                    spr = ImageEnhance.Brightness(spr).enhance(rng.uniform(0.85, 1.1))
                    off = P[q] + (0.35 * L * np.array([math.cos(math.radians(ang + side * 60)),
                                                       math.sin(math.radians(ang + side * 60))]) if side else 0)
                    im.alpha_composite(spr, (int(off[0] - spr.width / 2), int(off[1] - spr.height / 2)))
        t = np.asarray(im.resize((tile, tile), Image.LANCZOS)).astype(np.float32)
        t[..., :3] *= levels[k]
        e = np.minimum(np.arange(tile), np.arange(tile)[::-1]) / (0.04 * tile)
        t[..., 3] *= np.clip(np.minimum(e[:, None], e[None, :]), 0, 1)
        y, x = divmod(k, nx)
        out[y * tile:(y + 1) * tile, x * tile:(x + 1) * tile] = np.clip(t, 0, 255).astype(np.uint8)
    f = bleed_rgb(out.astype(np.float32) / 255)
    return (np.clip(f, 0, 1) * 255 + 0.5).astype(np.uint8)


def fetch(log=print) -> dict:
    """Download the catalogue's CC0 sources into the cache and build the atlases and bark textures."""
    from PIL import Image
    from .providers import download
    lib = load()
    cd = cache_dir()
    src = cd / "src"
    built = dict(lib.get("built", {}))
    for rec in lib["leaves"]:
        sprites = []
        for aid in rec["inputs"]:
            z = src / "ambientcg" / f"{aid}_1K-JPG.zip"
            download(ACG_GET.format(id=aid), z, log=log)
            sprites += leaf_sprites(z)
        conifer = "conifer" in rec["forms"]
        frac = tuple(v / 100 / (0.45 if not conifer else 0.6) for v in rec["leaf_cm"])   # leaf / card edge
        a = sprite_atlas(sprites, conifer, frac, seed=len(rec["id"]))
        p = cd / f"{rec['id']}.png"
        Image.fromarray(a, "RGBA").save(p, optimize=True)
        built[rec["id"]] = {"path": str(p), "sprites": len(sprites)}
        log(f"  {rec['id']}: {len(sprites)} leaves from {', '.join(rec['inputs'])}")
    for rec in lib["bark"]:
        paths = {}
        for m in ("diff", "nor_gl"):
            f = src / "polyhaven" / f"{rec['asset']}_{m}_1k.jpg"
            download(PH_FILE.format(a=rec["asset"], m=m), f, log=log)
            im = Image.open(f).convert("RGB").resize((256, 256), Image.LANCZOS)
            q = cd / f"{rec['id']}_{m}.png"
            im.save(q, optimize=True)
            paths[m] = str(q)
        built[rec["id"]] = {"path": paths["diff"], "normal": paths["nor_gl"]}
        log(f"  {rec['id']}")
    (cd / "built.json").write_text(json.dumps(built, indent=1))
    return built
