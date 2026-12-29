"""macpanel backup dest: target of the offsite copy (external disk) and the public key that encrypts the secrets.

Stored in a file separate from backup.conf (which `backup config` rewrites completely):
  OFFSITE_DIR=/Volumes/<disk>[/sub]   a copy of every backup is synced to this place and then verified by checksum
  BACKUP_DIR=/Volumes/<disk>[/sub]    the ACTIVE backup location (empty = internal disk); see backuploc.py
  AGE_RECIPIENT=age1...               PUBLIC KEY of age; the archive with secrets (.env, data of 9Router) is encrypted for this key.
                                      Its private key is kept by the user outside this Mac; it is never stored here.
backup.sh records the result of the last sync in offsite-last.json.
"""

import json
import os
import plistlib
import re
import subprocess
import time
from pathlib import Path
from xml.parsers.expat import ExpatError

from labcli import pkglock
from labcli.core import BREW, HOME, die, sh, stream

DEST_CONF = HOME / ".config/macminiops/backup-dest.conf"
LAST = HOME / ".config/macminiops/offsite-last.json"
AGE = Path(BREW).with_name("age")
B32 = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"
AGE_LEN = {"age": 58, "age1pq": 1952}  # letters after the prefix: X25519 (32 bytes) and the post-quantum hybrid (1216 bytes, the age-keygen 1.4 default), plus a 6-letter checksum
DIR_RE = re.compile(r"^/Volumes/[A-Za-z0-9._@+ -]{1,80}(/[A-Za-z0-9._@+ -]{1,80}){0,3}\Z")
MAX_STALE_DAYS = 14
PLIST_ERRORS = (OSError, ValueError, plistlib.InvalidFileException, ExpatError)  # a truncated XML plist raises ExpatError, which is NOT a ValueError


def read_dest():
    d = {"OFFSITE_DIR": "", "AGE_RECIPIENT": "", "BACKUP_DIR": ""}
    if DEST_CONF.exists():
        for ln in DEST_CONF.read_text().splitlines():
            k, _, v = ln.partition("=")
            if k in d:
                d[k] = v.strip()
    return d


def volume_of(path):
    """/Volumes/<name> of a path below /Volumes."""
    parts = path.split("/")
    return "/".join(parts[:3]) if len(parts) >= 3 else ""


def mounted(path):
    vol = volume_of(path)
    if not vol or not os.path.ismount(vol):
        return False
    return os.path.isdir(path)


def read_json(path):
    """Content of a JSON file as a dict; {} when it is missing, damaged or not a dict."""
    try:
        d = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def read_last():
    return read_json(LAST)


def recipient_problem(key):
    """Why `key` is not an intact age public key (bech32), "" when it is. The reason never contains the key itself: a private key may have been pasted by mistake.
    The same rule lives in internal/backup/secrets.go and ui/src/features/backup/ageKey.ts; all three share one file of examples."""
    if re.search(r"age-secret-key-|private key", key, re.I):
        return "itu kunci privat, jadi ditolak dan tidak disimpan. Tempel kunci publiknya, yang diawali age1"
    if not re.fullmatch(r"age1[0-9a-z]+", key):
        return "kunci publik age tidak dikenali. Kuncinya diawali age1 dan tidak memuat spasi"
    hrp = "age1pq" if key.startswith("age1pq1") else "age"
    data, chk = key[len(hrp) + 1 :], 1
    if len(data) == AGE_LEN[hrp] and not set(data) - set(B32):
        for v in [*(ord(c) >> 5 for c in hrp), 0, *(ord(c) & 31 for c in hrp), *(B32.index(c) for c in data)]:
            top = chk >> 25
            chk = (chk & 0x1FFFFFF) << 5 ^ v
            for i, g in enumerate((0x3B6A57B2, 0x26508E6D, 0x1EA119FA, 0x3D4233DD, 0x2A1462B3)):
                chk ^= g if top >> i & 1 else 0
        if chk == 1:
            return ""
    return "kunci publik age tidak utuh: ada huruf yang hilang atau berubah. Salin lagi seluruh kuncinya"


def usable(key):
    """Can the `age` on this Mac encrypt to that key? Versions before 1.3 refuse post-quantum keys, and without trying it here that only shows up as
    backups that silently lack the secrets. Not installed means it cannot be judged yet, so it does not block."""
    if not AGE.exists():
        return True
    try:
        return sh([str(AGE), "-a", "-r", key], input="x", timeout=20).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def age_state():
    """For the panel. The key is shortened: the panel masks runs of letters as long as a full key, and its start and end are enough for a person to compare."""
    key = read_dest()["AGE_RECIPIENT"]
    return {"key": f"{key[:16]}…{key[-6:]}" if key else "", "ok": bool(key) and not recipient_problem(key), "installed": AGE.exists()}


def install_age():
    if AGE.exists():
        print("sudah terpasang: age")
        return
    with pkglock.hold("backup dest install-age"):  # one lock with updates and other package installs
        if stream([BREW, "install", "age"]) or not AGE.exists():
            die("brew install gagal")
    print("OK: age terpasang")


def offsite_state(now=None):
    """Is there a REAL offsite copy? Conditions: the last sync passed verification, it is not stale, and its copy is still on the target disk."""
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
        print(json.dumps(dict(offsite_state(), age=age_state())))
        return
    if a.dact == "install-age":
        return install_age()
    if a.dact == "clear":
        write_dest({"BACKUP_DIR": read_dest()["BACKUP_DIR"]})  # the active backup location is NOT removed along with it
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
        try:  # this folder also marks the disk that was chosen: backup.sh does not write to another disk with the same name
            os.makedirs(os.path.join(d, "macmini-backup"), mode=0o700, exist_ok=True)
            probe = os.path.join(d, "macmini-backup", f".macpanel-write-test-{os.getpid()}")
            open(probe, "w").close()
            os.remove(probe)
        except OSError:
            die(f"{d} tidak bisa ditulis oleh user ini")
        cfg["OFFSITE_DIR"] = d
    if a.age_recipient is not None:
        why = recipient_problem(a.age_recipient) if a.age_recipient else ""
        if why:
            die(why)
        if a.age_recipient and not usable(a.age_recipient):
            die("program age di Mac ini tidak bisa memakai kunci itu. Perbarui age di halaman Pembaruan, lalu coba lagi")
        cfg["AGE_RECIPIENT"] = a.age_recipient
    if a.dir is None and a.age_recipient is None:
        die("beri --dir dan/atau --age-recipient")
    write_dest(cfg)
    print("OK: tersimpan. Berlaku pada backup berikutnya (macpanel backup run).")
    if not cfg["AGE_RECIPIENT"]:
        print("catatan: tanpa --age-recipient, arsip rahasia (.env, 9Router) tidak dibuat.")
