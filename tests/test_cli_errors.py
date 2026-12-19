# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
"""The CLI reports user errors in one line on stderr and exits 2, with no traceback."""
from __future__ import annotations

import pytest

from arborama import cli


def test_missing_scene_is_one_line(tmp_path, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["credits", str(tmp_path / "no-such-scene")])
    assert e.value.code == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and err[0].startswith("arborama: error: ")


def test_bad_scene_is_one_line(tmp_path, capsys):
    (tmp_path / "scene.toml").write_text('name = "x"\nbbox = [1, 2]\n')
    with pytest.raises(SystemExit) as e:
        cli.main(["credits", str(tmp_path)])
    assert e.value.code == 2
    err = capsys.readouterr().err
    assert err.startswith("arborama: error: ") and "bbox" in err and "Traceback" not in err


def test_help_lists_every_subcommand(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    for name in ("init", "fetch", "build", "render", "serve", "credits", "library", "uncertainty", "export",
                 "repack"):
        assert name in out


@pytest.mark.parametrize("args", [["--bbox", "1,2,3,4", "--provider", "bogus"], ["--bbox", "1,2"], ["--bbox", "a,b,c,d"]])
def test_init_bad_input_is_one_line_and_makes_no_folder(tmp_path, capsys, args):
    scene = tmp_path / "s"
    with pytest.raises(SystemExit) as e:
        cli.main(["init", str(scene), *args])
    assert e.value.code == 2
    err = capsys.readouterr().err.strip().splitlines()
    assert len(err) == 1 and err[0].startswith("arborama: error: ")
    assert not scene.exists()
