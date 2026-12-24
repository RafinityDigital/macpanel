"""Sumber proxy: WARP, Tor, proxy kustom, dan akun Trojan/VLESS/VMess/SS/Hysteria2 atau langganan (lihat mihomo.py).
Tiap sumber hanya menyediakan SATU port lokal di 127.0.0.1.

"Sumber aktif" cukup mengganti port yang dipakai proxy sistem macOS dan proxy aplikasi Docker; sisanya tidak peduli sumbernya apa.
Id sumber tetap (port, LaunchAgent, dan pilihan bergantung padanya); yang bisa diganti hanya nama tampilnya (`label`).

Keamanan:
- Semua listener bind ke 127.0.0.1. Container Docker menjangkaunya lewat host.docker.internal.
- Login proxy kustom tidak pernah masuk ke argumen proses atau ke container: disimpan di berkas 0600 dan dipakai oleh penerus lokal (gost).
- Semua nilai divalidasi dengan fullmatch, dan semua perintah tanpa shell dari string.
"""

import contextlib
import ipaddress
import json
import os
import plistlib
import re
import shutil
import socket
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor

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
TOR_BIN, GOST_BIN = f"{BREW}/tor", f"{BREW}/gost"
HOST = "127.0.0.1"
BASE_PORT = {"tor": 40010, "custom": 40200, "proxy": 40300}  # rentangnya sama dengan warp.PANEL_PORTS
ADDED = ("tor", "custom", "proxy")  # jenis lain di registry = sisa versi lama: tampil, tidak pernah dijalankan, hanya bisa dihapus
KINDS = ("warp", *ADDED)
ID_RE = re.compile(r"[a-z][a-z0-9-]{1,19}")
HOST_RE = re.compile(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?){0,8}")
CRED_RE = re.compile(r"[\x21-\x7e]{1,128}")  # tanpa spasi dan karakter kendali
SCHEMES = ("http", "https", "socks5")


class SourceError(WarpError):
    pass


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
            d["sources"] = {i: {"kind": "", "port": 0, **s} for i, s in d["sources"].items() if isinstance(s, dict)}
            return d
    except (OSError, ValueError):
        pass
    return {"active": "warp", "sources": {}}


UNSUPPORTED = "jenis koneksi ini tidak didukung lagi; koneksi ini hanya bisa dihapus"


def unsupported(s):
    return s["kind"] not in ADDED


def save(d):
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    tmp = REG.with_suffix(".new")
    tmp.write_text(json.dumps(d, indent=1))
    os.chmod(tmp, 0o600)
    os.replace(tmp, REG)


def load_pending():
    """Id penyiapan VPS yang belum selesai dari versi lama. Hanya untuk ditampilkan dan dibuang."""
    try:
        d = json.loads((DIR / "pending.json").read_text())
        return sorted(k for k in d if ID_RE.fullmatch(k)) if isinstance(d, dict) else []
    except (OSError, ValueError):
        return []


def drop_pending(sid):
    f = DIR / "pending.json"
    left = {k: v for k, v in json.loads(f.read_text()).items() if k != sid}
    if left:
        write_private(f, json.dumps(left))
    else:
        f.unlink()


def write_private(path, text):
    """Berkas dibuat dengan izin 0600 sejak awal, bukan dilonggarkan lalu dikencangkan."""
    tmp = path.with_name(path.name + ".new")
    tmp.unlink(missing_ok=True)
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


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
    if unsupported(s):
        raise SourceError(UNSUPPORTED)
    return s["port"]


def known_ports(reg=None, info=None):
    reg = reg or load()
    return {(info or warp_info())["proxy_port"], *(s["port"] for s in reg["sources"].values())}


def label(sid):
    return LABEL_PREFIX + sid


