"""Sumber proxy: WARP, Tor, VPS sendiri (SSH -D), proxy kustom, dan akun Trojan/VLESS/VMess/SS/Hysteria2 atau langganan (lihat mihomo.py).
Tiap sumber hanya menyediakan SATU port lokal di 127.0.0.1.

"Sumber aktif" cukup mengganti port yang dipakai proxy sistem macOS dan proxy aplikasi Docker; sisanya tidak peduli sumbernya apa.

Keamanan:
- Semua listener bind ke 127.0.0.1. Container Docker menjangkaunya lewat host.docker.internal.
- Login proxy kustom tidak pernah masuk ke argumen proses atau ke container: disimpan di berkas 0600 dan dipakai oleh penerus lokal (gost).
- Tunnel VPS: kunci host DIPIN. Panel hanya menerima kunci host yang sidik jarinya sama dengan yang Anda tempel; ssh dijalankan dengan
  StrictHostKeyChecking=yes dan known_hosts khusus. Panel tidak pernah membaca kunci privat Anda; hanya ssh yang membacanya.
- Kunci khusus yang dibuat panel (~/.ssh/macpanel_proxy_<id>) hanya dibaca oleh ssh dan ssh-keygen, dan dihapus bersama sumbernya.
- Semua nilai divalidasi dengan fullmatch, dan semua perintah tanpa shell dari string.
"""

import json
import os
import plistlib
import re
import shutil
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from labcli import launchd, proxystat
from labcli.core import HOME
from labcli.warp import TRACE_URL, WarpError, parse_trace, warp_info
from labcli.warp import mask_ip as _mask

DIR = HOME / ".config" / "macminiops" / "proxy"
REG = DIR / "sources.json"
SECRETS = DIR / "secrets"
LOGDIR = HOME / "Library" / "Logs" / "macminiops"
AGENTS = HOME / "Library" / "LaunchAgents"
LABEL_PREFIX = "com.macminiops.proxy."
BREW = "/opt/homebrew/bin"
TOR_BIN, GOST_BIN, SSH_BIN = f"{BREW}/tor", f"{BREW}/gost", "/usr/bin/ssh"
KEYSCAN, KEYGEN = "/usr/bin/ssh-keyscan", "/usr/bin/ssh-keygen"
HOST = "127.0.0.1"
BASE_PORT = {"tor": 40010, "ssh": 40100, "custom": 40200, "proxy": 40300}  # rentangnya sama dengan warp.PANEL_PORTS
KINDS = ("warp", "tor", "ssh", "custom", "proxy")
ID_RE = re.compile(r"[a-z][a-z0-9-]{1,19}")
HOST_RE = re.compile(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?){0,8}")
USER_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_.-]{0,31}")
CRED_RE = re.compile(r"[\x21-\x7e]{1,128}")  # tanpa spasi dan karakter kendali
FP_RE = re.compile(r"SHA256:[A-Za-z0-9+/]{43}")
SCHEMES = ("http", "https", "socks5")


class SourceError(WarpError):
    pass


class SilentHost(SourceError):
    """VPS tidak menjawab ssh-keyscan (dibedakan dari sidik jari yang tidak cocok)."""


def _run(argv, timeout=30, input=None):
    return subprocess.run(argv, text=True, capture_output=True, timeout=timeout, input=input)


# ------------------------------------------------------------------ validasi (murni)


def check_port(p, lo=1, hi=65535):
    if not isinstance(p, int) or isinstance(p, bool) or not lo <= p <= hi:
        raise SourceError(f"port harus {lo}-{hi}")
    return p


def check_host(h):
    if not isinstance(h, str) or len(h) > 253 or not HOST_RE.fullmatch(h):
        raise SourceError("host tidak valid (nama domain atau alamat IPv4)")
    return h


def check_user(u):
    if not isinstance(u, str) or not USER_RE.fullmatch(u):
        raise SourceError("nama pengguna tidak valid")
    return u


def check_key_path(p, home=None):
    """Kunci privat milik pengguna: ada di ~/.ssh, berkas biasa, bukan symlink, izin tidak lebih longgar dari 0600. Isinya TIDAK dibaca."""
    home = (home or HOME).resolve()
    if not isinstance(p, str) or not p.startswith("/") or any(ord(c) < 32 for c in p) or ".." in p.split("/"):
        raise SourceError("jalur kunci harus absolut dan tanpa '..'")
    q = Path(p)
    if q.is_symlink() or not q.is_file():
        raise SourceError("kunci tidak ditemukan (symlink ditolak)")
    try:
        q.resolve().relative_to(home / ".ssh")
    except ValueError:
        raise SourceError("kunci harus berada di ~/.ssh") from None
    if q.stat().st_mode & 0o077:
        raise SourceError("izin kunci terlalu longgar (harus 600)")
    return str(q)


