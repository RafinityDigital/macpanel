"""macpanel laravel queue: the failed jobs of a Laravel site, and its last errors grouped, so that they can be read and tried again without Terminal.

The project itself says which jobs failed (queue.php): they may be in its database, in another one, or somewhere else. Messages of an app can hold data of its
visitors, so the panel shows this to admins only."""

import datetime
import json
import os
import re
import subprocess
import zoneinfo
from pathlib import Path

from labcli import isolaterun
from labcli import laravel as projects
from labcli.core import ENV, die
from labcli.laravelsetup import laravel
from labcli.phpenv import php_binary

PROBE = Path(__file__).with_name("queue.php")
ID = re.compile(r"(?:\d{1,18}|[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12})\Z")
MAX_IDS = 50
TAIL = 3 << 20  # of the newest log file
HEAD = re.compile(r"^\[(\d{4}-\d\d-\d\d[T ]\d\d:\d\d:\d\d)[^\]]*\] [\w-]+\.(EMERGENCY|ALERT|CRITICAL|ERROR): (.*)$")
SAME = re.compile(r"0x[0-9a-f]+|\b[0-9a-f]{8}-[0-9a-f-]{27}\b|\d+|'[^']*'|\"[^\"]*\"", re.I)


def probe(d, v):
    try:
        argv, env = isolaterun.guarded(d, [php_binary(v), str(PROBE)], ENV, [PROBE])
        r = subprocess.run(argv, cwd=str(d), env=env, text=True, errors="replace", capture_output=True, timeout=40, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return {"error": "boot"}
    for ln in reversed(r.stdout.splitlines()):
        if ln.startswith("LABQUEUE "):
            try:
                return json.loads(ln[9:])
            except ValueError:
                break
    return {"error": "boot"}


def newest_log(d):
    """laravel.log or the newest laravel-<date>.log. Only inside storage/logs of the project itself."""
    base = d / "storage/logs"
    try:
        found = [p for p in base.glob("laravel*.log") if p.is_file() and not p.is_symlink()]
        return max(found, key=lambda p: p.stat().st_mtime) if found and base.resolve() == base else None
    except OSError:
        return None


def zone(name):
    """The time zone in which the app writes its log; None = that of this Mac."""
    try:
        return zoneinfo.ZoneInfo(name) if name else None
    except (ValueError, OSError, zoneinfo.ZoneInfoNotFoundError):
        return None


def errors(d, tz=None, top=8):
    """The last errors, the same one once: [{level, text, n, at}], newest first."""
    f, out = newest_log(d), {}
    if not f:
        return []
    with f.open("rb") as h:
        h.seek(0, os.SEEK_END)
        h.seek(max(0, h.tell() - TAIL))
        text = h.read().decode("utf-8", "replace")
    for ln in text.splitlines():
        m = HEAD.match(ln)
        if not m:
            continue
        # Laravel writes the context as JSON behind the message: the trace, and data of the visitor
        msg = m.group(3).split(' {"')[0].strip().replace(f"{d}/", "")
        try:
            at = int(datetime.datetime.fromisoformat(m.group(1).replace("T", " ")).replace(tzinfo=tz).timestamp())
        except ValueError:
            at = 0
        k = SAME.sub("#", msg)[:200]
        old = out.pop(k, None)  # put back at the end: the order is that of the last time
        out[k] = {"level": m.group(2).lower(), "text": msg[:400], "n": (old["n"] if old else 0) + 1, "at": at}
    return list(out.values())[::-1][:top]


def show(site):
    d, v = laravel(site)
    got = probe(d, v) if (d / "vendor/autoload.php").exists() else {"error": "vendor"}
    tz = zone(got.pop("tz", ""))
    work = next((p["queue"] for p in projects.projects() if p["site"] == site), {})
    print(
        json.dumps(
            {"failed": [], "total": 0, "waiting": None, "connection": "", "driver": "", **got, "workers": work.get("workers", []), "worker_state": work.get("state", ""), "errors": errors(d, tz)}
        )
    )


def act(site, what, ids):
    """retry or forget. `ids` empty = all of them."""
    d, v = laravel(site)
    if len(ids) > MAX_IDS or not all(ID.match(i) for i in ids):
        die("id job tidak valid")
    if what == "retry":
        cmds = [["queue:retry", *(ids or ["all"])]]
    else:
        cmds = [["queue:forget", i] for i in ids] or [["queue:flush"]]
    for c in cmds:
        argv, env = isolaterun.guarded(d, [php_binary(v), "artisan", *c, "--no-interaction", "--no-ansi"], ENV)
        r = subprocess.run(argv, cwd=str(d), env=env, text=True, errors="replace", capture_output=True, timeout=120, stdin=subprocess.DEVNULL)
        if r.returncode:
            die("artisan menolak: " + ((r.stderr or r.stdout).strip().splitlines() or ["tanpa pesan"])[-1][:200])
    print("OK: " + ("job gagal dimasukkan lagi ke antrean" if what == "retry" else "job gagal dihapus dari daftar"))


def run(a):
    if a.qact == "show":
        return show(a.site)
    return act(a.site, a.qact, a.ids or [])
