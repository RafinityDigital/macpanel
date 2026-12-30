"""MacPanel updates itself: the checks before it (selfupdate.py) and the program that replaces the panel (updater/run.py).

Git, bash and the files are real, in a temporary folder; launchd is a script that "starts" the panel program that is on disk, and /healthz answers with the
version which that program prints. The real launchd, build and install.sh are proven by .github/workflows/selfupdate.yml on a disposable Mac."""

import argparse
import ast
import http.server
import importlib.util
import json
import os
import plistlib
import re
import sqlite3
import subprocess
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest
from labcli import selfupdate, update, updatecheck
from pkgbox import PANEL, REPO, Page, package
from test_panel_channel import commit, git

RUN = Path(selfupdate.__file__).with_name("updater") / "run.py"

BUILD = """#!/bin/bash
[ "${1:-}" != --missing ] || { cat "$BOX/missing" 2>/dev/null; exit 0; }
echo built >> "$BOX/built"
cd "$(dirname "$0")/.."
[ ! -e broken-build ] || exit 11
mkdir -p ui/dist; echo "ui $(cat number)" > ui/dist/index.html
v=$(git describe --tags --match 'v[0-9]*' --always)
printf '#!/bin/bash\\n[ "$1" != start ] || [ ! -e "%s" ] || exit 1\\necho "MacPanel %s (commit x)"\\n' "$PWD/../no-start-$v" "$v" > panel
chmod +x panel; cp panel fwhelper
"""
INSTALL = """#!/bin/bash
[ "$1 $2" = "--yes --prebuilt" ] || exit 2
[ ! -e die-early ] || exit 1
cp "$3/panel" panel.new; mv -f panel.new panel; cp "$3/fwhelper" fwhelper; rm -rf ui/dist; cp -R "$3/ui/dist" ui/dist
echo "new $(cat number)" > "$MACPANEL_HOME/server/nginx/snippets/a.conf"
[ ! -e breaks-db ] || echo garbage > "$HOME/.config/macminiops/panel/panel.db"
"$LAUNCHCTL" bootout gui/1/com.macminiops.panel; "$LAUNCHCTL" bootstrap gui/1 x
exit "$(cat install-rc 2>/dev/null || echo 0)"
"""
LAUNCHCTL = """#!/bin/bash
echo "$1" >> "$BOX/launchctl"
case "$1" in
  bootout) rm -f "$BOX/running";;
  bootstrap) /usr/bin/env python3 -c 'import sqlite3,sys; sqlite3.connect(sys.argv[1]).execute("select * from jobs")' "$HOME/.config/macminiops/panel/panel.db" 2>/dev/null || exit 0
    v=$("$REPO/panel" start) && echo "$v" | cut -d" " -f2 > "$BOX/running";;
esac
exit 0
"""


def load():
    spec = importlib.util.spec_from_file_location("updater_run", RUN)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def write(p, text, mode=0o755):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text)
    p.chmod(mode)


