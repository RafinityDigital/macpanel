"""Replaces MacPanel with a newer version. Started by `macpanel update apply panel` (cli/labcli/selfupdate.py) as a launchd job of its own, because the panel, and
every job it started, is stopped halfway.

`lab` copies this file next to the state first: the checkout it comes from changes while it runs. So: standard library only, nothing from labcli.

The new version is made ready in a separate folder: the finished build from its release page, or else built here. Until that has worked nothing in use is touched;
after that, every failure puts the old version back.
This file belongs to the version that is replaced, and it runs scripts of the NEW one: fetch-package.sh, build.sh, wait-jobs.sh and install.sh.
State for the panel: state.json (step and error are codes that the UI translates; internal/updates/self.go reads them)."""

import contextlib
import fcntl
import json
import os
import shutil
import signal
import sqlite3
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

LABEL = "com.macminiops.panel"
BEAT_S = 5
PAUSE_S = 2
HEALTH_S = 90
LOCK_S = 60
GIT = "/usr/bin/git"
LAUNCHCTL = "/bin/launchctl"
# Exit codes of scripts/fetch-package.sh that allow building instead: no package for this commit, and no download. 124 = it took longer than FETCH_S.
MAY_BUILD = (20, 21, 124)
FETCH_S = 2700
BUILD_BYTES = 3e9  # same as NEED_GB in cli/labcli/selfupdate.py


class Fail(Exception):
    """args[0] = the error code for the UI."""


