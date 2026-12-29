"""macpanel repos: which git repositories on this Mac hold work that exists nowhere else.

Looks at wwwroot, ~/Developer and the extra backup folders. Only reads, never contacts the server: a commit that is on no remote-tracking branch has not been
sent from here, and that is known without a network. The panel shows the stored result and warns about commits that have waited for a week."""

import json
import os
import re
import subprocess
import time
from pathlib import Path

from labcli import backupdest, backupfolders
from labcli.core import HOME, ROOT, die

STATE = HOME / ".config/macminiops/repos.json"
GIT = "/usr/bin/git"
DEPTH = 4
MAX_REPOS = 200
MAX_DIRS = 20_000
SECS = 30
SKIP = {"node_modules", "vendor", "__pycache__", "dist", "build", "storage", "Pods", "DerivedData"}
ENV = {"PATH": "/usr/bin:/bin", "HOME": str(HOME), "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "GIT_CONFIG_NOSYSTEM": "1"}
URL = re.compile(r"^(?:[a-z+]+://)?(?:[^@/]*@)?([A-Za-z0-9.-]+)(?::\d+/|[:/])([A-Za-z0-9._~/-]{1,200}?)(?:\.git)?/?\Z")


def tilde(p):
    s = str(p)
    return "~" + s[len(str(HOME)) :] if s.startswith(f"{HOME}/") else s


def roots():
    out = [ROOT / "wwwroot", HOME / "Developer"]
    return [p for p in [*out, *(HOME / r["path"] for r in backupfolders.read())] if p.is_dir()]


def find(tops):
    """The folders with a .git of their own. Does not look inside a repository (its submodules belong to it) or through links."""
    out, seen, todo = [], 0, [(Path(p), 0) for p in reversed(tops)]
    while todo and seen < MAX_DIRS and len(out) < MAX_REPOS:
        d, deep = todo.pop()
        seen += 1
        if (d / ".git").is_dir():
            out.append(d)
            continue
        if deep >= DEPTH:
            continue
        try:
            with os.scandir(d) as it:
                sub = sorted(e.name for e in it if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and e.name not in SKIP)
        except OSError:
            continue
        todo += [(d / n, deep + 1) for n in reversed(sub)]
    return list(dict.fromkeys(out))


def git(d, *args):
    """Output of a git command that only reads, None when it failed. No fsmonitor: that setting of a repository can name a program to run."""
    try:
        r = subprocess.run([GIT, "-c", "core.fsmonitor=false", "-C", str(d), *args], env=ENV, stdin=subprocess.DEVNULL, capture_output=True, text=True, errors="replace", timeout=SECS)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def remote_name(url):
    """host/path without a name or token in front of it; "" for a folder on this Mac, which is not another place."""
    m = URL.match((url or "").strip())
    return f"{m.group(1)}/{m.group(2)}" if m and not (url or "").startswith(("/", ".", "~", "file:")) else ""


def look(d):
    urls = [x.split("\t")[1].rsplit(" ", 1)[0] for x in (git(d, "remote", "-v") or "").splitlines() if "\t" in x]
    remote = next((n for n in map(remote_name, urls) if n), "")
    waiting = git(d, "rev-list", "--timestamp", "--branches", "--not", "--remotes") if git(d, "for-each-ref", "--count=1", "refs/heads") else ""
    at = [int(x.split()[0]) for x in (waiting or "").splitlines() if x[:1].isdigit()]
    status = git(d, "status", "--porcelain", "--untracked-files=normal", "--ignore-submodules=dirty")
    sent = git(d, "for-each-ref", "--sort=-committerdate", "--count=1", "--format=%(committerdate:unix)", "refs/remotes") or ""
    return {
        "path": tilde(d),
        "remote": remote,
        "branch": (git(d, "symbolic-ref", "--short", "-q", "HEAD") or "").strip()[:100],
        "commits": len(at),
        "oldest": min(at, default=0),
        "dirty": len(status.splitlines()) if status is not None else 0,
        "stash": len((git(d, "stash", "list", "--format=%h") or "").splitlines()),
        "sent": int(sent) if sent.strip().isdigit() else 0,
        "unread": waiting is None or status is None,
    }


def load():
    st = backupdest.read_json(STATE)
    pick = lambda k: st[k] if isinstance(st.get(k), list) else []
    return {"at": int(st.get("at") or 0), "repos": [r for r in pick("repos") if isinstance(r, dict)], "muted": [p for p in pick("muted") if isinstance(p, str)]}


def save(st):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_name(STATE.name + ".tmp")
    tmp.write_text(json.dumps(st, indent=1))
    os.chmod(tmp, 0o600)
    os.replace(tmp, STATE)


def show(st):
    print(json.dumps({"at": st["at"], "repos": [dict(r, muted=r.get("path") in st["muted"]) for r in st["repos"]], "roots": [tilde(p) for p in roots()]}))


def cmd(a):
    st = load()
    if a.act == "scan":
        st = {"at": int(time.time()), "repos": [look(d) for d in find(roots())], "muted": load()["muted"]}
        save(st)
    elif a.act in ("mute", "unmute"):
        if a.path not in [r.get("path") for r in st["repos"]]:
            die("repo itu tidak ada di daftar. Periksa ulang dulu")
        left = [p for p in st["muted"] if p != a.path]
        save({**st, "muted": [*left, a.path] if a.act == "mute" else left})
        print("OK: " + (f"{a.path} tidak diingatkan lagi" if a.act == "mute" else f"{a.path} diingatkan lagi"))
        return
    show(st)
