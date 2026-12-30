"""`lab`, the name of the command before 1.10.0, ended in 1.13.0. It runs nothing for a person or for a task of theirs, and it still runs for the parts of an older
MacPanel that call it while that version is being replaced.

The second half updates a Mac from 1.9.1 and from 1.12.0 with the real code of those versions, taken from git: their install.sh, and their updater/run.py. The new
version is the code in this checkout. Fakes: Homebrew, launchctl, nginx and the rest of test_install_sh.py, the build, and the panel program. The last one is a process
with the name and the empty environment that the real one has; `ps` and the environment of launchd are what the answer depends on, and `ps` is the real one."""

import json
import os
import plistlib
import re
import shutil
import sqlite3
import subprocess
import sys
import threading
import types
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from labcli import autoupdate, backupcatch, cli, core, oldname, public, publictunnel, regproxy, securedns, selfupdate, warp, warpfull
from test_install_sh import Mac, script
from test_macpanel_command import in_terminal

REPO = Path(__file__).resolve().parents[2]
EN, ID = "lab: this name ended in MacPanel 1.13.0, so nothing was run.", "lab: nama ini berhenti di MacPanel 1.13.0, jadi tidak ada yang dijalankan."
# What launchd puts in XPC_SERVICE_NAME, and what stands there in a program that somebody opened.
OURS = [autoupdate.LABEL, backupcatch.LABEL, publictunnel.LABEL, public.LABEL + "toko", regproxy.LABEL, securedns.GUARD_LABEL, selfupdate.LABEL, warp.LABEL, warpfull.LABEL]
THEIRS = ["", "0", "application.com.apple.Terminal.1152921500311890129.1152921500311890134", "com.lab.job.cadang", "com.lab.worker.antrean", "id.contoh.com.macminiops.x", "com.macminiopsx"]


@pytest.fixture
def box(tmp_path):
    """The folders that install.sh makes, with a copy of cli/ so that a test can put a program next to `lab`."""
    root = tmp_path / "home/MacPanel"
    src = tmp_path / "src"
    (root / "server/scripts").mkdir(parents=True)
    shutil.copytree(REPO / "cli", src / "cli", symlinks=True, ignore=shutil.ignore_patterns("tests", "__pycache__"))
    (root / "server/panel").symlink_to(src)
    for n, to in {"lab": "lab", "macpanel": "lab", "taskrun.sh": "labcli/taskrun.sh", "backup.sh": "backup.sh", "addsite.sh": "addsite.sh"}.items():
        (root / "server/scripts" / n).symlink_to(f"../panel/cli/{to}")
    (src / "panel").write_text("")
    env = {"HOME": str(tmp_path / "home"), "MACPANEL_HOME": str(root), "PATH": "/usr/bin:/bin", "MACPANEL_LANG": "en", "PYTHONDONTWRITEBYTECODE": "1"}
    b = types.SimpleNamespace(tmp=tmp_path, root=root, src=src, env=env, lab=str(root / "server/scripts/lab"), panel=str(root / "server/panel/panel"))
    b.run = lambda *cmd, **more: subprocess.run([str(c) for c in cmd], capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60, env={**env, **more})
    return b


def ran(r):
    return r.returncode == 0 and r.stdout.startswith("MacPanel ") and r.stderr == ""


def ended(r, text=EN):
    return r.returncode == 1 and r.stdout == "" and r.stderr.startswith(text) and r.stderr.count("\n") == 1


# ---------------------------------------------------------------- a person, and a task of theirs


@pytest.mark.parametrize("service", THEIRS)
def test_nothing_runs_for_anybody_else(box, service):
    home = lambda: sorted(p.relative_to(box.tmp) for p in box.root.parent.rglob("*"))
    (box.root / "server/scripts/macpanel").unlink()  # every other command makes this link when it is not there
    before = home()
    for args in (["version"], ["--help"], ["backup", "run"], [], ["mr", "list"]):
        r = box.run(sys.executable, box.lab, *args, XPC_SERVICE_NAME=service)
        assert ended(r), r
    assert home() == before


