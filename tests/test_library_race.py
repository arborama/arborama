# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""A cold atlas cache may be shared by concurrent scene builds."""
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import numpy as np
import pytest
from PIL import Image

from arborama import library
from arborama.trees import drawn_atlas


def test_concurrent_atlas_publication(tmp_path, monkeypatch):
    monkeypatch.setenv("ARBORAMA_LIBRARY", str(tmp_path))
    ready = Barrier(2)
    save = Image.Image.save

    def simultaneous_save(self, *args, **kwargs):
        save(self, *args, **kwargs)
        ready.wait(timeout=10)

    rgba = np.full((4, 4, 4), 127, dtype=np.uint8)
    monkeypatch.setattr(drawn_atlas, "draw_atlas", lambda *a, **k: rgba)
    monkeypatch.setattr(Image.Image, "save", simultaneous_save)
    with ThreadPoolExecutor(2) as pool:
        paths = list(pool.map(lambda _: library._drawn("broadleaf", None)["path"], range(2)))
    assert paths[0] == paths[1]
    assert len(list(tmp_path.iterdir())) == 1
    with Image.open(paths[0]) as im:
        np.testing.assert_array_equal(im, rgba)
    plain = tmp_path / "plain"
    plain.write_bytes(b"")
    assert Path(paths[0]).stat().st_mode == plain.stat().st_mode      # as readable as any other file of this user


def test_failed_save_cleans_private_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ARBORAMA_LIBRARY", str(tmp_path))
    monkeypatch.setattr(drawn_atlas, "draw_atlas", lambda *a, **k: np.zeros((4, 4, 4), np.uint8))

    def fail(*args, **kwargs):
        raise OSError("write failed")

    monkeypatch.setattr(Image.Image, "save", fail)
    with pytest.raises(OSError, match="write failed"):
        library._drawn("broadleaf", None)
    assert not list(tmp_path.iterdir())
