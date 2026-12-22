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
import sys
import threading
import time
from urllib.parse import quote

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


def _write_private(path, text):
    """Berkas dibuat dengan izin 0600 sejak awal, bukan dilonggarkan lalu dikencangkan."""
    tmp = path.with_name(path.name + ".new")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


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
    _write_private(secret_path(sid), json.dumps(doc, ensure_ascii=False))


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
        yield


# ------------------------------------------------------------------ konfigurasi (murni)


def _node(sid, srv, tls):
    p = json.loads(json.dumps(srv["proxy"]))
    if srv.get("insecure") and tls == "insecure":  # hanya dengan persetujuan yang tercatat di registry
        (p["plugin-opts"] if p["type"] == "ss" else p)["skip-cert-verify"] = True
    return {"name": f"{sid}|{srv['key']}", **p}


def usable(doc):
    blocked = set(doc.get("blocked", ()))
    return [s for s in doc["servers"] if s["key"] not in blocked]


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
        "dns": {"enable": False},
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
        out["listeners"].append({"name": f"in-{sid}", "type": "mixed", "listen": P.HOST, "port": s["port"], "udp": False, "proxy": f"g-{sid}"})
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
        _write_private(f, _dump(cfg))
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
    _write_private(cfg, new)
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
    _write_private(cfg_path(), old)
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


def serving(sid, s, probe=False):
    """Untuk proxy sistem dan penjaganya. probe=True (hanya penjaga): hasil uji yang sudah basi diperbarui dengan satu permintaan kecil lewat server
    yang dipakai; bila gagal dan pilihannya otomatis, semua server diuji supaya mihomo pindah ke yang masih hidup."""
    snap = snapshot()
    st = state(sid, s, snap)
    if not st["running"] or s["port"] not in snap["ports"]:
        return False
    if not probe:
        return st["up"]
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


def _free_port(reg):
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