def plist_path(sid):
    return AGENTS / f"{label(sid)}.plist"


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
    out = {
        "services": [{"name": "local", "addr": f"{HOST}:{int(port)}", "handler": {"type": "auto", "chain": "up"}, "listener": {"type": "tcp"}}],
        "chains": [{"name": "up", "hops": [{"name": "h", "nodes": [node]}]}],
    }
    from labcli import proxyacct

    if proxyacct.public_name(host):
        node["resolver"] = "own"
        # Jaringan yang memblokir DoH tidak boleh mematikan koneksinya: gost tidak bisa kembali ke DNS macOS, jadi DNS biasa yang terakhir.
        # Tanpa batas waktu, DoH yang diam menahan tiap sambungan lebih dari 15 detik (terukur 2026-12-24).
        out["resolvers"] = [{"name": "own", "nameservers": [*({"addr": x, "timeout": "2s"} for x in proxyacct.OWN_DNS), *({"addr": x} for x in proxyacct.PLAIN_DNS)]}]
    return out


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


# ------------------------------------------------------------------ launchd


def _uid():
    return os.getuid()


def own_dns(sid, s, run=None):
    """Koneksi dari versi lama belum (atau belum lengkap) mencari nama servernya sendiri: tulis ulang dan jalankan lagi sebelum DNS macOS dipindah
    ke dalamnya."""
    from labcli import proxyacct

    if s.get("kind") != "custom" or not proxyacct.public_name(s["host"]):
        return False
    try:
        if json.loads((DIR / f"gost-{sid}.json").read_text())["resolvers"] == gost_config(s["port"], s["scheme"], s["host"], s["up_port"])["resolvers"]:
            return False
    except (OSError, ValueError, KeyError, TypeError):
        pass
    start_source(sid, run=run)
    for _ in range(20):
        if alive(s["port"]):
            break
        time.sleep(0.25)
    return True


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


def display(sid, s):
    """Nama yang dibaca pengguna; id hanya bila belum diberi nama."""
    return s.get("label") or ("Tor" if s.get("kind") == "tor" else sid)


def check_label(v, reg, sid=None):
    """Nama tampil: bebas, tetapi satu baris, pendek, tidak dipakai koneksi lain, dan tidak menyerupai tautan atau rahasia."""
    from labcli import proxyacct

    name = proxyacct.clean_label(v)
    if name is None:
        raise SourceError("nama harus 1-40 karakter, satu baris, dan bukan tautan atau password")
    taken = {"cloudflare warp", *(display(i, s).casefold() for i, s in reg["sources"].items() if i != sid)}
    if name.casefold() in taken:
        raise SourceError(f"nama '{name}' sudah dipakai koneksi lain")
    return name


def _custom(opts):
    if opts.get("scheme") not in SCHEMES:
        raise SourceError("skema harus http, https, atau socks5")
    return {"scheme": opts["scheme"], "host": check_host(opts.get("host")), "up_port": check_port(opts.get("up_port"))}


def _save_login(sid, secret):
    if secret is None:
        (SECRETS / sid).unlink(missing_ok=True)
        return
    SECRETS.mkdir(parents=True, exist_ok=True)
    os.chmod(SECRETS, 0o700)
    write_private(SECRETS / sid, secret)


def add_source(sid, kind, opts, reg=None, secret=None, name=None):
    """Daftarkan sumber (belum dijalankan). Mengembalikan catatan sumber."""
    reg = reg or load()
    if kind not in ("tor", "custom"):
        raise SourceError("jenis sumber harus tor, custom, atau proxy (WARP sudah bawaan)")
    sid = check_new_id(sid or kind, kind, reg)
    used = {s["port"] for s in reg["sources"].values()}
    rec = {"kind": kind, "port": alloc_port(kind, used)}
    if name:
        rec["label"] = check_label(name, reg)
    login = None
    if kind == "custom":
        rec |= {**_custom(opts), "user": ""}
        if opts.get("user"):
            rec["user"] = check_cred(opts["user"], "user proxy")
            login = check_cred(secret or "", "password proxy")
    reg["sources"][sid] = rec
    if login is not None:
        _save_login(sid, login)
    save(reg)
    return rec


def rename_source(sid, name):
    """Hanya nama tampil. Kosong = kembali memakai id."""
    with _mihomo().lock():
        reg = load()
        s = need(sid, reg)
        if name.strip():
            label = check_label(name, reg, sid)
            if s["kind"] == "proxy":
                _mihomo().check_not_secret(sid, label)
            s["label"] = label
        else:
            s.pop("label", None)
        save(reg)


