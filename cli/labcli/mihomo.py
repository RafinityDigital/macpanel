"""Koneksi Trojan, VLESS, VMess, Shadowsocks, dan Hysteria2 (akun tempelan atau langganan) lewat mihomo.

Satu proses mihomo (LaunchAgent milik pengguna) untuk semua koneksi; tiap koneksi punya satu port sendiri di 127.0.0.1. Konfigurasinya selalu
disusun di sini dari isian yang sudah disaring (proxyacct), diperiksa `mihomo -t`, lalu ditukar secara atomik dan dikembalikan bila gagal.
Perubahan dimuat ke proses yang sedang berjalan, jadi sambungan koneksi lain tidak ikut putus.

Rahasia (tautan, password, UUID, URL langganan) hanya ada di berkas 0600: SECRETS/<id>.json dan mihomo/config.json. Tidak pernah di argumen
proses, registry, status, log, atau teks galat. Keluaran mihomo dibuang; alasan gagal dibaca dari aliran lognya di memori lalu diringkas menjadi kode.
Kendali mihomo hanya lewat soket Unix di folder 0700; tidak ada port kendali.
"""

import contextlib
import datetime
import fcntl
import http.client
import json
import os
import plistlib
import re
import secrets as rnd
import socket
import subprocess
import sys
import threading
import time
from urllib.parse import quote, unquote

from labcli import launchd, proxyacct, proxystat, subfetch
from labcli import proxysrc as P
from labcli.proxysrc import SourceError

BIN = "/opt/homebrew/bin/mihomo"
LABEL = "com.macminiops.mihomo"
# Dua alamat: satu yang diblokir di sebuah negara tidak boleh membuat server yang sehat tampak mati.
TEST_URLS = ("https://www.gstatic.com/generate_204", "https://cp.cloudflare.com/generate_204")
DELAY_MS = 5000
MAX_PASTE = 1024 * 1024
FRESH_S = 60  # umur hasil uji yang masih dipercaya penjaga
WARMUP_S = 120  # detik sejak mihomo menyala; sesudah Mac dimulai ulang, Tailscale atau Wi-Fi bisa siap belakangan
WARMUP_RETEST_S = 5
RETEST_MAX = 10  # server per pembacaan daftar
RETEST_S = 30  # detik; uji yang gagal dan lebih tua dari ini diulang saat statusnya dibaca
SWEEP_S = 60  # jeda paling singkat antara dua uji semua server oleh penjaga
CTL_TIMEOUT = 5
PRUNE_S = 25
TLS_POLICY = ("ask", "verify", "insecure")

# Panel menerjemahkannya lewat katalog galat (err.px.why_<kode>).
WHY_TEXT = {
    "auth": "server menolak password atau kunci akun ini",
    "closed": "server memutus sambungan tanpa penjelasan; biasanya password atau UUID salah, atau akunnya sudah tidak aktif",
    "tls_pin": "sertifikat server tidak cocok dengan sidik jari yang disimpan; sambungan ditolak",
    "tls": "sertifikat TLS server tidak bisa dipercaya atau tidak cocok dengan namanya",
    "refused": "port server tertutup",
    "timeout": "server tidak menjawab sampai batas waktu",
    "dns": "nama host server tidak ditemukan",
    "unreachable": "server tidak terjangkau dari jaringan ini",
    "port_busy": "port lokal koneksi ini sudah dipakai program lain",
    "all_down": "tidak ada satu pun server yang menjawab",
    "other": "penyebabnya belum diketahui; coba server lain atau uji lagi",
}
_WHY = [
    ("tls_pin", r"fingerprints? do(?:es)? not match"),
    ("auth", r"authentication failed|auth(?:entication)? (?:error|fail)|invalid (?:user|password)|rejected"),
    ("dns", r"dns resolve failed|couldn't find ip|no such host"),
    ("refused", r"connection refused"),
    ("unreachable", r"no route to host|network is unreachable|host is down"),
    ("timeout", r"timeout|timed out|deadline exceeded|no recent network activity"),
    ("tls", r"x509:|certificate|tls: |handshake"),
    ("closed", r"EOF|reset by peer|broken pipe|closed"),
]
_WHY_RE = [(c, re.compile(rx, re.I)) for c, rx in _WHY]


# ------------------------------------------------------------------ berkas


def base():
    return P.DIR / "mihomo"


def cfg_path():
    return base() / "config.json"  # JSON adalah YAML yang sah: tidak ada aturan kutip yang bisa dipermainkan


def sock_path():
    return base() / "ctl.sock"


def secret_path(sid):
    return P.SECRETS / f"{sid}.json"


def _private_dir(d):
    d.mkdir(parents=True, exist_ok=True)
    os.chmod(d, 0o700)


def load_doc(sid):
    try:
        d = json.loads(secret_path(sid).read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("servers"), list):
            return d
    except (OSError, ValueError):
        pass
    raise SourceError("data akun koneksi ini hilang atau rusak; hapus koneksinya lalu tambahkan lagi")


def save_doc(sid, doc):
    _private_dir(P.DIR)
    _private_dir(P.SECRETS)
    P.write_private(secret_path(sid), json.dumps(doc, ensure_ascii=False))


@contextlib.contextmanager
def lock(tries=240):
    """Satu perubahan pada satu waktu, juga antara panel dan terminal."""
    _private_dir(P.DIR)
    with os.fdopen(os.open(P.DIR / "mihomo.lock", os.O_WRONLY | os.O_CREAT, 0o600), "w") as f:
        for _ in range(tries):
            try:
                fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                time.sleep(0.25)
        else:
            raise SourceError("perubahan lain pada koneksi masih berjalan; coba lagi sebentar lagi")
        secret_path(P.TRIAL).unlink(missing_ok=True)  # sisa uji yang terputus di tengah
        yield


# ------------------------------------------------------------------ konfigurasi (murni)


def _node(sid, srv, tls):
    p = json.loads(json.dumps(srv["proxy"]))
    p["udp"] = True  # tanpa ini mihomo tidak pernah mencoba; benar tidaknya diuji (warpfull.carries_udp)
    if srv.get("insecure") and not srv.get("deny") and tls == "insecure":  # hanya dengan persetujuan yang tercatat di registry
        (p["plugin-opts"] if p["type"] == "ss" else p)["skip-cert-verify"] = True
    return {"name": f"{sid}|{srv['key']}", **p}


