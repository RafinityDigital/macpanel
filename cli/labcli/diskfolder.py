"""macpanel sys folder: what takes up the space inside one folder, one level at a time, and when it was last used or changed. Only reads.

Answers "why is Application Support so big?" from the panel. Every item at this level is walked once; sizes are the blocks on disk, a file with several names
counts once, links are not followed and other disks are not entered. A time limit keeps a huge folder from hanging the page: the result then says it is a
minimum."""

import json
import os
import re
import stat
import subprocess
import time
from datetime import datetime
from pathlib import Path

from labcli.core import HOME, die

TOPS = (HOME, Path("/Applications"), Path("/opt/homebrew"))
LIMIT = 75.0
ROWS = 60
BAD = re.compile(r"[\x00-\x1f\x7f]")


def resolve(path):
    """The folder for "~", "~/x" or an absolute path below TOPS. A link or ".." never leads out of them."""
    s = str(path or "~")
    if BAD.search(s) or len(s) > 1000 or ".." in s.split("/"):
        die("nama folder tidak valid")
    p = HOME / s[2:] if s.startswith("~/") else HOME if s == "~" else Path(s)
    if not any(p == top or top in p.parents for top in TOPS):
        die("folder ini tidak bisa dilihat dari sini")
    if not p.is_dir() or p.is_symlink() or p.resolve() != p:
        die("folder tidak ada, atau hanya tautan ke folder lain")
    return p


def measure(path, dev, seen, stop, clock=time.monotonic):
    """(bytes, files, newest change, complete) of one file or folder."""
    size = files = newest = 0
    whole, todo = True, [path]
    while todo:
        if clock() > stop:
            return size, files, newest, False
        p = todo.pop()
        try:
            st = os.lstat(p)
            if stat.S_ISDIR(st.st_mode):
                if st.st_dev != dev:
                    continue
                with os.scandir(p) as it:
                    todo += [e.path for e in it]
            else:
                files += 1
                newest = max(newest, int(st.st_mtime))
            if st.st_nlink > 1 and not stat.S_ISDIR(st.st_mode):
                if st.st_ino in seen:
                    continue
                seen.add(st.st_ino)
            size += st.st_blocks * 512
        except OSError:
            whole = False  # macOS keeps some folders to itself
    return size, files, newest, whole


def opened(apps):
    """{path: when this app was last opened}, from Spotlight."""
    out = {}
    for p in apps:
        try:
            r = subprocess.run(["/usr/bin/mdls", "-raw", "-name", "kMDItemLastUsedDate", p], capture_output=True, text=True, timeout=5)
            out[p] = int(datetime.strptime(r.stdout.strip(), "%Y-%m-%d %H:%M:%S %z").timestamp())
        except (OSError, ValueError, subprocess.TimeoutExpired):
            continue
    return out


def look(p, limit=LIMIT):
    stop = time.monotonic() + limit
    try:
        with os.scandir(p) as it:
            items = [(e.name, e.path, e.is_dir(follow_symlinks=False)) for e in it if not e.is_symlink()]
        dev = os.lstat(p).st_dev
    except OSError:
        die("macOS menolak akses ke folder ini. Izinkan di Pengaturan Sistem > Privasi & Keamanan > Akses Disk Penuh")
    seen, rows, whole = set(), [], True
    for name, path, is_dir in sorted(items):
        size, files, newest, ok = measure(path, dev, seen, stop)
        whole = whole and ok
        rows.append({"name": BAD.sub("?", name), "dir": is_dir and not name.endswith(".app"), "bytes": size, "files": files, "changed": newest, "opened": 0, "complete": ok, "_p": path})
    rows.sort(key=lambda r: (-r["bytes"], r["name"].lower()))
    shown = rows[:ROWS]
    used = opened([r["_p"] for r in shown if r["name"].endswith(".app")])
    for r in shown:
        r["opened"] = used.get(r.pop("_p"), 0)
    rest = rows[ROWS:]
    return {"path": tilde(p), "total": sum(r["bytes"] for r in rows), "rows": shown, "more": len(rest), "more_bytes": sum(r["bytes"] for r in rest), "complete": whole}


def tilde(p):
    s = str(p)
    return "~" if p == HOME else "~" + s[len(str(HOME)) :] if s.startswith(f"{HOME}/") else s


def run(path):
    print(json.dumps(look(resolve(path))))
