"""Indeks isi arsip backup (developer.tar.gz / dotfiles.tar.gz) untuk penjelajah di panel.

Membaca arsip 1,3 GB butuh beberapa detik, jadi satu kali baca dirangkum jadi indeks per folder (nama, ukuran total, waktu ubah) yang disimpan
di ~/.config/macminiops/backup-index. Klik folder berikutnya membaca indeks, bukan arsip. Kunci indeks memuat ukuran + mtime arsip, jadi arsip
yang berubah otomatis diindeks ulang. Indeks hanya berisi NAMA berkas, bukan isinya, dan berkas/folder 0600/0700.
"""

import gzip
import json
import os
import tarfile
import time
import zlib

from labcli.core import HOME

DAMAGED = (tarfile.TarError, OSError, EOFError, zlib.error)  # semua bentuk galat dari arsip yang rusak atau terpotong

INDEX_DIR = HOME / ".config/macminiops/backup-index"
MAX_AGE_DAYS = 14
MAX_ENTRIES = 5000  # batas satu folder yang dikirim ke UI (sisanya ditandai terpotong)


def norm(p):
    """Nama anggota arsip tanpa ./ dan / di depan/belakang. '' = akar."""
    while p.startswith("./"):
        p = p[2:]
    return p.strip("/")


def _key(f):
    st = f.stat()
    return f"{f.parent.name}-{f.name.split('.')[0]}-{st.st_size}-{st.st_mtime_ns}"


def build(f):
    """Satu kali baca arsip -> {'files': n, 'bytes': total, 'dirs': {path_folder: {nama: [dir, ukuran, mtime]}}}. Ukuran folder = jumlah rekursif."""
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
    """Indeks arsip `f` (dari cache bila arsip belum berubah)."""
    INDEX_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(INDEX_DIR, 0o700)
    name = _key(f) + ".json.gz"
    p = INDEX_DIR / name
    if p.is_file():
        try:
            with gzip.open(p, "rt", encoding="utf-8") as fh:
                return json.load(fh)
        except (ValueError, *DAMAGED):
            p.unlink(missing_ok=True)  # rusak: bangun ulang
    idx = build(f)
    tmp = INDEX_DIR / f".{name}.{os.getpid()}.tmp"
    try:
        with gzip.open(tmp, "wt", encoding="utf-8") as fh:
            json.dump(idx, fh, separators=(",", ":"))
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except OSError:  # disk penuh: isi backup tetap bisa dilihat, hanya tanpa cache
        tmp.unlink(missing_ok=True)
        return idx
    # indeks lama untuk backup+bagian yang sama (arsip berubah) tidak berguna lagi
    stem = name.rsplit("-", 2)[0] + "-"
    for old in INDEX_DIR.glob(stem + "*.json.gz"):
        if old.name != name:
            old.unlink(missing_ok=True)
    _prune(name)
    return idx


def entries(idx, pre):
    """(daftar entri, terpotong?) untuk folder `pre`, folder dulu lalu nama. None bila folder tidak ada di arsip."""
    d = idx["dirs"].get(pre)
    if d is None:
        return None
    # "._nama" = metadata AppleDouble macOS (atribut tambahan), bukan berkas pengguna: disembunyikan dari daftar (tetap ikut saat folder induknya diekstrak)
    rows = sorted(((n, v) for n, v in d.items() if v[0] or not n.startswith("._")), key=lambda kv: (not kv[1][0], kv[0].lower(), kv[0]))
    out = [{"name": n, "dir": bool(v[0]), "size": v[1], "mtime": v[2]} for n, v in rows[:MAX_ENTRIES]]
    return out, len(rows) > MAX_ENTRIES


def forget(name):
    """Hapus indeks sebuah backup (dipanggil saat backup dihapus/dipindah)."""
    if not INDEX_DIR.is_dir():
        return
    for p in INDEX_DIR.glob(f"{name}-*.json.gz"):
        p.unlink(missing_ok=True)
