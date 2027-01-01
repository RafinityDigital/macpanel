"""A fake MacPanel for the tests of the test copies: the commands run as separate processes with the REAL sandbox-exec, git and PHP-FPM, in a fake HOME.

launchctl, nginx, mkcert and brew are stand-ins (previewkit_lab.py, sitebox.py). A database is a server that the test started itself, on its own port.
"""

import contextlib
import json
import os
import random
import shutil
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

from sitebox import Box

PHP = "8.4"
FPM = Path(f"/opt/homebrew/opt/php@{PHP}/sbin/php-fpm")


def fcgi(sock, file, uri="/"):
    """(status, body) of one page, asked from PHP-FPM as nginx does."""
    s = socket.socket(socket.AF_UNIX)
    s.settimeout(20)
    s.connect(str(sock))
    rec = lambda t, c: bytes([1, t, 0, 1, len(c) >> 8, len(c) & 255, 0, 0]) + c
    size = lambda n: bytes([n]) if n < 128 else (n | 0x80000000).to_bytes(4, "big")
    kv = b""
    for k, v in {"SCRIPT_FILENAME": str(file), "REQUEST_METHOD": "GET", "REQUEST_URI": uri, "GATEWAY_INTERFACE": "CGI/1.1", "SERVER_PROTOCOL": "HTTP/1.1"}.items():
        kv += size(len(k)) + size(len(v)) + k.encode() + v.encode()
    s.sendall(rec(1, bytes([0, 1, 0, 0, 0, 0, 0, 0])) + rec(4, kv) + rec(4, b"") + rec(5, b""))
    buf = b""
    while d := s.recv(65536):
        buf += d
    s.close()
    out, i = b"", 0
    while i + 8 <= len(buf):
        n = buf[i + 4] << 8 | buf[i + 5]
        if buf[i + 1] == 6:
            out += buf[i + 8 : i + 8 + n]
        i += 8 + n + buf[i + 6]
    head, _, body = out.decode(errors="replace").partition("\r\n\r\n")
    status = next((int(x.split()[1]) for x in head.splitlines() if x.lower().startswith("status:")), 200)
    return status, body


def ask(run, root, c):
    """(status, body) of the front page of a copy."""
    if c["kind"] == "static":
        f = Path(root) / "index.html"
        return (200, f.read_text()) if f.is_file() else (404, "")
    if c["kind"] in ("go", "python", "next", "node"):
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{c['port']}/", timeout=10) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, ""
    return fcgi(next(Path(run).glob("*.sock"), Path(run) / "none.sock"), Path(root) / "index.php")