def test_one_sentence_in_the_language_of_the_user_with_the_command_to_type(box):
    r = box.run(sys.executable, box.lab, "db", "passwd", "--password", "budi", MACPANEL_LANG="id")
    assert ended(r, ID) and r.stderr.endswith(f"Pakai macpanel dengan perintah yang sama: {box.root}/server/scripts/macpanel db ...\n"), "without `macpanel` in PATH: where it is"
    assert "budi" not in r.stderr, "the log of a task can be read by others than who wrote the command"
    links = box.tmp / "bin"
    links.mkdir()
    (links / "macpanel").symlink_to(box.root / "server/scripts/macpanel")
    r = box.run(sys.executable, box.lab, "db", "list", PATH=f"{links}:/usr/bin:/bin")
    assert ended(r) and r.stderr.endswith("Use macpanel with the same commands: macpanel db ...\n")
    r = box.run(sys.executable, box.lab, "budi", PATH=f"{links}:/usr/bin:/bin")
    assert r.stderr.endswith("the same commands: macpanel\n")
    (links / "macpanel").unlink()
    script(links / "macpanel", "exit 9")  # of another program
    assert f": {box.root}/server/scripts/macpanel db ..." in box.run(sys.executable, box.lab, "db", PATH=f"{links}:/usr/bin:/bin").stderr


def test_the_new_name_never_says_it(box):
    r = box.run(sys.executable, box.root / "server/scripts/macpanel", "version")
    assert ran(r)
    assert ran(box.run(sys.executable, box.src / "cli/macpanel", "version")), "scripts/deploy.sh, before install.sh has made any link"


def test_typed_in_a_terminal_and_in_a_script(box):
    out, code = in_terminal([sys.executable, box.lab, "version"], box.env)
    assert code == 1 and out.startswith(EN) and out.count("\n") == 1
    out, code = in_terminal(["/bin/bash", "-c", f"'{sys.executable}' '{box.lab}' version; exit 7"], box.env)
    assert code == 7 and out.startswith(EN)


@pytest.mark.macos  # /bin/zsh
def test_a_task_of_the_user_that_calls_it(box):
    """With the real program that runs a task (taskrun.sh). The path of `lab` is then in the words of its parent, which does not make the parent ours."""
    task = box.tmp / "home/.config/macminiops/tasks/cek.sh"
    task.parent.mkdir(parents=True)
    task.write_text(f"'{sys.executable}' '{box.lab}' version\n")
    log = box.tmp / "cek.log"
    runner = REPO / "cli/labcli/taskrun.sh"
    for cmd in ([sys.executable, box.lab, "version"], ["/bin/zsh", task], ["/bin/zsh", task, box.lab], ["/bin/zsh", task, box.panel, "serve"]):
        assert ended(box.run("/bin/bash", runner, "job.cek", log, *cmd, XPC_SERVICE_NAME="com.lab.job.cek")), cmd
    history = (box.tmp / "home/Library/Logs/lab/history/job.cek").read_text().splitlines()
    assert [ln.split()[-1] for ln in history if ln.startswith("E")] == ["1"] * 4, "the page Workers and cron shows the run as failed"


# ---------------------------------------------------------------- the parts of an older MacPanel


@pytest.mark.parametrize("label", OURS)
def test_a_launch_agent_of_ours_that_still_has_the_old_name(box, label):
    """launchd starts `lab` itself, or python with it. A shell in between would lose the label: macOS makes it 0 in every process that is forked."""
    assert ran(box.run(sys.executable, box.lab, "version", XPC_SERVICE_NAME=label))
    assert ran(box.run("/usr/bin/env", "python3", box.lab, "version", XPC_SERVICE_NAME=label)), "the first line of the program itself"


def as_program(path, *cmd):
    """A process that `ps` shows as `<path> ...`, like the panel, which waits for the command and ends with its code."""
    return ["/bin/bash", "-c", 'p=$1; shift; exec -a "$p" /bin/bash -c \'"$@"; exit $?\' serve "$@"', "x", str(path), *map(str, cmd)]


