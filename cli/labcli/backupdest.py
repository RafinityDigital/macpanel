"""lab backup dest: tujuan salinan offsite (disk eksternal) dan kunci publik enkripsi rahasia.

Disimpan di berkas terpisah dari backup.conf (yang ditulis ulang utuh oleh `backup config`):
  OFFSITE_DIR=/Volumes/<disk>[/sub]   salinan tiap backup disinkronkan ke sini lalu diverifikasi checksum
  BACKUP_DIR=/Volumes/<disk>[/sub]    lokasi backup AKTIF (kosong = disk internal); lihat backuploc.py
  AGE_RECIPIENT=age1...               KUNCI PUBLIK age; arsip rahasia (.env, data 9Router) dienkripsi untuk kunci ini.
                                      Kunci privatnya dipegang pemilik di luar Mac ini; tidak pernah disimpan di sini.
Hasil sinkron terakhir dicatat backup.sh di offsite-last.json.
"""

import json
import os
import plistlib
import re
import time
from xml.parsers.expat import ExpatError

from labcli.core import HOME, die

DEST_CONF = HOME / ".config/macminiops/backup-dest.conf"
LAST = HOME / ".config/macminiops/offsite-last.json"
AGE_RE = re.compile(r"^age1(pq1)?[0-9a-z]{58,3000}\Z")  # X25519 (62 karakter) atau hibrida pasca-kuantum age 1.4 (sangat panjang)
DIR_RE = re.compile(r"^/Volumes/[A-Za-z0-9._@+ -]{1,80}(/[A-Za-z0-9._@+ -]{1,80}){0,3}\Z")
MAX_STALE_DAYS = 14
PLIST_ERRORS = (OSError, ValueError, plistlib.InvalidFileException, ExpatError)  # plist XML yang terpotong melempar ExpatError, yang BUKAN ValueError


def read_dest():
    d = {"OFFSITE_DIR": "", "AGE_RECIPIENT": "", "BACKUP_DIR": ""}
    if DEST_CONF.exists():
        for ln in DEST_CONF.read_text().splitlines():
            k, _, v = ln.partition("=")
            if k in d:
                d[k] = v.strip()
    return d


def volume_of(path):
    """/Volumes/<nama> dari sebuah path di bawah /Volumes."""
    parts = path.split("/")
    return "/".join(parts[:3]) if len(parts) >= 3 else ""


def mounted(path):
    vol = volume_of(path)
    if not vol or not os.path.ismount(vol):
        return False
    return os.path.isdir(path)


def read_json(path):
    """Isi berkas JSON berupa kamus; {} bila tidak ada, rusak, atau bukan kamus."""
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def read_last():
    return read_json(LAST)


def offsite_state(now=None):
    """Ada salinan offsite NYATA? Syarat: sinkron terakhir lolos verifikasi, belum basi, dan salinannya masih ada di disk tujuan."""
    now = now or time.time()
    cfg, last = read_dest(), read_last()
    st = {"configured": bool(cfg["OFFSITE_DIR"]), "dir": cfg["OFFSITE_DIR"], "mounted": False, "ok": False, "name": "", "at": 0, "age_days": None, "secrets": bool(cfg["AGE_RECIPIENT"]), "error": ""}
    if not st["configured"]:
        return st
    st["mounted"] = mounted(cfg["OFFSITE_DIR"])
    if not last or last.get("dir") != cfg["OFFSITE_DIR"]:
        st["error"] = "belum pernah tersalin"
    elif not last.get("ok"):
        st["error"] = last.get("error", "sinkron terakhir gagal")
    else:
        st["name"], st["at"] = last.get("name", ""), int(last.get("at", 0))
        st["age_days"] = round((now - st["at"]) / 86400, 1)
        copy = os.path.join(cfg["OFFSITE_DIR"], "macmini-backup", st["name"])
        if st["age_days"] > MAX_STALE_DAYS:
            st["error"] = f"salinan terakhir lebih dari {MAX_STALE_DAYS} hari lalu"
        elif not (st["mounted"] and os.path.isdir(copy)):
            st["error"] = "disk tujuan tidak terpasang atau salinan hilang"
        else:
            st["ok"] = True
    return st


def write_dest(d):
    DEST_CONF.parent.mkdir(parents=True, exist_ok=True)
    tmp = DEST_CONF.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        f.write("".join(f"{k}={v}\n" for k, v in d.items() if v))
    os.replace(tmp, DEST_CONF)
    os.chmod(DEST_CONF, 0o600)


def cmd_dest(a):
    if a.dact == "status":
        print(json.dumps(offsite_state()))
        return
    if a.dact == "clear":
        write_dest({"BACKUP_DIR": read_dest()["BACKUP_DIR"]})  # lokasi backup aktif TIDAK ikut terhapus
        print("OK: tujuan offsite dan kunci enkripsi dihapus dari konfigurasi (salinan yang sudah ada tidak disentuh).")
        return
    cfg = read_dest()
    if a.dir is not None:
        d = a.dir.rstrip("/")
        if ".." in d.split("/") or not DIR_RE.match(d):
            die("folder harus berada di bawah /Volumes/<nama disk> (maks 4 tingkat, tanpa '..')")
        if not os.path.isdir(d) or os.path.islink(d):
            die(f"{d} tidak ditemukan atau berupa symlink; colok disk dan buat folder dulu")
        if not os.path.ismount(volume_of(d)):
            die(f"{volume_of(d)} bukan volume yang sedang terpasang")
        try:  # folder ini sekaligus penanda bahwa disk inilah yang dipilih: backup.sh tidak menulis ke disk lain yang bernama sama
            os.makedirs(os.path.join(d, "macmini-backup"), mode=0o700, exist_ok=True)
            probe = os.path.join(d, "macmini-backup", f".macpanel-write-test-{os.getpid()}")
            open(probe, "w").close()
            os.remove(probe)
        except OSError:
            die(f"{d} tidak bisa ditulis oleh user ini")
        cfg["OFFSITE_DIR"] = d
    if a.age_recipient is not None:
        if a.age_recipient and not AGE_RE.match(a.age_recipient):
            die("kunci publik age tidak valid (harus berawalan age1). Jangan masukkan kunci PRIVAT (AGE-SECRET-KEY-...)")
        cfg["AGE_RECIPIENT"] = a.age_recipient
    if a.dir is None and a.age_recipient is None:
        die("beri --dir dan/atau --age-recipient")
    write_dest(cfg)
    print("OK: tersimpan. Berlaku pada backup berikutnya (lab backup run).")
    if not cfg["AGE_RECIPIENT"]:
        print("catatan: tanpa --age-recipient, arsip rahasia (.env, 9Router) tidak dibuat.")