class Kit(Box):
    def __init__(self, tmp, ports=None, keys=None):
        super().__init__(tmp, php=(PHP,))
        self.options = {"ports": ports or {}, "apps_from": random.randrange(3100, 3950)}
        self.write_options()
        self.cred = self.home / ".config/macminiops"
        self.cred.mkdir(parents=True)
        if keys:
            (self.cred / "db.env").write_text("".join(f"{k}={v}\n" for k, v in keys.items()))
        lab = self.ops / "scripts/macpanel"
        lab.write_text(f'#!/bin/bash\nexec "{sys.executable}" "{Path(__file__).with_name("previewkit_lab.py")}" "$@"\n')
        lab.chmod(0o755)

    def write_options(self, **more):
        self.options |= more
        (self.tmp / "options.json").write_text(json.dumps(self.options))

    def env(self):
        return super().env() | {
            "PREVIEW_KIT": str(self.tmp),
            "MACPANEL_BREW_PREFIX": str(self.brew),
            "MACPANEL_LANG": "id",
            "MISE_OFFLINE": "1",
            "npm_config_offline": "true",
            "PGPORT": str(self.options["ports"].get("pgsql", 1)),
            # The real folder, not the link in the fake home: a venv remembers the path of its Python, and the box does not follow a link that it cannot see
            **({"MISE_DATA_DIR": str(Path.home() / ".local/share/mise")} if self.options.get("mise") else {}),
        }

    def run(self, argv, stdin="", timeout=180):
        r = subprocess.run([*map(str, argv)], env=self.env(), input=stdin, capture_output=True, text=True, timeout=timeout, cwd=self.tmp, start_new_session=True)
        self.out = r.stdout + r.stderr
        return r.returncode

    def processes(self):
        """Every process of this test, parents first: those that name its folder, and what they started. The workers of PHP-FPM are only called "php-fpm: pool toko"; they
        stay for good when their master is killed without them."""
        ps = subprocess.run(["/bin/ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True).stdout.splitlines()
        rows = [(int(pid), int(parent), cmd) for pid, parent, cmd in (x.split(None, 2) for x in ps if len(x.split(None, 2)) == 3)]
        found = [pid for pid, _, cmd in rows if f"/{self.tmp.name}/" in cmd and pid != os.getpid()]
        for pid in found:  # grows while it is read
            found += [child for child, parent, _ in rows if parent == pid and child not in found and child != os.getpid()]
        return found

    def close(self):
        left = self.processes()
        for f in (self.tmp / "jobs").glob("*"):
            for stop in (os.killpg, os.kill):
                try:
                    stop(int(f.read_text()), signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    pass
        # PHP-FPM is in a process group of its own; its title has the path of its config, which is in the folder of this test. A worker that was started while the test
        # ended is in no file of jobs/, and starts its program again when it is asked to stop.
        for pid in [*left, *self.processes()]:
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.kill(pid, signal.SIGKILL)
        shutil.rmtree(self.tmp, ignore_errors=True)  # about 100 MB when the test installed something, and nothing else ever removes it

    def tools(self):
        """The runtimes that are on this Mac already; nothing is downloaded."""
        share = self.home / ".local/share"
        share.mkdir(parents=True)
        (share / "mise").symlink_to(Path.home() / ".local/share/mise")
        conf = self.home / ".config/mise/config.toml"
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text('[tools]\nnode = "24"\npnpm = "latest"\n')
        self.write_options(mise=True)

    def wait(self, seconds):
        time.sleep(seconds)

    def get(self, port):
        """What an app of this test says, as JSON."""
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=10) as r:
            return json.loads(r.read())

    def calls(self, clear=False):
        p = self.tmp / "calls"
        return p.read_text().splitlines() if p.exists() else []

    # ---------------------------------------------------------------- the parent

    def parent(self, files, name="toko", root=".", php=True, extra=(), untracked=None, port=0, site=True):
        """A site that was cloned from a repository. untracked: files that are only in the folder, such as .env. site=False: only the folder."""
        work, bare = self.tmp / "work" / name, self.tmp / "repos" / f"{name}.git"
        work.mkdir(parents=True)
        self.git(work, "init", "-q", "-b", "main")
        self.git(self.tmp, "init", "-q", "--bare", "-b", "main", bare)
        self.git(work, "remote", "add", "origin", bare)
        self.push(work, files)
        d = self.www / name
        self.git(self.tmp, "clone", "-q", bare, d)
        for rel, text in (untracked or {}).items():
            (d / rel).parent.mkdir(parents=True, exist_ok=True)
            (d / rel).write_text(text)
        if not site:
            return work
        self.ok("site", "add", name, port or d / root, *(["--php", PHP] if php and not port else []), *extra)
        return work

    def branch(self, work, name, files):
        """A branch from where the work tree is now, pushed; the work tree stays on it."""
        self.git(work, "checkout", "-q", "-B", name)
        self.push(work, files)

    # ---------------------------------------------------------------- what is there

    def record(self):
        f = self.ops / "preview/preview.json"
        return json.loads(f.read_text()) if f.exists() else {"copies": {}, "sites": {}}

    def copy(self, name):
        return self.record()["copies"].get(name)

    def page(self, name):
        c = self.copy(name)
        return ask(self.tmp / "r" / name, self.www / name / c["root"], c)

    def cut(self, where, how):
        (self.tmp / "cut").write_text(f"{where} {how}")

    def traces(self, name):
        """Every path of this MacPanel that has the name of the copy in it, and its database files. Its lock file is no trace: it is empty and is used again."""
        db = name.replace("-", "_")
        out = [
            str(p.relative_to(self.tmp))
            for top in (self.home, self.brew, self.tmp / "r", self.tmp / "jobs", self.tmp / "log")
            if top.exists()
            for p in top.rglob("*")
            if name in p.name or db in p.name
        ]
        return sorted(x for x in out if not x.endswith(f"deploy/{name}.lock"))