def test_the_old_panel_until_it_is_replaced(box):
    """It gives its children this environment (labCmd in internal/core/runner.go of 1.9.1), so nothing in there says who asks."""
    env = ["/usr/bin/env", "-i", f"PATH={box.env['PATH']}", f"HOME={box.env['HOME']}", f"MACPANEL_HOME={box.root}", "LANG=en_US.UTF-8"]
    assert ran(box.run(*as_program(box.panel, *env, sys.executable, box.lab, "version")))
    link = box.tmp / "brew-lab"  # 0.1.0 calls the link in Homebrew
    link.with_name("lab-link").mkdir()
    link = link.with_name("lab-link") / "lab"
    link.symlink_to(box.lab)
    assert ran(box.run(*as_program(box.panel, *env, sys.executable, link, "version")))
    for other in ("/x/panel", box.tmp / "panel", "panel"):
        assert ended(box.run(*as_program(other, *env, "MACPANEL_LANG=en", sys.executable, box.lab, "version"))), other


@pytest.mark.parametrize("name", ["backup.sh", "lab"])
def test_a_program_of_the_old_version_that_was_already_running(box, name):
    """backup.sh of 1.9.1 calls `lab backup prune` as its last step, which can be long after the code was replaced; `lab deploy` calls `lab worker restart`."""
    f = box.src / "cli" / name
    f.unlink()
    f.write_text(f"#!/bin/bash\n'{sys.executable}' '{box.src}/cli/labcli/../lab.real' version; exit $?\n")
    shutil.copy2(REPO / "cli/lab", box.src / "cli/lab.real")
    (box.src / "cli/lab.real").rename(box.src / "cli/labcli/lab")  # any file that is called `lab`: what counts is who starts it
    f.write_text(f"#!/bin/bash\nPYTHONPATH='{box.src}/cli' '{sys.executable}' '{box.src}/cli/labcli/lab' version; exit $?\n")
    assert ran(box.run("/bin/bash", box.root / "server/scripts" / name))
    own = box.tmp / name
    own.write_text(f.read_text())
    assert ended(box.run("/bin/bash", own)), "a script of the user by the same name"


PS = [  # the command as `ps` printed it on a Mac with MacPanel, with other folders
    ("{panel} serve --addr 127.0.0.1:9100 --hook-addr 127.0.0.1:9101 --origin https://panel.lab --ui {root}/server/panel/ui/dist", True),
    ("{panel} job backup-catchup", True),
    ("/opt/homebrew/Cellar/python@3.15/3.15.3/Frameworks/Python.framework/Versions/3.15/Resources/Python.app/Contents/MacOS/Python {root}/server/scripts/lab proxy serve", True),
    ("/opt/homebrew/bin/python3 -u {root}/server/scripts/lab deploy run toko", True),
    ("/bin/bash {root}/server/scripts/backup.sh", True),
    ("/bin/bash {root}/server/scripts/addsite.sh toko 4000", True),
    ("-zsh", False),
    ("/bin/zsh -il", False),
    ("/bin/zsh -c {root}/server/scripts/lab backup run; echo ok", False),
    ("/bin/zsh -lc {root}/server/scripts/lab backup run; echo ok", False),
    ("/bin/bash /Users/user/.config/macminiops/taskrun.sh job.cek /Users/user/Library/Logs/lab/cek.log {root}/server/scripts/lab backup run", False),
    ("/usr/sbin/cron", False),
    ("/sbin/launchd", False),
    ("npm run build", False),
    ("/opt/homebrew/bin/node /x/server.js {panel}", False),
    ("panel serve", False),
    ("", False),
]


@pytest.mark.parametrize(("line", "ours"), PS)
def test_who_the_parent_is(box, monkeypatch, line, ours):
    monkeypatch.setattr(oldname, "OPS", box.root / "server")
    monkeypatch.setattr(oldname, "OLDBIN", box.lab)
    monkeypatch.delenv("XPC_SERVICE_NAME", raising=False)
    monkeypatch.setattr(oldname, "_parent", lambda: line.format(panel=box.panel, root=box.root).split())
    assert oldname.called_by_us() is ours


def test_a_parent_that_cannot_be_read_does_not_stop_an_update(monkeypatch):
    monkeypatch.delenv("XPC_SERVICE_NAME", raising=False)
    for e in (PermissionError(1, "Operation not permitted"), FileNotFoundError(2, "ps"), subprocess.TimeoutExpired("ps", 10)):

        def ps(*a, _e=e, **k):
            raise _e

        monkeypatch.setattr(oldname.subprocess, "run", ps)
        assert oldname.called_by_us()


