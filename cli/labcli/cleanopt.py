"""macpanel clean optimize: macOS maintenance tasks at user level. All opt-in, with a preview, without sudo, without touching the network.

Tasks (fixed ids, from the catalog in the code, not from input):
- op:saved-state  delete `*.savedState` folders in ~/Library/Saved Application State that were not changed for >= 30 days. Skipped when the app
                  seems to be running or the process list is not readable.
- op:ql-cache     reset the thumbnail cache of Quick Look (`qlmanage -r cache`). macOS creates it again automatically.
Results are recorded as they are, including "no change". No task needs sudo or interrupts the network.
"""

import os
import re
import shutil
import subprocess
import time
from pathlib import Path

from labcli import clean
from labcli.core import HOME

SAVED_DAYS = 30
TASKS = ("op:saved-state", "op:ql-cache")
SS_RE = re.compile(r"^[A-Za-z0-9._-]{1,150}\.savedState\Z")


def running_names():
    """(set of process names in lower case, ok). Failed = not ok (the caller skips the tasks that need to know)."""
    try:
        r = subprocess.run(["/bin/ps", "-axo", "comm="], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return set(), False
    if r.returncode != 0 or not r.stdout:
        return set(), False
    return {os.path.basename(line.strip()).lower() for line in r.stdout.splitlines() if line.strip()}, True


def _app_running(bundle_id, names):
    """Careful heuristic: the last component of the bundle id (e.g. 'Safari') matches the name of any process."""
    last = bundle_id.rsplit(".", 1)[-1].lower()
    return len(last) >= 3 and any(last == n or n.startswith(last) for n in names)


def _saved_dir(home):
    return Path(home or HOME) / "Library/Saved Application State"


def saved_candidates(home=None, now=None, names_fn=running_names, days=SAVED_DAYS):
    """(daftar [(path, bytes, idle_days, state)], ok_proses). state: ok | running | procs."""
    now = now if now is not None else time.time()
    base = _saved_dir(home)
    names, ok = names_fn()
    out = []
    try:
        entries = [e for e in os.scandir(base) if e.is_dir(follow_symlinks=False) and SS_RE.match(e.name)]
    except OSError:
        return [], ok
    for e in entries:
        try:
            newest = max([e.stat(follow_symlinks=False).st_mtime] + [os.lstat(os.path.join(r, f)).st_mtime for r, _, fs in os.walk(e.path) for f in fs])
            idle = int((now - newest) // 86400)
            size = sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(e.path) for f in fs)
        except OSError:
            continue
        if idle < days:
            continue
        bid = e.name[: -len(".savedState")]
        state = "procs" if not ok else ("running" if _app_running(bid, names) else "ok")
        out.append((Path(e.path), size, idle, state))
    return out, ok


def _ql_dir():
    try:
        r = subprocess.run(["/usr/bin/getconf", "DARWIN_USER_CACHE_DIR"], capture_output=True, text=True, timeout=10)
        d = r.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return None
    return Path(d) / "com.apple.QuickLook.thumbnailcache" if d.startswith("/") else None


def _size(p):
    try:
        return sum(os.lstat(os.path.join(r, f)).st_size for r, _, fs in os.walk(p) for f in fs)
    except OSError:
        return 0


def scan(home=None, now=None, names_fn=running_names, ql_dir=None):
    """Only reads. Result: dict(at, tasks[{id,label,bytes,count,state,note}])."""
    cands, ok = saved_candidates(home, now, names_fn)
    usable = [c for c in cands if c[3] == "ok"]
    ql = ql_dir if ql_dir is not None else _ql_dir()
    tasks = [
        dict(id="op:saved-state", bytes=sum(c[1] for c in usable), count=len(usable), skipped=len(cands) - len(usable), procs_ok=ok, days=SAVED_DAYS),
        dict(id="op:ql-cache", bytes=_size(ql) if ql and ql.exists() else 0, count=1 if ql and ql.exists() else 0, skipped=0, procs_ok=True, days=0),
    ]
    return dict(at=int(now if now is not None else time.time()), tasks=tasks)


def run(ids, apply, home=None, now=None, names_fn=running_names, ql_dir=None, runner=None, history_path=None):
    """The answer has the same form as `macpanel clean run`. A preview when apply=False."""
    if not ids:
        raise clean.CleanError("sebutkan id tugas (lihat: macpanel clean optimize scan)")
    items, skipped = [], []
    seen = set()
    for i in ids:
        if i not in TASKS or i in seen:
            skipped.append(clean.skip(i, "tugas tidak dikenal atau ganda", "bad_id"))
            continue
        seen.add(i)
        if i == "op:saved-state":
            cands, ok = saved_candidates(home, now, names_fn)
            if not ok:
                skipped.append(clean.skip(i, "daftar proses tidak terbaca", "procs"))
                continue
            base = os.path.realpath(_saved_dir(home))
            total, errs, n = 0, [], 0
            for p, size, _idle, state in cands:
                if state != "ok":
                    skipped.append(clean.skip(i, "aplikasi sedang berjalan: " + p.name[:80], "running"))
                    continue
                if p.is_symlink() or os.path.realpath(p.parent) != base or not SS_RE.match(p.name):
                    skipped.append(clean.skip(i, "folder berubah; cari ulang", "changed"))
                    continue
                if apply:
                    shutil.rmtree(p, onexc=lambda fn, path, exc: errs.append((getattr(exc, "strerror", None) or str(exc))[:100]))
                    if p.exists():
                        continue
                total += size
                n += 1
            items.append(dict(id=i, label=f"saved-state ({n})", tier="safe", bytes=total, error=errs[0] if errs else None))
        else:
            ql = ql_dir if ql_dir is not None else _ql_dir()
            before = _size(ql) if ql and ql.exists() else 0
            err = None
            if apply:
                run_ = runner or (lambda a: subprocess.run(a, capture_output=True, text=True, timeout=60))
                try:
                    r = run_(["/usr/bin/qlmanage", "-r", "cache"])
                    if getattr(r, "returncode", 0) != 0:
                        err = "qlmanage gagal"
                except (OSError, subprocess.TimeoutExpired):
                    err = "qlmanage tidak bisa dijalankan"
            after = _size(ql) if (apply and ql and ql.exists()) else before
            items.append(dict(id=i, label="ql-cache", tier="safe", bytes=(max(0, before - after) if apply else before), error=err))
    total = sum(it["bytes"] for it in items if not it["error"])
    res = dict(dry_run=not apply, items=items, skipped=skipped, bytes=total)
    if apply:
        clean.record_history(res, ids, path=history_path)
    return res