def check_cred(v, what):
    if not isinstance(v, str) or not CRED_RE.fullmatch(v):
        raise SourceError(f"{what} tidak valid (tanpa spasi atau karakter kendali, maks 128)")
    return v


def mask_ip(ip):
    """Samaran yang sama di semua kartu (warp.mask_ip): IPv4 a.b.*.*, IPv6 dua grup pertama. (Bentuk lama, 6 huruf depan + 4 belakang, membiarkan IP pendek tampil utuh.)"""
    return _mask(ip) or "(kosong)"


# ------------------------------------------------------------------ registry


def load():
    """active: id sumber yang dipilih, atau None = sengaja tidak ada yang dipilih. Registry lama tanpa kolom itu berarti "warp"."""
    try:
        d = json.loads(REG.read_text())
        if isinstance(d, dict) and isinstance(d.get("sources"), dict):
            d.setdefault("active", "warp")
            return d
    except (OSError, ValueError):
        pass
    return {"active": "warp", "sources": {}}


def save(d):
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    tmp = REG.with_suffix(".new")
    tmp.write_text(json.dumps(d, indent=1))
    os.chmod(tmp, 0o600)
    os.replace(tmp, REG)


def load_pending():
    """Penyiapan VPS yang belum selesai: {id: {host, ssh_port, user}}. Terpisah dari registry supaya tidak ikut dianggap sumber."""
    try:
        d = json.loads((DIR / "pending.json").read_text())
        return {k: v for k, v in d.items() if ID_RE.fullmatch(k) and isinstance(v, dict) and {"host", "ssh_port", "user"} <= v.keys()} if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_pending(d):
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    tmp = DIR / "pending.new"
    tmp.write_text(json.dumps(d, indent=1))
    os.chmod(tmp, 0o600)
    os.replace(tmp, DIR / "pending.json")


def alloc_port(kind, used):
    p = BASE_PORT[kind]
    while p in used:
        p += 1
    if p >= BASE_PORT[kind] + 90:
        raise SourceError("terlalu banyak sumber sejenis")
    return p


def port_of(sid, reg=None, info=None):
    reg = reg or load()
    if sid == "warp":
        return (info or warp_info())["proxy_port"]
    s = reg["sources"].get(sid)
    if not s:
        raise SourceError(f"sumber '{sid}' tidak ada")
    return s["port"]


def known_ports(reg=None, info=None):
    reg = reg or load()
    return {(info or warp_info())["proxy_port"], *(s["port"] for s in reg["sources"].values())}


def label(sid):
    return LABEL_PREFIX + sid


def plist_path(sid):
    return AGENTS / f"{label(sid)}.plist"


def log_path(sid):
    return LOGDIR / f"proxy-{sid}.log"


def managed_key(sid):
    """Kunci khusus buatan panel untuk sumber ini."""
    return HOME / ".ssh" / f"macpanel_proxy_{sid}"


def drop_managed_key(sid):
    k = managed_key(sid)
    for p in (k, k.with_name(k.name + ".pub")):
        p.unlink(missing_ok=True)


# ------------------------------------------------------------------ pembuat konfigurasi (murni)


def torrc(port, data_dir, log):
    return f"SocksPort {HOST}:{int(port)}\nDataDirectory {data_dir}\nLog notice file {log}\nClientOnly 1\nAvoidDiskWrites 1\n"


def gost_config(port, scheme, host, uport, user=None, password=None):
    if scheme not in SCHEMES:
        raise SourceError("skema harus http, https, atau socks5")
    node = {"name": "up", "addr": f"{host}:{int(uport)}", "connector": {"type": "http" if scheme in ("http", "https") else "socks5"}, "dialer": {"type": "tls" if scheme == "https" else "tcp"}}
    if scheme == "https":
        node["dialer"]["tls"] = {"serverName": host}
    if user:
        node["connector"]["auth"] = {"username": user, "password": password or ""}
    return {
        "services": [{"name": "local", "addr": f"{HOST}:{int(port)}", "handler": {"type": "auto", "chain": "up"}, "listener": {"type": "tcp"}}],
        "chains": [{"name": "up", "hops": [{"name": "h", "nodes": [node]}]}],
    }