def test_who_asks_is_only_looked_at_for_the_old_name(monkeypatch):
    monkeypatch.setattr(oldname, "called_by_us", lambda: pytest.fail("not for macpanel"))
    monkeypatch.setitem(cli.HANDLERS, "version", lambda a: 0)
    monkeypatch.setattr(sys, "argv", ["macpanel", "version"])
    cli.main()
    assert core.PROG == "macpanel"


# ---------------------------------------------------------------- from 1.9.1 and from 1.12.0

OLD = {"1.9.1": ("v1.9.1",), "1.12.0": ("v1.12.0", "973f9b20")}
PANEL = """case "$1" in version) echo "MacPanel %s (commit x)";; user) echo "ci admin";; init-key) exit 3;; esac"""
LAUNCHCTL = """l="${2##*/}"; d="$STUB/loaded"; mkdir -p "$d"; pb() { /usr/libexec/PlistBuddy -c "Print :$1" "$d/$l" 2>/dev/null; }
case "$1" in
  bootstrap) l="$(basename "$3" .plist)"; [ ! -f "$d/$l" ] || exit 5; /usr/bin/plutil -lint -s "$3" || exit 1; cp "$3" "$d/$l";;
  bootout) [ -f "$d/$l" ] || exit 3; rm "$d/$l";;
  print) [ -f "$d/$l" ] || exit 113
    if [ "$(pb KeepAlive)" = true ]; then s=running c="(never exited)"; else s="not running" c=0; fi
    printf '%s = {\\n\\tstate = %s\\n\\targuments = {\\n' "$2" "$s"; pb ProgramArguments | sed -e 1d -e '$d' -e 's/^ */\\t\\t/'; printf '\\t}\\n\\truns = 1\\n\\tlast exit code = %s\\n}\\n' "$c";;
  print-disabled) exit 0;;
esac"""
# Runs in the installer of the new version at the moment when it waits for the jobs of the old panel: the code is new, the panel and the agents are old.
WINDOW = f"""LAB="$MACPANEL_HOME/server/scripts/@NAME@"; P="$MACPANEL_HOME/server/panel/panel"; PY="{sys.executable}"
say() {{ echo "$1 $2" >> "$STUB/window"; }}
clean=(/usr/bin/env -i "PATH=$PATH" "HOME=$HOME" "MACPANEL_HOME=$MACPANEL_HOME")
asked() {{ (exec -a "$P" /bin/bash -c '"$@"; exit $?' serve "${{clean[@]}}" "$@"); }}
asked "$LAB" version > /dev/null 2>&1; say panel $?
asked "$LAB" site list > /dev/null 2>&1; say panel-sites $?
for l in regproxy doh-guard; do
  f="$HOME/Library/LaunchAgents/com.macminiops.$l.plist"
  "${{clean[@]}}" "XPC_SERVICE_NAME=com.macminiops.$l" "$("$PB" -c 'Print :ProgramArguments:0' "$f")" "$("$PB" -c 'Print :ProgramArguments:1' "$f")" version > /dev/null 2>&1; say "$l" $?
done
"${{clean[@]}}" XPC_SERVICE_NAME=com.lab.job.cadang /bin/bash "$MACPANEL_HOME/server/panel/cli/labcli/taskrun.sh" job.cadang "$STUB/cadang.log" "$MACPANEL_HOME/server/scripts/lab" version > /dev/null 2>&1; say task $?
""".replace("$PB", "/usr/libexec/PlistBuddy")
DRIVER = """import sys
sys.path.insert(0, sys.argv[1])
import run
run.LAUNCHCTL, run.PAUSE_S, run.HEALTH_S, run.GIT = sys.argv[2], 0.01, 20, sys.argv[3]
run.Updater(sys.argv[1]).run()
"""