def usable(doc):
    blocked = set(doc.get("blocked", ()))
    return [s for s in doc["servers"] if s["key"] not in blocked]


def _dns(hosts):
    if not any(map(proxyacct.public_name, hosts)):
        return {"enable": False}
    out = {"enable": True, "ipv6": True, "enhanced-mode": "normal", "use-hosts": False, "use-system-hosts": False, "nameserver": [*proxyacct.OWN_DNS, "system"]}
    names = sorted({h for h in hosts if not proxyacct.public_name(h) and re.fullmatch(r"[A-Za-z0-9.-]*[A-Za-z][A-Za-z0-9.-]*", h)})
    return out | ({"nameserver-policy": {h: ["system"] for h in names}} if names else {})


def render(items):
    """items: [(id, catatan registry, server yang dipakai)] -> konfigurasi mihomo lengkap. Tidak ada satu pun bagian yang berasal dari langganan
    selain isian server yang sudah disaring; nama server memakai kunci buatan sendiri."""
    out = {
        "log-level": "silent",
        "mode": "rule",
        "allow-lan": False,
        "bind-address": P.HOST,
        "ipv6": True,
        "find-process-mode": "off",
        "geo-auto-update": False,
        "unified-delay": True,
        "external-controller-unix": sock_path().name,
        "profile": {"store-selected": False, "store-fake-ip": False},
        "dns": _dns([x["proxy"]["server"] for _, _, servers in items for x in servers]),
        "listeners": [],
        "proxies": [],
        "proxy-groups": [],
        "rules": ["MATCH,REJECT"],
    }
    for sid, s, servers in items:
        nodes = [_node(sid, x, s.get("tls")) for x in servers]
        names = [n["name"] for n in nodes]
        auto = f"a-{sid}"
        pick = f"{sid}|{s.get('pick')}"
        order = [pick, auto, *(n for n in names if n != pick)] if pick in names else [auto, *names]  # yang pertama = yang terpilih
        out["listeners"].append({"name": f"in-{sid}", "type": "mixed", "listen": P.HOST, "port": s["port"], "udp": True, "proxy": f"g-{sid}"})
        out["proxies"] += nodes
        out["proxy-groups"] += [
            {"name": auto, "type": "url-test", "proxies": names, "url": TEST_URLS[0], "interval": 300, "tolerance": 50, "lazy": True, "timeout": DELAY_MS, "max-failed-times": 3},
            {"name": f"g-{sid}", "type": "select", "proxies": order},
        ]
    return out


def _dump(cfg):
    return json.dumps(cfg, ensure_ascii=False)


def _test(cfg):
    """`mihomo -t`: None bila sah, nomor server yang ditolak, atau -1. Keluarannya bisa memuat isian akun, jadi tidak pernah diteruskan."""
    _private_dir(P.DIR)
    _private_dir(base())
    f = base() / "check.json"
    try:
        P.write_private(f, _dump(cfg))
        r = P._run([BIN, "-t", "-d", str(base()), "-f", str(f)], timeout=30)
    finally:
        f.unlink(missing_ok=True)
    if r.returncode == 0:
        return None
    m = re.search(r"\bproxy (\d+):", (r.stdout or "") + (r.stderr or ""))
    return int(m[1]) if m else -1


REFUSED = "mihomo menolak konfigurasi yang disusun; tidak ada yang diubah"


def prune(servers):
    """Buang server yang isiannya ditolak mihomo, supaya satu akun rusak tidak menggagalkan ratusan yang lain. Mengembalikan (sisa, jumlah dibuang)."""
    left, end = list(servers), time.monotonic() + PRUNE_S
    while time.monotonic() < end:
        if not left:
            break
        i = _test(render([("cek", {"port": 1, "tls": "insecure"}, left)]))
        if i is None:
            return left, len(servers) - len(left)
        if not 0 <= i < len(left):
            raise SourceError(REFUSED)
        left.pop(i)
    if left:
        raise SourceError(REFUSED)
    return left, len(servers)


# ------------------------------------------------------------------ proses dan kendali


def _lc(*a):
    return P._run(["/bin/launchctl", *a])


def _plist():
    return P.AGENTS / f"{LABEL}.plist"


def agent_plist():
    return {
        "Label": LABEL,
        "ProgramArguments": [BIN, "-d", str(base()), "-f", str(cfg_path())],
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 15,
        "ProcessType": "Background",
        "Umask": 0o077,
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": "/dev/null",
        "EnvironmentVariables": {"PATH": "/usr/bin:/bin"},
    }


def agent_start():
    P.AGENTS.mkdir(parents=True, exist_ok=True)
    _plist().write_bytes(plistlib.dumps(agent_plist()))
    os.chmod(_plist(), 0o600)
    r = launchd.reload_job(_lc, f"gui/{os.getuid()}", LABEL, _plist())
    if r.returncode:
        raise SourceError("launchctl gagal: " + (r.stderr or r.stdout).strip()[-160:])


def agent_stop():
    _lc("bootout", f"gui/{os.getuid()}/{LABEL}")
    _plist().unlink(missing_ok=True)


def agent_pid():
    r = _lc("print", f"gui/{os.getuid()}/{LABEL}")
    m = re.search(r"^\s*pid = (\d+)\s*$", r.stdout or "", re.M)
    return int(m[1]) if r.returncode == 0 and m else None


def listening(pid):
    """Port yang benar-benar dibuka proses mihomo itu; port yang dijawab program lain tidak dihitung."""
    if not pid:
        return set()
    r = P._run(["/usr/sbin/lsof", "-nP", "-a", "-p", str(int(pid)), "-iTCP", "-sTCP:LISTEN", "-Fn"])
    return {int(m) for m in re.findall(r"^n127\.0\.0\.1:(\d+)$", r.stdout or "", re.M)}


class _Unix(http.client.HTTPConnection):
    def connect(self):
        s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        s.settimeout(self.timeout)
        p = sock_path()
        if p.stat().st_mode & 0o177:  # mihomo membuatnya 0666; folder 0700 sudah menutupnya, ini lapis kedua
            os.chmod(p, 0o600)
        s.connect(str(p))
        self.sock = s