def add(sid, body, tls="ask", allow_http=False):
    """Daftarkan akun atau langganan dari teks (belum dijalankan). Mengembalikan baris hasil tanpa rahasia."""
    sid = P.check_new_id(sid or "proxy", "proxy", P.load())
    if tls not in TLS_POLICY:
        raise SourceError("pilihan sertifikat harus ask, verify, atau insecure")
    url, usage, salt = proxyacct.subscription_url(body), {}, rnd.token_hex(16)
    if url:
        body, usage = _download(url, allow_http)
    servers, skipped = _accounts(body, not url, salt)
    ask = sum(1 for s in servers if s["insecure"])
    if ask and tls == "ask":
        raise SourceError(f"{ask} dari {len(servers)} server meminta sertifikat TLS tidak diperiksa; pilih dulu: tetap diperiksa, atau izinkan tanpa pemeriksaan")
    with lock():
        reg = P.load()
        P.check_new_id(sid, "proxy", reg)
        rec = {"kind": "proxy", "port": _free_port(reg), "mode": "sub" if url else "links", "enabled": False, "pick": "auto", "tls": "insecure" if ask and tls == "insecure" else "verify"}
        rec |= {"http": url.lower().startswith("http://"), "usage": usage, **_facts(servers, skipped)}
        save_doc(sid, {"salt": salt, "url": url, "servers": servers})
        reg["sources"][sid] = rec
        P.save(reg)
    return [f"OK: sumber '{sid}' terdaftar (belum dijalankan)", f"OK: {len(servers)} server siap dipakai", *_skip_lines(skipped)]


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
    rows = []
    for x in doc["servers"]:
        ms, _ = last_delay(snap, f"{sid}|{x['key']}")
        p = x["proxy"]
        rows.append(
            {
                "key": x["key"],
                "name": x["name"],
                "type": p["type"],
                "host": proxyacct.mask_host(p["server"]),
                "ms": ms or None,
                "ok": None if ms is None else ms > 0,
                "insecure": ("allowed" if s.get("tls") == "insecure" else "refused") if x.get("insecure") else "",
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
            hit = [x for x in usable(load_doc(sid)) if want in (x["key"], x["name"])]
            if not hit:
                raise SourceError("server itu tidak ada di koneksi ini; muat ulang daftarnya")
            want, name = hit[0]["key"], hit[0]["name"]
        s["pick"] = want
        if s.get("enabled"):
            conf = render([(i, x, usable(load_doc(i))) for i, x in enabled(reg)])
            if _test(conf) is not None:
                raise SourceError(REFUSED)
            _write_private(cfg_path(), _dump(conf))
            if ctl("PUT", f"/proxies/g-{sid}", {"name": f"a-{sid}" if want == "auto" else f"{sid}|{want}"})[0] != 204:
                _load(_dump(conf))
            drop_connections(sid)
        P.save(reg)
    if s.get("enabled") and want != "auto":
        if sweep(sid, only_current=True):
            _alive_after(sid, {})
        else:
            explain(sid, s)
    return name


def refresh(sid):
    """Perbarui langganan sekarang. Yang lama tetap dipakai bila unduhan gagal atau isinya tidak berguna."""
    s = need(P.load(), sid)
    if s["mode"] != "sub":
        raise SourceError("koneksi ini bukan langganan, jadi tidak ada yang bisa diperbarui")
    doc = load_doc(sid)
    body, usage = _download(doc["url"], s.get("http", False))
    new, skipped = _accounts(body, False, doc["salt"])
    lines = []
    with lock():
        reg = P.load()
        s = need(reg, sid)
        old = load_doc(sid)
        chosen = next((x for x in old["servers"] if x["key"] == s.get("pick")), None)
        if chosen and all(x["key"] != chosen["key"] for x in new):
            same = next((x for x in new if (x["name"], x["proxy"]["type"]) == (chosen["name"], chosen["proxy"]["type"])), None)
            s["pick"] = same["key"] if same else "auto"
            if not same:
                lines.append("PERINGATAN: server yang dipilih sudah tidak ada di langganan; pilihan kembali ke otomatis")
        s |= {"usage": usage, **_facts(new, skipped)}
        changed = new != old["servers"] or old.get("blocked")
        save_doc(sid, {"salt": old["salt"], "url": old["url"], "servers": new})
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
    return [f"OK: langganan diperbarui: {len(new)} server", *_skip_lines(skipped), *lines]


def describe(sid, s, snap):
    st = state(sid, s, snap)
    d = {"running": st["running"], "alive": st["up"], "why": st["why"], "why_first": st["why_first"], "installed": os.access(BIN, os.X_OK)}
    d |= {k: s.get(k) for k in ("mode", "count", "types", "skipped", "updated", "usage", "pick", "tls", "http")}
    key = st["key"] or (s.get("pick") if s.get("pick") != "auto" else "")
    with contextlib.suppress(SourceError):
        hit = next((x for x in load_doc(sid)["servers"] if x["key"] == key), None)
        d["server"] = {"name": hit["name"], "type": hit["proxy"]["type"], "ms": st["ms"], "at": st["tested"] or None} if hit else None
    return d


def action(a):
    """Perintah `lab egress servers|pick|delay|refresh`."""
    if a.pact == "servers":
        print(json.dumps(servers(a.id), ensure_ascii=False))
    elif a.pact == "delay":
        print(json.dumps(delay(a.id), ensure_ascii=False))
    elif a.pact == "pick":
        name = pick(a.id, a.server)
        print("OK: server dipilih otomatis (tercepat)" if name == "auto" else "OK: server dipilih")
    elif a.pact == "refresh":
        print("\n".join(refresh(a.id)))


def read_stdin():
    """Teks dari stdin; pesan bila dijalankan di terminal tanpa pipa supaya tidak tampak macet."""
    if sys.stdin.isatty():
        print("Tempel tautan akun, URL langganan, atau YAML Clash, lalu tekan Ctrl-D:", file=sys.stderr)
    raw = sys.stdin.buffer.read(MAX_PASTE + 1) if hasattr(sys.stdin, "buffer") else sys.stdin.read(MAX_PASTE + 1).encode()
    if len(raw) > MAX_PASTE:
        raise SourceError("isi tempelan terlalu besar (maks 1 MB)")
    return raw.decode("utf-8", "replace")
