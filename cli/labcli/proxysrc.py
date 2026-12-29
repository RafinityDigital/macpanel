"""Proxy sources: WARP, Tor, a custom proxy, and Trojan/VLESS/VMess/SS/Hysteria2 accounts or a subscription (see mihomo.py).
Each source provides just ONE local port on 127.0.0.1.

The "active source" only decides which port the macOS system proxy and the proxy of Docker apps use; nothing else cares what the source is.
The id of a source is fixed (its port, LaunchAgent, and selection depend on it); only its display name (`label`) can be changed.

Security:
- All listeners bind to 127.0.0.1. Docker containers reach them through host.docker.internal.
- The login of a custom proxy never gets into process arguments or a container: it is stored in a 0600 file and used by the local forwarder (gost).
- All values are validated with fullmatch, and no command is built as a shell string.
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
from labcli.core import HOME, PROG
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
BASE_PORT = {"tor": 40010, "custom": 40200, "proxy": 40300}  # the same range as warp.PANEL_PORTS
ADDED = ("tor", "custom", "proxy")  # other kinds in the registry = leftovers of an old version: shown, never started, can only be removed
KINDS = ("warp", *ADDED)
ID_RE = re.compile(r"[a-z][a-z0-9-]{1,19}")
HOST_RE = re.compile(r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?){0,8}")
CRED_RE = re.compile(r"[\x21-\x7e]{1,128}")  # no spaces or control characters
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
    """Same mask on all cards (warp.mask_ip): IPv4 a.b.*.*, IPv6 first two groups. (The old form, first 6 + last 4 characters, showed short IPs in full.)"""
    return _mask(ip) or "(kosong)"


# ------------------------------------------------------------------ registry


def load():
    """active: the id of the selected source, or None = deliberately none selected. An old registry without this field means "warp"."""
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
    """Ids of VPS setups that an old version did not finish. Only to be shown and discarded."""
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
    """The file is created with mode 0600 from the start, not opened up first and tightened afterwards."""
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


# ------------------------------------------------------------------ building the configuration (pure)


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
        # A network that blocks DoH must not take the connection down: gost cannot fall back to macOS DNS, so plain DNS comes last.
        # Without a timeout, a silent DoH server holds up every connection for more than 15 seconds (measured on 2026-12-24).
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
    """A connection from an old version does not resolve its server name by itself yet (or not completely): rewrite it and start it again before macOS DNS is
    moved into it."""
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
    """Latest Tor bootstrap percentage from the notice log (0 if none yet). The Tor port opens before the circuit is ready, so `alive` alone is not enough."""
    try:
        txt = (log or LOGDIR / "proxy-tor-notice.log").read_text(errors="replace")
    except OSError:
        return 0
    hits = re.findall(r"Bootstrapped (\d{1,3})%", txt)
    return min(100, int(hits[-1])) if hits else 0


def ready(sid, reg=None, port=None):
    """Ready for use: the listener answers, and for Tor the bootstrap is at 100% as well."""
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


# ------------------------------------------------------------------ operations


def need_bin(path, formula):
    if not os.access(path, os.X_OK):
        raise SourceError(f"{formula} belum terpasang (brew install {formula})")


def check_new_id(sid, kind, reg):
    """An id for a new source: valid, not reserved for another kind, and not in use yet."""
    if sid in KINDS and sid != kind:
        raise SourceError("id itu dicadangkan")
    if not ID_RE.fullmatch(sid):
        raise SourceError("id: huruf kecil, angka, '-', 2-20 karakter, diawali huruf")
    if sid in reg["sources"]:
        raise SourceError(f"sumber '{sid}' sudah ada")
    return sid


def display(sid, s):
    """The name the user reads; the id only when it has not been given a name."""
    return s.get("label") or ("Tor" if s.get("kind") == "tor" else sid)


def check_label(v, reg, sid=None):
    """Display name: free text, but one line, short, not used by another connection, and not resembling a link or a secret."""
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
    """Register a source (not started yet). Returns the record of the source."""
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
    """Only the display name. Empty = back to the id."""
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
    """The record of a source that is still supported, or an error with the reason."""
    s = reg["sources"].get(sid)
    if not s:
        raise SourceError(f"sumber '{sid}' tidak ada")
    if unsupported(s):
        raise SourceError(UNSUPPORTED)
    return s


TRIAL = "0uji"  # not a valid id, so it cannot clash with any connection


def kept(why):
    return SourceError(f"perubahan dibatalkan, pengaturan lama tetap dipakai: {why}")


def _spawn(argv):
    return subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


def _try_custom(rec, password, port, run=None, spawn=None, sleep=time.sleep):
    """Run a temporary forwarder on another port and try to go out through the new settings. The old one is not touched."""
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
    """Change a custom proxy. Fields that are not given stay the same. It is tested first; on failure the old one keeps running."""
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
            raise SourceError("alamat proxy diganti; isi lagi user dan password-nya, atau hapus login-nya")  # the old login is not sent to the new address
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
    if active_id() == sid:  # the new proxy does not necessarily carry UDP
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
        raise SourceError("WARP dijalankan lewat `macpanel warp connect`")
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
        raise SourceError("WARP diputus lewat `macpanel warp disconnect`")
    reg = load()
    s = reg["sources"].get(sid)
    if not s:
        raise SourceError(f"sumber '{sid}' tidak ada")
    if _under_sysproxy(sid, reg) or _tun().uses(s["port"]):
        raise SourceError(IN_USE)
    if s["kind"] == "proxy":
        _mihomo().stop(sid)
        return "dihentikan"
    bootout(sid, run, remove_plist=True)  # a plist left behind (RunAtLoad) would start it again at the next login; start writes it anew
    return "dihentikan"


CARRIES = "proxy sistem masih menyala lewat koneksi ini; matikan proxy sistem dulu, baru hapus koneksinya"
NO_WAY = "koneksi ini sedang tidak sampai ke internet, jadi koneksi lama tetap dipakai"
IN_USE = "koneksi ini sedang dipakai; matikan proxy atau pilih koneksi lain dulu, baru hentikan"


def sysproxy_rows():
    from labcli import warp

    return warp.sysproxy_info()["services"]


def _under_sysproxy(sid, reg):
    """The system proxy is on and goes through this connection. Stopping or removing it would make apps suddenly go out without a proxy."""
    return any(r["enabled"] and (reg.get("active") == sid or r["port"] == reg["sources"][sid]["port"]) for r in sysproxy_rows())


def clear_active():
    """No connection is selected. The guard's plan to turn the system proxy back on is canceled too, so that it does not come back on without a connection."""
    from labcli import warp

    reg = load()
    reg["active"] = None
    save(reg)
    warp.sysproxy_off()