def ctl(method, path, body=None, timeout=CTL_TIMEOUT):
    """(kode HTTP, JSON atau None). (0, None) bila mihomo tidak menjawab."""
    c = _Unix("mihomo", timeout=timeout)
    try:
        c.request(method, path, body=None if body is None else json.dumps(body, ensure_ascii=False).encode())
        r = c.getresponse()
        raw = r.read()
        try:
            return r.status, json.loads(raw) if raw else None
        except ValueError:
            return r.status, None
    except (OSError, http.client.HTTPException):
        return 0, None
    finally:
        c.close()


def _wait(ok, tries=40):
    for _ in range(tries):
        if ok():
            return True
        time.sleep(0.25)
    return False


def _load(text):
    """Muat konfigurasi: ke proses yang hidup tanpa memutus koneksi lain, atau jalankan prosesnya."""
    if ctl("GET", "/version")[0] == 200:
        if ctl("PUT", "/configs?force=false", {"path": "", "payload": text}, timeout=20)[0] != 204:
            raise SourceError(REFUSED)
        return
    agent_start()
    if not _wait(lambda: ctl("GET", "/version")[0] == 200):
        raise SourceError("mihomo tidak mau berjalan; coba lagi atau pasang ulang paketnya")


def reload():
    """Muat ulang berkas yang tersimpan. Prosesnya bisa tertinggal dari berkasnya, dan apply() hanya membandingkan berkas."""
    with contextlib.suppress(OSError):
        _load(cfg_path().read_text(encoding="utf-8"))


def _same_but_order(old, new):
    """Dua konfigurasi hanya berbeda pilihan servernya? Selain itu mihomo harus memuatnya, bukan sekadar berpindah pilihan."""
    try:
        a = json.loads(old)
    except ValueError:
        return False
    return {**a, "proxy-groups": 0} == {**new, "proxy-groups": 0}


def enabled(reg):
    return [(i, s) for i, s in sorted(reg["sources"].items()) if s["kind"] == "proxy" and s.get("enabled")]


def apply(reg, sid=None, undo=True):
    """Samakan mihomo dengan registry `reg` (yang belum disimpan). Gagal = konfigurasi lama dipasang kembali dan galat dilempar.
    sid: koneksi yang sedang dijalankan; portnya harus benar-benar terbuka. undo=False (saat menghapus): konfigurasi lama memuat rahasia yang sedang
    dihapus, jadi tidak pernah dikembalikan."""
    items = []
    for i, s in enabled(reg):
        try:
            items.append((i, s, usable(load_doc(i))))
        except SourceError:
            if undo:
                raise
    cfg = cfg_path()
    old = cfg.read_text(encoding="utf-8") if cfg.exists() else None
    if not items:
        agent_stop()
        cfg.unlink(missing_ok=True)
        sock_path().unlink(missing_ok=True)
        return
    if undo:
        P.need_bin(BIN, "mihomo")
    conf = render(items)
    new = _dump(conf)
    if new == old and not sid:
        return
    if undo and _test(conf) is not None:
        raise SourceError(REFUSED)
    _private_dir(P.DIR)
    _private_dir(base())
    P.write_private(cfg, new)
    try:
        _load(new)
        port = reg["sources"][sid]["port"] if sid else 0
        if port and not _wait(lambda: port in listening(agent_pid()), 20):
            raise SourceError(f"port lokal {port} sudah dipakai program lain; hentikan program itu lalu coba lagi")
    except SourceError:
        if not undo:
            with contextlib.suppress(SourceError):
                agent_start()
            return
        _rollback(old)
        raise


def _rollback(old):
    if old is None:
        agent_stop()
        cfg_path().unlink(missing_ok=True)
        return
    P.write_private(cfg_path(), old)
    with contextlib.suppress(SourceError):
        _load(old)


def drop_connections(sid):
    """Tutup sambungan yang masih terbuka lewat koneksi ini saja (server diganti, dihentikan, atau dihapus)."""
    _, d = ctl("GET", "/connections")
    for c in (d or {}).get("connections") or []:
        if f"g-{sid}" in (c.get("chains") or []) and re.fullmatch(r"[0-9a-fA-F-]{36}", str(c.get("id"))):
            ctl("DELETE", f"/connections/{c['id']}")


# ------------------------------------------------------------------ keadaan


def snapshot():
    """Sekali baca untuk semua koneksi: {"pid", "ports", "proxies"}. Hanya proses lokal; tidak menghubungi server mana pun."""
    pid = agent_pid()
    if not pid:
        return {"pid": None, "ports": set(), "proxies": {}}
    code, d = ctl("GET", "/proxies")
    return {"pid": pid, "ports": listening(pid), "proxies": (d or {}).get("proxies") or {} if code == 200 else {}}


def _when(s):
    m = re.match(r"(\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d)(?:\.\d+)?(Z|[+-]\d\d:\d\d)$", s or "")
    if not m:
        return 0
    return int(datetime.datetime.fromisoformat(m[1] + ("+00:00" if m[2] == "Z" else m[2])).timestamp())


def last_delay(snap, name):
    """(ms, waktu): ms None = belum diuji, 0 = gagal pada uji terakhir."""
    h = (snap["proxies"].get(name) or {}).get("history") or []
    ms = h[-1].get("delay") if h else None
    if not isinstance(ms, int):
        return None, 0
    return ms if 0 < ms < 65535 else 0, _when(h[-1].get("time"))


def current(snap, sid):
    """Kunci server yang sedang dipakai koneksi ini menurut mihomo, atau ""."""
    now = (snap["proxies"].get(f"g-{sid}") or {}).get("now") or ""
    if now == f"a-{sid}":
        now = (snap["proxies"].get(now) or {}).get("now") or ""
    return now.partition("|")[2] if now.startswith(sid + "|") else ""


def state(sid, s, snap=None):
    """{"running", "up", "why", "why_first", "key", "ms", "tested"}. up = port milik mihomo terbuka dan uji terakhir server yang dipakai tidak gagal."""
    snap = snap or snapshot()
    out = {"running": bool(s.get("enabled")), "up": False, "why": "", "why_first": "", "key": "", "ms": None, "tested": 0}
    if not s.get("enabled"):
        return out
    if s["port"] not in snap["ports"]:
        out["why"] = "port_busy" if snap["pid"] and P.alive(s["port"]) else ""
        return out
    key = current(snap, sid)
    ms, at = last_delay(snap, f"{sid}|{key}") if key else (None, 0)
    out |= {"key": key, "ms": ms or None, "tested": at, "up": ms != 0}
    if ms == 0:
        rec = proxystat.read("health", sid)
        out |= {"why": rec.get("why") if rec.get("why") in WHY_TEXT else "other", "why_first": rec.get("first") if rec.get("first") in WHY_TEXT else ""}
    return out


