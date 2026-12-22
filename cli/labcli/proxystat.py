"""Keadaan tunnel VPS: alasan gagal dari stderr ssh, kapan tersambung dan putus, hasil ukur terakhir, dan uji akses internal.

Tanpa daemon tambahan: awal sambungan = umur proses ssh milik launchd, dan putus dicatat oleh siapa pun yang kebetulan melihatnya (penjaga proxy
sistem tiap 15 dtk selama proxy sistem menyala, atau kartu di panel). Karena itu waktu putus bisa hanya diketahui batas akhirnya (`approx`).
Catatan ada di STATE, terpisah dari konfigurasi sumber, dan boleh hilang kapan saja. IP disimpan sudah disamarkan.
"""

import json
import os
import re
import socket
import struct
import time

from labcli.core import HOME

STATE = HOME / ".config" / "macminiops" / "proxy-state"
LOCAL = "127.0.0.1"
METADATA_IP = "169.254.169.254"
LOG_TAIL = 64 * 1024
SAVE_EVERY = 25  # detik; jeda tulis bila tidak ada perubahan
WATCH_GAP = 60  # detik tanpa pengamat sebelum waktu putus dianggap perkiraan
SKEW = 10  # toleransi pembulatan umur proses

# Urutan penting: baris yang lebih khusus dulu. Baris "channel N: open failed" (situs tujuan gagal, bukan tunnel) sengaja tidak cocok dengan apa pun.
_WHY = [
    ("host_key", r"REMOTE HOST IDENTIFICATION HAS CHANGED|^Host key verification failed|^No \S+ host key is known for"),
    ("key_rejected", r"Permission denied \(|Too many authentication failures"),
    ("dns", r"^ssh: Could not resolve hostname"),
    ("port_busy", r"^bind \[.*\]:\d+: |channel_setup_fwd_listener_tcpip: cannot listen to port|^Could not request local forwarding"),
    ("refused", r"^ssh: connect to host .*: Connection refused"),
    ("timeout", r"^ssh: connect to host .*: (?:Operation|Connection) timed out|^Connection timed out during banner exchange"),
    ("unreachable", r"^ssh: connect to host "),
    ("dropped", r"^Timeout, server |^client_loop: |closed by remote host|^Read from remote host |^Connection to \S+ closed"),
    ("closed", r"^kex_exchange_identification|^Connection (?:closed|reset) by|^banner exchange"),
]
_WHY_RE = [(code, re.compile(rx)) for code, rx in _WHY]

# Kalimat untuk terminal; panel menerjemahkannya lewat katalog galat (err.vps.why_<kode>).
WHY_TEXT = {
    "key_rejected": "VPS menolak kunci (pengguna salah, kunci belum terpasang di VPS, atau dibatasi AllowUsers di sshd)",
    "key_locked": "kunci memakai passphrase; pakai kunci khusus tanpa passphrase",
    "key_missing": "berkas kunci sudah tidak ada di ~/.ssh",
    "refused": "port SSH di VPS tertutup",
    "timeout": "VPS tidak menjawab sampai batas waktu; periksa alamat, port SSH, dan firewall VPS",
    "unreachable": "VPS tidak terjangkau dari jaringan ini",
    "host_key": "sidik jari kunci host VPS berubah, sambungan ditolak; bila VPS memang dipasang ulang, hapus sumber ini lalu tambahkan lagi",
    "dns": "nama host VPS tidak ditemukan",
    "port_busy": "port lokal sumber ini sudah dipakai program lain",
    "dropped": "sambungan ke VPS terputus",
    "closed": "VPS menutup sambungan sebelum login selesai",
    "other": "penyebabnya belum diketahui; lihat log di ~/Library/Logs/macminiops",
}


def classify(text):
    """Kode alasan dari baris stderr ssh TERAKHIR yang dikenali; "" bila tidak ada."""
    for ln in reversed((text or "").splitlines()):
        for code, rx in _WHY_RE:
            if rx.search(ln.strip()):
                return code
    return ""


def log_size(log):
    try:
        return os.path.getsize(log)
    except OSError:
        return 0


def log_since(log, offset=0):
    """Ekor log sesudah `offset` (dicatat saat sumber dijalankan, supaya galat dari percobaan lama tidak ikut terbaca)."""
    try:
        size = os.path.getsize(log)
        start = offset if isinstance(offset, int) and 0 <= offset <= size else 0
        with open(log, "rb") as f:
            f.seek(max(start, size - LOG_TAIL))
            return f.read(LOG_TAIL).decode(errors="replace")
    except OSError:
        return ""


# ------------------------------------------------------------------ catatan per sumber


def _file(kind, sid):
    return STATE / f"{kind}-{sid}.json"


