"""Muat ulang LaunchAgent dengan aman: bootout selesai di latar, jadi bootstrap tepat sesudahnya bisa gagal
"Bootstrap failed: 5: Input/output error" (terjadi 2026-12-16 untuk DNS terenkripsi; diulang belasan detik kemudian berhasil).
Tunggu job lama hilang (`launchctl print` gagal), lalu coba bootstrap beberapa kali.

`lc(*args)` adalah pemanggil launchctl milik modul pemanggil (pembungkus subprocess, atau tiruan di tes) yang menerima
argumen launchctl tanpa nama programnya dan mengembalikan objek dengan `returncode`, `stdout`, `stderr`.
Helper tidak melempar galat: pemanggil memeriksa `returncode` hasil akhir dan memakai jenis/pesan galatnya sendiri.
Hanya pustaka standar; tidak mengimpor modul labcli lain."""

import os
import plistlib
import time

BOOTSTRAP_TRIES = 4
GONE_TRIES = 20
GONE_INTERVAL = 0.25
RETRY_DELAY = 1.0
_sleep = time.sleep  # diganti di tes (conftest)


def read_plist(path):
    """Isi plist berupa kamus; {} bila tidak ada atau rusak. plistlib melempar banyak jenis galat, dan ExpatError (XML yang terpotong karena mati
    listrik) bukan ValueError: satu berkas rusak tidak boleh menghentikan perintah atau menyembunyikan tugas yang lain."""
    try:
        with open(path, "rb") as fh:
            d = plistlib.load(fh)
    except Exception:
        return {}
    return d if isinstance(d, dict) else {}


def _pause(sleep, s):
    (sleep or _sleep)(s)


def wait_gone(lc, target, tries=GONE_TRIES, interval=GONE_INTERVAL, sleep=None):
    """Tunggu sampai `launchctl print <target>` gagal (job sudah dilepas). True bila hilang dalam batas waktu."""
    for _ in range(tries):
        if lc("print", target).returncode:
            return True
        _pause(sleep, interval)
    return False


def bootstrap(lc, domain, plist, tries=BOOTSTRAP_TRIES, sleep=None):
    """`launchctl bootstrap <domain> <plist>`, diulang bila gagal (jeda RETRY_DELAY). Mengembalikan hasil percobaan terakhir."""
    r = None
    for attempt in range(tries):
        r = lc("bootstrap", domain, str(plist))
        if not r.returncode:
            return r
        if attempt + 1 < tries:
            _pause(sleep, RETRY_DELAY)
    return r


def reload_job(lc, domain, label, plist, sleep=None):
    """bootout <domain>/<label>, tunggu job lama hilang, lalu bootstrap ulang (dengan percobaan ulang)."""
    target = f"{domain}/{label}"
    lc("bootout", target)
    wait_gone(lc, target, sleep=sleep)
    return bootstrap(lc, domain, plist, sleep=sleep)


def panel_bin():
    from labcli.core import OPS

    return OPS / "panel/panel"


def via_panel(job, argv):
    """argv LaunchAgent untuk pekerjaan yang menyentuh lokasi backup. macOS menolak bash dan python dari launchd membaca disk eksternal tanpa
    bertanya; biner panel sudah diizinkan pengguna, jadi pekerjaannya dijalankan sebagai anaknya (`panel job`, cmd/panel/job.go)."""
    panel = panel_bin()
    return [str(panel), "job", job] if os.access(panel, os.X_OK) else argv