def need(sid, reg):
    """Catatan sumber yang masih didukung, atau galat dengan alasannya."""
    s = reg["sources"].get(sid)
    if not s:
        raise SourceError(f"sumber '{sid}' tidak ada")
    if unsupported(s):
        raise SourceError(UNSUPPORTED)
    return s


TRIAL = "0uji"  # bukan id yang sah, jadi tidak bisa bentrok dengan koneksi mana pun


def kept(why):
    return SourceError(f"perubahan dibatalkan, pengaturan lama tetap dipakai: {why}")


def _spawn(argv):
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _try_custom(rec, password, port, run=None, spawn=None, sleep=time.sleep):
    """Jalankan penerus sementara di port lain dan coba keluar lewat pengaturan baru. Yang lama tidak disentuh."""
    need_bin(GOST_BIN, "gost")
    cfg = DIR / f"gost-{TRIAL}.json"
    proc = None
    try:
        write_private(cfg, json.dumps(gost_config(port, rec["scheme"], rec["host"], rec["up_port"], rec["user"], password)))
        proc = (spawn or _spawn)([GOST_BIN, "-C", str(cfg)])
        for _ in range(20):
            if alive(port):
                break
            sleep(0.25)
        egress_ip(port, run)
    except (SourceError, subprocess.TimeoutExpired):
        raise kept("tidak bisa keluar lewat proxy ini") from None
    finally:
        if proc:
            proc.terminate()
            with contextlib.suppress(subprocess.TimeoutExpired):
                proc.wait(5)
        cfg.unlink(missing_ok=True)


def edit_custom(sid, opts, secret=None, no_login=False, run=None, spawn=None, sleep=time.sleep):
    """Ubah proxy kustom. Isian yang tidak diberikan tetap. Diuji dulu; bila gagal, yang lama tetap berjalan."""
    with _mihomo().lock():
        reg = load()
        old = need(sid, reg)
        if old["kind"] != "custom":
            raise SourceError("alamat hanya bisa diubah pada proxy kustom")
        old_pw = (SECRETS / sid).read_text() if old["user"] else None
        new = {**old, **_custom({k: opts.get(k) or old[k] for k in ("scheme", "host", "up_port")})}
        pw = old_pw
        if no_login:
            new["user"], pw = "", None
        elif opts.get("user"):
            new["user"], pw = check_cred(opts["user"], "user proxy"), check_cred(secret or "", "password proxy")
        elif old["user"] and any(new[k] != old[k] for k in ("scheme", "host", "up_port")):
            raise SourceError("alamat proxy diganti; isi lagi user dan password-nya, atau hapus login-nya")  # login lama tidak dikirim ke alamat baru
        if new == old and pw == old_pw:
            return False
        _try_custom(new, pw or "", _mihomo().free_port(reg), run, spawn, sleep)
        running = loaded(sid, run)
        reg["sources"][sid] = new
        try:
            _save_login(sid, pw)
            save(reg)
            if running:
                _serve_again(sid, new["port"], run, sleep)
        except (SourceError, OSError, subprocess.TimeoutExpired):
            reg["sources"][sid] = old
            _save_login(sid, old_pw)
            save(reg)
            if running:
                start_source(sid, run)
            raise kept("koneksi baru tidak mau berjalan") from None
    proxystat.forget(sid)
    if active_id() == sid:  # proxy yang baru belum tentu membawa UDP
        with contextlib.suppress(WarpError):
            _tun().sync(udp=True)
    return True


def _serve_again(sid, port, run, sleep):
    start_source(sid, run)
    for _ in range(20):
        if alive(port):
            return
        sleep(0.25)
    raise SourceError("koneksi baru tidak mau berjalan")


def start_source(sid, run=None):
    reg = load()
    if sid == "warp":
        raise SourceError("WARP dijalankan lewat `lab warp connect`")
    s = need(sid, reg)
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
    else:
        need_bin(GOST_BIN, "gost")
        pw = ""
        if s["user"]:
            pw = (SECRETS / sid).read_text()
        cfg = DIR / f"gost-{sid}.json"
        cfg.write_text(json.dumps(gost_config(s["port"], s["scheme"], s["host"], s["up_port"], s["user"], pw)))
        os.chmod(cfg, 0o600)
        argv = [GOST_BIN, "-C", str(cfg)]
    bootstrap(sid, argv, run)
    return "dijalankan"