def _alive_after(sid, res):
    proxystat.write("health", sid, {"at": int(time.time()), **res})


def sweep(sid, only_current=False):
    """Uji jeda lewat mihomo. Mengembalikan {kunci: ms} untuk server yang menjawab. Server yang dipakai diuji dengan namanya sendiri, bukan lewat
    grupnya: mihomo mencatat hasil uji pada yang ditanya, dan state() membaca catatan servernya. Uji grup selalu memakai alamat uji milik grup itu
    (TEST_URLS[0]), jadi bila semuanya gagal, server yang dipakai dicoba sekali lagi dengan alamat lain."""
    if not only_current:
        code, d = ctl("GET", f"/group/a-{sid}/delay?url={quote(TEST_URLS[0], safe='')}&timeout={DELAY_MS}", timeout=DELAY_MS / 1000 + 10)
        got = {k.partition("|")[2]: v for k, v in d.items() if isinstance(v, int) and v > 0} if code == 200 and isinstance(d, dict) else {}
        if got or len(TEST_URLS) == 1:
            return got
    key = current(snapshot(), sid)
    if not key:
        return {}
    for url in TEST_URLS if only_current else TEST_URLS[1:]:
        code, d = ctl("GET", f"/proxies/{quote(f'{sid}|{key}', safe='')}/delay?url={quote(url, safe='')}&timeout={DELAY_MS}", timeout=DELAY_MS / 1000 + 5)
        if code == 200 and isinstance(d, dict) and d.get("delay"):
            return {key: d["delay"]}
    return {}


def classify(line):
    """Kode alasan dari satu baris galat mihomo."""
    msg = line.partition(" error: ")[2] or line
    msg = re.sub(r"^\S+:\d+ connect error: ", "", msg)
    for code, rx in _WHY_RE:
        if rx.search(msg):
            return code
    return "other"


def diagnose(sid, port, run=None):
    """Kirim satu permintaan lewat koneksi ini sambil membaca aliran log mihomo di memori. "" = ternyata tersambung."""
    lines: list[str] = []
    c = _Unix("mihomo", timeout=15)
    try:
        c.request("GET", "/logs?level=warning")
        sock = c.sock
    except (OSError, http.client.HTTPException):
        return "other"

    def read():  # mihomo baru mengirim header saat ada baris log pertama, jadi jawabannya juga ditunggu di sini
        with contextlib.suppress(OSError, ValueError, AttributeError, http.client.HTTPException):
            r = c.getresponse()
            while True:
                ln = r.readline()
                if not ln:
                    return
                lines.append(ln.decode("utf-8", "replace"))

    threading.Thread(target=read, daemon=True).start()
    time.sleep(0.2)  # langganan log harus sudah tercatat sebelum permintaannya dikirim
    try:
        q = (run or P._run)(["/usr/bin/curl", "-s", "-o", "/dev/null", "-m", "9", "-w", "%{http_code} %{exitcode}", "--socks5-hostname", f"{P.HOST}:{int(port)}", TEST_URLS[0]], timeout=15)
        time.sleep(0.2)
    finally:
        with contextlib.suppress(OSError):
            sock.shutdown(socket.SHUT_RDWR)
    if (q.stdout or "").startswith("204"):
        return ""
    mine = [x for x in lines if f"dial g-{sid} " in x]
    if mine:
        return classify(json.loads(mine[-1]).get("payload", "") if mine[-1].startswith("{") else mine[-1])
    return "timeout" if (q.stdout or "").endswith(" 28") else "closed"


def explain(sid, s):
    """Cari dan simpan alasan koneksi tidak berfungsi. Mengembalikan kalimatnya, atau "" bila ternyata berfungsi."""
    first = diagnose(sid, s["port"])
    if not first:
        _alive_after(sid, {})
        return ""
    many = s.get("pick", "auto") == "auto" and s.get("count", 1) > 1
    _alive_after(sid, {"why": "all_down", "first": first} if many else {"why": first})
    return WHY_TEXT["all_down"] if many else WHY_TEXT[first]


def _age(pid):
    """Umur proses dalam detik, atau None. etime: [[hari-]jam:]menit:detik."""
    try:
        text = subprocess.run(["/bin/ps", "-o", "etime=", "-p", str(int(pid))], capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, TypeError, ValueError, subprocess.SubprocessError):
        return None
    m = re.fullmatch(r"(?:(?:(\d+)-)?(\d+):)?(\d+):(\d+)", text)
    if not m:
        return None
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return ((d * 24 + h) * 60 + mi) * 60 + s


def warming(sid, st, snap):
    """Uji pertama gagal karena jaringannya belum siap (terbukti 2026-12-24: mihomo menguji 7 detik sebelum Tailscale tersambung). Selama masa ini
    koneksinya masih menyambung, bukan gagal, kecuali alasannya sudah pernah dicari sejak mihomo menyala."""
    if not st["running"] or not st["key"] or st["up"]:
        return False
    age = _age(snap["pid"])
    return age is not None and age < WARMUP_S and proxystat.read("health", sid).get("at", 0) < time.time() - age


def stale_failure(st):
    """Uji terakhir gagal, tetapi sudah lama. mihomo tidak menguji ulang koneksi yang tidak dipakai, jadi satu kegagalan sesaat (misalnya tepat
    sesudah Mac dimulai ulang, sebelum jaringannya siap) akan menempel terus."""
    return bool(st["running"] and st["key"] and not st["up"] and time.time() - st["tested"] > RETEST_S)


def nudge(sid, key):
    """Minta mihomo menguji satu server tanpa menunggu hasilnya; hasilnya terbaca pada pembacaan status berikutnya."""
    c = _Unix("mihomo", timeout=2)
    with contextlib.suppress(OSError, http.client.HTTPException):
        c.request("GET", f"/proxies/{quote(f'{sid}|{key}', safe='')}/delay?url={quote(TEST_URLS[0], safe='')}&timeout={DELAY_MS}")
    c.close()