def ssh_argv(s, known_hosts):
    return [
        SSH_BIN, "-N", "-D", f"{HOST}:{int(s['port'])}", "-p", str(int(s["ssh_port"])), "-i", s["key"],
        "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "ExitOnForwardFailure=yes",
        "-o", "ServerAliveInterval=30", "-o", "ServerAliveCountMax=3",
        "-o", "StrictHostKeyChecking=yes", "-o", f"UserKnownHostsFile={known_hosts}", "-o", "GlobalKnownHostsFile=/dev/null",
        f"{s['user']}@{s['host']}",
    ]  # fmt: skip


def launchd_plist(sid, argv):
    return {
        "Label": label(sid),
        "ProgramArguments": list(argv),
        "RunAtLoad": True,
        "KeepAlive": True,
        "ThrottleInterval": 15,
        "ProcessType": "Background",
        "StandardOutPath": str(LOGDIR / f"proxy-{sid}.log"),
        "StandardErrorPath": str(LOGDIR / f"proxy-{sid}.log"),
        "EnvironmentVariables": {"PATH": "/usr/bin:/bin:/opt/homebrew/bin"},
    }


# ------------------------------------------------------------------ kunci host SSH (pin)


def fingerprint_of(keyline, run=None):
    """Sidik jari SHA256 dari satu baris known_hosts/ssh-keyscan, memakai ssh-keygen."""
    run = run or _run
    r = run([KEYGEN, "-lf", "-", "-E", "sha256"], input=keyline + "\n")
    m = FP_RE.search(r.stdout or "")
    return m.group(0) if r.returncode == 0 and m else ""


def pin_host_key(host, port, expected_fp, known_hosts, run=None):
    """Ambil kunci host lewat ssh-keyscan, simpan HANYA baris yang sidik jarinya sama dengan `expected_fp`. Selain itu: tolak."""
    run = run or _run
    check_host(host)
    check_port(port)
    if not FP_RE.fullmatch(expected_fp or ""):
        raise SourceError("sidik jari harus berbentuk SHA256:<43 karakter> (dari `ssh-keygen -lf` di VPS)")
    r = run([KEYSCAN, "-T", "10", "-p", str(port), "-t", "ed25519,ecdsa,rsa", host], timeout=30)
    lines = [ln for ln in (r.stdout or "").splitlines() if ln and not ln.startswith("#")]
    if not lines:
        raise SilentHost("VPS tidak menjawab ssh-keyscan")
    for ln in lines:
        if fingerprint_of(ln, run) == expected_fp:
            Path(known_hosts).parent.mkdir(parents=True, exist_ok=True)
            Path(known_hosts).write_text(ln + "\n")
            os.chmod(known_hosts, 0o600)
            return ln.split()[1]
    raise SourceError("sidik jari kunci host TIDAK cocok; sambungan ditolak (kemungkinan salah salin atau ada yang menyadap)")


# ------------------------------------------------------------------ launchd


def _uid():
    return os.getuid()


def bootstrap(sid, argv, run=None):
    run = run or _run
    LOGDIR.mkdir(parents=True, exist_ok=True)
    AGENTS.mkdir(parents=True, exist_ok=True)
    p = plist_path(sid)
    p.write_bytes(plistlib.dumps(launchd_plist(sid, argv)))
    os.chmod(p, 0o600)
    r = launchd.reload_job(lambda *a: run(["/bin/launchctl", *a]), f"gui/{_uid()}", label(sid), p)
    if r.returncode:
        raise SourceError("launchctl gagal: " + (r.stderr or r.stdout).strip()[-160:])


def bootout(sid, run=None, remove_plist=False):
    run = run or _run
    run(["/bin/launchctl", "bootout", f"gui/{_uid()}/{label(sid)}"])
    if remove_plist:
        plist_path(sid).unlink(missing_ok=True)


def loaded(sid, run=None):
    run = run or _run
    return run(["/bin/launchctl", "print", f"gui/{_uid()}/{label(sid)}"]).returncode == 0