@pytest.fixture
def mac(tmp_path, monkeypatch):
    """v1.0.0 installed and running from a clone of `src`."""
    src, home = tmp_path / "src", tmp_path / "home"
    root = home / "MacPanel"
    repo, box = root / "server/panel", home / ".config/macminiops/self-update"
    git(tmp_path, "init", "-q", "-b", "stable", str(src))
    write(src / "scripts/build.sh", BUILD)
    write(src / "scripts/wait-jobs.sh", "exit 0\n")
    write(src / "scripts/guide.sh", "exit 0\n")
    write(src / "scripts/fetch-package.sh", (REPO / "scripts/fetch-package.sh").read_text())
    write(src / "install.sh", INSTALL)
    write(src / "number", "1\n", 0o644)
    write(src / ".gitignore", "/panel\n/fwhelper\nui/dist\n", 0o644)
    git(src, "add", ".")
    commit(src, "one")
    git(src, "tag", "-am", "r", "v1.0.0")
    repo.parent.mkdir(parents=True)
    git(tmp_path, "clone", "-q", "-b", "stable", str(src), str(repo))
    subprocess.run(["bash", "scripts/build.sh"], cwd=repo, check=True)
    write(root / "server/nginx/snippets/a.conf", "new 1\n", 0o644)
    write(home / "Library/LaunchAgents/com.macminiops.panel.plist", "agent 1", 0o644)
    db = home / ".config/macminiops/panel/panel.db"
    db.parent.mkdir(parents=True)
    with sqlite3.connect(db) as c:
        c.execute("create table jobs(id)")
        c.execute("insert into jobs values(41)")
    c.close()
    write(tmp_path / "launchctl.sh", LAUNCHCTL)
    write(tmp_path / "bin/nginx", '#!/bin/bash\necho "$*" >> "$BOX/nginx"\n')
    monkeypatch.setenv("PATH", f"{tmp_path / 'bin'}:{os.environ['PATH']}")
    write(tmp_path / "running", "v1.0.0\n", 0o644)

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            try:
                v = (tmp_path / "running").read_text().strip()
            except OSError:
                v = ""
            self.send_response(200 if v else 502)
            self.end_headers()
            self.wfile.write(json.dumps({"version": v}).encode())

        def log_message(self, *_):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    for k, v in {"HOME": home, "MACPANEL_HOME": root, "BOX": tmp_path, "REPO": repo, "LAUNCHCTL": tmp_path / "launchctl.sh"}.items():
        monkeypatch.setenv(k, str(v))
    for k, v in {
        "REPO": repo, "ROOT": root, "HOME": home, "BOX": box, "LOG": home / "Library/Logs/self.log", "PANEL_AGENT": home / "Library/LaunchAgents/com.macminiops.panel.plist",
        "HEALTH": f"http://127.0.0.1:{srv.server_port}/healthz", "ENV": {**selfupdate.ENV, "BOX": str(tmp_path)},
    }.items():  # fmt: skip
        monkeypatch.setattr(selfupdate, k, v)
    monkeypatch.setattr(selfupdate.shutil, "disk_usage", lambda _: SimpleNamespace(free=50e9))

    m = SimpleNamespace(tmp=tmp_path, src=src, home=home, root=root, repo=repo, box=box, db=db)

    def release(version, **files):
        n = version.removeprefix("v")[0]
        write(src / "number", n + "\n", 0o644)
        for name, text in files.items():
            write(src / name.replace("_", "-"), text, 0o644)
        git(src, "add", ".")
        commit(src, version)
        git(src, "tag", "-am", "r", version)

    def update_now():
        """What start() does, without launchd: the job file, then the runner in this process."""
        job = selfupdate.prepare()
        box.mkdir(parents=True, exist_ok=True)
        (home / "Library/Logs").mkdir(exist_ok=True)
        (box / "job.json").write_text(json.dumps(job))
        r = load()
        r.LAUNCHCTL, r.PAUSE_S, r.HEALTH_S, r.LOCK_S = str(tmp_path / "launchctl.sh"), 0.01, 0.5, 0.2
        m.runner = r.Updater(box)
        m.runner.run()
        return json.loads((box / "state.json").read_text())

    m.release, m.update = release, update_now
    m.log = lambda: (home / "Library/Logs/self.log").read_text()
    m.running = lambda: (tmp_path / "running").read_text().strip() if (tmp_path / "running").exists() else ""
    yield m
    srv.shutdown()
    srv.server_close()


def is_old(m):
    """Every part of v1.0.0 is back."""
    assert m.running() == "v1.0.0", m.log()
    assert "v1.0.0" in subprocess.run([str(m.repo / "panel"), "version"], capture_output=True, text=True).stdout
    assert (m.repo / "ui/dist/index.html").read_text() == "ui 1\n" and (m.repo / "number").read_text() == "1\n"
    assert (m.root / "server/nginx/snippets/a.conf").read_text() == "new 1\n"
    assert git(m.repo, "describe", "--tags") == "v1.0.0" and git(m.repo, "status", "--porcelain") == ""
    assert git(m.repo, "rev-parse", "--abbrev-ref", "HEAD") == "stable", "still on the branch, so the next update works"
    with sqlite3.connect(m.db) as c:
        assert c.execute("select id from jobs").fetchall() == [(41,)]


def tidy(m):
    assert not (m.box / "build").exists() and len(git(m.repo, "worktree", "list").splitlines()) == 1


