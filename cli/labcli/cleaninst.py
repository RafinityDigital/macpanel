"""lab clean installers: cari installer lama (.dmg/.pkg/.mpkg/.iso/.xip) di Downloads dan Desktop, lalu pindahkan ke Tempat Sampah.

Prinsip keamanan:
- Hanya dua folder (Downloads, Desktop), kedalaman 2 (file langsung atau satu subfolder). Symlink, file tersembunyi, dan file yang baru diubah tidak pernah ikut
  (unduhan yang belum selesai berakhiran .download/.crdownload sehingga otomatis di luar daftar ekstensi).
- Klien hanya mengirim id (hash dari jalur relatif), TIDAK pernah jalur. `trash` memindai ulang dan hanya bertindak pada id yang ada di hasil segar.
- Dicek ulang tepat sebelum dipindah (bukan symlink, masih langsung di bawah folder yang dipindai). Dipindah dengan rename ke ~/.Trash; bila gagal
  tidak ada salinan-lalu-hapus. Tidak ada penghapusan permanen. "Put Back" Finder tidak tersedia; pulihkan manual dari Tempat Sampah.
- Folder yang tidak terbaca (izin macOS) dilaporkan, bukan dianggap kosong.
"""

import hashlib
import os
import re
import time
from pathlib import Path

from labcli import clean
from labcli.core import HOME

EXTS = (".dmg", ".pkg", ".mpkg", ".iso", ".xip")
ROOTS = ("Downloads", "Desktop")
MAX_DEPTH = 2
MAX_ROWS = 200
RECENT_SECS = 600
ID_RE = re.compile(r"^in:[0-9a-f]{12}\Z")


def _id(rel):
    return "in:" + hashlib.sha1(rel.encode()).hexdigest()[:12]


def _size(p):
    """File biasa: ukuran sebenarnya. Bundel folder (.pkg/.mpkg): du."""
    return clean.du_bytes(p)[0] if p.is_dir() else p.stat().st_size


def scan(home=None, now=None):
    """Hasil: dict(at, rows, total, unreadable). Hanya membaca."""
    home = Path(home or HOME)
    now = now if now is not None else time.time()
    rows, unreadable = [], []
    for rn in ROOTS:
        root = home / rn
        if not root.is_dir() or root.is_symlink():
            continue
        try:
            entries = [(root, e) for e in sorted(root.iterdir())]
            subs = [e for _, e in entries if e.is_dir() and not e.is_symlink() and not e.name.startswith(".") and e.suffix.lower() not in EXTS]
        except OSError:
            unreadable.append(rn)
            continue
        for s in subs:
            try:
                entries += [(s, e) for e in sorted(s.iterdir())]
            except OSError:
                unreadable.append(f"{rn}/{s.name}")
        for parent, e in entries:
            if e.name.startswith(".") or e.is_symlink() or e.suffix.lower() not in EXTS:
                continue
            try:
                st = e.stat()
                if now - st.st_mtime < RECENT_SECS:
                    continue
                rel = str(e.relative_to(home))
                rows.append(
                    dict(
                        id=_id(rel),
                        name=e.name,
                        where=str(parent.relative_to(home)),
                        bytes=_size(e),
                        age_days=max(0, int((now - st.st_mtime) // 86400)),
                    )
                )
            except OSError:
                continue
    rows.sort(key=lambda r: -r["bytes"])
    return dict(at=int(now), rows=rows[:MAX_ROWS], total=sum(r["bytes"] for r in rows[:MAX_ROWS]), unreadable=unreadable, truncated=len(rows) > MAX_ROWS)


def _unique(trash, name):
    dest = trash / name
    if not dest.exists() and not dest.is_symlink():
        return dest
    p = Path(name)
    return trash / f"{p.stem} {int(time.time() * 1000)}{p.suffix}"


def trash(ids, apply, home=None, now=None, history_path=None):
    """Pratinjau bila apply=False. Mengembalikan bentuk yang sama dengan `lab clean run`."""
    home = Path(home or HOME)
    if not ids:
        raise clean.CleanError("sebutkan id installer (lihat: lab clean installers scan)")
    fresh = {r["id"]: r for r in scan(home, now)["rows"]}
    items, skipped, total = [], [], 0
    dest_dir = home / ".Trash"
    for i in ids:
        if not ID_RE.match(i or ""):
            skipped.append(clean.skip(i, "id installer tidak sah", "bad_id"))
            continue
        r = fresh.get(i)
        if r is None:
            skipped.append(clean.skip(i, "installer sudah tidak ada atau berubah; analisis ulang", "gone"))
            continue
        p = home / r["where"] / r["name"]
        err = None
        root = os.path.realpath(home / Path(r["where"]).parts[0])
        if p.is_symlink() or not os.path.lexists(p) or not os.path.realpath(p).startswith(root + os.sep):
            skipped.append(clean.skip(i, "installer berubah sejak dianalisis; analisis ulang", "changed"))
            continue
        if apply:
            try:
                dest_dir.mkdir(exist_ok=True)
                os.rename(p, _unique(dest_dir, r["name"]))
            except OSError as x:
                err = (x.strerror or str(x))[:160]
        items.append(dict(id=i, label=r["name"], tier="careful", bytes=r["bytes"], error=err))
        if not err:
            total += r["bytes"]
    res = dict(dry_run=not apply, items=items, skipped=skipped, bytes=total)
    if apply:
        clean.record_history(res, ids, path=history_path)
    return res
