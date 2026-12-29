"""macpanel sys vol: usage per folder and large files on an EXTERNAL disk. READ-ONLY.

The internal disk has its own tools (macpanel sys disk for chosen folders, macpanel clean large for large files in the home folder). For an external disk, one scan
produces both at once, because USB disks (exFAT HDDs above all) are slow and scanning them twice wastes time.

Principles:
- Only volumes that are really mounted and of kind external according to `macpanel sys volumes` may be scanned. A path from outside is matched against that list,
  not trusted as it is.
- Size = used blocks (st_blocks*512). Symlinks are not followed; folders on another device are not entered.
- macOS system folders at the root of the disk (.Spotlight-V100, .fseventsd, .Trashes, ...) and AppleDouble files (._*) are skipped.
- There is a time limit. When it runs out, the result is marked incomplete (the folder numbers are a minimum, not a total) instead of being taken as complete.
- Results are stored per disk, 0600, in ~/.config/macminiops/vol-scan/<key>.json.
"""

import hashlib
import json
import os
import time
from pathlib import Path

from labcli.core import HOME, die

SCAN_DIR = HOME / ".config/macminiops/vol-scan"
TIME_LIMIT = 180.0
MIN_BYTES = 200 * 1000 * 1000
MAX_ROWS = 50
MAX_DIRS = 40
ROOT_FILES = "(file di akar)"
SKIP_TOP = {".Spotlight-V100", ".fseventsd", ".Trashes", ".TemporaryItems", ".DocumentRevisions-V100", ".PKInstallSandboxManager", ".apdisk"}


def vol_key(mount):
    return "v" + hashlib.sha1(mount.encode()).hexdigest()[:12]


def _clean(s):
    return "".join(c if c.isprintable() else "?" for c in s)


def resolve(mount, vols=None):
    """The entry of a mounted external volume whose mount point is exactly `mount`, or None."""
    if vols is None:
        from labcli.volumes import collect

        vols = collect()
    for v in vols:
        if v.get("mount") == mount and v.get("kind") == "external":
            return v
    return None


def scan(root, name, limit=TIME_LIMIT, min_bytes=MIN_BYTES, now=None, clock=time.monotonic):
    """One scan: the size of every folder at the root + large files. The result is a dict ready to save. Only reads."""
    root = Path(root)
    now = now if now is not None else time.time()
    t0 = clock()
    try:
        dev = os.stat(root).st_dev
    except OSError:
        return dict(at=int(now), mount=str(root), name=name, dirs=[], large=[], large_total=0, complete=False, unreadable=["/"], truncated=False)
    sizes = {}
    large, unreadable, complete = [], [], True
    # (folder, label of the folder at the root)
    stack = []
    try:
        top = list(os.scandir(root))
    except OSError:
        return dict(at=int(now), mount=str(root), name=name, dirs=[], large=[], large_total=0, complete=False, unreadable=["/"], truncated=False)

    def add_file(e, label, st):
        size = st.st_blocks * 512
        sizes[label] = sizes.get(label, 0) + size
        if size >= min_bytes:
            rel = os.path.relpath(e.path, root)
            large.append(dict(path=_clean(rel), bytes=size, age_days=max(0, int((now - st.st_mtime) // 86400))))

    for e in top:
        try:
            if e.name in SKIP_TOP or e.name.startswith("._") or e.is_symlink():
                continue
            if e.is_dir(follow_symlinks=False):
                if e.stat(follow_symlinks=False).st_dev != dev:
                    continue
                label = _clean(e.name)
                sizes.setdefault(label, 0)
                stack.append((e.path, label))
            elif e.is_file(follow_symlinks=False):
                add_file(e, ROOT_FILES, e.stat(follow_symlinks=False))
        except OSError:
            continue
    while stack:
        if clock() - t0 > limit:
            complete = False
            break
        d, label = stack.pop()
        try:
            it = list(os.scandir(d))
        except OSError:
            unreadable.append(label)
            continue
        for e in it:
            try:
                if e.is_symlink() or e.name.startswith("._"):
                    continue
                if e.is_dir(follow_symlinks=False):
                    if e.stat(follow_symlinks=False).st_dev == dev:
                        stack.append((e.path, label))
                elif e.is_file(follow_symlinks=False):
                    add_file(e, label, e.stat(follow_symlinks=False))
            except OSError:
                continue
    dirs = sorted(({"name": k, "bytes": v} for k, v in sizes.items()), key=lambda r: -r["bytes"])
    large.sort(key=lambda r: -r["bytes"])
    kept = large[:MAX_ROWS]
    return dict(
        at=int(now),
        mount=str(root),
        name=_clean(name),
        dirs=dirs[:MAX_DIRS],
        large=kept,
        large_total=sum(r["bytes"] for r in kept),
        complete=complete,
        unreadable=sorted(set(unreadable)),
        truncated=len(large) > MAX_ROWS,
    )


def save(data, base=None):
    d = Path(base or SCAN_DIR)
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)
    p = d / f"{vol_key(data['mount'])}.json"
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(data))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def _valid(d):
    if not isinstance(d, dict) or not isinstance(d.get("mount"), str) or not isinstance(d.get("dirs"), list) or not isinstance(d.get("large"), list):
        return False
    return all(isinstance(r, dict) and isinstance(r.get("name"), str) and isinstance(r.get("bytes"), int) for r in d["dirs"]) and all(
        isinstance(r, dict) and isinstance(r.get("path"), str) and isinstance(r.get("bytes"), int) for r in d["large"]
    )


def load_all(base=None):
    """All stored results, keyed by mount point. Damaged files are skipped (no guessing)."""
    out = {}
    d = Path(base or SCAN_DIR)
    for p in sorted(d.glob("v*.json")) if d.exists() else []:
        try:
            data = json.loads(p.read_text())
        except (OSError, ValueError):
            continue
        if _valid(data) and p.stem == vol_key(data["mount"]):
            out[data["mount"]] = data
    return out


def sys_vol(a):
    if a.vact == "scan":
        v = resolve(a.mount)
        if not v:
            die("bukan disk eksternal yang sedang terpasang")
        print(f"Menelusuri {v['name']} (maks {int(TIME_LIMIT)} detik)...", flush=True)
        d = scan(v["mount"], v["name"])
        if not os.path.isdir(v["mount"]):
            die(f"disk {v['name']} dicabut saat ditelusuri; hasil lamanya tidak diubah")
        save(d)
        print(json.dumps(d))
        return
    print(json.dumps({"scans": load_all()}))