def serving(sid, s, probe=False):
    """Untuk proxy sistem dan penjaganya. probe=True (hanya penjaga): hasil uji yang sudah basi diperbarui dengan satu permintaan kecil lewat server
    yang dipakai; bila gagal dan pilihannya otomatis, semua server diuji supaya mihomo pindah ke yang masih hidup."""
    snap = snapshot()
    st = state(sid, s, snap)
    if not st["running"] or s["port"] not in snap["ports"]:
        return False
    if not probe:
        return st["up"] or (stale_failure(st) and bool(sweep(sid, only_current=True)))
    if st["up"] and st["ms"] and time.time() - st["tested"] < FRESH_S:
        return True
    if sweep(sid, only_current=True):
        return True
    if s.get("pick", "auto") != "auto":
        return False
    last = proxystat.read("sweep", sid).get("at", 0)
    if time.time() - last < SWEEP_S:
        return False
    proxystat.write("sweep", sid, {"at": int(time.time())})
    return bool(sweep(sid))


# ------------------------------------------------------------------ operasi


def need(reg, sid):
    s = reg["sources"].get(sid)
    if not s:
        raise SourceError(f"sumber '{sid}' tidak ada")
    if P.unsupported(s):
        raise SourceError(P.UNSUPPORTED)
    if s["kind"] != "proxy":
        raise SourceError("koneksi ini tidak punya daftar server")
    return s


def _download(url, allow_http):
    try:
        return subfetch.fetch(url, allow_http)
    except subfetch.FetchError as e:
        raise SourceError(e.text()) from None


def _accounts(body, manual, salt):
    """Teks -> (server, yang dilewati). Melempar bila tidak ada satu pun yang bisa dipakai."""
    try:
        raws = proxyacct.read_accounts(body)
    except proxyacct.Unreadable as e:
        raise SourceError(proxyacct.UNREADABLE_TEXT[e.args[0]].format(line=e.args[1] if len(e.args) > 1 else 0)) from None
    servers, skipped = proxyacct.build(raws, manual, salt)
    if servers and os.access(BIN, os.X_OK):
        servers, n = prune(servers)
        if n:
            skipped["core"] = skipped.get("core", 0) + n
    if not servers:
        code = max(skipped, key=lambda k: skipped[k]) if skipped else "field"
        raise SourceError(f"tidak ada akun yang bisa dipakai: {proxyacct.SKIP_TEXT[code]}")
    return servers, skipped


def _facts(servers, skipped):
    types: dict[str, int] = {}
    for s in servers:
        types[s["proxy"]["type"]] = types.get(s["proxy"]["type"], 0) + 1
    return {"count": len(servers), "types": types, "skipped": skipped, "updated": int(time.time())}


def _skip_lines(skipped):
    return [f"PERINGATAN: {n} server dilewati: {proxyacct.SKIP_TEXT[c]}" for c, n in sorted(skipped.items())]


def free_port(reg):
    used = {s["port"] for s in reg["sources"].values()}
    while True:
        p = P.alloc_port("proxy", used)
        with socket.socket() as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind((P.HOST, p))
                return p
            except OSError:
                used.add(p)


def _intake(body, tls, allow_http, salt, links_only=False):
    """Tempelan -> {"url", "http", "usage", "servers", "skipped", "tls", "name"}. Berhenti bila ada akun yang minta sertifikat tidak diperiksa dan belum dijawab."""
    if tls not in TLS_POLICY:
        raise SourceError("pilihan sertifikat harus ask, verify, atau insecure")
    url, usage = proxyacct.subscription_url(body), {}
    if url and links_only:
        raise SourceError("tempel akun servernya, bukan URL langganan")
    if url:
        body, usage = _download(url, allow_http)
    title = proxyacct.clean_label(str(usage.pop("title", ""))[: proxyacct.LABEL_MAX])
    servers, skipped = _accounts(body, not url, salt)
    ask = sum(1 for s in servers if s["insecure"])
    if ask and tls == "ask":
        raise SourceError(f"{ask} dari {len(servers)} server meminta sertifikat TLS tidak diperiksa; pilih dulu: tetap diperiksa, atau izinkan tanpa pemeriksaan")
    if not title or proxyacct.leaks(title, servers) or (url and title.lower() in unquote(re.sub(r"^https?://[^/?#]*", "", url, flags=re.I)).lower()):
        title = proxyacct.server_name(servers[0]) + (f" +{len(servers) - 1}" if len(servers) > 1 else "")
        if url:
            title = proxyacct.mask_host(re.sub(r"^https?://(?:[^/@]*@)?|[:/?#].*$", "", url, flags=re.I).lower())
    return {
        "url": url,
        "http": url.lower().startswith("http://"),
        "usage": usage,
        "servers": servers,
        "skipped": skipped,
        "tls": "insecure" if ask and tls == "insecure" else "verify",
        "name": title[: proxyacct.LABEL_MAX],
    }


def _record(got):
    """Bagian catatan registry yang berasal dari isi tempelan."""
    return {"mode": "sub" if got["url"] else "links", "tls": got["tls"], "http": got["http"], "usage": got["usage"], **_facts(got["servers"], got["skipped"])}


def _free_label(name, reg):
    out, n = name, 1
    while True:
        try:
            return P.check_label(out, reg)
        except SourceError:
            n += 1
            if n > 99:
                return ""
            out = f"{name[: proxyacct.LABEL_MAX - 5]} ({n})"


def check_not_secret(sid, name):
    if proxyacct.leaks(name, load_doc(sid)["servers"]):
        raise SourceError("nama tidak boleh memuat password, kunci, atau alamat server")


