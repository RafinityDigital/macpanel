"""What to know before installing something with Homebrew: download size, disk space, and which program holds the port. Read-only.

Sizes come from Homebrew itself (`brew install --dry-run`, `brew info`), so they stay right when versions change. A size that cannot be read is None,
not zero: the panel says it is unknown instead of promising a 0 MB download.
"""

import re
import socket
import subprocess
from types import SimpleNamespace

from labcli.core import BREW, sh
from labcli.exposure import parse_lsof

LSOF = "/usr/sbin/lsof"
WAIT = 30  # seconds per brew command: without internet it keeps retrying far longer than anyone waits for a dialog
UNIT = {"B": 1, "KB": 1e3, "MB": 1e6, "GB": 1e9}
NAME = r"([a-z0-9][a-z0-9@._+-]*)"
SIZED = re.compile(NAME + r"\s.*\(([\d.]+)([KMG]?B)\)")  # `mysql@8.0  8.0.46_7  (83.4MB)` and `protobuf 37.0 -> 37.1 (3.9MB)`
DEPS = re.compile(r"==> Would (?:install|upgrade) \d+ dependenc(?:y|ies) for ")
TITLE = re.compile("==> " + NAME + ": ")
INSTALLED = re.compile(r"Installed Size: ([\d.]+)([KMG]?B)")


def _bytes(n, unit):
    return int(float(n) * UNIT[unit])


def parse_dry_run(text):
    """(download size per package, dependencies that come along) from `brew install --dry-run`."""
    sizes, deps, listing = {}, [], False
    for ln in text.splitlines():
        if ln.startswith("==>"):
            listing = bool(DEPS.match(ln))
        elif m := SIZED.fullmatch(ln.strip()):
            sizes[m[1]] = _bytes(m[2], m[3])
        elif listing and (m := re.match(NAME + r"(?:\s|$)", ln)) and m[1] not in deps:
            deps.append(m[1])
    return sizes, deps


def parse_info(text):
    """{package: installed size} from `brew info`. A package that is already installed prints no size."""
    out, cur = {}, None
    for ln in text.splitlines():
        if m := TITLE.match(ln):
            cur = m[1]
        elif cur and (m := INSTALLED.match(ln)):
            out[cur] = _bytes(m[1], m[2])
    return out


def brew_need(formula, run=sh, brew=BREW):
    """{download, packages, disk}: bytes to download, number of packages, and disk space used (download + result). None = Homebrew cannot tell."""

    def ask(*args):
        try:
            return run([brew, *args], timeout=WAIT).stdout or ""
        except (OSError, subprocess.TimeoutExpired):
            return ""

    sizes, deps = parse_dry_run(ask("install", "--dry-run", formula))
    names = [formula, *(d for d in deps if d != formula)]
    if deps:  # a dependency's size is only printed when it is named on the command line
        sizes = {**parse_dry_run(ask("install", "--dry-run", *names))[0], **sizes}
    download = sum(sizes[n] for n in names) if all(n in sizes for n in names) else None
    room = {} if download is None else parse_info(ask("info", *names))
    return dict(download=download, packages=len(names), disk=download + sum(room.values()) if formula in room else None)


def port_open(port):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def port_user(port, run=sh, lsof=LSOF, is_open=port_open):
    """The program holding this port: {name, cmd, pid, path}. name = the app name (DBngin, Docker) when there is one, because that is what people know and can
    quit. name "" = something answers, but it belongs to another user (root), so lsof without sudo cannot see it. None = the port is free."""
    if not is_open(port):
        return None

    def ask(*cmd):
        try:
            return run(list(cmd), timeout=20)
        except (OSError, subprocess.TimeoutExpired):
            return SimpleNamespace(stdout="")

    rows = [r for r in parse_lsof(ask(lsof, "+c", "0", "-nP", f"-iTCP:{port}", "-sTCP:LISTEN", "-Fpcn").stdout or "") if r["port"] == port]
    if not rows:
        return dict(name="", cmd="", pid=None, path="")
    pid, cmd = rows[0]["pid"], rows[0]["cmd"]
    path = (ask("/bin/ps", "-o", "comm=", "-p", str(pid)).stdout or "").strip()
    app = re.search(r"/([^/]+)\.app/", path)
    return dict(name=app[1] if app else cmd, cmd=cmd, pid=pid, path=path)
