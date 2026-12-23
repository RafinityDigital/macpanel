"""Hitungan jadwal pembaruan otomatis (murni: tanpa berkas, jaringan, atau proses).

Satu *slot* adalah satu waktu jadwal, dikenali dari tulisan waktu lokalnya ("2026-12-27 04:00"). Yang disimpan hanya slot terakhir yang
sudah ditangani. LaunchAgent bangun tiap beberapa menit dan bertanya: adakah slot yang sudah lewat dan lebih baru dari itu? Karena yang
dibandingkan selalu slot TERBARU, lima minggu mati menghasilkan satu kali jalan, bukan lima.

Mengapa tulisan waktu lokal, bukan detik unix: pindah zona waktu atau jam musim dingin yang berulang tidak membuat slot yang sama
tampak baru. Mengapa bukan StartCalendarInterval: launchd mengejarnya setelah tidur, tetapi tidak setelah Mac dimatikan."""

import re
from datetime import datetime, timedelta

DAYS = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
EVERY = ("daily", "weekly")
MODES = ("install", "notify")
DEFAULT = {"enabled": False, "mode": "install", "every": "weekly", "day": "sun", "time": "04:00"}
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d\Z", re.ASCII)

SETTLE = 300  # detik setelah login/start sebelum boleh berjalan
LATE = 1800  # lebih dari ini setelah waktunya = jadwal terlewat yang dikejar
RETRY = 900  # jeda antar percobaan saat menunggu
MAX_TRIES = 48  # sekitar 12 jam menyala; setelah itu menunggu jadwal berikutnya


def clean_config(raw):
    """Setelan yang tersimpan, disaring: nilai di luar daftar kembali ke bawaan, dan hanya `true` sungguhan yang menyalakan."""
    raw = raw if isinstance(raw, dict) else {}
    c = dict(DEFAULT, enabled=raw.get("enabled") is True)
    for k, ok in (("mode", MODES), ("every", EVERY), ("day", DAYS)):
        if raw.get(k) in ok:
            c[k] = raw[k]
    if isinstance(raw.get("time"), str) and TIME_RE.match(raw["time"]):
        c["time"] = raw["time"]
    elif "time" in raw or any(k in raw and raw[k] != c[k] for k in ("mode", "every", "day")):
        c["enabled"] = False  # berkas rusak: jangan memasang apa pun dengan jadwal tebakan
    if any(k in raw and raw[k] != c[k] for k in ("mode", "every", "day")):
        c["enabled"] = False
    return c


def _slot(cfg, day):
    h, m = map(int, cfg["time"].split(":"))
    # Jam yang tidak ada (awal musim panas) digeser maju oleh .timestamp(); jam yang berulang memakai yang pertama.
    return f"{day:%Y-%m-%d} {cfg['time']}", int(datetime(day.year, day.month, day.day, h, m).timestamp())


def _days(cfg, now, step):
    d = datetime.fromtimestamp(now).date()
    for i in range(9):
        x = d + timedelta(days=i * step)
        if cfg["every"] == "daily" or x.isoweekday() % 7 == DAYS.index(cfg["day"]):
            yield x


def latest(cfg, now):
    """(kunci, detik unix) slot terbaru yang sudah lewat."""
    return next(s for s in (_slot(cfg, d) for d in _days(cfg, now, -1)) if s[1] <= now)


def upcoming(cfg, now, done_key=""):
    """(kunci, detik unix) slot berikutnya yang akan dijalankan."""
    ahead = [s for s in (_slot(cfg, d) for d in _days(cfg, now, 1)) if s[1] > now]
    return next((s for s in ahead if s[0] > done_key), ahead[-1])


def anchor(cfg, now):
    """Dipakai saat dinyalakan atau jadwal diganti: slot yang sudah lewat dianggap selesai, jadi tidak ada jalan "terlewat" seketika."""
    key, at = latest(cfg, now)
    return {"done_key": key, "done_at": at}


def due(cfg, st, now):
    """Slot yang harus dijalankan (kunci, detik unix) atau None. `st` disesuaikan bila jam sempat maju lalu dibetulkan."""
    if not isinstance(st.get("done_key"), str) or type(st.get("done_at")) is not int or st["done_at"] > now + 3600:
        st.update(anchor(cfg, now))  # tanpa catatan, atau catatan dari "masa depan": mulai dari sekarang, jangan mengejar
        return None
    key, at = latest(cfg, now)
    return (key, at) if key > st["done_key"] else None


def waiting(st, key, now):
    """True bila slot ini sedang menunggu dan belum waktunya dicoba lagi."""
    w = st.get("wait") or {}
    nxt = w.get("next", 0)
    return w.get("key") == key and now < nxt <= now + RETRY  # jam mundur: `next` yang terlalu jauh diabaikan


def note_wait(st, key, why, now, names=()):
    """Catat satu percobaan yang ditunda. True bila batasnya habis (slot dilepas sampai jadwal berikutnya)."""
    w = st.get("wait") or {}
    if w.get("key") != key:
        w = {"key": key, "since": now, "tries": 0}
    w.update(why=why, names=list(names)[:5], tries=w["tries"] + 1, next=now + RETRY)
    st["wait"] = w
    return w["tries"] >= MAX_TRIES
