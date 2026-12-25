"""The MacPanel version and the notice about a new one: one source (git release tags) that follows the cloned branch, not always `main`."""

import argparse
import contextlib
import http.server
import json
import re
import shutil
import subprocess
import threading
from pathlib import Path

import pytest
import test_update_reads
from labcli import update
from labcli.cli import build_parser
from labcli.updatecheck import RELEASE, fetch_panel, fetch_version, read_version

REPO = Path(__file__).resolve().parents[2]
mesin = test_update_reads.mesin
GIT = ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]


def git(d, *a):
    return subprocess.run([*GIT, *a], cwd=d, capture_output=True, check=True, text=True).stdout.strip()


def commit(d, msg):
    git(d, "commit", "-q", "--allow-empty", "-m", msg)


@pytest.fixture
def repo(tmp_path):
    src = tmp_path / "src"
    src.mkdir()
    git(src, "init", "-q", "-b", "main")
    commit(src, "rilis 1")
    git(src, "tag", "-am", "rilis", "v0.1.0")
    git(src, "branch", "stable")
    for b in ("stable", "main"):
        git(tmp_path, "clone", "-q", "-b", b, str(src), b)
    return src


@contextlib.contextmanager
def panel(body, status=200):
    """A stand-in for /healthz on a random port."""

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(status)
            self.end_headers()
            self.wfile.write(body if isinstance(body, bytes) else json.dumps(body).encode())

        def log_message(self, *_):
            pass

    s = http.server.HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    try:
        yield f"http://127.0.0.1:{s.server_port}/healthz"
    finally:
        s.shutdown()
        s.server_close()


def test_a_clone_of_stable_hears_about_releases_only(repo, tmp_path):
    commit(repo, "pekerjaan harian")
    assert fetch_panel(tmp_path / "stable")[2] == 0, "a commit on main is not released yet"
    sha = git(repo, "rev-parse", "--short", "HEAD")
    assert fetch_panel(tmp_path / "main") == ("v0.1.0", f"v0.1.0-1-g{sha}", 1)
    git(repo, "tag", "-am", "rilis", "v0.2.0")
    git(repo, "branch", "-f", "stable", "main")
    assert fetch_panel(tmp_path / "stable") == ("v0.1.0", "v0.2.0", 1), "the latest version is named by its release number, not by a hash"
    git(tmp_path / "stable", "checkout", "-q", "--detach")
    assert fetch_panel(tmp_path / "stable")[2] == 1, "without a branch: should be compared with main"


def test_the_installed_version_is_the_running_panel_not_the_code_on_disk(repo, tmp_path):
    """`git pull` worked, then the install failed: the code on disk is new, the panel is not. The notice must not disappear."""
    commit(repo, "two")
    git(repo, "tag", "-am", "rilis", "v0.2.0")
    commit(repo, "three")
    mine = tmp_path / "main"
    git(mine, "pull", "-q", "--ff-only")
    at3 = "v0.2.0-1-g" + git(mine, "rev-parse", "--short", "HEAD")
    assert fetch_panel(mine) == (at3, at3, 0)
    with panel({"status": "ok", "version": "v0.1.0"}) as url:
        assert fetch_panel(mine, url) == ("v0.1.0", at3, 2)
    with panel({"version": "v0.2.0-dirty"}) as url:
        assert fetch_panel(mine, url) == ("v0.2.0-dirty", at3, 1)
    with panel({"version": at3}) as url:
        assert fetch_panel(mine, url) == (at3, at3, 0)
    git(mine, "branch", "dev", "v0.1.0")
    # An old release that does not say its version, a binary built without git, a commit that is not here, and answers that are not from the panel:
    # the code on disk is used.
    for answer in ({"status": "ok"}, {"version": "dev"}, {"version": "v9.9.9"}, {"version": "--all"}, {"version": "HEAD~1"}, {"version": None}, ["x"], b"<html>"):
        with panel(answer) as url:
            assert fetch_panel(mine, url) == (at3, at3, 0), answer
    with panel({"version": "v0.1.0"}, status=502) as url:
        assert fetch_version(url) == ""
    assert fetch_version(url) == "", "a panel that is down"


def test_a_system_proxy_does_not_answer_for_the_panel(monkeypatch):
    with panel({"version": "v1.0.0"}) as url, panel({"version": "v6.6.6"}) as proxy:
        monkeypatch.setenv("http_proxy", proxy)
        assert fetch_version(url) == "v1.0.0"


