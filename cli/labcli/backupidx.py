"""Index of the contents of a backup archive (developer.tar.gz / dotfiles.tar.gz) for the file browser of the panel.

Reading a 1.3 GB archive takes a few seconds, so one pass is summarized into an index per folder (name, total size, modification time) that is stored
in ~/.config/macminiops/backup-index. The next click on a folder reads the index, not the archive. The index key contains the size + mtime of the
archive, so a changed archive is indexed again automatically. The index only holds file NAMES, not their content, and its files/folder are 0600/0700.
"""

import gzip
import json
import os
import tarfile
import time
import zlib

from labcli.core import HOME

DAMAGED = (tarfile.TarError, OSError, EOFError, zlib.error)  # every kind of error from a damaged or truncated archive

INDEX_DIR = HOME / ".config/macminiops/backup-index"
MAX_AGE_DAYS = 14
MAX_ENTRIES = 5000  # limit for one folder that is sent to the UI (the rest is marked as truncated)


def norm(p):
    """Name of an archive member without ./ and / at the start/end. '' = the root."""
    while p.startswith("./"):
        p = p[2:]
    return p.strip("/")


def _key(f):
    st = f.stat()
    return f"{f.parent.name}-{f.name.split('.')[0]}-{st.st_size}-{st.st_mtime_ns}"


def build(f):
    """One pass over the archive -> {'files': n, 'bytes': total, 'dirs': {folder_path: {name: [dir, size, mtime]}}}. Size of a folder = recursive sum."""
    tree = {"": {}}
    files = total = 0
    with tarfile.open(f, "r|gz") as tf:
        for m in tf:
            path = norm(m.name)
            if not path or path == ".":
                continue
            parts = path.split("/")
            size = 0 if m.isdir() else max(m.size, 0)
            if not m.isdir():
                files += 1
                total += size
            for i, part in enumerate(parts):
                parent = "/".join(parts[:i])
                last = i == len(parts) - 1
                is_dir = (not last) or m.isdir()
                row = tree.setdefault(parent, {}).setdefault(part, [is_dir, 0, 0])
                if is_dir:
                    tree.setdefault("/".join(parts[: i + 1]), {})
                row[0] = row[0] or is_dir
                row[1] += size
                row[2] = max(row[2], int(m.mtime))
    return {"files": files, "bytes": total, "dirs": {k: v for k, v in tree.items()}}


def _prune(keep):
    cutoff = time.time() - MAX_AGE_DAYS * 86400
    for p in INDEX_DIR.glob("*.json.gz"):
        try:
            if p.name != keep and p.stat().st_mtime < cutoff:
                p.unlink()
        except OSError:
            pass


def load(f):
    """Index of the archive `f` (from the cache when the archive has not changed)."""
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(INDEX_DIR, 0o700)
    name = _key(f) + ".json.gz"
    p = INDEX_DIR / name
    if p.is_file():
        try:
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, *DAMAGED):
            p.unlink(missing_ok=True)  # damaged: build it again
    idx = build(f)
    tmp = INDEX_DIR / f".{name}.{os.getpid()}.tmp"
    try:
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump(idx, fh, separators=(",", ":"))
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except OSError:  # disk full: the contents of the backup can still be viewed, only without the cache
        tmp.unlink(missing_ok=True)
        return idx
    # an old index for the same backup+part (the archive changed) is of no use anymore
    stem = name.rsplit("-", 2)[0] + "-"
    for old in INDEX_DIR.glob(stem + "*.json.gz"):
        if old.name != name:
            old.unlink(missing_ok=True)
    _prune(name)
    return idx


def entries(idx, pre):
    """(list of entries, truncated?) for the folder `pre`, folders first, then by name. None when the folder is not in the archive."""
    d = idx["dirs"].get(pre)
    if d is None:
        return None
    # "._name" = macOS AppleDouble metadata (extended attributes), not a user file: hidden from the list (still included when its parent folder is extracted)
    rows = sorted(((n, v) for n, v in d.items() if v[0] or not n.startswith("._")), key=lambda kv: (not kv[1][0], kv[0].lower(), kv[0]))
    out = [{"name": n, "dir": bool(v[0]), "size": v[1], "mtime": v[2]} for n, v in rows[:MAX_ENTRIES]]
    return out, len(rows) > MAX_ENTRIES


def forget(name):
    """Delete the index of a backup (called when the backup is deleted/moved)."""
    if not INDEX_DIR.is_dir():
        return
    for p in INDEX_DIR.glob(f"{name}-*.json.gz"):
        p.unlink(missing_ok=True)