class Updater:
    def __init__(self, box):
        self.box = Path(box)
        self.job = json.loads((self.box / "job.json").read_text())
        self.repo, self.root, self.home = (Path(self.job[k]) for k in ("repo", "root", "home"))
        self.build, self.package, self.old = self.box / "build", self.box / "package", self.box / "previous"
        self.new = self.build  # the folder with the finished panel, fwhelper and ui/dist
        self.nginx = self.root / "server/nginx"
        self.plist = self.home / f"Library/LaunchAgents/{LABEL}.plist"
        self.db = self.home / ".config/macminiops/panel/panel.db"
        self.gui = f"gui/{os.getuid()}"
        self.log = open(self.job["log"], "a", buffering=1)  # noqa: SIM115 - open until the process ends
        self.state = {"state": "running", "step": "build", "from": self.job["from"], "to": self.job["to"], "error": "", "started": int(time.time()), "ended": 0, "pid": os.getpid()}
        self.lock_fd = -1
        self.done = threading.Event()
        self.touched = False  # from here on the old version has to be put back when something fails

    # ---- small tools

    def say(self, line):
        self.log.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {line}\n")

    def save(self, **kw):
        self.state.update(kw)
        tmp = self.box / "state.json.new"
        tmp.write_text(json.dumps(self.state))
        tmp.chmod(0o600)
        os.replace(tmp, self.box / "state.json")

    def step(self, name):
        self.say(f"== {name}")
        self.save(step=name)

    def beat(self):
        """The panel tells an update that was cut off (the Mac restarted) from a slow one by the age of the file."""
        while not self.done.wait(BEAT_S):
            with contextlib.suppress(OSError):
                os.utime(self.box / "state.json")

    def sh(self, *cmd, cwd=None, timeout=120, **env):
        self.say("$ " + " ".join(map(str, cmd)))
        try:
            p = subprocess.Popen([str(c) for c in cmd], cwd=str(cwd or self.repo), stdin=subprocess.DEVNULL, stdout=self.log, stderr=self.log, start_new_session=True, env={**os.environ, **env})
        except OSError as e:
            self.say(str(e))
            return 127
        try:
            return p.wait(timeout)
        except subprocess.TimeoutExpired:
            self.say(f"stopped after {timeout} s")
            with contextlib.suppress(OSError):
                os.killpg(p.pid, signal.SIGKILL)
            p.wait()
            return 124

    def read(self, *cmd):
        r = subprocess.run([str(c) for c in cmd], cwd=str(self.repo), stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=60)
        return r.stdout.strip() if r.returncode == 0 else ""

    def running_version(self):
        try:
            direct = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            with direct.open(self.job["health"], timeout=3) as r:
                return str(json.load(r).get("version", ""))
        except (OSError, ValueError, AttributeError):
            return ""

    def answers(self, version):
        end = time.monotonic() + HEALTH_S
        while True:
            if self.running_version() == version:
                return True
            if time.monotonic() > end:
                self.say(f"the panel does not answer as {version}")
                return False
            time.sleep(PAUSE_S)

    # ---- forward

    def make_build(self):
        self.drop_build()
        if self.sh(GIT, "worktree", "add", "--detach", "--force", self.build, self.job["new"]):
            raise Fail("code")
        if self.job.get("package") and self.get_package():
            self.new = self.package
        elif self.sh("/bin/bash", self.build / "scripts/build.sh", cwd=self.build, timeout=2400):
            raise Fail("build")
        # Started once before anything is replaced: a program that macOS refuses to run must not take the place of one that works.
        r = subprocess.run([str(self.new / "panel"), "version"], capture_output=True, text=True, timeout=60)
        self.say((r.stdout + r.stderr).strip())
        if r.returncode or self.job["to"] not in r.stdout:
            raise Fail("build")

    def get_package(self):
        """True when the finished build is there and checked, False when it has to be built here. A package that is refused is never replaced by building."""
        rc = self.sh("/bin/bash", self.build / "scripts/fetch-package.sh", self.package, cwd=self.build, timeout=FETCH_S)
        if rc == 0:
            return True
        if rc not in MAY_BUILD:
            raise Fail("package")
        missing = self.read("/bin/bash", self.build / "scripts/build.sh", "--missing").split()
        if missing or shutil.disk_usage(self.box).free < BUILD_BYTES:
            self.say(f"it cannot be built here either: {'no ' + ', '.join(missing) if missing else 'not enough disk space'}")
            raise Fail("download")
        self.say("building it here instead")
        return False

    def drop_build(self):
        for d in self.box.glob("package*"):  # also what a download that was killed left behind
            shutil.rmtree(d, ignore_errors=True)
        if self.build.exists():
            self.sh(GIT, "worktree", "remove", "--force", self.build)
            shutil.rmtree(self.build, ignore_errors=True)
        self.sh(GIT, "worktree", "prune")

    def keep_old(self):
        """Everything install.sh replaces. After an update that was cut off halfway the copy of that time is the good one, so it stays."""
        if self.job.get("resume") and (self.old / "whole").exists():
            self.say("keeping the copy from the update that was cut off")
            return
        shutil.rmtree(self.old, ignore_errors=True)
        self.old.mkdir(mode=0o700)
        try:
            for n in ("panel", "fwhelper"):
                shutil.copy2(self.repo / n, self.old / n)
            shutil.copytree(self.repo / "ui/dist", self.old / "dist")
            shutil.copy2(self.plist, self.old / "agent.plist")
            for f in self.nginx_files():
                to = self.old / "nginx" / f.relative_to(self.nginx)
                to.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(f, to)
            with contextlib.closing(sqlite3.connect(f"file:{self.db}?mode=ro", uri=True)) as src, contextlib.closing(sqlite3.connect(self.old / "panel.db")) as dst:
                src.backup(dst)
            (self.old / "panel.db").chmod(0o600)
            (self.old / "whole").touch()
        except (OSError, shutil.Error, sqlite3.Error) as e:
            self.say(f"the old version could not be saved: {e}")
            raise Fail("save") from e

    def nginx_files(self):
        files = [self.nginx / "nginx.conf", self.nginx / "sites/panel.conf", *sorted((self.nginx / "snippets").glob("*.conf")), *sorted((self.nginx / "guard").glob("*.conf"))]
        return [f for f in files if f.is_file()]

    def switch(self):
        # Again, right before it counts: getting here can take minutes.
        if self.read(GIT, "status", "--porcelain", "--untracked-files=no") or self.read(GIT, "rev-parse", "HEAD") != self.job["head"]:
            raise Fail("changed")
        self.touched = True
        if self.sh(GIT, "merge", "--ff-only", self.job["new"]):
            raise Fail("code")
        # The exit code also reports things that are not about the new version (a certificate, DNS), so what counts is the panel that answers.
        rc = self.sh("/bin/bash", self.repo / "install.sh", "--yes", "--prebuilt", self.new, timeout=2400, DEPLOY_WAIT="600")
        self.say(f"install.sh ended with {rc}")
        self.step("check")
        if not self.answers(self.job["to"]):
            raise Fail("start")
        return rc

    # ---- back

    def restart(self):
        self.sh(LAUNCHCTL, "bootout", f"{self.gui}/{LABEL}")
        for _ in range(10):  # bootout finishes in the background; a bootstrap that comes too early fails
            time.sleep(PAUSE_S)
            if self.sh(LAUNCHCTL, "bootstrap", self.gui, self.plist) == 0:
                return

    def put_back(self):
        """True when the old version answers again."""
        head = self.read(GIT, "rev-parse", "HEAD")
        if head != self.job["old"] and self.sh(GIT, "reset", "--keep", self.job["old"]):
            self.say("the code could not be put back; the old program is, so the panel works")
        for n in ("panel", "fwhelper"):
            shutil.copy2(self.old / n, self.repo / f"{n}.old")
            os.replace(self.repo / f"{n}.old", self.repo / n)
        shutil.rmtree(self.repo / "ui/dist", ignore_errors=True)
        shutil.copytree(self.old / "dist", self.repo / "ui/dist")
        shutil.copy2(self.old / "agent.plist", self.plist)
        changed = False
        for f in sorted((self.old / "nginx").rglob("*.conf")):
            to = self.nginx / f.relative_to(self.old / "nginx")
            if not to.exists() or to.read_bytes() != f.read_bytes():
                shutil.copy2(f, to)
                changed = True
        if changed and self.sh("nginx", "-t") == 0:
            self.sh("nginx", "-s", "reload")
        # The newer version may have moved the line that guards a site from its own configuration into an access list that is the old one again: `lab` of the old
        # version puts it back. The sites themselves are not in the copy, because somebody can have changed one in the meantime.
        self.sh(self.root / "server/scripts/macpanel", "waf", "install")
        self.sh("/bin/bash", self.repo / "scripts/guide.sh", "install")
        self.restart()
        if self.answers(self.job["from"]):
            return True
        # A newer version may have left the database in a shape the old one cannot read.
        self.say("putting the database back as well")
        self.sh(LAUNCHCTL, "bootout", f"{self.gui}/{LABEL}")
        time.sleep(PAUSE_S)
        for end in ("-wal", "-shm"):
            Path(f"{self.db}{end}").unlink(missing_ok=True)
        os.replace(self.db, f"{self.db}.failed-update")
        shutil.copy2(self.old / "panel.db", self.db)
        self.restart()
        return self.answers(self.job["from"])

    # ---- all of it

    def lock(self):
        """The same lock as every other package job (cli/labcli/pkglock.py). `lab` still holds it for a moment when this starts."""
        self.lock_fd = fd = os.open(self.home / ".config/macminiops/update.lock", os.O_RDWR | os.O_CREAT, 0o600)
        end = time.monotonic() + LOCK_S
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > end:
                    raise Fail("busy") from None
                time.sleep(1)
        os.ftruncate(fd, 0)
        os.pwrite(fd, json.dumps({"pid": os.getpid(), "what": "update panel"}).encode(), 0)

    def forward(self):
        self.lock()
        self.make_build()
        self.step("wait")
        if self.sh("/bin/bash", self.build / "scripts/wait-jobs.sh", "waiting for running panel jobs", timeout=2000, DEPLOY_WAIT="1800"):
            raise Fail("busy")
        self.step("save")
        self.keep_old()
        self.step("install")
        return self.switch()

    def run(self):
        self.save()
        threading.Thread(target=self.beat, daemon=True).start()
        self.say(f"MacPanel {self.job['from']} -> {self.job['to']}")
        try:
            rc = self.forward()
            result = {"state": "ok", "error": "checks" if rc else ""}
        except Exception as e:  # whatever it is: the old version has to come back
            code = e.args[0] if isinstance(e, Fail) else "unknown"
            self.say(f"FAILED: {code} ({e!r})")
            result = {"state": "failed", "error": code}
            if self.touched:
                self.save(step="undo", error=code)
                try:
                    back = self.put_back()
                except Exception as e2:
                    self.say(f"putting the old version back failed: {e2!r}")
                    back = False
                result["state"] = "undone" if back else "broken"
        with contextlib.suppress(Exception):
            self.drop_build()
        self.say(f"result: {result}")
        self.save(ended=int(time.time()), **result)
        if self.lock_fd >= 0:
            os.close(self.lock_fd)
        return result


if __name__ == "__main__":
    u = Updater(sys.argv[1])
    u.run()
    # Last: this ends the launchd job, and with it this process. Without it the job stays listed until the next login.
    subprocess.run([LAUNCHCTL, "bootout", f"{u.gui}/{u.job['label']}"], capture_output=True)