def remove_source(sid, run=None):
    """Remove a source, also the selected one (then nothing is selected). Refused while the system proxy or the All apps coverage uses it: apps must not
    suddenly go out without a proxy."""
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
    """Make it the active one. Condition: the listener of that source really answers."""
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
    """The id of the selected connection, or None. An id whose source no longer exists also means None, not a fallback to WARP."""
    reg = reg or load()
    sid = reg.get("active", "warp")
    return sid if sid == "warp" or (sid in reg["sources"] and not unsupported(reg["sources"][sid])) else None


def _prove(sid, s, full):
    """Tested now, before any traffic moves: the recorded test of a connection that is not in use can be stale, and the forwarder on this Mac keeps listening
    even when its destination is dead."""
    from labcli import warp

    if warp._port_serving(sid, s["port"], probe=True) and (not full or reaches(s["port"])):
        return
    if s["kind"] != "proxy":
        raise SourceError(NO_WAY)
    why = _mihomo().explain(sid, s)
    if why:
        raise SourceError(f"koneksi belum tersambung: {why}")


def switch_to(sid):
    """Select a connection; what is on (system proxy or All apps) moves along. On failure, the selection and the traffic stay on the old connection."""
    from labcli import warp

    reg = load()
    before, s = reg["active"], reg["sources"].get(sid)
    on, full = warp.sysproxy_info()["enabled"], _tun().carrying()
    portless = full and sid == "warp"  # its full tunnel has no proxy port: the system proxy is turned off once all apps have moved (tun.sync), not pointed there
    # A test that the old connection also holds back proves nothing: even a healthy connection would fail. This one is tested once its server has a route.
    late = bool(s) and sid != before and full and _tun().in_the_way()
    if s and sid != before and (on or full) and not late and ready(sid, reg, s["port"]):  # use_source explains one that is not ready yet
        _prove(sid, s, full)
    use_source(sid)
    try:
        if on and not portless:
            warp.sysproxy_on()
        moved = _tun().follow() or on
        if late:
            _prove(sid, s, full)
    except WarpError:
        reg = load()
        reg["active"] = before
        save(reg)
        if on:  # anything that had already moved is moved back too
            with contextlib.suppress(WarpError):
                warp.sysproxy_on()
        with contextlib.suppress(WarpError):
            _tun().sync()
        raise
    return moved


def upstream_up(s, timeout=4.0):
    """The destination server of a custom proxy still accepts connections. gost on this Mac keeps listening even when its destination is dead. A name that is
    not found proves nothing: gost looks it up with its own DNS."""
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
    """One small request reaches the internet through this port: the same condition as the root service uses (tun.sh, reach)."""
    for url in _mihomo().TEST_URLS:
        r = (run or _run)(["/usr/bin/curl", "-q", "-s", "-o", "/dev/null", "-m", "8", "-w", "%{http_code}", "--socks5-hostname", f"{HOST}:{int(port)}", url], timeout=12)
        if r.returncode == 0 and r.stdout.strip() == "204":
            return True
    return False