def add(sid, body, tls="ask", allow_http=False, name=None):
    """Daftarkan akun atau langganan dari teks (belum dijalankan). Mengembalikan baris hasil tanpa rahasia. Nama kosong (atau tanpa id): diambil dari akun atau
    langganannya; hanya id yang diberikan: id itu yang tampil."""
    reg = P.load()
    if sid:
        P.check_new_id(sid, "proxy", reg)
    if name:
        P.check_label(name, reg)
    salt = rnd.token_hex(16)
    got = _intake(body, tls, allow_http, salt)
    if name and proxyacct.leaks(name, got["servers"]):
        raise SourceError("nama tidak boleh memuat password, kunci, atau alamat server")
    with lock():
        reg = P.load()
        label = P.check_label(name, reg) if name else "" if sid and name is None else _free_label(got["name"], reg)
        sid = P.check_new_id(sid or proxyacct.slug(label or got["name"], {*reg["sources"], *P.KINDS}), "proxy", reg)
        rec = {"kind": "proxy", "port": free_port(reg), "enabled": False, "pick": "auto", **_record(got)}
        if label:
            rec["label"] = label
        save_doc(sid, {"salt": salt, "url": got["url"], "servers": got["servers"]})
        reg["sources"][sid] = rec
        P.save(reg)
    return [f"OK: sumber '{sid}' terdaftar (belum dijalankan)", f"OK: {len(got['servers'])} server siap dipakai", *_skip_lines(got["skipped"])]


# ------------------------------------------------------------------ mengubah koneksi yang sudah ada


def _trial(reg, rec, servers):
    """Uji server baru di koneksi sementara dengan port sendiri, di proses yang sama. Koneksi lama tetap melayani; tidak ada yang disimpan."""
    P.need_bin(BIN, "mihomo")
    tmp = {**rec, "port": free_port(reg), "enabled": True, "pick": "auto", "count": len(servers)}
    why = ""
    try:
        save_doc(P.TRIAL, {"servers": servers})
        apply({**reg, "sources": {**reg["sources"], P.TRIAL: tmp}}, P.TRIAL)
        if not sweep(P.TRIAL):
            why = explain(P.TRIAL, tmp)
    finally:
        drop_connections(P.TRIAL)
        secret_path(P.TRIAL).unlink(missing_ok=True)
        try:
            apply(reg)
        except SourceError:
            apply(reg, undo=False)
        proxystat.forget(P.TRIAL)
    if why:
        raise P.kept(why)


def _commit(reg, sid, rec, doc, old_doc):
    """Tukar isi koneksi. Port, id, dan pilihan koneksi tidak berubah, jadi proxy sistem tidak pernah dimatikan. Gagal = isi lama dipasang lagi."""
    keys = {x["key"] for x in doc["servers"]}
    doc["labels"] = {k: v for k, v in (old_doc.get("labels") or {}).items() if k in keys}
    before = P.load()
    try:
        save_doc(sid, doc)
        reg["sources"][sid] = rec
        if rec.get("enabled"):
            apply(reg, sid)
        P.save(reg)
    except Exception:
        save_doc(sid, old_doc)
        if rec.get("enabled"):
            with contextlib.suppress(SourceError):
                apply(before)
        raise


def _after_change(sid):
    """Sambungan lewat server lama ditutup, lalu jeda dan IP keluar diukur ulang."""
    proxystat.forget(sid)
    if not P.load()["sources"][sid].get("enabled"):
        return []
    drop_connections(sid)
    try:
        lines = bring_up(sid)
    except SourceError as e:
        lines = [f"PERINGATAN: {e}"]
    return lines + _udp_again(sid)


def _udp_again(sid):
    """Server lain belum tentu membawa UDP, jadi cakupan Semua aplikasi mengukurnya lagi. Perubahannya sendiri sudah tersimpan."""
    from labcli import tun

    try:
        if P.active_id() == sid:
            tun.sync(udp=True)
    except P.WarpError as e:
        return [f"PERINGATAN: {e}"]
    return []


def _keep_pick(s, old, new):
    """Pilihan server dipertahankan lewat kuncinya, atau lewat nama dan jenis yang sama. False = kembali ke otomatis."""
    chosen = next((x for x in old if x["key"] == s.get("pick")), None)
    if not chosen or any(x["key"] == chosen["key"] for x in new):
        return True
    same = next((x for x in new if (x["name"], x["proxy"]["type"]) == (chosen["name"], chosen["proxy"]["type"])), None)
    s["pick"] = same["key"] if same else "auto"
    return bool(same)


def replace(sid, body, tls="ask", allow_http=False):
    """Ganti isi koneksi dengan tempelan baru. Diuji dulu; bila tidak ada yang menjawab, yang lama tetap dipakai."""
    need(P.load(), sid)
    old = load_doc(sid)
    got = _intake(body, tls, allow_http, old["salt"])
    with lock():
        reg = P.load()
        s, old = dict(need(reg, sid)), load_doc(sid)
        _trial(reg, {**s, **_record(got)}, got["servers"])
        _keep_pick(s, old["servers"], got["servers"])
        s |= _record(got)
        _commit(reg, sid, s, {"salt": old["salt"], "url": got["url"], "servers": got["servers"]}, old)
    return ["OK: pengaturan koneksi diganti", f"OK: {len(got['servers'])} server siap dipakai", *_skip_lines(got["skipped"]), *_after_change(sid)]


def _links_doc(reg, sid):
    s = dict(need(reg, sid))
    if s["mode"] != "links":
        raise SourceError("daftar server langganan diatur penyedianya; yang bisa diubah hanya namanya")
    return s, load_doc(sid)


def server_add(sid, body, tls="ask"):
    """Tambah server ke koneksi tempelan. Hanya server baru yang diuji; yang lama tidak diubah."""
    _, doc = _links_doc(P.load(), sid)
    got = _intake(body, tls, False, doc["salt"], links_only=True)
    with lock():
        reg = P.load()
        s, old = _links_doc(reg, sid)
        have = {x["key"]: x for x in old["servers"]}
        fresh = [x for x in got["servers"] if have.get(x["key"], {}).get("proxy") != x["proxy"]]
        if not fresh:
            raise SourceError("server itu sudah ada di koneksi ini")
        _trial(reg, {**s, "tls": got["tls"], "mode": "links"}, fresh)
        # Jawaban soal sertifikat hanya berlaku untuk server yang ditanyakan, bukan untuk yang sudah ada.
        kept = [{**x, "deny": True} if x["insecure"] and s.get("tls") != "insecure" else x for x in old["servers"] if x["key"] not in {y["key"] for y in fresh}]
        fresh = [{**x, "deny": True} if x["insecure"] and got["tls"] != "insecure" else x for x in fresh]
        servers = kept + fresh
        if len(servers) > proxyacct.MAX_SERVERS:
            raise SourceError(f"tidak ada akun yang bisa dipakai: {proxyacct.SKIP_TEXT['limit']}")
        s |= {**_facts(servers, got["skipped"]), "tls": "insecure" if "insecure" in (s.get("tls"), got["tls"]) else "verify"}
        _commit(reg, sid, s, {**old, "servers": servers}, old)
    return [f"OK: {len(fresh)} server ditambahkan", *_skip_lines(got["skipped"]), *_after_change(sid)]


