"""macpanel clean purge: delete node_modules / vendor of projects that are NOT active (they can be installed again from the lockfile).

Safety principles (fail-closed: not sure = not offered):
- Candidates are only folders named exactly `node_modules` (the parent has a package.json) or `vendor` (the parent has a composer.json), and the parent
  has a lockfile (so that exactly the same can be installed again). Without a lockfile: visible, but it cannot be deleted.
- A project that nginx SERVES can never be deleted: root/alias in the nginx configuration (including what is turned off), everything in ~/MacPanel, and
  when the configuration is not readable all projects count as served.
- A project in use by a process (the cwd of the process is inside it) cannot be deleted; when the process list cannot be read, all count as in use.
- "Not active": no change (project folder, top-level content, lockfile, .git) for INACTIVE_DAYS days.
- The client only sends an id (`pg:<12 hex>`, hash of the relative path), NOT a path. `run` scans again and only acts on ids that have the status ok in
  the fresh result, then checks again right before deleting (not a symlink, below the home folder, correct name and manifest).
- The deletion is permanent (not the Trash) because the content can be created again; symlinks are not followed.
- Folders that cannot be read are reported; the time limit of the scan marks the result as incomplete.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from labcli import clean
from labcli.core import HOME, ROOT

PURGE_FILE = HOME / ".config/macminiops/clean-purge.json"
INACTIVE_DAYS = 30
MAX_DEPTH = 6
MAX_ROWS = 100
TIME_LIMIT = 60.0
SKIP_TOP = ("Library", "Applications", "Movies", "Music", "Pictures", "Public")
KINDS = {
    "node_modules": ("node", "package.json", ("package-lock.json", "npm-shrinkwrap.json", "pnpm-lock.yaml", "yarn.lock", "bun.lockb", "bun.lock")),
    "vendor": ("php", "composer.json", ("composer.lock",)),
}
# The "not eligible" states are also the skip-reason codes in the UI (a test checks them against SKIP_CODES).
INELIGIBLE = ("served", "running", "procs", "nolock", "recent")
ID_RE = re.compile(r"^pg:[0-9a-f]{12}\Z")
ROOT_RE = re.compile(r"(?<![\w$])(?:root|alias)\s+([^;{}]+);")
COMMENT_RE = re.compile(r"#[^\n]*")


def _id(rel):
    return "pg:" + hashlib.sha1(rel.encode()).hexdigest()[:12]


def _clean_name(s):
    return "".join(c if c.isprintable() else "?" for c in s)


def served_roots(nginx_dir=None, root=None):
    """(list of real paths, readable). An unreadable configuration = not readable (the caller treats everything as served)."""
    root = Path(root or ROOT)
    d = Path(nginx_dir) if nginx_dir else root / "server/nginx"
    out = [os.path.realpath(root)]
    if not d.exists():
        return out, True
    try:
        files = [p for p in d.rglob("*") if p.is_file() and (".conf" in p.name)]
        for f in files:
            for m in ROOT_RE.finditer(COMMENT_RE.sub("", f.read_text(errors="replace"))):
                v = m.group(1).strip().strip("\"'")
                if v.startswith("/"):
                    out.append(os.path.realpath(v))
    except OSError:
        return out, False
    return out, True


def running_cwds():
    """(set of the real cwd paths of the processes, ok). One lsof call; failed = not ok."""
    try:
        r = subprocess.run(["/usr/sbin/lsof", "-nP", "-d", "cwd", "-Fn"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return set(), False
    if r.returncode not in (0, 1) or not r.stdout:
        return set(), False
    return {os.path.realpath(line[1:]) for line in r.stdout.splitlines() if line.startswith("n/")}, True


def _inside(child, parent):
    """child equals / is below parent."""
    return child == parent or child.startswith(parent + os.sep)


def _related(a, b):
    """One path equals / is below / is above another."""
    return a == b or a.startswith(b + os.sep) or b.startswith(a + os.sep)


def _idle(d, lockfile, now):
    """Days since the last change of the project (folder, top-level content, lockfile, .git)."""
    newest = 0.0
    paths = [d, d / lockfile, d / ".git/HEAD", d / ".git/index", d / ".git/logs/HEAD"]
    try:
        paths += [Path(e.path) for e in os.scandir(d) if e.name not in KINDS and e.name != ".git"]
    except OSError:
        return 0
    for p in paths:
        try:
            newest = max(newest, os.lstat(p).st_mtime)
        except OSError:
            continue
    return max(0, int((now - newest) // 86400)) if newest else 0


def scan(*a, **kw):
    """Result: dict(at, rows, total, ok_total, dirs, unreadable, complete, truncated, procs_ok, nginx_ok, days). Only reads."""
    return _scan(*a, **kw)[0]


def _scan(home=None, now=None, limit=TIME_LIMIT, clock=time.monotonic, served_fn=served_roots, procs_fn=running_cwds, size_fn=None):
    """(result, {id: real path}). The real paths are only used inside the process; they are never sent to the client."""
    home = Path(os.path.realpath(home or HOME))
    now = now if now is not None else time.time()
    size_fn = size_fn or (lambda p: clean.du_bytes(p, timeout=60)[0])
    served, nginx_ok = served_fn()
    cwds, procs_ok = procs_fn()
    t0 = clock()
    found, unreadable, dirs, complete = [], [], 0, True
    try:
        dev = os.stat(home).st_dev
    except OSError:
        return dict(at=int(now), rows=[], total=0, ok_total=0, dirs=0, unreadable=[home.name], complete=False, truncated=False, procs_ok=procs_ok, nginx_ok=nginx_ok, days=INACTIVE_DAYS), {}
    stack = [(home, 0)]
    skip_real = {os.path.realpath(ROOT)}
    while stack:
        if clock() - t0 > limit:
            complete = False
            break
        d, depth = stack.pop()
        try:
            entries = list(os.scandir(d))
        except OSError:
            unreadable.append(_clean_name(str(d.relative_to(home)).split(os.sep)[0]) if d != home else home.name)
            continue
        dirs += 1
        for e in entries:
            try:
                if e.is_symlink() or not e.is_dir(follow_symlinks=False):
                    continue
                if e.name in KINDS:
                    kind, manifest, locks = KINDS[e.name]
                    if (d / manifest).is_file() and not (d / manifest).is_symlink():
                        found.append((Path(e.path), d, kind, locks))
                    continue
                if e.name.startswith(".") or e.name == ".git":
                    continue
                if d == home and e.name in SKIP_TOP:
                    continue
                if os.path.realpath(e.path) in skip_real or e.stat(follow_symlinks=False).st_dev != dev:
                    continue
                if depth + 1 <= MAX_DEPTH:
                    stack.append((Path(e.path), depth + 1))
            except OSError:
                continue
    rows, paths = [], {}
    for dep, proj, kind, locks in found:
        lock = next((n for n in locks if (proj / n).is_file()), None)
        preal = os.path.realpath(proj)
        if not nginx_ok or any(_related(preal, s) for s in served):
            state = "served"
        elif not procs_ok or any(_inside(c, preal) for c in cwds):
            state = "procs" if not procs_ok else "running"
        elif lock is None:
            state = "nolock"
        else:
            idle = _idle(proj, lock, now)
            state = "ok" if idle >= INACTIVE_DAYS else "recent"
        idle_days = _idle(proj, lock or "", now)
        rel = str(dep.relative_to(home))
        paths[_id(rel)] = dep
        rows.append(dict(id=_id(rel), project="~/" + _clean_name(str(proj.relative_to(home))), kind=kind, bytes=size_fn(dep), idle_days=idle_days, state=state))
    rows.sort(key=lambda r: -r["bytes"])
    kept = rows[:MAX_ROWS]
    res = dict(
        at=int(now),
        rows=kept,
        total=sum(r["bytes"] for r in kept),
        ok_total=sum(r["bytes"] for r in kept if r["state"] == "ok"),
        dirs=dirs,
        unreadable=sorted(set(unreadable)),
        complete=complete,
        truncated=len(rows) > MAX_ROWS,
        procs_ok=procs_ok,
        nginx_ok=nginx_ok,
        days=INACTIVE_DAYS,
    )
    return res, {r["id"]: paths[r["id"]] for r in kept}


def _rmtree(p):
    errs = []

    def onexc(fn, path, exc):
        try:  # folder without write permission: try once after granting it to the owner
            os.chmod(os.path.dirname(path), 0o700)
            fn(path)
        except OSError:
            errs.append((exc.strerror or str(exc))[:120])

    shutil.rmtree(p, onexc=onexc)
    return errs[0] if errs else None


def purge(ids, apply, home=None, now=None, history_path=None, purge_path=None, **scan_kw):
    """A preview when apply=False. The answer has the same form as `macpanel clean run`."""
    home = Path(os.path.realpath(home or HOME))
    if not ids:
        raise clean.CleanError("sebutkan id (lihat: macpanel clean purge scan)")
    result, paths = _scan(home, now, **scan_kw)
    fresh = {r["id"]: r for r in result["rows"]}
    items, skipped, total = [], [], 0
    for i in ids:
        if not ID_RE.match(i or ""):
            skipped.append(clean.skip(i, "id tidak sah", "bad_id"))
            continue
        r = fresh.get(i)
        if r is None:
            skipped.append(clean.skip(i, "folder sudah tidak ada atau berubah; cari ulang", "gone"))
            continue
        if r["state"] != "ok":
            code = r["state"] if r["state"] in INELIGIBLE else "changed"
            skipped.append(clean.skip(i, "proyek tidak memenuhi syarat (" + r["state"] + ")", code))
            continue
        p = paths[i]
        if p.is_symlink() or not os.path.isdir(p) or p.name not in KINDS or os.path.realpath(p) != str(p) or not str(p).startswith(str(home) + os.sep):
            skipped.append(clean.skip(i, "folder berubah sejak dicari; cari ulang", "changed"))
            continue
        kind, manifest, locks = KINDS[p.name]
        if not (p.parent / manifest).is_file() or not any((p.parent / n).is_file() for n in locks):
            skipped.append(clean.skip(i, "manifest atau lockfile hilang; cari ulang", "changed"))
            continue
        err = _rmtree(p) if apply else None
        items.append(dict(id=i, label=r["project"] + "/" + p.name, tier="review", bytes=r["bytes"], error=err))
        if not err:
            total += r["bytes"]
    res = dict(dry_run=not apply, items=items, skipped=skipped, bytes=total)
    if apply:
        clean.record_history(res, ids, path=history_path)
        forget([i["id"] for i in items if not i["error"]], path=purge_path)
    return res


def forget(ids, path=None):
    """Drop deleted ids from the stored search result, so that the list in the panel does not show folders that no longer exist."""
    p = Path(path or PURGE_FILE)
    d = load(p)
    if d is None or not ids:
        return
    gone = set(ids)
    d["rows"] = [r for r in d["rows"] if r["id"] not in gone]
    d["total"] = sum(r["bytes"] for r in d["rows"])
    d["ok_total"] = sum(r["bytes"] for r in d["rows"] if r["state"] == "ok")
    try:
        save(d, p)
    except OSError:
        pass  # a stale list is harmless: run always scans again


def save(data, path=None):
    p = Path(path or PURGE_FILE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def load(path=None):
    try:
        d = json.loads(Path(path or PURGE_FILE).read_text())
    except (OSError, ValueError):
        return None
    ok = (
        isinstance(d, dict)
        and isinstance(d.get("rows"), list)
        and all(isinstance(r, dict) and isinstance(r.get("id"), str) and isinstance(r.get("project"), str) and isinstance(r.get("bytes"), int) and isinstance(r.get("state"), str) for r in d["rows"])
    )
    return d if ok else None