def stop_source(sid, run=None):
    if sid == "warp":
        raise SourceError("WARP diputus lewat `lab warp disconnect`")
    reg = load()
    s = reg["sources"].get(sid)
    if not s:
        raise SourceError(f"sumber '{sid}' tidak ada")
    if _under_sysproxy(sid, reg) or _tun().uses(s["port"]):
        raise SourceError(IN_USE)
    if s["kind"] == "proxy":
        _mihomo().stop(sid)
        return "dihentikan"
    bootout(sid, run, remove_plist=True)  # plist yang tertinggal (RunAtLoad) menyalakannya lagi saat login berikutnya; start menulisnya ulang
    return "dihentikan"


CARRIES = "proxy sistem masih menyala lewat koneksi ini; matikan proxy sistem dulu, baru hapus koneksinya"
NO_WAY = "koneksi ini sedang tidak sampai ke internet, jadi koneksi lama tetap dipakai"
IN_USE = "koneksi ini sedang dipakai; matikan proxy atau pilih koneksi lain dulu, baru hentikan"


def sysproxy_rows():
    from labcli import warp

    return warp.sysproxy_info()["services"]


def _under_sysproxy(sid, reg):
    """Proxy sistem menyala lewat koneksi ini. Menghentikan atau menghapusnya membuat aplikasi tiba-tiba keluar tanpa proxy."""
    return any(r["enabled"] and (reg.get("active") == sid or r["port"] == reg["sources"][sid]["port"]) for r in sysproxy_rows())


def clear_active():
    """Tidak ada koneksi yang dipilih. Rencana nyala ulang penjaga ikut dibatalkan supaya proxy sistem tidak menyala lagi tanpa koneksi."""
    from labcli import warp

    reg = load()
    reg["active"] = None
    save(reg)
    warp.sysproxy_off()


def remove_source(sid, run=None):
    """Hapus sumber, juga yang sedang dipilih (lalu tidak ada yang dipilih). Ditolak selama proxy sistem atau cakupan Semua aplikasi memakainya: aplikasi tidak boleh tiba-tiba keluar tanpa proxy."""
    reg = load()
    if sid not in reg["sources"]:
        if sid in load_pending():
            drop_pending(sid)
            return "dihapus"
        raise SourceError(f"sumber '{sid}' tidak ada")
    if _under_sysproxy(sid, reg):
        raise SourceError(CARRIES)
    _tun().need_free(reg["sources"][sid]["port"])
    if reg.get("active") == sid:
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
    reg["sources"].pop(sid)
    save(reg)
    if sid in load_pending():
        drop_pending(sid)
    return "dihapus"


def use_source(sid, info=None):
    """Jadikan aktif. Syarat: listener sumber itu benar-benar menjawab."""
    reg = load()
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
    return sid if sid == "warp" or (sid in reg["sources"] and not unsupported(reg["sources"][sid])) else None


def _prove(sid, s, full):
    """Diuji sekarang, sebelum lalu lintas dipindah: catatan uji koneksi yang tidak dipakai bisa sudah basi, dan penerus di Mac ini tetap mendengarkan
    walau tujuannya mati."""
    from labcli import warp

    if warp._port_serving(sid, s["port"], probe=True) and (not full or reaches(s["port"])):
        return
    if s["kind"] != "proxy":
        raise SourceError(NO_WAY)
    why = _mihomo().explain(sid, s)
    if why:
        raise SourceError(f"koneksi belum tersambung: {why}")