def read(kind, sid):
    try:
        d = json.loads(_file(kind, sid).read_text())
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def write(kind, sid, d):
    """Gagal menulis tidak boleh menggagalkan status atau penjaga: catatan ini hanya pelengkap."""
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        os.chmod(STATE, 0o700)
        p = _file(kind, sid)
        tmp = p.with_suffix(f".{os.getpid()}.new")
        tmp.write_text(json.dumps(d))
        os.chmod(tmp, 0o600)
        os.replace(tmp, p)
    except OSError:
        pass


def forget(sid):
    for kind in ("conn", "check", "health", "sweep"):
        try:
            _file(kind, sid).unlink(missing_ok=True)
        except OSError:
            pass


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def next_conn(prev, up, start, now):
    """Catatan sambungan berikutnya (murni). up = melayani; start = waktu mulai proses ssh atau None."""
    c = dict(prev)
    seen = c.get("seen") if _num(c.get("seen")) else None
    gap = seen is None or now - seen > WATCH_GAP
    if up:
        since = c.get("since") if _num(c.get("since")) else None
        if c.get("up") is True:
            if start is not None and since is not None and start - since > SKEW:
                # Proses ssh sudah berganti: ada putus di antara pengamatan terakhir dan awal proses baru.
                c |= {"last_down": start, "approx": seen is None or start - seen > WATCH_GAP, "since": start}
            elif since is None and start is not None:
                c["since"] = start
        else:
            c["since"] = start if start is not None else now
        c["up"] = True
    else:
        if c.get("up") is True:
            c |= {"last_down": now, "approx": gap}
        c["up"] = False
        c.pop("since", None)
    c["seen"] = now
    return c


def observe(sid, up, start, now=None):
    now = time.time() if now is None else now
    prev = read("conn", sid)
    cur = next_conn(prev, up, start, now)
    if {**cur, "seen": 0} != {**prev, "seen": 0} or not _num(prev.get("seen")) or now - prev["seen"] >= SAVE_EVERY:
        write("conn", sid, cur)
    return cur


def reset_conn(sid, log=None):
    """Dijalankan atau dihentikan dengan sengaja: bukan "putus". Waktu putus terakhir yang sebenarnya tetap disimpan."""
    old = read("conn", sid)
    c = {k: old[k] for k in ("last_down", "approx") if k in old}
    c["up"] = False
    if log is not None:
        c["log_from"] = log_size(log)
    elif "log_from" in old:
        c["log_from"] = old["log_from"]
    write("conn", sid, c)


def parse_etime(s):
    """Keluaran `ps -o etime=` ([[hh-]jj:]mm:dd) dalam detik, atau None."""
    m = re.fullmatch(r"(?:(?:(\d+)-)?(\d+):)?(\d+):(\d+)", (s or "").strip())
    if not m:
        return None
    d, h, mi, sec = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + sec


# ------------------------------------------------------------------ uji akses internal VPS lewat proxy


def _exact(s, n):
    buf = b""
    while len(buf) < n:
        part = s.recv(n - len(buf))
        if not part:
            raise ConnectionError("ditutup")
        buf += part
    return buf


def reachable(proxy_port, ip, port, payload=b"", timeout=6.0):
    """Lewat SOCKS5 lokal, apakah ip:port di sisi VPS menjawab? True = ada data balasan; False = ditolak/ditutup; None = tidak bisa dipastikan.
    `ssh -D` membalas "berhasil" sebelum sambungan sebenarnya terbuka, jadi yang dihitung hanya data yang benar-benar datang."""
    try:
        s = socket.create_connection((LOCAL, int(proxy_port)), timeout=timeout)
    except OSError:
        return None
    with s:
        try:
            s.sendall(b"\x05\x01\x00")
            if _exact(s, 2) != b"\x05\x00":
                return None
        except OSError:
            return None
        try:
            s.sendall(b"\x05\x01\x00\x01" + socket.inet_aton(ip) + struct.pack(">H", int(port)))
            if _exact(s, 10)[1] != 0:
                return False
            if payload:
                s.sendall(payload)
            return bool(s.recv(64))
        except TimeoutError:
            return None
        except OSError:
            return False


def _verdict(results):
    if any(r is True for r in results):
        return "open"
    return "blocked" if results and all(r is False for r in results) else "unknown"


def internal_access(proxy_port, ssh_ports, probe=None):
    """{"loopback", "metadata"}: open | blocked | unknown. Port sshd yang sebenarnya ikut dicoba, karena 22 yang kosong bukan bukti terblokir."""
    probe = probe or reachable
    return {
        "loopback": _verdict([probe(proxy_port, LOCAL, p) for p in dict.fromkeys([22, *ssh_ports])]),
        "metadata": _verdict([probe(proxy_port, METADATA_IP, 80, b"GET / HTTP/1.0\r\nHost: 169.254.169.254\r\n\r\n")]),
    }