def test_lab_and_the_panel_binary_read_the_version_the_same_way(tmp_path):
    """scripts/version.sh fills in the panel binary; `lab --version` and the Updates page use read_version."""
    d = tmp_path / "clone"
    (d / "scripts").mkdir(parents=True)
    script = d / "scripts/version.sh"
    shutil.copy2(REPO / "scripts/version.sh", script)

    def both():
        out = subprocess.run(["bash", str(script)], capture_output=True, text=True, check=True).stdout
        m = re.search(r"\.Version=(\S+)", out)
        return m[1] if m else "dev", read_version(d)

    assert both() == ("dev", "dev"), "a zip archive without git"
    # The home folder itself is often a repo (dotfiles): an archive unpacked in there is not that repo.
    git(tmp_path, "init", "-q", "-b", "main")
    commit(tmp_path, "dotfiles")
    git(tmp_path, "tag", "-am", "r", "v7.0.0")
    git(tmp_path, "remote", "add", "origin", str(tmp_path))
    assert both() == ("dev", "dev") and fetch_panel(d) is None
    git(d, "init", "-q", "-b", "main")
    git(d, "add", ".")
    commit(d, "one")
    steps = (
        lambda: None,
        lambda: git(d, "tag", "-am", "r", "v1.0.0"),
        lambda: commit(d, "two"),
        lambda: git(d, "tag", "pre-phase9"),
        lambda: script.write_text(script.read_text() + "# changed\n"),
    )
    seen = []
    for step in steps:
        step()
        a, b = both()
        assert a == b and RELEASE.match(a.removesuffix("-dirty")), (a, b)
        seen.append(a)
    sha = git(d, "rev-parse", "--short", "HEAD")
    assert seen[1:] == ["v1.0.0", f"v1.0.0-1-g{sha}", f"v1.0.0-1-g{sha}", f"v1.0.0-1-g{sha}-dirty"]


def test_lab_version_prints_one_line_and_needs_no_command(capsys):
    with pytest.raises(SystemExit) as e:
        build_parser().parse_args(["--version"])
    assert e.value.code == 0 and re.fullmatch(r"MacPanel \S+\n", capsys.readouterr().out)


def test_the_update_hint_fetches_the_new_code(monkeypatch, capsys):
    """`make deploy` rebuilds the old commit: afterwards "3 commit baru" is still shown."""
    item = {"kind": "panel", "source": "git", "name": "MacPanel", "from": "aaa", "to": "bbb", "behind": 3, "major": False}
    monkeypatch.setattr(update, "collect", lambda *a, **k: ([item], [], []))
    update.check(argparse.Namespace(json=False))
    out = capsys.readouterr().out
    assert "3 commit baru (aaa -> bbb)" in out and "git pull --ff-only && ./install.sh --yes" in out and "make deploy" not in out
    with pytest.raises(SystemExit):
        update._apply(argparse.Namespace(target="panel"))
    assert "git pull --ff-only" in capsys.readouterr().err


def test_macpanel_is_up_to_date_only_after_a_comparison(mesin, monkeypatch, tmp_path, capsys):
    """No row for MacPanel has three causes: nothing newer, a check that failed, or an install without git. Only the first is good news."""
    found = None
    monkeypatch.setattr(update.uc, "fetch_panel", lambda *a, **k: found)

    def run():
        update.check(argparse.Namespace(json=False))
        text = next(ln for ln in capsys.readouterr().out.splitlines() if ln.startswith("MacPanel:"))
        update.check(argparse.Namespace(json=True))
        return text, json.loads(capsys.readouterr().out)["panel"]

    assert run() == ("MacPanel: tidak bisa diperiksa, dipasang tanpa git", "")
    (tmp_path / "server/panel/.git").mkdir(parents=True)
    assert run() == ("MacPanel: TIDAK TERBACA", "")
    found = ("v0.2.0", "v0.2.0", 0)
    assert run() == ("MacPanel: terbaru (v0.2.0)", "v0.2.0")
    found = ("v0.1.0", "v0.2.0", 4)
    text, version = run()
    assert version == "v0.1.0" and "4 commit baru (v0.1.0 -> v0.2.0)" in text
