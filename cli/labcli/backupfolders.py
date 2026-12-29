"""macpanel backup folders: folders in the home folder that go into every backup next to MacPanel and Developer, such as documents.

They get an archive of their own (folders.tar.gz): the restore refuses anything in developer.tar.gz that is not MacPanel or Developer, and that rule stays.
The list holds paths relative to HOME. What may be on it is decided here, for the panel too."""

import contextlib
import json
import os
import re
import subprocess
import time

from labcli import backupdest, backuploc
from labcli.core import HOME, ROOT, die, du_kb

FILE = HOME / ".config/macminiops/backup-folders.json"
MAX = 20
ROWS = 300  # folders shown at one level of the picker
ASK = 12  # seconds; macOS holds the first read of Documents, Desktop or Downloads until somebody answers its question on the screen
BAD = re.compile(r"[\x00-\x1f\x7f;$`|<>\\\\\"*?]")  # the same characters as path_ok in backup.py and bkPathRE in internal/backup


def problem(rel, others=()):
    """Why this folder cannot be added, "" when it can. Only looks at the path."""
    parts = rel.split("/")
    if not rel or len(rel) > 200 or BAD.search(rel) or rel.startswith("-") or any(p in ("", ".", "..") for p in parts):
        return "nama folder tidak valid"
    if parts[0].startswith(".") or parts[0] == "Library":
        return "folder sistem dan folder tersembunyi tidak bisa ditambahkan: isinya bisa memuat kunci dan kata sandi"
    p = HOME / rel
    for inside in (ROOT, HOME / "Developer"):
        if p == inside or inside in p.parents:
            return "folder ini sudah ikut di setiap backup"
        if p in inside.parents:
            return f"folder ini memuat {inside.name}, yang sudah ikut di setiap backup. Pilih folder di dalamnya"
    for o in others:
        if rel == o or rel.startswith(o + "/"):
            return f"sudah ikut lewat folder {o}"
        if o.startswith(rel + "/"):
            return f"folder {o} di dalamnya sudah ada di daftar. Hapus dulu dari daftar"
    return ""


def read():
    """[{path, kb, at}] that is still allowed. A damaged file counts as empty here; add() refuses to overwrite it."""
    out = []
    for r in backupdest.read_json(FILE).get("folders") or []:
        if isinstance(r, dict) and isinstance(r.get("path"), str) and not problem(r["path"], [o["path"] for o in out]) and len(out) < MAX:
            out.append({"path": r["path"], "kb": int(r.get("kb") or 0), "at": int(r.get("at") or 0)})
    return out


def _save(rows):
    FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = FILE.with_name(FILE.name + ".tmp")
    tmp.write_text(json.dumps({"folders": rows}, indent=1))
    os.chmod(tmp, 0o600)
    os.replace(tmp, FILE)


def state(rel):
    """ok, missing, link (it leads somewhere else, so tar would only store the link), or denied (macOS refuses to show it). Runs in a process of its own,
    because the read hangs while macOS waits for an answer on the screen."""
    p = HOME / rel
    if any((HOME / "/".join(rel.split("/")[: n + 1])).is_symlink() for n in range(rel.count("/") + 1)):
        return "link"
    if not p.is_dir():
        return "missing"
    try:
        return "ok" if subprocess.run(["/bin/ls", "-f", str(p)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=ASK).returncode == 0 else "denied"
    except subprocess.TimeoutExpired:
        return "denied"


WHY = {
    "missing": "folder tidak ditemukan",
    "link": "ini tautan ke folder lain. Pilih folder aslinya",
    "denied": "macOS belum mengizinkan MacPanel membaca folder ini. Izinkan di layar Mac, atau di Pengaturan Sistem > Privasi & Keamanan > Berkas dan Folder",
}


def clean(path):
    """A path relative to HOME, from "~/x", an absolute path in HOME, or "x"."""
    s = str(path or "").strip().rstrip("/")
    s = s[2:] if s.startswith("~/") else s
    return s[len(str(HOME)) + 1 :] if s.startswith(f"{HOME}/") else s


def add(path):
    rel, rows = clean(path), read()
    if FILE.exists() and not isinstance(backupdest.read_json(FILE).get("folders"), list):
        die(f"daftar folder rusak: {backuploc.tilde(FILE)}. Hapus berkas itu, lalu tambahkan lagi foldernya")
    if len(rows) >= MAX:
        die(f"maksimal {MAX} folder tambahan")
    why = problem(rel, [r["path"] for r in rows])
    if not why:
        why = WHY.get(state(rel), "")
    if why:
        die(why)
    kb = du_kb(HOME / rel)
    _save([*rows, {"path": rel, "kb": kb or 0, "at": int(time.time()) if kb is not None else 0}])
    print(f"OK: ~/{rel} ikut mulai backup berikutnya")


def remove(path):
    rel, rows = clean(path), read()
    left = [r for r in rows if r["path"] != rel]
    if len(left) == len(rows):
        die("folder itu tidak ada di daftar")
    _save(left)
    print(f"OK: ~/{rel} tidak ikut lagi. Backup lama yang memuatnya tidak diubah")


def browse(path):
    """The folders at one level, for the picker in the panel."""
    rel, rows = clean(path), read()
    if rel and (BAD.search(rel) or ".." in rel.split("/")):
        die("nama folder tidak valid")
    if rel and (st := state(rel)) != "ok":
        die(WHY[st])
    names = []
    with contextlib.suppress(OSError), os.scandir(HOME / rel) as it:
        names = sorted((e.name for e in it if e.is_dir(follow_symlinks=False) and not e.name.startswith(".") and not BAD.search(e.name) and not (not rel and e.name == "Library")), key=str.lower)
    have = [r["path"] for r in rows]
    full = [f"{rel}/{n}" if rel else n for n in names[:ROWS]]
    print(json.dumps({"path": rel, "folders": [{"name": f.rsplit("/", 1)[-1], "path": f, "why": problem(f, have)} for f in full], "more": max(0, len(names) - ROWS)}))


def measured():
    """After a backup: the sizes as they are now. The size of a folder that grows is what fills the backup disk."""
    rows = read()
    for r in rows:
        kb = du_kb(HOME / r["path"], timeout=120)
        if kb is not None:
            r.update(kb=kb, at=int(time.time()))
    if rows:
        _save(rows)


def cmd(a):
    if a.fact == "add":
        return add(a.path)
    if a.fact == "remove":
        return remove(a.path)
    if a.fact == "browse":
        return browse(a.path)
    if a.fact == "paths":  # for backup.sh: one path per line; problem() keeps newlines out
        print("\n".join(r["path"] for r in read()))
        return None
    if a.fact == "measure":
        return measured()
    print(json.dumps({"folders": [dict(r, state=state(r["path"])) for r in read()], "max": MAX}))
    return None