def _find(doc, want):
    hit = [x for x in doc["servers"] if want in (x["key"], proxyacct.server_name(x, doc.get("labels")))]
    if not hit:
        raise SourceError("server itu tidak ada di koneksi ini; muat ulang daftarnya")
    return hit[0]


def server_remove(sid, want):
    """Buang satu server. Bila yang dibuang sedang dipakai, sisanya harus terbukti menjawab dulu."""
    with lock():
        reg = P.load()
        s, old = _links_doc(reg, sid)
        gone = _find(old, want)["key"]
        left = [x for x in old["servers"] if x["key"] != gone]
        if not left:
            raise SourceError("ini satu-satunya server; hapus koneksinya bila tidak dipakai lagi")
        used = bool(s.get("enabled")) and gone in (current(snapshot(), sid), s.get("pick"))
        if used:
            _trial(reg, s, left)
        if s.get("pick") == gone:
            s["pick"] = "auto"
        s |= {**_facts(left, s.get("skipped", {}))}
        _commit(reg, sid, s, {**old, "servers": left}, old)
    return ["OK: server dihapus", *(_after_change(sid) if used else [])]


def server_rename(sid, want, name):
    """Nama tampil server; bertahan saat langganan diperbarui. Kosong = nama dari akunnya."""
    with lock():
        need(P.load(), sid)
        doc = load_doc(sid)
        key = _find(doc, want)["key"]
        labels = {k: v for k, v in (doc.get("labels") or {}).items() if k != key}
        if name.strip():
            label = proxyacct.clean_label(name)
            if label is None:
                raise SourceError("nama harus 1-40 karakter, satu baris, dan bukan tautan atau password")
            if proxyacct.leaks(label, doc["servers"]):
                raise SourceError("nama tidak boleh memuat password, kunci, atau alamat server")
            if label.casefold() in {proxyacct.server_name(x, labels).casefold() for x in doc["servers"] if x["key"] != key}:
                raise SourceError(f"nama '{label}' sudah dipakai server lain di koneksi ini")
            labels[key] = label
        save_doc(sid, {**doc, "labels": labels})


def _recheck(sid, s, doc):
    """Alamat bisa berubah sejak ditambahkan: yang kini menunjuk ke tempat terlarang tidak ikut dipakai."""
    ips = proxyacct.resolve([x["proxy"]["server"] for x in doc["servers"]])
    blocked = [x["key"] for x in doc["servers"] if proxyacct.address_problem(ips.get(x["proxy"]["server"], []), s["mode"] == "links")]
    if blocked != doc.get("blocked", []):
        doc["blocked"] = blocked
        save_doc(sid, doc)
    if len(blocked) == len(doc["servers"]):
        raise SourceError(f"tidak ada akun yang bisa dipakai: {proxyacct.SKIP_TEXT['loopback' if s['mode'] == 'links' else 'private']}")


def start(sid):
    P.need_bin(BIN, "mihomo")
    with lock():
        reg = P.load()
        s = need(reg, sid)
        _recheck(sid, s, load_doc(sid))
        s["enabled"] = True
        apply(reg, sid)
        P.save(reg)
    _alive_after(sid, {})


def bring_up(sid):
    """Sesudah dijalankan: uji server lalu IP keluar. Melempar dengan alasan bila belum ada yang menjawab."""
    s = need(P.load(), sid)
    auto = s.get("pick", "auto") == "auto"
    got = sweep(sid, only_current=not auto)
    if not got:
        why = explain(sid, s)
        if why:
            raise SourceError(f"koneksi belum tersambung: {why}")
    lines = [f"OK: {len(got)} dari {s['count']} server menjawab"] if auto and got else ["OK: server menjawab"]
    try:
        lines.append(f"OK: IP keluar {P.test_source(sid)['via']}")
    except (SourceError, P.subprocess.TimeoutExpired):
        lines.append("PERINGATAN: server menjawab, tetapi IP keluar belum bisa diuji; coba tombol Uji")
    return lines


def stop(sid):
    with lock():
        reg = P.load()
        s = need(reg, sid)
        if s.get("enabled"):
            drop_connections(sid)
            s["enabled"] = False
            apply(reg)
            P.save(reg)
    _alive_after(sid, {})


def forget(sid, reg):
    """Dipanggil remove_source sesudah koneksi dikeluarkan dari `reg`: rahasianya hilang dari berkas akun dan dari konfigurasi mihomo."""
    drop_connections(sid)
    secret_path(sid).unlink(missing_ok=True)
    apply(reg, undo=False)


def servers(sid, snap=None):
    """Daftar server untuk ditampilkan: nama, jenis, alamat tersamar, jeda. Tanpa rahasia."""
    s = need(P.load(), sid)
    doc = load_doc(sid)
    snap = snap or (snapshot() if s.get("enabled") else {"pid": None, "ports": set(), "proxies": {}})
    blocked = set(doc.get("blocked", ()))
    rows, labels, again = [], doc.get("labels"), 0
    for x in doc["servers"]:
        ms, at = last_delay(snap, f"{sid}|{x['key']}")
        p = x["proxy"]
        # Server cadangan tidak pernah diuji ulang mihomo, jadi kegagalan lama (misalnya sesudah Mac dimulai ulang) akan menempel.
        retest = ms == 0 and x["key"] not in blocked and again < RETEST_MAX and time.time() - at > RETEST_S
        if retest:
            again += 1
            nudge(sid, x["key"])
        rows.append(
            {
                "key": x["key"],
                "name": proxyacct.server_name(x, labels),
                "type": p["type"],
                "host": proxyacct.mask_host(p["server"]),
                "ms": ms or None,
                "ok": None if ms is None else ms > 0,
                "retest": retest,
                "insecure": ("allowed" if s.get("tls") == "insecure" and not x.get("deny") else "refused") if x.get("insecure") else "",
                "plain": proxyacct.is_plain(p),
                "blocked": x["key"] in blocked,
            }
        )
    return {"id": sid, "pick": s.get("pick", "auto"), "now": current(snap, sid), "running": bool(s.get("enabled")), "servers": rows}


