"""Pemberitahuan versi baru MacPanel mengikuti cabang yang diklona, bukan selalu `main`."""

import argparse
import subprocess

import pytest
from labcli import update
from labcli.updatecheck import fetch_panel

GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null"]


def git(d, *a):
    subprocess.run([*GIT, *a], cwd=d, capture_output=True, check=True)


def test_a_clone_of_stable_hears_about_releases_only(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    git(src, "init", "-q", "-b", "main")
    git(src, "commit", "-q", "--allow-empty", "-m", "rilis 1")
    git(src, "branch", "stable")
    for b in ("stable", "main"):
        git(tmp_path, "clone", "-q", "-b", b, str(src), b)
    git(src, "commit", "-q", "--allow-empty", "-m", "pekerjaan harian")
    assert fetch_panel(tmp_path / "stable")[2] == 0, "commit di main belum dirilis"
    assert fetch_panel(tmp_path / "main")[2] == 1
    git(src, "branch", "-f", "stable", "main")
    head, remote, behind = fetch_panel(tmp_path / "stable")
    assert behind == 1 and head != remote
    git(tmp_path / "stable", "checkout", "-q", "--detach")
    assert fetch_panel(tmp_path / "stable")[2] == 1, "tanpa cabang: dibandingkan dengan main"


def test_the_update_hint_fetches_the_new_code(monkeypatch, capsys):
    """`make deploy` membangun ulang commit yang lama: sesudahnya "3 commit baru" tetap tampil."""
    item = {"kind": "panel", "source": "git", "name": "MacPanel", "from": "aaa", "to": "bbb", "behind": 3, "major": False}
    monkeypatch.setattr(update, "collect", lambda *a, **k: ([item], [], []))
    update.check(argparse.Namespace(json=False))
    out = capsys.readouterr().out
    assert "3 commit baru (aaa -> bbb)" in out and "git pull --ff-only && ./install.sh --yes" in out and "make deploy" not in out
    with pytest.raises(SystemExit):
        update._apply(argparse.Namespace(target="panel"))
    assert "git pull --ff-only" in capsys.readouterr().err