def test_the_new_version_is_installed_and_the_old_one_is_kept(mac):
    mac.release("v2.0.0")
    s = mac.update()
    assert (s["state"], s["error"], s["from"], s["to"]) == ("ok", "", "v1.0.0", "v2.0.0") and s["ended"] >= s["started"], mac.log()
    assert mac.running() == "v2.0.0" and (mac.repo / "ui/dist/index.html").read_text() == "ui 2\n" and git(mac.repo, "describe", "--tags") == "v2.0.0"
    assert (mac.box / "previous/dist/index.html").read_text() == "ui 1\n" and (mac.box / "previous/panel.db").stat().st_mode & 0o777 == 0o600
    tidy(mac)
    mac.release("v3.0.0")
    assert mac.update()["state"] == "ok" and mac.running() == "v3.0.0", "and once more, from the version it installed itself"


def test_a_version_that_does_not_build_touches_nothing(mac):
    mac.release("v2.0.0", broken_build="x")
    s = mac.update()
    assert (s["state"], s["error"], s["step"]) == ("failed", "build", "build")
    is_old(mac)
    assert not (mac.tmp / "launchctl").exists(), "the panel must not be restarted"
    tidy(mac)


def test_a_version_that_does_not_start_is_replaced_by_the_old_one(mac):
    mac.release("v2.0.0")
    (mac.box / "no-start-v2.0.0").parent.mkdir(parents=True)
    (mac.box / "no-start-v2.0.0").touch()
    s = mac.update()
    assert (s["state"], s["error"]) == ("undone", "start")
    is_old(mac)
    tidy(mac)
    (mac.box / "no-start-v2.0.0").unlink()
    assert mac.update()["state"] == "ok", "the same version can be tried again"


def test_after_going_back_the_old_version_guards_every_site_again(mac):
    """Only the access lists were put back: a site whose own line the newer version had taken away was left without its blocks."""
    lab = mac.root / "server/scripts/macpanel"
    write(lab, '#!/bin/bash\necho "$* $(cat "$REPO/number") $(cat "$MACPANEL_HOME/server/nginx/snippets/a.conf")" >> "$BOX/lab"\n')
    mac.release("v2.0.0", die_early="x")
    assert mac.update()["state"] == "undone"
    assert (mac.tmp / "lab").read_text() == "waf install 1 new 1\n", "with the old code, after the old files are back"
    is_old(mac)


def test_an_installer_that_stops_early_is_undone(mac):
    mac.release("v2.0.0", die_early="x")
    assert mac.update()["state"] == "undone"
    is_old(mac)


def test_a_database_that_the_old_version_cannot_read_is_put_back_too(mac):
    mac.release("v2.0.0", breaks_db="x")
    assert mac.update()["state"] == "undone", mac.log()
    is_old(mac)
    assert (mac.tmp / "nginx").read_text() == "-t\n-s reload\n", "nginx has to load the old access lists"
    assert Path(f"{mac.db}.failed-update").read_text() == "garbage\n", "the other one is kept to look at"


def test_nothing_helps_is_said_plainly(mac):
    mac.release("v2.0.0", die_early="x")
    (mac.tmp / "launchctl.sh").write_text('#!/bin/bash\nrm -f "$BOX/running"\n')
    assert mac.update()["state"] == "broken"


def test_the_installer_complains_but_the_new_panel_answers(mac):
    mac.release("v2.0.0", install_rc="1")
    s = mac.update()
    assert (s["state"], s["error"]) == ("ok", "checks") and mac.running() == "v2.0.0"


def test_a_job_that_does_not_end_stops_the_update_before_anything_changes(mac):
    mac.release("v2.0.0")
    write(mac.src / "scripts/wait-jobs.sh", "exit 1\n")
    git(mac.src, "add", ".")
    commit(mac.src, "busy")
    s = mac.update()
    assert (s["state"], s["error"], s["step"]) == ("failed", "busy", "wait")
    is_old(mac)