def delay(sid):
    """Uji jeda semua server, lalu daftar terbarunya."""
    s = need(P.load(), sid)
    if s["port"] not in snapshot()["ports"]:
        raise SourceError(f"sumber '{sid}' belum melayani di {P.HOST}:{s['port']}; jalankan dulu")
    got = sweep(sid)
    if got:
        _alive_after(sid, {})
    else:
        explain(sid, s)
    return servers(sid)


def pick(sid, want):
    """Pilih server (kunci, atau nama persis) atau "auto". Hanya sambungan lewat koneksi ini yang dibuka ulang."""
    with lock():
        reg = P.load()
        s = need(reg, sid)
        name = "auto"
        if want != "auto":
            doc = load_doc(sid)
            hit = _find({**doc, "servers": usable(doc)}, want)
            want, name = hit["key"], proxyacct.server_name(hit, doc.get("labels"))
        s["pick"] = want
        if s.get("enabled"):
            conf = render([(i, x, usable(load_doc(i))) for i, x in enabled(reg)])
            if _test(conf) is not None:
                raise SourceError(REFUSED)
            old = cfg_path().read_text(encoding="utf-8") if cfg_path().exists() else ""
            P.write_private(cfg_path(), _dump(conf))
            if not _same_but_order(old, conf):  # misalnya sesudah panel diperbarui
                _load(_dump(conf))
            if ctl("PUT", f"/proxies/g-{sid}", {"name": f"a-{sid}" if want == "auto" else f"{sid}|{want}"})[0] != 204:
                _load(_dump(conf))
            drop_connections(sid)
        P.save(reg)
    if s.get("enabled") and want != "auto":
        if sweep(sid, only_current=True):
            _alive_after(sid, {})
        else:
            explain(sid, s)
    if P.active_id() == sid:  # server lain belum tentu membawa UDP
        from labcli import tun

        tun.sync(udp=True)
    return name


def refresh(sid):
    """Perbarui langganan sekarang. Yang lama tetap dipakai bila unduhan gagal atau isinya tidak berguna."""
    s = need(P.load(), sid)
    if s["mode"] != "sub":
        raise SourceError("koneksi ini bukan langganan, jadi tidak ada yang bisa diperbarui")
    doc = load_doc(sid)
    body, usage = _download(doc["url"], s.get("http", False))
    usage.pop("title", None)
    new, skipped = _accounts(body, False, doc["salt"])
    lines = []
    with lock():
        reg = P.load()
        s = need(reg, sid)
        old = load_doc(sid)
        if not _keep_pick(s, old["servers"], new):
            lines.append("PERINGATAN: server yang dipilih sudah tidak ada di langganan; pilihan kembali ke otomatis")
        s |= {"usage": usage, **_facts(new, skipped)}
        changed = new != old["servers"] or old.get("blocked")
        keys = {x["key"] for x in new}
        save_doc(sid, {"salt": old["salt"], "url": old["url"], "servers": new, "labels": {k: v for k, v in (old.get("labels") or {}).items() if k in keys}})
        try:
            if changed and s.get("enabled"):
                apply(reg)
        except SourceError:
            save_doc(sid, old)
            raise
        P.save(reg)
    asks = sum(1 for x in new if x["insecure"])
    if asks and s.get("tls") != "insecure":
        lines.append(f"PERINGATAN: {asks} server meminta sertifikat TLS tidak diperiksa; permintaan itu tidak diikuti")
    if changed and s.get("enabled"):
        sweep(sid)
        lines += _udp_again(sid)
    return [f"OK: langganan diperbarui: {len(new)} server", *_skip_lines(skipped), *lines]


def describe(sid, s, snap):
    st = state(sid, s, snap)
    warm = warming(sid, st, snap)
    if stale_failure(st) or (warm and time.time() - st["tested"] > WARMUP_RETEST_S):
        nudge(sid, st["key"])
    if warm:
        st |= {"why": "", "why_first": ""}
    d = {"running": st["running"], "alive": st["up"], "why": st["why"], "why_first": st["why_first"], "installed": os.access(BIN, os.X_OK)}
    d |= {k: s.get(k) for k in ("mode", "count", "types", "skipped", "updated", "usage", "pick", "tls", "http")}
    key = st["key"] or (s.get("pick") if s.get("pick") != "auto" else "")
    with contextlib.suppress(SourceError):
        doc = load_doc(sid)
        hit = next((x for x in doc["servers"] if x["key"] == key), doc["servers"][0] if len(doc["servers"]) == 1 else None)
        d["server"] = (
            {"name": proxyacct.server_name(hit, doc.get("labels")), "type": hit["proxy"]["type"], "host": proxyacct.mask_host(hit["proxy"]["server"]), "ms": st["ms"], "at": st["tested"] or None}
            if hit
            else None
        )
    return d


def action(a):
    """Perintah `lab egress servers|pick|delay|refresh|server`."""
    if a.pact == "servers":
        print(json.dumps(servers(a.id), ensure_ascii=False))
    elif a.pact == "delay":
        print(json.dumps(delay(a.id), ensure_ascii=False))
    elif a.pact == "pick":
        name = pick(a.id, a.server)
        print("OK: server dipilih otomatis (tercepat)" if name == "auto" else "OK: server dipilih")
    elif a.pact == "refresh":
        print("\n".join(refresh(a.id)))
    elif a.sact == "add":
        print("\n".join(server_add(a.id, read_stdin(), a.tls)))
    elif a.sact == "remove":
        print("\n".join(server_remove(a.id, a.server)))
    else:
        server_rename(a.id, a.server, a.name)
        print("OK: nama server disimpan")


def read_stdin():
    """Teks dari stdin; pesan bila dijalankan di terminal tanpa pipa supaya tidak tampak macet."""
    if sys.stdin.isatty():
        print("Tempel tautan akun, URL langganan, atau YAML Clash, lalu tekan Ctrl-D:", file=sys.stderr)
    raw = sys.stdin.buffer.read(MAX_PASTE + 1) if hasattr(sys.stdin, "buffer") else sys.stdin.read(MAX_PASTE + 1).encode()
    if len(raw) > MAX_PASTE:
        raise SourceError("isi tempelan terlalu besar (maks 1 MB)")
    return raw.decode("utf-8", "replace")