def job_info(sid, run=None):
    """(terdaftar di launchd, pid atau None)."""
    r = (run or _run)(["/bin/launchctl", "print", f"gui/{_uid()}/{label(sid)}"])
    m = re.search(r"^\s*pid = (\d+)\s*$", r.stdout or "", re.M)
    return r.returncode == 0, int(m[1]) if r.returncode == 0 and m else None


def _owns_port(pid, port, run):
    r = run(["/usr/sbin/lsof", "-nP", "-t", f"-iTCP:{int(port)}", "-sTCP:LISTEN"])
    return str(pid) in (r.stdout or "").split()


def key_locked(path, run=None):
    """Kunci berpassphrase? ssh dengan BatchMode hanya melaporkan "Permission denied", jadi ditanyakan ke ssh-keygen (keluarannya kunci publik, dibuang)."""
    r = (run or _run)([KEYGEN, "-y", "-P", "", "-f", path], input="")
    return r.returncode != 0 and "passphrase" in (r.stderr or "").lower()


def tunnel_state(sid, s, run=None, now=None):
    """Keadaan tunnel VPS: {"running", "up", "why", "since", "last_down", "approx"}. Hanya membaca proses dan log lokal; tidak menghubungi VPS."""
    run = run or _run
    now = time.time() if now is None else now
    running, pid = job_info(sid, run)
    why = proxystat.classify(proxystat.log_since(log_path(sid), proxystat.read("conn", sid).get("log_from", 0)))
    up = running and alive(s["port"])
    if up and why == "port_busy":  # yang menjawab mungkin program lain
        up = pid is not None and _owns_port(pid, s["port"], run)
    age = proxystat.parse_etime(run(["/bin/ps", "-o", "etime=", "-p", str(pid)]).stdout) if pid else None
    c = proxystat.observe(sid, up, None if age is None else now - age, now)
    if up or not running:
        why = ""
    elif why == "key_rejected":
        why = "key_missing" if not Path(s["key"]).is_file() else "key_locked" if key_locked(s["key"], run) else why
    return {"running": running, "up": up, "why": why, "since": c.get("since"), "last_down": c.get("last_down"), "approx": bool(c.get("approx"))}


def watch_tunnels(run=None):
    """Dipanggil penjaga proxy sistem: catat putus/sambung tunnel VPS yang sedang dijalankan."""
    for sid, s in load()["sources"].items():
        if s["kind"] == "ssh" and plist_path(sid).exists():
            tunnel_state(sid, s, run)


def wait_tunnel(sid, run=None, tries=30, sleep=None):
    """Tunggu tunnel yang baru dijalankan melayani. Mengembalikan "" bila tersambung, atau kode alasan. Berhenti lebih awal bila ssh sudah melapor gagal."""
    s = load()["sources"][sid]
    why = ""
    for _ in range(tries):
        (sleep or time.sleep)(0.5)
        st = tunnel_state(sid, s, run)
        if st["up"]:
            return ""
        why = st["why"]
        if why:
            break
    return why or "timeout"  # ssh masih mencoba tanpa melapor apa pun: VPS belum menjawab


def tor_progress(log=None):
    """Persen bootstrap Tor terakhir dari log notice (0 bila belum ada). Port Tor sudah terbuka sebelum rangkaian siap, jadi `alive` saja tidak cukup."""
    try:
        txt = (log or LOGDIR / "proxy-tor-notice.log").read_text(errors="replace")
    except OSError:
        return 0
    hits = re.findall(r"Bootstrapped (\d{1,3})%", txt)
    return min(100, int(hits[-1])) if hits else 0


def ready(sid, reg=None, port=None):
    """Siap dipakai: listener menjawab, dan untuk Tor juga bootstrap 100%."""
    reg = reg or load()
    port = port if port is not None else port_of(sid, reg)
    if not alive(port):
        return False
    if sid != "warp" and reg["sources"][sid]["kind"] == "tor":
        return tor_progress() >= 100
    return True