def test_another_package_job_holds_the_lock(mac):
    import fcntl

    mac.release("v2.0.0")
    with open(mac.home / ".config/macminiops/update.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        assert mac.update()["error"] == "busy"
    is_old(mac)


def test_code_that_changes_during_the_build_is_not_overwritten(mac, monkeypatch):
    mac.release("v2.0.0")
    job = selfupdate.prepare()
    monkeypatch.setattr(selfupdate, "prepare", lambda: job)
    (mac.repo / "number").write_text("mine\n")
    assert mac.update()["error"] == "changed"
    assert (mac.repo / "number").read_text() == "mine\n" and mac.running() == "v1.0.0"


def test_an_update_that_was_cut_off_after_the_code_changed_can_be_done_again(mac):
    """The Mac restarted between the new code and the new program. The saved copy is still v1.0.0 and has to stay that."""
    mac.release("v2.0.0", die_early="x")
    mac.update()
    git(mac.repo, "pull", "-q", "--ff-only")
    (mac.repo / "ui/dist/index.html").write_text("half")
    s = json.loads((mac.box / "state.json").read_text())
    (mac.box / "state.json").write_text(json.dumps({**s, "state": "running", "pid": 2**22 + 1}))
    assert selfupdate.state()["state"] == "cut"
    job = selfupdate.prepare()
    assert job["resume"] and job["old"] == git(mac.src, "rev-parse", "v1.0.0^{commit}") and job["head"] == job["new"]
    assert mac.update()["state"] == "undone"
    is_old(mac)


# ---- the finished build of a release


@pytest.fixture
def page(mac, monkeypatch):
    p = Page()
    monkeypatch.setenv("MACPANEL_DOWNLOAD_URL", p.url)
    monkeypatch.setenv("MACPANEL_RETRY_DELAY", "0")

    def release(made_from="", panel=PANEL):
        mac.release("v2.0.0")
        at = made_from or git(mac.src, "rev-parse", "HEAD")
        p.put("v2.0.0", package("v2.0.0", at, panel=panel % ("v2.0.0", at[:7])))

    p.release = release
    yield p
    p.stop()


def built(m):
    return (m.tmp / "built").exists()


def test_the_finished_build_is_installed_without_building(mac, page):
    (mac.tmp / "missing").write_text("go\nnode\npnpm\n")
    page.release()
    s = mac.update()
    assert (s["state"], s["error"]) == ("ok", ""), mac.log()
    assert mac.running() == "v2.0.0" and (mac.repo / "ui/dist/index.html").read_text() == "ui v2.0.0\n" and not built(mac)
    tidy(mac)
    assert not list(mac.box.glob("package*"))


@pytest.mark.parametrize("tools", [True, False])
@pytest.mark.parametrize("why", ["not there yet", "no server", "not a release"])
def test_without_a_package_it_builds_when_it_can(mac, page, monkeypatch, tools, why):
    mac.release("v2.0.0")
    if why == "no server":
        monkeypatch.setenv("MACPANEL_DOWNLOAD_URL", "http://127.0.0.1:1")
    if why == "not a release":  # known here as v2.0.0, but the new code does not agree
        real = selfupdate.prepare
        commit(mac.src, "after")
        monkeypatch.setattr(selfupdate, "prepare", lambda: {**real(), "package": True})
    if not tools:
        (mac.tmp / "missing").write_text("node\npnpm\n")
        if why == "not a release":
            monkeypatch.setattr(selfupdate, "missing_tools", list)
    s = mac.update()
    if tools:
        assert s["state"] == "ok" and built(mac), mac.log()
    else:
        assert (s["state"], s["error"], s["step"]) == ("failed", "download", "build") and not built(mac)
        assert "no node, pnpm" in mac.log()
        is_old(mac)
        assert not (mac.tmp / "launchctl").exists(), "the panel must not be restarted"
    tidy(mac)


def test_without_a_package_and_without_room_to_build_it_stops(mac, page, monkeypatch):
    mac.release("v2.0.0")
    monkeypatch.setattr(selfupdate.shutil, "disk_usage", lambda _: SimpleNamespace(free=2e9))
    assert mac.update()["error"] == "download" and "not enough disk space" in mac.log() and not built(mac)
    is_old(mac)


@pytest.mark.parametrize("rc", [1, 2, 22, 23])
def test_a_refused_package_is_never_replaced_by_building(mac, page, rc):
    """Also for a code that this version does not know yet: the script belongs to the newer version."""
    if rc == 22:
        page.release(made_from="0" * 40)
    else:
        write(mac.src / "scripts/fetch-package.sh", f"exit {rc}\n")
        page.release()
    s = mac.update()
    assert (s["state"], s["error"], s["step"]) == ("failed", "package", "build") and not built(mac), mac.log()
    is_old(mac)
    assert not (mac.tmp / "launchctl").exists()
    tidy(mac)
    assert not list(mac.box.glob("package*"))


def test_a_package_whose_panel_does_not_serve_is_undone(mac, page):
    page.release(panel=PANEL.replace('|"start "', ""))
    assert mac.update()["state"] == "undone"
    is_old(mac)
    assert not built(mac)


def test_what_a_killed_download_left_behind_is_removed(mac, page):
    (mac.box / "package.Ab12Cd").mkdir(parents=True)
    mac.release("v2.0.0")
    assert mac.update()["state"] == "ok" and not list(mac.box.glob("package*"))


def test_a_clone_that_follows_main_builds(mac, page, monkeypatch, capsys):
    git(mac.src, "branch", "main")
    git(mac.repo, "fetch", "-q")
    git(mac.repo, "branch", "-q", "--set-upstream-to", "origin/main")
    page.release()
    git(mac.src, "branch", "-f", "main", "stable")
    assert not selfupdate.prepare()["package"]
    assert mac.update()["state"] == "ok" and built(mac) and page.asked == []


def test_what_a_build_needs_is_only_asked_for_when_it_builds(mac, page, monkeypatch, capsys):
    (mac.tmp / "missing").write_text("go\n")
    page.release()
    monkeypatch.setattr(selfupdate.shutil, "disk_usage", lambda _: SimpleNamespace(free=2e9))
    assert selfupdate.prepare()["package"]
    commit(mac.src, "after")
    assert "harus dirakit di Mac ini, tetapi go belum ada. Pasang dengan: brew install go" in refused(capsys)
    (mac.tmp / "missing").unlink()
    assert "butuh 3 GB, tersisa 2.0 GB" in refused(capsys)
    git(mac.src, "tag", "-am", "r", "v3.0.0")
    monkeypatch.setattr(selfupdate.shutil, "disk_usage", lambda _: SimpleNamespace(free=0.5e9))
    assert "butuh 1 GB, tersisa 0.5 GB" in refused(capsys)


def refused(capsys):
    with pytest.raises(SystemExit):
        selfupdate.prepare()
    return capsys.readouterr().err


def test_what_cannot_work_is_refused_before_it_starts(mac, monkeypatch, capsys):
    assert "sudah versi terbaru (v1.0.0)" in refused(capsys)
    mac.release("v2.0.0")
    assert selfupdate.prepare()["to"] == "v2.0.0"
    (mac.repo / "number").write_text("mine\n")
    assert "pernah diubah (number)" in refused(capsys)
    git(mac.repo, "checkout", "-q", "number")
    (mac.repo / "my-notes.txt").write_text("x")
    assert selfupdate.prepare(), "a file of one's own next to the code is in nobody's way"
    monkeypatch.setattr(selfupdate.shutil, "disk_usage", lambda _: SimpleNamespace(free=0.9e9))
    assert "butuh 1 GB, tersisa 0.9 GB" in refused(capsys)
    monkeypatch.setattr(selfupdate.shutil, "disk_usage", lambda _: SimpleNamespace(free=50e9))
    (mac.tmp / "running").unlink()
    assert "panel tidak menjawab" in refused(capsys)
    write(mac.tmp / "running", "v1.0.0", 0o644)
    commit(mac.repo, "my own")
    assert "punya commit sendiri" in refused(capsys)
    git(mac.repo, "reset", "-q", "--hard", "HEAD~1")
    git(mac.repo, "checkout", "-q", "--detach")
    assert "tidak mengikuti cabang rilis" in refused(capsys)
    git(mac.repo, "checkout", "-q", "stable")
    git(mac.repo, "remote", "set-url", "origin", str(mac.tmp / "gone"))
    assert "tidak bisa diambil" in refused(capsys)
    selfupdate.PANEL_AGENT.unlink()
    assert "belum terpasang lengkap" in refused(capsys)
    monkeypatch.setattr(selfupdate, "REPO", mac.tmp)
    assert "tanpa git" in refused(capsys)


def test_only_one_update_at_a_time(mac, capsys):
    mac.release("v2.0.0")
    mac.box.mkdir()
    f = mac.box / "state.json"
    f.write_text(json.dumps({"state": "running", "pid": os.getpid(), "from": "v1.0.0", "to": "v2.0.0"}))
    assert "sedang berjalan" in refused(capsys)
    os.utime(f, (time.time() - 3600,) * 2)
    assert selfupdate.state()["state"] == "cut", "the process number belongs to another program by now"
    assert selfupdate.prepare()


def test_start_hands_over_to_launchd_outside_the_login_items(mac, monkeypatch, capsys):
    mac.release("v2.0.0")
    calls = []

    def lc(*a):
        calls.append(a)
        if a[0] == "bootstrap":
            d = plistlib.loads(Path(a[2]).read_bytes())
            assert d["ProgramArguments"][1:] == [str(mac.box / "run.py"), str(mac.box)] and d["RunAtLoad"] and "KeepAlive" not in d
            s = json.loads((mac.box / "state.json").read_text())
            assert s["state"] == "running" and d["EnvironmentVariables"].get("MACPANEL_DOWNLOAD_URL") == os.environ.get("MACPANEL_DOWNLOAD_URL")
            (mac.box / "state.json").write_text(json.dumps({**s, "pid": 1}))
        return subprocess.CompletedProcess(a, 1 if a[0] == "print" else 0, "", "")

    monkeypatch.setattr(selfupdate, "_launchctl", lc)
    update._apply(argparse.Namespace(target="panel"))
    monkeypatch.setenv("MACPANEL_DOWNLOAD_URL", "https://example.com")
    (mac.box / "state.json").unlink()
    selfupdate.start()
    monkeypatch.delenv("MACPANEL_DOWNLOAD_URL")
    assert [c[0] for c in calls[-3:]] == ["bootout", "print", "bootstrap"]
    del calls[3:]
    assert "OK: pembaruan MacPanel v1.0.0 -> v2.0.0 dimulai" in capsys.readouterr().out
    assert [c[0] for c in calls] == ["bootout", "print", "bootstrap"] and not list((mac.home / "Library/LaunchAgents").glob("*self-update*"))
    assert (mac.box / "run.py").read_text() == RUN.read_text() and mac.box.stat().st_mode & 0o777 == 0o700
    (mac.box / "state.json").unlink()
    monkeypatch.setattr(selfupdate, "_launchctl", lambda *a: subprocess.CompletedProcess(a, 1, "", "Bootstrap failed: 5"))
    with pytest.raises(SystemExit):
        selfupdate.start()
    assert "tidak bisa dimulai: Bootstrap failed: 5" in capsys.readouterr().err and selfupdate.state() == {}


def test_every_way_to_fail_has_a_text():
    codes = {n.args[0].value for n in ast.walk(ast.parse(RUN.read_text())) if isinstance(n, ast.Call) and getattr(n.func, "id", "") == "Fail"} | {"unknown"}
    assert {"download", "package", "build"} <= codes
    known = re.search(r"selfErrOK += map\[string\]bool\{(.*)\}", (REPO / "internal/updates/self.go").read_text())[1]
    assert codes | {"", "checks"} == set(re.findall(r'"(\w*)": true', known))
    for lang in ("id", "en"):
        assert codes == set(re.findall(r'"ops\.self\.e\.(\w+)": "\S', (REPO / f"ui/src/i18n/locales/parts/ops.{lang}.ts").read_text())), lang


def test_the_runner_needs_nothing_from_the_checkout_that_it_replaces():
    names = {a.name.split(".")[0] for n in ast.walk(ast.parse(RUN.read_text())) if isinstance(n, ast.Import) for a in n.names} | {
        (n.module or "").split(".")[0] for n in ast.walk(ast.parse(RUN.read_text())) if isinstance(n, ast.ImportFrom)
    }
    assert "labcli" not in names and names <= {"contextlib", "fcntl", "json", "os", "pathlib", "shutil", "signal", "sqlite3", "subprocess", "sys", "threading", "time", "urllib"}


def test_news_and_the_link_to_the_release_notes(mac, capsys):
    selfupdate.show(argparse.Namespace(json=True))
    assert json.loads(capsys.readouterr().out) == {"ok": True, "version": "v1.0.0", "latest": "v1.0.0", "behind": 0}
    mac.release("v2.0.0")
    selfupdate.show(argparse.Namespace(json=False))
    assert "v1.0.0 -> v2.0.0" in capsys.readouterr().out
    assert selfupdate.notes_url("v2.0.0") == "", "not on GitHub"
    for url in ("https://github.com/o/r.git", "https://github.com/o/r", "git@github.com:o/r.git"):
        git(mac.repo, "remote", "set-url", "origin", url)
        assert selfupdate.notes_url("v2.0.0") == "https://github.com/o/r/releases/tag/v2.0.0"
    assert selfupdate.notes_url("v2.0.0-3-gabc1234") == "", "between two releases there are no notes"
    assert updatecheck.panel_item("a", "b", 1, "u")[0]["homepage"] == "u"


def release_notes(mac, capsys):
    selfupdate.show(argparse.Namespace(json=False, notes=True))
    return json.loads(capsys.readouterr().out)


def test_notes_come_from_the_last_fetch_without_the_network(mac, monkeypatch, capsys):
    n = release_notes(mac, capsys)
    assert (n["ok"], n["version"], n["checked"], n["notes"]) == (True, "v1.0.0", 0, {}), "a fresh clone was never compared, and that release had no notes"
    write(mac.src / "CHANGELOG.md", "## 2.0.0 (29 December 2026)\n", 0o644)
    (mac.src / "CHANGELOG.id.md").write_bytes("## 2.0.0 (29 Desember 2026)\n- caf\u00e9 ".encode() + b"\xff\n")
    mac.release("v2.0.0")
    assert release_notes(mac, capsys)["version"] == "v1.0.0", "it must not fetch by itself"
    assert selfupdate.news()["latest"] == "v2.0.0"
    real, calls = subprocess.run, []
    monkeypatch.setattr(subprocess, "run", lambda cmd, *a, **kw: calls.append(cmd) or real(cmd, *a, **kw))
    monkeypatch.setattr(updatecheck, "fetch_version", lambda *_a, **_k: pytest.fail("asks the panel"))
    n = release_notes(mac, capsys)
    assert n["version"] == "v2.0.0" and 0 <= time.time() - n["checked"] < 60
    assert n["notes"] == {"en": "## 2.0.0 (29 December 2026)\n", "id": "## 2.0.0 (29 Desember 2026)\n- caf\u00e9 \ufffd\n"}
    assert {c[3] for c in calls} <= {"rev-parse", "describe", "cat-file", "show", "remote"}
    assert git(mac.repo, "rev-parse", "HEAD") != git(mac.repo, "rev-parse", "origin/stable"), "the installed code stays as it was"


def test_a_check_that_failed_does_not_count_as_a_check(mac, capsys):
    mac.release("v2.0.0")
    selfupdate.news()
    mac.src.rename(mac.tmp / "gone")
    assert not selfupdate.news()["ok"]
    n = release_notes(mac, capsys)
    assert (n["ok"], n["version"], n["checked"]) == (True, "v2.0.0", 0)


def test_notes_without_git_or_with_a_huge_file(mac, monkeypatch, capsys):
    write(mac.src / "CHANGELOG.md", "x" * 3000, 0o644)
    write(mac.src / "CHANGELOG.id.md", "ok", 0o644)
    mac.release("v2.0.0")
    selfupdate.news()
    monkeypatch.setattr(selfupdate, "NOTES_MAX", 2000)
    assert release_notes(mac, capsys)["notes"] == {"id": "ok"}
    (mac.repo / ".git").rename(mac.tmp / "nogit")
    assert release_notes(mac, capsys) == {"ok": False, "version": "", "checked": 0, "url": "", "notes": {}}
