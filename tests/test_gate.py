# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Tim Welch
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import check_content  # noqa: E402


def test_repository_passes_the_gate():
    assert subprocess.run([sys.executable, str(ROOT / "tools" / "check_content.py")]).returncode == 0


def test_repository_passes_without_private_list(tmp_path):
    env = dict(os.environ, ARBORAMA_DENYLIST=str(tmp_path / "missing.txt"))
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "check_content.py")], env=env,
                       capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert "private list: not found, generic checks only" in r.stdout


def test_gate_catches_planted_content(tmp_path):
    planted = {
        "b.md": "data in " + "/" + "Volumes/Drive/" + "x\n",
        "c.sh": "scp out " + "/" + "home/someone/" + "y\n",
        "d.md": "Built with " + "A" + "I tools\n",
        "e.glb": "not really a model",
        "f.png": "",
        "g.txt": "server at " + "192." + "168.1.20\n",
        "h.txt": "open http://" + "203.0." + "113.5:8080/\n",
    }
    for k, v in planted.items():
        (tmp_path / k).write_text(v)
    bad = check_content.check(list(planted), tmp_path, check_content.DenyList())
    for k in planted:
        assert any(b.startswith(k) for b in bad), (k, bad)


def test_gate_leaves_ordinary_text_alone(tmp_path):
    (tmp_path / "ok.md").write_text("See https://example.org/" + "Users/x/ and http://127.0.0.1:8000, "
                                    "version 1.2.3.4.\nWe said the trail is fair.\n")
    assert check_content.check(["ok.md"], tmp_path, check_content.DenyList()) == []


def test_private_list_terms_and_regexes(tmp_path):
    deny_file = tmp_path / "deny.txt"
    deny_file.write_text("# comment\n\nClosedSource\nre:\\bREC-\\d{4}\\b\n")
    deny = check_content.load_denylist(deny_file)
    assert deny.found and len(deny.terms) == 1 and len(deny.regexes) == 1
    work = tmp_path / "work"
    work.mkdir()
    (work / "a.py").write_text("name = 'closedsource record'\n")
    (work / "b.json").write_text('{"id": "REC-1234"}\n')
    (work / "closedsource_notes.md").write_text("nothing here\n")
    (work / "c.md").write_text("open data only\n")
    bad = check_content.check(["a.py", "b.json", "closedsource_notes.md", "c.md"], work, deny)
    for k in ("a.py", "b.json", "closedsource_notes.md"):
        assert any(b.startswith(k) for b in bad), (k, bad)
    assert not any(b.startswith("c.md") for b in bad)
    assert not any("closedsource" in b.split(":", 1)[1].lower() for b in bad)  # output never repeats a term


def test_missing_private_list(tmp_path):
    deny = check_content.load_denylist(tmp_path / "missing.txt")
    assert not deny.found and not deny.terms and not deny.regexes