def alive(port, timeout=2.0):
    try:
        with socket.create_connection((HOST, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


# ------------------------------------------------------------------ operasi


def need_bin(path, formula):
    if not os.access(path, os.X_OK):
        raise SourceError(f"{formula} belum terpasang (brew install {formula})")


def check_new_id(sid, kind, reg):
    """Id untuk sumber baru: sah, tidak dicadangkan jenis lain, dan belum dipakai."""
    if sid in KINDS and sid != kind:
        raise SourceError("id itu dicadangkan")
    if not ID_RE.fullmatch(sid):
        raise SourceError("id: huruf kecil, angka, '-', 2-20 karakter, diawali huruf")
    if sid in reg["sources"]:
        raise SourceError(f"sumber '{sid}' sudah ada")
    return sid


def add_source(sid, kind, opts, reg=None, run=None, secret=None, extra=None):
    """Daftarkan sumber (belum dijalankan). Mengembalikan catatan sumber. extra = catatan tambahan dari panduan VPS."""
    reg = reg or load()
    if kind not in ("tor", "ssh", "custom"):
        raise SourceError("jenis sumber harus tor, ssh, atau custom (WARP sudah bawaan)")
    sid = check_new_id(sid or kind, kind, reg)
    used = {s["port"] for s in reg["sources"].values()}
    rec = {"kind": kind, "port": alloc_port(kind, used)}
    if kind == "ssh":
        rec |= {"host": check_host(opts.get("host")), "ssh_port": check_port(opts.get("ssh_port", 22)), "user": check_user(opts.get("user")), "key": check_key_path(opts.get("key"))}
        kh = DIR / f"known_hosts-{sid}"
        rec["key_type"] = pin_host_key(rec["host"], rec["ssh_port"], opts.get("fingerprint"), kh, run)
        rec["known_hosts"] = str(kh)
        rec |= extra or {}
    elif kind == "custom":
        if opts.get("scheme") not in SCHEMES:
            raise SourceError("skema harus http, https, atau socks5")
        rec |= {"scheme": opts["scheme"], "host": check_host(opts.get("host")), "up_port": check_port(opts.get("up_port")), "user": ""}
        if opts.get("user"):
            rec["user"] = check_cred(opts["user"], "user proxy")
            secret = check_cred(secret or "", "password proxy")
    reg["sources"][sid] = rec
    if kind == "custom" and rec["user"]:
        SECRETS.mkdir(parents=True, exist_ok=True)
        os.chmod(SECRETS, 0o700)
        f = SECRETS / sid
        f.write_text(secret or "")
        os.chmod(f, 0o600)
    save(reg)
    return rec


def start_source(sid, run=None):
    reg = load()
    if sid == "warp":
        raise SourceError("WARP dijalankan lewat `lab warp connect`")
    s = reg["sources"].get(sid)
    if not s:
        raise SourceError(f"sumber '{sid}' tidak ada")
    run = run or _run
    if s["kind"] == "proxy":
        _mihomo().start(sid)
        return "dijalankan"
    if s["kind"] == "tor":
        need_bin(TOR_BIN, "tor")
        data = DIR / "tor-data"
        data.mkdir(parents=True, exist_ok=True)
        os.chmod(data, 0o700)
        rc = DIR / "torrc"
        rc.write_text(torrc(s["port"], data, LOGDIR / "proxy-tor-notice.log"))
        os.chmod(rc, 0o600)
        argv = [TOR_BIN, "-f", str(rc)]
    elif s["kind"] == "ssh":
        argv = ssh_argv(s, s["known_hosts"])
        check_key_path(s["key"])
    else:
        need_bin(GOST_BIN, "gost")
        pw = ""
        if s["user"]:
            pw = (SECRETS / sid).read_text()
        cfg = DIR / f"gost-{sid}.json"
        cfg.write_text(json.dumps(gost_config(s["port"], s["scheme"], s["host"], s["up_port"], s["user"], pw)))
        os.chmod(cfg, 0o600)
        argv = [GOST_BIN, "-C", str(cfg)]
    if s["kind"] == "ssh":
        proxystat.reset_conn(sid, log_path(sid))
    bootstrap(sid, argv, run)
    return "dijalankan"


def stop_source(sid, run=None):
    if sid == "warp":
        raise SourceError("WARP diputus lewat `lab warp disconnect`")
    s = load()["sources"].get(sid)
    if not s:
        raise SourceError(f"sumber '{sid}' tidak ada")
    if s["kind"] == "proxy":
        _mihomo().stop(sid)
        return "dihentikan"
    bootout(sid, run, remove_plist=False)
    proxystat.reset_conn(sid)
    return "dihentikan"


CARRIES = "proxy sistem masih menyala lewat koneksi ini; matikan proxy sistem dulu, baru hapus koneksinya"


def sysproxy_rows():
    from labcli import warp

    return warp.sysproxy_info()["services"]


def clear_active():
    """Tidak ada koneksi yang dipilih. Rencana nyala ulang penjaga ikut dibatalkan supaya proxy sistem tidak menyala lagi tanpa koneksi."""
    from labcli import warp

    reg = load()
    reg["active"] = None
    save(reg)
    warp.sysproxy_off()


def remove_source(sid, run=None):
    """Hapus sumber, juga yang sedang dipilih (lalu tidak ada yang dipilih). Ditolak selama proxy sistem memakainya: IP rumah tidak boleh terbuka diam-diam."""
    reg = load()
    if sid not in reg["sources"]:
        raise SourceError(f"sumber '{sid}' tidak ada")
    chosen = active_id(reg) == sid
    if any(r["enabled"] and (chosen or r["port"] == reg["sources"][sid]["port"]) for r in sysproxy_rows()):
        raise SourceError(CARRIES)
    if chosen:
        clear_active()
        reg = load()
    if reg["sources"][sid]["kind"] == "proxy":
        with _mihomo().lock():
            reg = load()
            reg["sources"].pop(sid)
            _mihomo().forget(sid, reg)
            save(reg)
        proxystat.forget(sid)
        return "dihapus"
    bootout(sid, run, remove_plist=True)
    for f in (SECRETS / sid, DIR / f"gost-{sid}.json", DIR / f"known_hosts-{sid}"):
        f.unlink(missing_ok=True)
    proxystat.forget(sid)
    rec = reg["sources"].pop(sid)
    save(reg)
    if rec.get("managed") and rec.get("key") == str(managed_key(sid)):
        drop_managed_key(sid)
    return "dihapus"


def use_source(sid, info=None):
    """Jadikan aktif. Syarat: listener sumber itu benar-benar menjawab."""
    reg = load()
    if sid != "warp" and sid not in reg["sources"]:
        raise SourceError(f"sumber '{sid}' tidak ada")
    port = port_of(sid, reg, info)
    if not alive(port):
        raise SourceError(f"sumber '{sid}' belum melayani di {HOST}:{port}; jalankan dulu")
    if not ready(sid, reg, port):
        raise SourceError(f"Tor belum siap (bootstrap {tor_progress()}%); tunggu sampai 100%")
    if sid != "warp" and reg["sources"][sid]["kind"] == "proxy":
        st = _mihomo().state(sid, reg["sources"][sid])
        if not st["up"]:
            raise SourceError(f"koneksi belum tersambung: {_mihomo().WHY_TEXT[st['why'] or 'other']}")
    reg["active"] = sid
    save(reg)
    return sid


def active_id(reg=None):
    """Id koneksi yang dipilih, atau None. Id yang sumbernya sudah tidak ada juga berarti None, bukan kembali ke WARP."""
    reg = reg or load()
    sid = reg.get("active", "warp")
    return sid if sid == "warp" or sid in reg["sources"] else None


def egress_ip(port, run=None, tor=False):
    """IP keluar lewat proxy. Dikembalikan UTUH ke pemanggil; tampilkan hanya setelah mask_ip."""
    run = run or _run
    url = "https://check.torproject.org/api/ip" if tor else "https://api.ipify.org"
    r = run(["/usr/bin/curl", "-s", "-m", "20", "--socks5-hostname", f"{HOST}:{int(port)}", url], timeout=30)
    if r.returncode:
        raise SourceError("tidak bisa keluar lewat proxy ini")
    if tor:
        try:
            d = json.loads(r.stdout)
            return d.get("IP", ""), bool(d.get("IsTor"))
        except ValueError:
            raise SourceError("jawaban Tor tidak terbaca") from None
    return r.stdout.strip(), None


def exit_trace(port, run=None):
    """Negara IP keluar dan jeda satu permintaan lewat sambungan yang sudah terbuka (Mac -> sumber -> Cloudflare -> balik)."""
    r = (run or _run)(["/usr/bin/curl", "-s", "-m", "15", "-w", "\nwaktu=%{time_pretransfer} %{time_starttransfer}\n", "--socks5-hostname", f"{HOST}:{int(port)}", TRACE_URL], timeout=20)
    d = parse_trace(r.stdout)
    loc = d.get("loc", "")
    m = re.fullmatch(r"(\d+\.\d+) (\d+\.\d+)", d.get("waktu", ""))
    ms = round((float(m[2]) - float(m[1])) * 1000) if m and d.get("ip") else 0
    return {"country": loc if re.fullmatch(r"[A-Z]{2}", loc) and loc != "XX" else "", "ms": ms if ms > 0 else None}


def _mihomo():
    from labcli import mihomo

    return mihomo


def describe(sid, s, info=None, snap=None):
    kind = "warp" if sid == "warp" else s["kind"]
    port = (info or warp_info())["proxy_port"] if sid == "warp" else s["port"]
    if kind == "proxy":
        d = {"id": sid, "kind": kind, "port": port, **_mihomo().describe(sid, s, snap or _mihomo().snapshot())}
    elif kind == "ssh":
        st = tunnel_state(sid, s)
        d = {"id": sid, "kind": kind, "port": port, "alive": st["up"], "running": st["running"]}
        d |= {"host": s["host"], "ssh_port": s["ssh_port"], "user": s["user"], "key": s["key"], "managed": bool(s.get("managed"))}
        d |= {"why": st["why"], "since": st["since"], "last_down": st["last_down"], "down_approx": st["approx"]}
    else:
        d = {"id": sid, "kind": kind, "port": port, "alive": alive(port), "running": sid == "warp" or loaded(sid)}
    d["check"] = proxystat.read("check", sid) or None
    if kind == "custom":
        d |= {"scheme": s["scheme"], "host": s["host"], "up_port": s["up_port"], "login": bool(s["user"])}  # password TIDAK pernah dikembalikan
    elif kind == "tor":
        d["installed"] = os.access(TOR_BIN, os.X_OK)
        d["progress"] = tor_progress() if d["running"] else 0
    if kind == "custom":
        d["installed"] = os.access(GOST_BIN, os.X_OK)
    return d


def status(info=None):
    info = info or warp_info()
    reg = load()
    has_warp = bool(info.get("installed", True))  # WARP hanya koneksi biasa: tampil bila terpasang
    active = active_id(reg)
    if active == "warp" and not has_warp:
        active = None
    snap = _mihomo().snapshot() if any(s["kind"] == "proxy" for s in reg["sources"].values()) else None
    out = ([describe("warp", None, info)] if has_warp else []) + [describe(i, s, info, snap) for i, s in sorted(reg["sources"].items())]
    pending = [{"id": i, "host": p["host"], "ssh_port": p["ssh_port"]} for i, p in sorted(load_pending().items())]
    return {"active": active, "sources": out, "pending": pending}


def install_tool(kind, run=None):
    """brew install tor / gost / mihomo (formula resmi Homebrew, tanpa sudo)."""
    run = run or _run
    formula = {"tor": "tor", "custom": "gost", "proxy": "mihomo"}.get(kind)
    if not formula:
        raise SourceError("hanya tor, custom, dan proxy yang butuh paket tambahan")
    brew = shutil.which("brew", path=BREW) or f"{BREW}/brew"
    r = run([brew, "install", formula], timeout=900)
    if r.returncode:
        raise SourceError("brew install gagal: " + (r.stderr or r.stdout).strip()[-160:])
    return f"{formula} terpasang"


def _exit_or_reason(f_ip, sid, s):
    """Hasil uji IP keluar. Untuk akun lewat mihomo, kegagalannya dijelaskan dan alasannya ikut tersimpan untuk kartu."""
    try:
        return f_ip.result()
    except (SourceError, subprocess.TimeoutExpired):
        why = _mihomo().explain(sid, s) if s.get("kind") == "proxy" else ""
        if why:
            raise SourceError(f"koneksi belum tersambung: {why}") from None
        raise


def test_source(sid, run=None):
    """Uji nyata: keluar lewat sumber itu dan bandingkan dengan IP langsung. IP disamarkan; Tor juga dicek lewat check.torproject.org."""
    reg = load()
    if sid != "warp" and sid not in reg["sources"]:
        raise SourceError(f"sumber '{sid}' tidak ada")
    port = port_of(sid, reg)
    if not alive(port):
        raise SourceError(f"sumber '{sid}' belum melayani di {HOST}:{port}")
    if not ready(sid, reg, port):
        raise SourceError(f"Tor belum siap (bootstrap {tor_progress()}%); tunggu sampai 100%")
    kind = "warp" if sid == "warp" else reg["sources"][sid]["kind"]
    s = reg["sources"].get(sid, {})
    with ThreadPoolExecutor(4) as ex:  # bersamaan, supaya tetap muat dalam batas waktu panel
        f_ip = ex.submit(egress_ip, port, run, kind == "tor")
        f_direct = ex.submit(run or _run, ["/usr/bin/curl", "-s", "-m", "15", "https://api.ipify.org"], 25)
        f_trace = ex.submit(exit_trace, port, run) if kind != "tor" else None
        f_int = ex.submit(proxystat.internal_access, port, [s["ssh_port"], *s.get("vps_ports", [])]) if kind == "ssh" else None
        ip, is_tor = _exit_or_reason(f_ip, sid, s)
        direct = f_direct.result().stdout.strip()
        trace = f_trace.result() if f_trace else {"country": "", "ms": None}
        internal = f_int.result() if f_int else None
    out = {"id": sid, "via": mask_ip(ip), "direct": mask_ip(direct), "different": bool(ip) and ip != direct, **trace, "at": int(time.time())}
    if is_tor is not None:
        out["is_tor"] = is_tor
    if internal is not None:
        out["internal"] = internal
    proxystat.write("check", sid, {k: out[k] for k in ("via", "country", "ms", "at", "internal") if k in out})
    return out


def bring_up(sid, run=None, sleep=None):
    """Sesudah tunnel VPS dijalankan: tunggu tersambung, lalu ukur sekali. Mengembalikan baris hasil; melempar dengan alasan bila belum tersambung."""
    why = wait_tunnel(sid, run, sleep=sleep)
    if why:
        raise SourceError(f"tunnel belum tersambung: {proxystat.WHY_TEXT[why]}")
    lines = ["OK: tunnel ke VPS tersambung"]
    try:
        r = test_source(sid, run)
    except (SourceError, subprocess.TimeoutExpired):
        return [*lines, "PERINGATAN: tunnel tersambung, tetapi IP keluar belum bisa diuji; coba tombol Uji"]
    lines.append(f"OK: IP keluar {r['via']}")
    if "open" in r["internal"].values():
        lines.append("PERINGATAN: lewat proxy ini, layanan internal VPS masih bisa dijangkau")
    elif set(r["internal"].values()) == {"blocked"}:
        lines.append("OK: akses internal VPS diblokir")
    return lines


def egress_cmd(a):
    import sys

    try:
        if a.pact == "status":
            print(json.dumps(status(), ensure_ascii=False))
        elif a.pact == "add" and a.kind == "proxy":
            print("\n".join(_mihomo().add(a.id, _mihomo().read_stdin(), a.tls, a.allow_http)))
        elif a.pact in ("servers", "pick", "delay", "refresh"):
            _mihomo().action(a)
        elif a.pact == "add":
            secret = None
            if a.kind == "custom" and a.user:
                secret = sys.stdin.readline().rstrip("\n")
            opts = {"host": a.host, "ssh_port": a.ssh_port, "user": a.user, "key": a.key, "fingerprint": a.fingerprint, "scheme": a.scheme, "up_port": a.up_port}
            if a.kind == "ssh":
                opts["user"] = a.user
            add_source(a.id, a.kind, {k: v for k, v in opts.items() if v is not None}, secret=secret)
            print(f"OK: sumber '{a.id or a.kind}' terdaftar (belum dijalankan)")
        elif a.pact == "start":
            print("OK:", start_source(a.id))
            kind = load()["sources"][a.id]["kind"]
            if kind == "ssh":
                print("\n".join(bring_up(a.id)))
            elif kind == "proxy":
                print("\n".join(_mihomo().bring_up(a.id)))
        elif a.pact == "stop":
            print("OK:", stop_source(a.id))
        elif a.pact == "remove":
            print("OK:", remove_source(a.id))
            if active_id() is None:
                print("OK: tidak ada koneksi yang dipilih")
        elif a.pact == "use":
            print("OK: sumber aktif =", use_source(a.id))
            from labcli import warp as W

            if W.sysproxy_info()["enabled"]:  # proxy sistem sedang menyala: arahkan ke sumber baru
                W.sysproxy_on()
                print("OK: proxy sistem diarahkan ke sumber baru")
        elif a.pact == "test":
            print(json.dumps(test_source(a.id), ensure_ascii=False))
        elif a.pact == "install-tool":
            print("OK:", install_tool(a.kind))
        elif a.pact == "vps":
            from labcli import vpsproxy

            vpsproxy.vps_action(a)
        return 0
    except WarpError as e:
        print("lab:", e, file=sys.stderr)
        return 1