def outside(run=None):
    """Does this Mac itself, without a proxy, reach the internet over its current route?"""
    for url in _mihomo().TEST_URLS:
        r = (run or _run)(["/usr/bin/curl", "-q", "-s", "-o", "/dev/null", "-m", "5", "-w", "%{http_code}", "--noproxy", "*", url], timeout=8)
        if r.returncode == 0 and r.stdout.strip() == "204":
            return True
    return False


def egress_ip(port, run=None, tor=False):
    """The exit IP through the proxy. Returned IN FULL to the caller; show it only after mask_ip."""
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
    """The full addresses are compared here, before they are masked. None = one of them is unknown, so there is no conclusion."""
    try:
        return ipaddress.ip_address(ip) != ipaddress.ip_address(direct)
    except ValueError:
        return None


def exit_trace(port, run=None):
    """Country of the exit IP and the delay of one request over a connection that is already open (Mac -> source -> Cloudflare -> back)."""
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
        d |= {"scheme": s["scheme"], "host": s["host"], "up_port": s["up_port"], "login": bool(s["user"])}  # the password is NEVER returned
    elif kind == "tor":
        d["installed"] = os.access(TOR_BIN, os.X_OK)
        d["progress"] = tor_progress() if d["running"] else 0
    if kind == "custom":
        d["installed"] = os.access(GOST_BIN, os.X_OK)
    return d


def status(info=None):
    info = info or warp_info()
    reg = load()
    has_warp = bool(info.get("installed", True))  # WARP is just an ordinary connection: shown when it is installed
    active = active_id(reg)
    if active == "warp" and not has_warp:
        active = None
    snap = _mihomo().snapshot() if any(s["kind"] == "proxy" for s in reg["sources"].values()) else None
    out = ([describe("warp", None, info)] if has_warp else []) + [describe(i, s, info, snap) for i, s in sorted(reg["sources"].items())]
    out += [describe(i, {"kind": ""}) for i in load_pending() if i not in reg["sources"]]
    return {"active": active, "sources": out}


def install_tool(kind, run=None):
    """brew install tor / gost / mihomo (official Homebrew formulas, no sudo)."""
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
    """Result of the exit IP test. For accounts through mihomo, a failure is explained and the reason is also stored for the card."""
    try:
        return f_ip.result()
    except (SourceError, subprocess.TimeoutExpired):
        why = _mihomo().explain(sid, s) if s.get("kind") == "proxy" else ""
        if why:
            raise SourceError(f"koneksi belum tersambung: {why}") from None
        raise


def test_source(sid, run=None):
    """A real test: go out through that source and compare with the IP without a proxy. IPs are masked; Tor is also checked through check.torproject.org.
    While the All apps coverage is on, even the "direct" request goes through the connection, so there is nothing to compare with and no conclusion."""
    reg = load()
    port = port_of(sid, reg)
    if not alive(port):
        raise SourceError(f"sumber '{sid}' belum melayani di {HOST}:{port}")
    if not ready(sid, reg, port):
        raise SourceError(f"Tor belum siap (bootstrap {tor_progress()}%); tunggu sampai 100%")
    kind = "warp" if sid == "warp" else reg["sources"][sid]["kind"]
    s = reg["sources"].get(sid, {})
    with ThreadPoolExecutor(3) as ex:  # at the same time, so that it still fits in the panel's time limit
        f_ip = ex.submit(egress_ip, port, run, kind == "tor")
        f_direct = ex.submit(run or _run, ["/usr/bin/curl", "-s", "-m", "15", "https://api.ipify.org"], 25)
        f_trace = ex.submit(exit_trace, port, run) if kind != "tor" else None
        ip, is_tor = _exit_or_reason(f_ip, sid, s)
        direct = "" if _tun().active() else f_direct.result().stdout.strip()
        trace = f_trace.result() if f_trace else {"country": "", "ms": None}
    if kind == "proxy" and s.get("count") == 1:
        _mihomo().sweep(sid, only_current=True)  # one server: the same Test button also refreshes the delay of that server
    out = {"id": sid, "via": mask_ip(ip), "direct": mask_ip(direct), "different": differs(ip, direct), **trace, "at": int(time.time())}
    if is_tor is not None:
        out["is_tor"] = is_tor
    proxystat.write("check", sid, {k: out[k] for k in ("via", "country", "ms", "at", "different")})
    return out


def _login_stdin(a):
    import sys

    return sys.stdin.readline().rstrip("\n") if a.user else None


def edit_cmd(a):
    """`macpanel egress edit`: the name, and on request the configuration. The configuration goes first: if it is refused, the name does not change either."""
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
        print(f"{PROG}:", e, file=sys.stderr)
        return 1
