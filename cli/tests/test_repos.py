"""macpanel repos: what counts as not sent, checked with real git repositories that only know each other."""

import json
import os
import subprocess
import time
from types import SimpleNamespace

import pytest
from labcli import repos as R


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(R, "HOME", tmp_path)
    monkeypatch.setattr(R, "ROOT", tmp_path / "MacPanel")
    monkeypatch.setattr(R, "STATE", tmp_path / ".config/repos.json")
    monkeypatch.setattr(R, "ENV", dict(R.ENV, HOME=str(tmp_path)))
    monkeypatch.setattr(R.backupfolders, "read", list)
    (tmp_path / "Developer").mkdir()
    return tmp_path


def git(d, *args, when=None):
    env = {"PATH": os.environ["PATH"], "HOME": str(d), "GIT_CONFIG_NOSYSTEM": "1", "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@x", "GIT_COMMITTER_NAME": "a", "GIT_COMMITTER_EMAIL": "a@x"}
    if when:
        env |= {"GIT_AUTHOR_DATE": f"{when} +0000", "GIT_COMMITTER_DATE": f"{when} +0000"}
    subprocess.run(["git", *args], cwd=d, env=env, check=True, capture_output=True)


def repo(world, name, sent=1, waiting=0, age=0):
    d = world / "Developer" / name
    d.mkdir(parents=True)
    git(d, "init", "-q", "-b", "main")
    for n in range(sent + waiting):
        (d / f"f{n}").write_text(str(n))
        git(d, "add", ".")
        git(d, "commit", "-q", "-m", str(n), when=int(time.time()) - age)
        if n == sent - 1:
            git(d, "remote", "add", "origin", "https://token@github.com/contoh/" + name + ".git")
            git(d, "update-ref", "refs/remotes/origin/main", "HEAD")
    return d


def test_sent_waiting_changed_and_stashed(world):
    repo(world, "bersih")
    d = repo(world, "nunggu", waiting=3, age=9 * 86400)
    (d / "baru.txt").write_text("x")
    clean, wait = (R.look(world / "Developer" / n) for n in ("bersih", "nunggu"))
    assert (clean["commits"], clean["dirty"], clean["stash"], clean["unread"]) == (0, 0, 0, False)
    assert (wait["commits"], wait["dirty"], wait["branch"], wait["path"]) == (3, 1, "main", "~/Developer/nunggu")
    assert time.time() - wait["oldest"] > 8 * 86400
    git(d, "stash", "-u")
    assert (R.look(d)["dirty"], R.look(d)["stash"]) == (0, 1)


def test_the_token_in_the_address_is_never_stored(world):
    repo(world, "a")
    R.cmd(SimpleNamespace(act="scan"))
    assert "token" not in R.STATE.read_text() and json.loads(R.STATE.read_text())["repos"][0]["remote"] == "github.com/contoh/a"
    assert R.STATE.stat().st_mode & 0o777 == 0o600


@pytest.mark.parametrize(
    "url, name",
    [("git@github.com:a/b.git", "github.com/a/b"), ("ssh://git@h.id:2222/a/b.git", "h.id/a/b"), ("https://u:p@h.id/a/b", "h.id/a/b"), ("/tmp/x", ""), ("file:///x", ""), ("../x", ""), ("", "")],
)
def test_a_folder_on_this_mac_is_no_other_place(url, name):
    assert R.remote_name(url) == name


def test_a_program_named_in_the_repository_is_not_run(world):
    d = repo(world, "jahat")
    hook = d / "jalan.sh"
    hook.write_text(f"#!/bin/sh\ntouch {world}/dijalankan\n")
    hook.chmod(0o755)
    git(d, "config", "core.fsmonitor", str(hook))
    R.look(d)
    assert not (world / "dijalankan").exists()


def test_an_empty_repository_and_a_damaged_one(world):
    e = world / "Developer/kosong"
    e.mkdir()
    git(e, "init", "-q")
    assert (R.look(e)["commits"], R.look(e)["unread"]) == (0, False)
    b = world / "Developer/rusak"
    (b / ".git").mkdir(parents=True)
    assert R.look(b)["unread"] is True


def test_found_without_links_and_packages(world):
    repo(world, "satu")
    repo(world, "grup/dua")
    repo(world, "satu/vendor/paket")
    repo(world, "node_modules/x")
    (world / "Developer/tautan").symlink_to(world / "Developer/satu")
    assert [p.name for p in R.find([world / "Developer"])] == ["dua", "satu"]


def test_mute_survives_a_new_scan(world, capsys):
    repo(world, "a", waiting=1)
    R.cmd(SimpleNamespace(act="scan"))
    R.cmd(SimpleNamespace(act="mute", path="~/Developer/a"))
    R.cmd(SimpleNamespace(act="scan"))
    assert json.loads(capsys.readouterr().out.splitlines()[-1])["repos"][0]["muted"] is True
    with pytest.raises(SystemExit):
        R.cmd(SimpleNamespace(act="mute", path="~/Developer/lain"))
    R.cmd(SimpleNamespace(act="unmute", path="~/Developer/a"))
    assert R.load()["muted"] == []