def git(at, *a):
    who = ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null", "-c", "commit.gpgsign=false", "-c", "tag.gpgsign=false"]
    r = subprocess.run(["git", "-C", str(at), *who, *a], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


class OldMac(Mac):
    """A Mac on which the real install.sh of an older version ran, from a clone of this repository, with two services, a cron job that calls `lab`, and a running panel."""

    def __init__(self, tmp, version):
        self.version, self.window = version, ""
        super().__init__(tmp)
        at = next((x for x in OLD[version] if not subprocess.run(["git", "-C", str(REPO), "cat-file", "-e", x + "^{commit}"], capture_output=True).returncode), None)
        if not at:
            pytest.fail(f"the code of {version} is not in this clone: git fetch --tags --unshallow")
        shutil.rmtree(self.src)
        git(self.tmp, "clone", "-q", "--shared", "--no-checkout", str(REPO), str(self.src))
        git(self.src, "checkout", "-q", "-B", "stable", at)
        self.old = git(self.src, "rev-parse", "HEAD")
        (self.stub / "key").touch()
        script(self.prefix / "bin/launchctl", LAUNCHCTL)
        built = self.build(self.tmp / "old", "v" + version)
        self.ok("--prebuilt", str(built), *(["--no-menubar"] if version != "1.9.1" else []))
        self.write_agents()
        db = self.home / ".config/macminiops/panel/panel.db"
        db.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(db) as c:
            c.execute("create table jobs(id, action, status)")
        self.new = self.next_version()

    def profile(self):
        return super().profile() + '(allow process-exec (with no-sandbox) (literal "/bin/ps"))\n'  # setuid root, which a sandbox refuses otherwise

    def build(self, at, version):
        (at / "ui/dist").mkdir(parents=True)
        (at / "ui/dist/index.html").write_text(version)
        for n in ("panel", "fwhelper"):
            script(at / n, PANEL % version)
        return at

    def py(self, code):
        """Runs code with the CLI of the version that is installed now."""
        env = {"HOME": str(self.home), "MACPANEL_HOME": str(self.root), "PATH": "/usr/bin:/bin", "PYTHONDONTWRITEBYTECODE": "1"}
        r = subprocess.run([sys.executable, "-c", f"import sys; sys.path.insert(0, {str(self.src / 'cli')!r})\n{code}"], capture_output=True, env=env)
        assert r.returncode == 0, r.stderr.decode()
        return r.stdout

    def write_agents(self):
        for label, code in {
            "regproxy": "from labcli import regproxy as m; d = m._plist()",
            "doh-guard": "from labcli import securedns as m; d = m.guard_plist()",
        }.items():
            self.agent(label).write_bytes(self.py(f"import plistlib\n{code}\nsys.stdout.buffer.write(plistlib.dumps(d))"))
            shutil.copy(self.agent(label), self.stub / "loaded" / self.agent(label).stem)
        task = {"Label": "com.lab.job.cadang", "ProgramArguments": [str(self.root / "server/scripts/lab"), "backup", "run"], "StartInterval": 86400, "WorkingDirectory": str(self.root / "wwwroot")}
        self.task = self.home / "Library/LaunchAgents/com.lab.job.cadang.plist"
        self.task.write_bytes(plistlib.dumps(task))
        shutil.copy(self.task, self.stub / "loaded" / self.task.stem)

    def next_version(self):
        """The code of this checkout as a commit on top, with a build that takes no time and a wait in which the window script runs."""
        at = self.tmp / "next"
        git(self.src, "worktree", "add", "-q", "--detach", str(at), self.old)
        files = subprocess.run(["git", "ls-files", "-co", "--exclude-standard"], cwd=REPO, capture_output=True, text=True, check=True).stdout.splitlines()
        git(at, "rm", "-rqf", ".")
        for f in files:
            if f.startswith(("cli/", "scripts/", "nginx/", "docs/", "ui/pnpm-lock.yaml", "install.sh", ".gitignore")) and not f.startswith("cli/tests/") and os.path.lexists(REPO / f):
                (at / f).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(REPO / f, at / f, follow_symlinks=False)
        self.build(at / "made", "v9.0.0")
        script(at / "scripts/build.sh", '[ "${1:-}" != --missing ] || exit 0\ncd "$(dirname "$0")/.."; mkdir -p ui; cp -R made/ui/dist ui/; cp made/panel made/fwhelper .')
        wait = (at / "scripts/wait-jobs.sh").read_text()
        (at / "scripts/wait-jobs.sh").write_text(wait.replace("set -euo pipefail\n", 'set -euo pipefail\n[ -z "${WINDOW:-}" ] || /bin/bash "$WINDOW"\n', 1))
        git(at, "add", "-A", "-f")
        git(at, "commit", "-qm", "next")
        new = git(at, "rev-parse", "HEAD")
        git(self.src, "worktree", "remove", "--force", str(at))
        w = self.tmp / "window.sh"
        w.write_text(WINDOW.replace("@NAME@", "lab" if self.version == "1.9.1" else "macpanel"))
        self.env["WINDOW"] = str(w)
        return new

    def seen(self):
        return dict(ln.split() for ln in (self.stub / "window").read_text().splitlines())

    def as_person(self, name, *a):
        env = {"HOME": str(self.home), "MACPANEL_HOME": str(self.root), "PATH": f"{self.prefix}/bin:/usr/bin:/bin", "MACPANEL_LANG": "en", "STUB": str(self.stub), "PYTHONDONTWRITEBYTECODE": "1"}
        return subprocess.run([str(self.prefix / "bin" / name), *a], capture_output=True, text=True, env=env, timeout=60)

    def update_from_the_panel(self):
        """What selfupdate.start of the old version does: its own run.py, copied, as a job of launchd."""
        at = self.home / ".config/macminiops/self-update"
        at.mkdir(parents=True)
        shutil.copyfile(self.src / "cli/labcli/updater/run.py", at / "run.py")
        (at / "driver.py").write_text(DRIVER)
        mac = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                up = (mac.stub / "loaded/com.macminiops.panel").exists()
                v = subprocess.run([str(mac.src / "panel"), "version"], capture_output=True, text=True, env={"STUB": str(mac.stub), "PATH": "/usr/bin:/bin"}).stdout.split()[1] if up else ""
                self.send_response(200 if up else 502)
                self.end_headers()
                self.wfile.write(json.dumps({"version": v}).encode())

            def log_message(self, *_):
                pass

        srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.port, log = srv.server_port, self.home / "Library/Logs/macminiops-self-update.log"
        job = {
            "repo": self.src,
            "root": self.root,
            "home": self.home,
            "log": log,
            "label": selfupdate.LABEL,
            "health": f"http://127.0.0.1:{self.port}/healthz",
            "from": "v" + self.version,
            "to": "v9.0.0",
        }
        job = {k: str(v) for k, v in job.items()} | {"head": self.old, "old": self.old, "new": self.new, "resume": False, "package": False}
        (at / "job.json").write_text(json.dumps(job))
        env = {"HOME": self.home, "MACPANEL_HOME": self.root, "PATH": f"{self.prefix}/bin:/usr/bin:/bin:/usr/sbin:/sbin", "MACPANEL_LANG": "en", "LANG": "en_US.UTF-8", "CI": "1"}
        env |= {"XPC_SERVICE_NAME": selfupdate.LABEL, "STUB": self.stub, "MACPANEL_BREW_PREFIX": self.prefix, "TMPDIR": self.tmp / "t", "MACPANEL_RESOLVER_DIR": self.tmp / "resolver"}
        env |= {"MACPANEL_DNS_DIR": self.tmp / "MacPanelDNS", "MACPANEL_RETRY_DELAY": "0", "MACPANEL_CHECK_WAIT": "0", "PYTHONDONTWRITEBYTECODE": "1", "GIT_CONFIG_GLOBAL": "/dev/null", **self.env}
        cmd = ["/usr/bin/sandbox-exec", "-p", self.profile(), sys.executable, at / "driver.py", at, self.prefix / "bin/launchctl", "/usr/bin/git"]
        try:
            r = subprocess.run([str(c) for c in cmd], env={k: str(v) for k, v in env.items()}, capture_output=True, text=True, timeout=240)
        finally:
            srv.shutdown()
            srv.server_close()
        self.out = r.stdout + r.stderr + log.read_text()
        return json.loads((at / "state.json").read_text())


def is_updated(m):
    """How every way to the new version has to end."""
    assert m.seen() == {"panel": "0", "panel-sites": "0", "regproxy": "0", "doh-guard": "0", "task": "1"}, m.out
    new = str(m.root / "server/scripts/macpanel")
    for label in ("regproxy", "doh-guard"):
        args = plistlib.loads(m.agent(label).read_bytes())["ProgramArguments"]
        assert args[1] == new and plistlib.loads((m.stub / f"loaded/com.macminiops.{label}").read_bytes())["ProgramArguments"] == args, label
    assert "lab" in " ".join(plistlib.loads(m.task.read_bytes())["ProgramArguments"]).split("/")[-1], "a task of the user is never changed"
    assert m.as_person("macpanel", "version").returncode == 0
    r = m.as_person("lab", "backup", "run")
    assert ended(r) and r.stderr.endswith("macpanel backup ...\n"), "the link of who had it says where to go"


@pytest.mark.macos
@pytest.mark.parametrize("version", OLD)
def test_the_update_from_the_panel(tmp_path, version):
    m = OldMac(tmp_path, version)
    before = plistlib.loads(m.agent("regproxy").read_bytes())["ProgramArguments"][1]
    assert before == str(m.root / "server/scripts" / ("lab" if version == "1.9.1" else "macpanel"))
    assert (m.prefix / "bin/lab").is_symlink()
    s = m.update_from_the_panel()
    assert (s["state"], s["error"], s["to"]) == ("ok", "", "v9.0.0"), m.out
    is_updated(m)
    said = "job 'cadang' fails: it still calls lab (its command), a name that ended in 1.13.0. Change lab to macpanel: macpanel job edit cadang --cmd"
    assert m.out.count("PERINGATAN: " + said) == 1 and re.search(r"Steps left for you[^\0]*\d\. " + re.escape(said), m.out), "the log that the page Updates shows, also at its end"


@pytest.mark.macos
@pytest.mark.parametrize("version", OLD)
def test_the_update_by_hand(tmp_path, version):
    m = OldMac(tmp_path, version)
    git(m.src, "merge", "-q", "--ff-only", m.new)
    m.ok("--prebuilt", str(m.build(m.tmp / "new", "v9.0.0")))
    is_updated(m)


@pytest.mark.macos
def test_make_deploy_from_1_9_1(tmp_path):
    """`git pull && make deploy` does not run install.sh: there is no link to `macpanel` yet when deploy.sh calls the new code."""
    m = OldMac(tmp_path, "1.9.1")
    assert not (m.root / "server/scripts/macpanel").exists()
    git(m.src, "merge", "-q", "--ff-only", m.new)
    script(m.prefix / "bin/sleep", "exit 0")
    env = {
        "HOME": m.home,
        "MACPANEL_HOME": m.root,
        "PATH": f"{m.prefix}/bin:/usr/bin:/bin:/usr/sbin:/sbin",
        "STUB": m.stub,
        "MACPANEL_BREW_PREFIX": m.prefix,
        "TMPDIR": m.tmp / "t",
        "FAIL": "",
        **m.env,
    }
    r = subprocess.run(
        ["/usr/bin/sandbox-exec", "-p", m.profile(), "/bin/bash", str(m.src / "scripts/deploy.sh")], env={k: str(v) for k, v in env.items()}, capture_output=True, text=True, timeout=120
    )
    m.out = r.stdout + r.stderr
    assert r.returncode == 0 and "WARNING" not in m.out, m.out
    is_updated(m)


@pytest.mark.macos
def test_going_back_to_1_9_1_works_with_the_new_code_still_there(tmp_path):
    """run.py of 1.9.1 puts the old program back also when `git reset --keep` refuses, and then guards the sites again with `lab waf install`."""
    m = OldMac(tmp_path, "1.9.1")
    git(m.src, "merge", "-q", "--ff-only", m.new)
    env = {**os.environ, "HOME": str(m.home), "MACPANEL_HOME": str(m.root), "XPC_SERVICE_NAME": selfupdate.LABEL}
    code = 'import run, sys; u = run.Updater.__new__(run.Updater); u.repo = "/"; u.log = sys.stdout; sys.exit(u.sh(sys.argv[1], "waf", "install", "--help"))'
    r = subprocess.run([sys.executable, "-c", code, m.root / "server/scripts/lab"], cwd=m.src / "cli/labcli/updater", env=env, capture_output=True, text=True)
    assert r.returncode == 0 and "waf install" in r.stdout and EN not in r.stdout, r.stdout + r.stderr