def switch_to(sid):
    """Pilih koneksi; yang sedang menyala (proxy sistem atau Semua aplikasi) ikut diarahkan. Bila gagal, pilihan dan lalu lintas tetap pada koneksi lama."""
    from labcli import warp

    reg = load()
    before, s = reg["active"], reg["sources"].get(sid)
    on, full = warp.sysproxy_info()["enabled"], _tun().carrying()
    # Uji yang ikut tertahan koneksi lama bukan bukti: koneksi yang sehat pun pasti gagal. Yang ini diuji sesudah servernya diberi jalan.
    late = bool(s) and sid != before and full and _tun().in_the_way()
    if s and sid != before and (on or full) and not late and ready(sid, reg, s["port"]):  # yang belum siap dijelaskan use_source
        _prove(sid, s, full)
    use_source(sid)
    try:
        if on:
            warp.sysproxy_on()
        moved = _tun().follow() or on
        if late:
            _prove(sid, s, full)
    except WarpError:
        reg = load()
        reg["active"] = before
        save(reg)
        if on:  # yang sudah sempat pindah dikembalikan juga
            with contextlib.suppress(WarpError):
                warp.sysproxy_on()
        with contextlib.suppress(WarpError):
            _tun().sync()
        raise
    return moved


def upstream_up(s, timeout=4.0):
    """Server tujuan proxy kustom masih menerima sambungan. gost di Mac ini tetap mendengarkan walau tujuannya mati. Nama yang tidak ditemukan bukan bukti:
    gost mencarinya dengan DNS-nya sendiri."""
    if s.get("kind") != "custom" or not s.get("host"):
        return True
    try:
        with socket.create_connection((s["host"].strip("[]"), s["up_port"]), timeout):
            return True
    except socket.gaierror:
        return True
    except OSError:
        return False


def reaches(port, run=None):
    """Satu permintaan kecil sampai ke internet lewat port ini: syarat yang sama dengan layanan root (tun.sh, reach)."""
    for url in _mihomo().TEST_URLS:
        r = (run or _run)(["/usr/bin/curl", "-q", "-s", "-o", "/dev/null", "-m", "8", "-w", "%{http_code}", "--socks5-hostname", f"{HOST}:{int(port)}", url], timeout=12)
        if r.returncode == 0 and r.stdout.strip() == "204":
            return True
    return False


def outside(run=None):
    """Mac ini sendiri, tanpa proxy, sampai ke internet lewat rutenya sekarang?"""
    for url in _mihomo().TEST_URLS:
        r = (run or _run)(["/usr/bin/curl", "-q", "-s", "-o", "/dev/null", "-m", "5", "-w", "%{http_code}", "--noproxy", "*", url], timeout=8)
        if r.returncode == 0 and r.stdout.strip() == "204":
            return True
    return False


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


def differs(ip, direct):
    """Alamat penuh dibandingkan di sini, sebelum disamarkan. None = salah satunya tidak diketahui, jadi tidak ada kesimpulan."""
    try:
        return ipaddress.ip_address(ip) != ipaddress.ip_address(direct)
    except ValueError:
        return None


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


def _tun():
    from labcli import tun

    return tun


def describe(sid, s, info=None, snap=None):
    if sid != "warp" and unsupported(s):
        return {"id": sid, "kind": "old", "port": 0, "alive": False, "running": False, "check": None}
    kind = "warp" if sid == "warp" else s["kind"]
    port = (info or warp_info())["proxy_port"] if sid == "warp" else s["port"]
    if kind == "proxy":
        d = {"id": sid, "kind": kind, "port": port, **_mihomo().describe(sid, s, snap or _mihomo().snapshot())}
    else:
        d = {
            "id": sid,
            "kind": kind,
            "port": port,
            "alive": alive(port) or (sid == "warp" and bool((info or {}).get("full")) and info["state"] == "connected"),
            "running": sid == "warp" or loaded(sid),
        }
    d["check"] = proxystat.read("check", sid) or None
    d["label"] = s.get("label", "") if s else ""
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
    out += [describe(i, {"kind": ""}) for i in load_pending() if i not in reg["sources"]]
    return {"active": active, "sources": out}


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
    """Uji nyata: keluar lewat sumber itu dan bandingkan dengan IP tanpa proxy. IP disamarkan; Tor juga dicek lewat check.torproject.org.
    Selama cakupan Semua aplikasi menyala, permintaan "langsung" pun lewat koneksi, jadi pembandingnya tidak ada dan tidak ada kesimpulan."""
    reg = load()
    port = port_of(sid, reg)
    if not alive(port):
        raise SourceError(f"sumber '{sid}' belum melayani di {HOST}:{port}")
    if not ready(sid, reg, port):
        raise SourceError(f"Tor belum siap (bootstrap {tor_progress()}%); tunggu sampai 100%")
    kind = "warp" if sid == "warp" else reg["sources"][sid]["kind"]
    s = reg["sources"].get(sid, {})
    with ThreadPoolExecutor(3) as ex:  # bersamaan, supaya tetap muat dalam batas waktu panel
        f_ip = ex.submit(egress_ip, port, run, kind == "tor")
        f_direct = ex.submit(run or _run, ["/usr/bin/curl", "-s", "-m", "15", "https://api.ipify.org"], 25)
        f_trace = ex.submit(exit_trace, port, run) if kind != "tor" else None
        ip, is_tor = _exit_or_reason(f_ip, sid, s)
        direct = "" if _tun().active() else f_direct.result().stdout.strip()
        trace = f_trace.result() if f_trace else {"country": "", "ms": None}
    if kind == "proxy" and s.get("count") == 1:
        _mihomo().sweep(sid, only_current=True)  # satu server: tombol Uji yang sama juga memperbarui jeda server itu
    out = {"id": sid, "via": mask_ip(ip), "direct": mask_ip(direct), "different": differs(ip, direct), **trace, "at": int(time.time())}
    if is_tor is not None:
        out["is_tor"] = is_tor
    proxystat.write("check", sid, {k: out[k] for k in ("via", "country", "ms", "at", "different")})
    return out


