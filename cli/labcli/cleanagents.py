"""macpanel clean agents: LaunchAgents of the user whose target program no longer exists ("orphaned").

Principles (fail-closed: not sure = not orphaned):
- Only the user's ~/Library/LaunchAgents/*.plist. No sudo. LaunchDaemons and system folders are not touched.
- Orphaned only when the target program is an ABSOLUTE path that does not exist on the disk. A plist without Program/ProgramArguments, a relative path,
  a program on an external disk that is unmounted now, or an unreadable plist = "unknown", never offered.
- The labels com.macminiops.* (own infrastructure) and com.apple.* are protected even when they look orphaned.
- The client only sends an id (`la:<12 hex>`, hash of the label). The action scans again and checks again right before it acts.
- `disable`: launchctl bootout, then rename to .plist.disabled (launchd ignores it; rename it back to enable it again).
  `trash`: bootout, then move to ~/.Trash (rename, no permanent deletion).
"""

import hashlib
import os
import plistlib
import re
import subprocess
import time
from pathlib import Path

from labcli import clean
from labcli.core import HOME

PROTECTED_PREFIXES = ("com.macminiops.", "com.apple.")
# Skip-reason codes for agents that are not orphaned (a test checks them against SKIP_CODES in the UI).
AGENT_SKIP = {"unknown": "agent_unknown", "protected": "agent_protected"}
ID_RE = re.compile(r"^la:[0-9a-f]{12}\Z")
SUFFIX = ".disabled"


def _id(label):
    return "la:" + hashlib.sha1(label.encode()).hexdigest()[:12]


def _dir(home):
    return Path(home or HOME) / "Library/LaunchAgents"


def _program(d):
    p = d.get("Program")
    if not p and isinstance(d.get("ProgramArguments"), list) and d["ProgramArguments"]:
        p = d["ProgramArguments"][0]
    return p if isinstance(p, str) and p else None


def _missing(prog):
    """True when the program certainly does not exist. An external disk that is unmounted now and a folder that may not be viewed = uncertain (None)."""
    try:
        os.lstat(prog)
        return False
    except (FileNotFoundError, NotADirectoryError):
        parts = Path(prog).parts
        return None if parts[1:2] == ("Volumes",) and not os.path.ismount(os.path.join(*parts[:3])) else True
    except OSError:
        return None


def classify(path):
    """(label, program, state). state: ok | orphan | protected | unknown."""
    try:
        d = plistlib.loads(Path(path).read_bytes())
        label = d["Label"]
        if not isinstance(label, str) or not label:
            raise ValueError
    except Exception:
        return Path(path).stem, None, "unknown"
    prog = _program(d)
    if label.startswith(PROTECTED_PREFIXES):
        return label, prog, "protected"
    if prog is None or not prog.startswith("/"):
        return label, prog, "unknown"
    return label, prog, {False: "ok", True: "orphan", None: "unknown"}[_missing(prog)]


def scan(home=None, now=None):
    """Only reads. Result: dict(at, rows, unreadable)."""
    base = _dir(home)
    rows, unreadable = [], False
    try:
        files = sorted(p for p in base.iterdir() if p.suffix == ".plist" and not p.is_symlink())
    except FileNotFoundError:
        files = []
    except OSError:
        files, unreadable = [], True
    for f in files:
        label, prog, state = classify(f)
        if state != "ok":
            rows.append(dict(id=_id(label), label=label[:120], file=f.name, program=(prog or "")[:200], state=state))
    return dict(at=int(now if now is not None else time.time()), rows=rows, total=len(files), unreadable=unreadable)


def _bootout(label, runner=None):
    run = runner or (lambda a: subprocess.run(a, capture_output=True, text=True, timeout=30))
    try:
        run(["/bin/launchctl", "bootout", f"gui/{os.getuid()}/{label}"])
    except (OSError, subprocess.TimeoutExpired):
        pass  # not loaded / cannot be stopped: its file is still handled


def act(action, ids, apply, home=None, now=None, runner=None, history_path=None):
    """action: disable | trash. The answer has the same form as `macpanel clean run`."""
    if action not in ("disable", "trash"):
        raise clean.CleanError("aksi tidak dikenal")
    if not ids:
        raise clean.CleanError("sebutkan id (lihat: macpanel clean agents scan)")
    home = Path(home or HOME)
    base = _dir(home)
    fresh = {r["id"]: r for r in scan(home, now)["rows"]}
    items, skipped = [], []
    for i in ids:
        if not ID_RE.match(i or ""):
            skipped.append(clean.skip(i, "id tidak sah", "bad_id"))
            continue
        r = fresh.get(i)
        if r is None:
            skipped.append(clean.skip(i, "jadwal sudah tidak ada atau berubah; cari ulang", "gone"))
            continue
        if r["state"] != "orphan":
            skipped.append(clean.skip(i, "bukan jadwal yatim (" + r["state"] + ")", AGENT_SKIP.get(r["state"], "changed")))
            continue
        p = base / r["file"]
        label, _, state = classify(p) if p.exists() and not p.is_symlink() else ("", None, "gone")
        if state != "orphan" or _id(label) != i or os.path.realpath(p.parent) != os.path.realpath(base):
            skipped.append(clean.skip(i, "jadwal berubah sejak dicari; cari ulang", "changed"))
            continue
        err = None
        if apply:
            _bootout(label, runner)
            try:
                if action == "disable":
                    os.rename(p, p.with_name(p.name + SUFFIX))
                else:
                    trash = home / ".Trash"
                    trash.mkdir(exist_ok=True)
                    dest = trash / p.name
                    if os.path.lexists(dest):
                        dest = trash / f"{p.stem} {int(time.time() * 1000)}{p.suffix}"
                    os.rename(p, dest)
            except OSError as x:
                err = (x.strerror or str(x))[:160]
        items.append(dict(id=i, label=label, tier="review", bytes=0, error=err))
    res = dict(dry_run=not apply, items=items, skipped=skipped, bytes=0)
    if apply:
        clean.record_history(res, ids, path=history_path)
    return res
