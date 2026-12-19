# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""find_blender takes only an executable file, never the repository's blender/ add-on folder."""
from __future__ import annotations

import os
import stat
from pathlib import Path

import pytest

from arborama import render

REPO = Path(__file__).resolve().parents[1]


def test_find_blender_skips_repo_folder(monkeypatch, tmp_path):
    assert (REPO / "blender").is_dir()
    monkeypatch.chdir(REPO)
    monkeypatch.delenv("ARBORAMA_BLENDER", raising=False)
    monkeypatch.setenv("PATH", str(tmp_path))                 # no blender on PATH
    monkeypatch.setattr(render, "PLATFORM_BLENDERS", {})
    with pytest.raises(FileNotFoundError):
        render.find_blender("blender")
    with pytest.raises(FileNotFoundError):
        render.find_blender(None)


def test_find_blender_order(monkeypatch, tmp_path):
    def exe(name):
        p = tmp_path / name
        p.write_text("#!/bin/sh\n")
        p.chmod(p.stat().st_mode | stat.S_IXUSR)
        return p
    on_path, from_env, hinted = exe("blender"), exe("env-blender"), exe("hint-blender")
    monkeypatch.chdir(REPO)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(render, "PLATFORM_BLENDERS", {})
    monkeypatch.delenv("ARBORAMA_BLENDER", raising=False)
    assert Path(render.find_blender(None)) == on_path
    monkeypatch.setenv("ARBORAMA_BLENDER", str(from_env))
    assert Path(render.find_blender(None)) == from_env
    assert Path(render.find_blender(str(hinted))) == hinted
    plain = tmp_path / "not-executable"
    plain.write_text("")
    monkeypatch.delenv("ARBORAMA_BLENDER")
    assert Path(render.find_blender(str(plain))) == on_path   # a file without the execute bit is skipped
    assert os.access(on_path, os.X_OK)
