"""What every deploy of a site changed, and copies of what git does not hold (vendor, node_modules, build output), so that a deploy can be taken back.

backup/deploy/<site>/index.json    the deploys, oldest first
backup/deploy/<site>/<id>/<n>      a folder or file as it was before that deploy; on APFS a clone, which takes no space until one of the two changes
"""

import contextlib
import ctypes
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

from labcli.core import ROOT
from labcli.nginx import LABEL

DIR = ROOT / "backup/deploy"
KEEP = 5  # deploys that can be taken back
SHOWN = 20
ID = r"\d{8}-\d{6}(?:-\d+)?"


def folder(site):
    if not re.fullmatch(LABEL, site or ""):
        raise ValueError(site)
    return DIR / site


def load(site, project):
    """The deploys of this project folder. A site with the same name that used another folder has no history here."""
    try:
        d = json.loads((folder(site) / "index.json").read_text())
    except (OSError, ValueError):
        return []
    return d["runs"] if isinstance(d, dict) and d.get("dir") == str(project) and isinstance(d.get("runs"), list) else []


def store(site, project, runs):
    f = folder(site)
    f.mkdir(parents=True, exist_ok=True)
    for d in (DIR, f):
        d.chmod(0o700)
    tmp = f / ".index.tmp"
    tmp.write_text(json.dumps({"dir": str(project), "runs": runs}, indent=1))
    tmp.replace(f / "index.json")


def prune(site, runs):
    """The runs to keep. Older ones lose their copies, also the one of the database."""
    kept = [i for i, r in enumerate(runs) if r["kept"]]
    for r in runs[: kept[-KEEP] if len(kept) >= KEEP else 0]:
        drop(site, r)
        if r["db"]:
            Path(r["db"]["file"]).unlink(missing_ok=True)
            r["db"] = None
    known = {r["id"] for r in runs}
    for d in folder(site).iterdir():
        if d.is_dir() and d.name not in known:
            shutil.rmtree(d, ignore_errors=True)
    return runs[-SHOWN:]


def drop(site, run):
    """The copies of the files go; the line in the history stays."""
    run["kept"], run["saved"] = False, {}
    shutil.rmtree(folder(site) / run["id"], ignore_errors=True)


def forget(site):
    with contextlib.suppress(ValueError):
        shutil.rmtree(folder(site), ignore_errors=True)


def new_id(runs):
    now = time.strftime("%Y%m%d-%H%M%S")
    same = sum(r["id"].startswith(now) for r in runs)
    return f"{now}-{same}" if same else now


def clone(src, dst):
    """Copy a file or folder at once by sharing its blocks. False when this disk cannot do that; a full copy of node_modules would take minutes and gigabytes."""
    if sys.platform != "darwin":  # tests on Linux
        shutil.copytree(src, dst, symlinks=True) if src.is_dir() else shutil.copy2(src, dst)
        return True
    libc = ctypes.CDLL(None, use_errno=True)
    libc.clonefile.argtypes = [ctypes.c_char_p, ctypes.c_char_p, ctypes.c_uint32]
    return libc.clonefile(os.fsencode(src), os.fsencode(dst), 1) == 0  # 1 = CLONE_NOFOLLOW


def remove(p):
    if p.is_dir() and not p.is_symlink():
        shutil.rmtree(p, ignore_errors=True)
    else:
        p.unlink(missing_ok=True)


def swap_in(copy, target):
    """Put a copy (or, for None, nothing) in the place of target. The old content stays until the new one is complete. False when it could not be copied."""
    new, old = target.with_name(f".{target.name}.mp-new"), target.with_name(f".{target.name}.mp-old")
    remove(new)
    remove(old)
    if copy is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not clone(copy, new):
            remove(new)
            return False
    if target.exists() or target.is_symlink():
        target.rename(old)
    if copy is not None:
        new.rename(target)
    remove(old)
    return True