def _login_stdin(a):
    import sys

    return sys.stdin.readline().rstrip("\n") if a.user else None


def edit_cmd(a):
    """`lab egress edit`: nama, dan bila diminta konfigurasinya. Konfigurasi dulu: bila ditolak, namanya juga tidak berubah."""
    s = need(a.id, load())
    if a.name is not None and a.name.strip():
        check_label(a.name, load(), a.id)
    lines = []
    if a.config_stdin:
        if s["kind"] != "proxy":
            raise SourceError("koneksi ini tidak punya daftar server")
        lines += _mihomo().replace(a.id, _mihomo().read_stdin(), a.tls, a.allow_http)
    elif a.scheme or a.host or a.up_port or a.user or a.no_login:
        if edit_custom(a.id, {"scheme": a.scheme, "host": a.host, "up_port": a.up_port, "user": a.user}, _login_stdin(a), a.no_login):
            lines.append("OK: pengaturan koneksi diganti")
    if a.name is not None:
        rename_source(a.id, a.name)
        lines.append("OK: nama koneksi disimpan")
    print("\n".join(lines) or "OK: tidak ada yang berubah")


def egress_cmd(a):
    import sys

    try:
        if a.pact == "status":
            print(json.dumps(status(), ensure_ascii=False))
        elif a.pact == "add" and a.kind == "proxy":
            print("\n".join(_mihomo().add(a.id, _mihomo().read_stdin(), a.tls, a.allow_http, a.name)))
        elif a.pact in ("servers", "pick", "delay", "refresh", "server"):
            _mihomo().action(a)
        elif a.pact == "add":
            opts = {"host": a.host, "user": a.user, "scheme": a.scheme, "up_port": a.up_port}
            add_source(a.id, a.kind, opts, secret=_login_stdin(a) if a.kind == "custom" else None, name=a.name)
            print(f"OK: sumber '{a.id or a.kind}' terdaftar (belum dijalankan)")
        elif a.pact == "edit":
            edit_cmd(a)
        elif a.pact == "start":
            print("OK:", start_source(a.id))
            if load()["sources"][a.id]["kind"] == "proxy":
                print("\n".join(_mihomo().bring_up(a.id)))
        elif a.pact == "stop":
            print("OK:", stop_source(a.id))
        elif a.pact == "remove":
            print("OK:", remove_source(a.id))
            if active_id() is None:
                print("OK: tidak ada koneksi yang dipilih")
        elif a.pact == "use":
            moved = switch_to(a.id)
            print("OK: sumber aktif =", a.id)
            if moved:
                print("OK: proxy sistem diarahkan ke sumber baru")
        elif a.pact == "test":
            print(json.dumps(test_source(a.id), ensure_ascii=False))
        elif a.pact == "install-tool":
            print("OK:", install_tool(a.kind))
        return 0
    except WarpError as e:
        print("lab:", e, file=sys.stderr)
        return 1
