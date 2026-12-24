"""Cloudflare WARP di Mac mini (status, hidup/mati, mode aman) dan proxy sistem macOS beserta penjaga dan uji IP keluarnya.

Proxy sistem, penjaga, dan uji IP berlaku untuk KONEKSI AKTIF (WARP, Tor, akun, proxy kustom; lihat proxysrc), bukan hanya WARP.

Aturan inti (terbukti 2026-12-04): mode `warp` (terowongan penuh) memutus Tailscale (UDP mati, node offline) sehingga akses jarak jauh
hilang. Mode `proxy` (SOCKS5 127.0.0.1:40000) hanya dipakai aplikasi yang diarahkan ke proxy dan tidak menyentuh rute atau DNS sistem.
Karena itu modul ini MENOLAK mode yang membuat terowongan penuh. Satu-satunya pengecualian: cakupan Semua aplikasi, yang mengecualikan
server Tailscale lebih dulu dan mengembalikan modenya sendiri (warpfull).

Tanpa sudo: `warp-cli` dan `networksetup` berjalan sebagai user ini (anggota grup admin). Tanpa shell dari string.
"""

import contextlib
import json
import os
import plistlib
import re
import socket
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from labcli import launchd
from labcli.core import ENV, HOME, ROOT, active_tlds

APP = "/Applications/Cloudflare WARP.app"
CLI_CANDIDATES = ("/usr/local/bin/warp-cli", "/opt/homebrew/bin/warp-cli", APP + "/Contents/Resources/warp-cli")
PROXY_HOST = "127.0.0.1"
PROXY_PORT = 40000
TRACE_URL = "https://www.cloudflare.com/cdn-cgi/trace"

SAFE_MODES = ("proxy", "doh", "dot")
UNSAFE_REASON = "mode itu membuat terowongan penuh dan memutus Tailscale (akses jarak jauh) di Mac mini ini; pakai 'proxy'"

MACOS_BYPASS = ("*.local", "169.254/16")  # bawaan macOS


def bypass_list():
    """Alamat yang tidak boleh lewat proxy sistem: lokal, LAN, tailnet, dan domain .lab. Tanpa ini Chrome/Safari tidak bisa membuka panel.lab.
    Dibaca saat dipakai: akhiran domain lokal bisa berganti di tengah satu perintah (`lab domain set`)."""
    return (*MACOS_BYPASS, *(f"*.{t}" for t in active_tlds()), "localhost", "127.0.0.1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "*.ts.net")


STATE_DIR = HOME / ".config" / "macminiops"
STATE = STATE_DIR / "warp-sysproxy.json"
LABEL = "com.macminiops.warp-guard"
PLIST = HOME / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG = HOME / "Library" / "Logs" / "macminiops-warp-guard.log"
GUARD_INTERVAL = 15
# Proxy lokal WARP terbukti sering menolak koneksi beberapa detik lalu pulih sendiri (log 2026-12-07: 22:27, 22:58, 23:01, 23:03). Dua cek berjarak 3 dtk
# terlalu sensitif dan mematikan proxy sistem berulang kali. Kini: toleransi GUARD_GRACE dtk gagal terus-menerus, lalu nyala lagi sendiri.
GUARD_GRACE = 45  # detik gagal berturut-turut sebelum proxy sistem dimatikan
GUARD_RESTORE_STABLE = 30  # detik koneksi aktif harus melayani terus sebelum proxy sistem dinyalakan lagi otomatis
GUARD_AUTO_MAX = 12 * 3600  # setelah ini penjaga berhenti mencoba menyalakan lagi


class WarpError(Exception):
    pass


def _run(argv, timeout=20) -> "subprocess.CompletedProcess[str]":
    """Satu pintu menjalankan program (list argumen, tanpa shell). Diganti pada tes."""
    try:
        return subprocess.run(argv, env=ENV, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return subprocess.CompletedProcess(argv, 124, e.stdout or "", "timeout")
    except OSError as e:
        return subprocess.CompletedProcess(argv, 127, "", str(e))


def cli_path():
    for p in CLI_CANDIDATES:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


# ----------------------------------------------------------------- parsing (murni, diuji)


def parse_mode(settings_text):
    """Mode dari keluaran `warp-cli settings`. Kembalikan (mode, mentah). Mode tak dikenal dianggap tidak aman."""
    raw = ""
    for ln in settings_text.splitlines():
        m = re.search(r"\bMode:\s*(.+?)\s*$", ln)
        if m:
            raw = m.group(1)
            break
    if not raw:
        return "unknown", ""
    low = raw.lower()
    if "proxy" in low:
        return "proxy", raw
    if low.startswith("dnsoverhttps"):
        return "doh", raw
    if low.startswith("dnsovertls"):
        return "dot", raw
    if low.startswith("warp") and "dns" in low:
        return "warp+dns", raw
    if low.startswith("warp"):
        return "warp", raw
    if "tunnel" in low:
        return "tunnel_only", raw
    return "unknown", raw


def parse_state(status_text):
    """(state, reason). state: connected | connecting | disconnected | unavailable."""
    t = status_text or ""
    low = t.lower()
    if "unable to connect" in low or ("daemon" in low and "not" in low and "running" in low):
        return "unavailable", ""
    state = "unavailable"
    reason = ""
    for ln in t.splitlines():
        m = re.search(r"Status update:\s*(\w+)", ln)
        if m:
            w = m.group(1).lower()
            state = w if w in ("connected", "connecting", "disconnected") else "unavailable"
        m = re.match(r"\s*Reason:\s*(.+)", ln)
        if m:
            reason = m.group(1).strip()
    return state, reason


def mode_is_safe(mode):
    return mode in SAFE_MODES


def parse_trace(text):
    out = {}
    for ln in (text or "").splitlines():
        if "=" in ln:
            k, v = ln.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def mask_ip(ip):
    """Samarkan alamat untuk ditampilkan: IPv4 a.b.*.*, IPv6 dua grup pertama. Alamat penuh tidak pernah keluar dari modul ini."""
    ip = (ip or "").strip()
    if re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", ip):
        a, b = ip.split(".")[:2]
        return f"{a}.{b}.*.*"
    if ":" in ip:
        g = [x for x in ip.split(":") if x != ""][:2]
        return ":".join(g) + "::*"
    return ""


def parse_socks(text):
    d = {}
    for ln in (text or "").splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            d[k.strip().lower()] = v.strip()
    port = d.get("port", "0")
    return {"enabled": d.get("enabled", "No").lower().startswith("y"), "server": d.get("server", ""), "port": int(port) if port.isdigit() else 0}


def _source_ports():
    """Port semua sumber proxy yang dikenal (WARP + sumber terdaftar). Ringan: tidak memanggil warp-cli."""
    from labcli import proxysrc

    return {PROXY_PORT, *(s["port"] for s in proxysrc.load()["sources"].values())}


# Semua port yang bisa dibagikan panel: WARP 40000, sumber lain dari proxysrc.BASE_PORT.
PANEL_PORTS = range(40000, 40400)


def panel_port(port):
    """Port ini milik panel? Juga benar untuk sumber yang tidak lagi aktif atau sudah dihapus, supaya aplikasi yang masih menunjuk ke sana bisa dikembalikan."""
    return port in PANEL_PORTS or port in _source_ports()


NONE_CHOSEN = "belum ada koneksi yang dipilih; pilih salah satu dulu"


def source_name():
    """Nama koneksi yang dipilih, untuk pesan dan log."""
    from labcli import proxysrc

    reg = proxysrc.load()
    sid = proxysrc.active_id(reg)
    if sid is None:
        return "(tidak ada yang dipilih)"
    if sid == "warp":
        return "Cloudflare WARP"
    return proxysrc.display(sid, reg["sources"][sid])


def not_serving(info):
    """Alasan proxy belum bisa dipakai, dari egress_info()."""
    return f"koneksi {source_name()} belum melayani; sambungkan dulu" if info.get("source", "warp") else NONE_CHOSEN


def active_source(run=None):
    """(id, port) koneksi yang dipilih; (None, None) bila tidak ada."""
    from labcli import proxysrc

    sid = proxysrc.active_id()
    if sid is None:
        return None, None
    return sid, (warp_info(run)["proxy_port"] if sid == "warp" else proxysrc.port_of(sid))


def _port_serving(sid, port, probe=False):
    """Koneksi selain WARP melayani? Port lokal yang terbuka saja belum cukup: server yang dipakai juga harus menjawab. probe=True mengujinya sekarang."""
    from labcli import proxysrc

    s = proxysrc.load()["sources"].get(sid) or {}
    if s.get("kind") == "proxy":
        from labcli import mihomo

        return mihomo.serving(sid, s, probe)
    return proxy_alive(PROXY_HOST, port) and (not probe or proxysrc.upstream_up(s))


def egress_info(run=None):
    """Seperti warp_info() untuk kebutuhan proxy aplikasi: port dan keaktifan SUMBER AKTIF (WARP atau sumber lain)."""
    sid, port = active_source(run)
    if sid is None:
        return {"proxy_port": 0, "proxy_alive": False, "source": None}
    if sid == "warp":
        i = warp_info(run)
        return {"proxy_port": i["proxy_port"], "proxy_alive": i["proxy_alive"] or (i.get("full", False) and i["state"] == "connected"), "source": "warp"}
    return {"proxy_port": port, "proxy_alive": _port_serving(sid, port), "source": sid}


def is_ours(socks):
    return socks["enabled"] and socks["server"] == PROXY_HOST and socks["port"] in _source_ports()


def parse_services(text):
    """Layanan jaringan yang aktif (baris berbintang = dimatikan, baris pertama = keterangan)."""
    out = []
    for ln in (text or "").splitlines()[1:]:
        ln = ln.strip()
        if ln and not ln.startswith("*"):
            out.append(ln)
    return out


def merge_bypass(existing):
    seen, out = set(), []
    for x in [*existing, *bypass_list()]:
        if x and x not in seen:
            seen.add(x)
            out.append(x)
    return out


# ----------------------------------------------------------------- WARP


def _warp(args, timeout=20, run=None):
    run = run or _run
    p = cli_path()
    if not p:
        raise WarpError("warp-cli tidak ditemukan; WARP belum terpasang")
    return run([p, *args], timeout=timeout)


def proxy_alive(host=PROXY_HOST, port=PROXY_PORT, timeout=2.0):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _full_is_ours():
    from labcli import warpfull

    return warpfull.is_on()


def warp_info(run=None):
    run = run or _run
    p = cli_path()
    info: dict[str, Any] = {
        "installed": os.path.isdir(APP) or bool(p),
        "cli": bool(p),
        "registered": False,
        "state": "unavailable",
        "reason": "",
        "mode": "unknown",
        "mode_raw": "",
        "mode_safe": False,
        "proxy_port": PROXY_PORT,
        "proxy_alive": False,
        "full": False,
    }
    if not p:
        return info
    st = run([p, "status"], timeout=10)
    info["state"], info["reason"] = parse_state(st.stdout + st.stderr)
    se = run([p, "settings"], timeout=10)
    info["mode"], info["mode_raw"] = parse_mode(se.stdout)
    info["mode_safe"] = mode_is_safe(info["mode"])
    m = re.search(r"port\s+(\d{2,5})", info["mode_raw"])
    if m:
        info["proxy_port"] = int(m.group(1))
    rg = run([p, "registration", "show"], timeout=10)
    info["registered"] = rg.returncode == 0 and "account type" in rg.stdout.lower()
    info["proxy_alive"] = info["state"] == "connected" and info["mode"] == "proxy" and proxy_alive(port=info["proxy_port"])
    info["full"] = info["mode"] == "warp" and _full_is_ours()  # terowongan penuh yang dipasang cakupan Semua aplikasi
    info["mode_safe"] = info["mode_safe"] or info["full"]
    return info


def warp_connect(run=None):
    run = run or _run
    info = warp_info(run)
    if not info["cli"]:
        raise WarpError("WARP belum terpasang")
    if not info["registered"]:
        raise WarpError("WARP belum terdaftar (buka aplikasi WARP sekali untuk mendaftar)")
    if not info["mode_safe"]:
        raise WarpError(f"mode saat ini '{info['mode_raw'] or info['mode']}' tidak aman: {UNSAFE_REASON}. Jalankan: lab warp mode proxy")
    if _full_is_ours():  # modenya bisa saja diganti lewat aplikasi WARP selama Semua aplikasi menyala
        from labcli import warpfull

        warpfull.up(run)
    r = _warp(["connect"], run=run)
    if r.returncode:
        raise WarpError("warp-cli connect gagal: " + (r.stderr or r.stdout).strip()[-200:])


def _carries_sysproxy(run):
    """Proxy sistem (atau rencana nyala ulang penjaga) bergantung pada WARP? Bila koneksi lain yang aktif, memutus WARP tidak boleh ikut mematikannya."""
    if active_source(run)[0] == "warp":
        return True
    port = warp_info(run)["proxy_port"]
    return any(s["enabled"] and s["port"] == port for s in sysproxy_info(run)["services"])


def warp_disconnect(run=None, state_path=None):
    """Mengembalikan daftar layanan jaringan yang proxy sistemnya ikut dimatikan."""
    run = run or _run
    # Selalu, bukan hanya saat proxy sistem menyala: bila penjaga sudah mematikannya duluan (WARP berhenti melayani), rencana
    # "nyalakan lagi saat WARP pulih" dan catatan last_off tetap harus dibatalkan. Kalau tidak, peringatan tertinggal dan proxy
    # sistem menyala sendiri begitu WARP disambung lagi. sysproxy_off idempoten (tidak ada yang dipulihkan bila sudah mati).
    # Mode ketat: proxy sistem sengaja tetap menunjuk ke WARP yang putus, jadi lalu lintas ditahan dan tidak keluar tanpa proxy.
    restored = sysproxy_off(run, state_path) if _carries_sysproxy(run) and not _holding(run, state_path) else []  # lebih dulu: proxy sistem yang menunjuk ke WARP mati memutus internet
    r = _warp(["disconnect"], run=run)
    if r.returncode:
        raise WarpError("warp-cli disconnect gagal: " + (r.stderr or r.stdout).strip()[-200:])
    return restored


def warp_set_mode(mode, run=None):
    run = run or _run
    if mode not in SAFE_MODES:
        raise WarpError(f"mode '{mode}' ditolak: {UNSAFE_REASON}. Mode yang diizinkan: {', '.join(SAFE_MODES)}")
    before = warp_info(run)
    if not before["cli"]:
        raise WarpError("WARP belum terpasang")
    if before.get("full"):
        from labcli import tun

        raise tun.fail("busy")
    if before["mode"] == "proxy" and mode != "proxy" and sysproxy_info(run)["enabled"] and _carries_sysproxy(run) and not is_strict():
        sysproxy_off(run)  # proxy sistem tidak boleh menunjuk ke proxy yang akan hilang
    r = _warp(["mode", mode], run=run)
    if r.returncode:
        raise WarpError("warp-cli mode gagal: " + (r.stderr or r.stdout).strip()[-200:])
    after = warp_info(run)
    if after["mode"] != mode:
        raise WarpError(f"mode tidak berubah (sekarang '{after['mode']}')")
    if before["state"] == "connected" and after["state"] != "connected":
        _warp(["connect"], run=run)  # mengganti mode memutus; sambungkan lagi seperti semula


# ----------------------------------------------------------------- uji IP keluar


# Kode keluar curl yang lazim saat jaringan atau proxy sedang tersendat, dalam bahasa pengguna.
CURL_REASONS = {
    5: "proxy tidak bisa diselesaikan",
    6: "nama situs tidak ditemukan (DNS)",
    7: "tidak bisa tersambung",
    28: "waktu habis",
    35: "jabat tangan TLS gagal",
    52: "server tidak menjawab",
    56: "sambungan terputus",
    97: "proxy menolak sambungan",
}


def _trace_once(port, run):
    """port = port lokal koneksi yang diuji; None = langsung, tanpa proxy."""
    argv = ["/usr/bin/curl", "-s", "-m", "10"]
    if port:
        argv += ["--socks5-hostname", f"{PROXY_HOST}:{int(port)}"]
    r = run([*argv, TRACE_URL], timeout=14)
    d = parse_trace(r.stdout)
    if d.get("ip"):
        return d, ""
    reason = CURL_REASONS.get(r.returncode) or "tidak ada jawaban"
    return d, f"{reason} (curl {r.returncode})"


RETRY_PAUSE_S = 2
NO_DIRECT = "tidak bisa diukur selama Semua aplikasi menyala"


def _trace(port, run=None, sleep=time.sleep):
    """Satu kali coba ulang setelah jeda singkat: jaringan proxy sesekali tersendat beberapa detik (RTT naik,
    sambungan direset beruntun), jadi coba ulang seketika sering kena gangguan yang sama."""
    run = run or _run
    d, err = _trace_once(port, run)
    if err:
        sleep(RETRY_PAUSE_S)
        d, err = _trace_once(port, run)
    return d, err


def ip_check(run=None):
    """IP yang terlihat dunia luar: langsung vs lewat koneksi aktif. Alamat penuh tidak dikembalikan, hanya yang disamarkan.
    Kedua jalur diperiksa bersamaan supaya coba ulang tetap muat dalam batas waktu panel (45 dtk)."""
    from concurrent.futures import ThreadPoolExecutor

    from labcli import tun

    sid, port = active_source(run)
    covered = tun.active()
    if covered and sid == "warp" and _full_is_ours():
        port = None  # terowongan penuh tidak punya port proxy: jalur biasa Mac ini sudah lewat WARP
    # semua aplikasi lewat koneksi, juga curl ini: IP tanpa proxy tidak bisa diukur
    with ThreadPoolExecutor(2) as ex:
        fd, fv = ex.submit(lambda: ({}, NO_DIRECT)) if covered else ex.submit(_trace, None, run), ex.submit(_trace, port, run) if sid else ex.submit(lambda: ({}, NONE_CHOSEN))
        (direct, derr), (via, verr) = fd.result(), fv.result()
    out = {
        "source": sid,
        "direct": {"ip": mask_ip(direct.get("ip")), "colo": direct.get("colo", ""), "warp": direct.get("warp", ""), "error": derr},
        "proxy": {"ip": mask_ip(via.get("ip")), "colo": via.get("colo", ""), "warp": via.get("warp", ""), "error": verr},
    }
    # WARP melaporkan sendiri apakah lalu lintas benar lewat jaringannya; koneksi lain cukup dibuktikan dari IP yang berbeda.
    out["hidden"] = bool(direct.get("ip") and via.get("ip") and direct["ip"] != via["ip"] and (sid != "warp" or via.get("warp") in ("on", "plus")))
    # Salah satu jalur gagal: tidak bisa dibandingkan. Ini bukan bukti IP bocor, jadi jangan dilaporkan "tidak tersembunyi".
    out["unknown"] = not (direct.get("ip") and via.get("ip"))
    out["at"] = int(time.time())
    if sid and not out["unknown"]:
        _remember_check(sid, via, direct, out["at"])
    return out


def _remember_check(sid, via, direct, at):
    """Hasil Cek IP juga dipakai baris koneksinya, supaya keduanya tidak pernah berbeda pendapat."""
    from labcli import proxysrc, proxystat

    old = proxystat.read("check", sid)
    proxystat.write("check", sid, {**old, "via": mask_ip(via["ip"]), "at": at, "different": proxysrc.differs(via["ip"], direct["ip"])})


# ----------------------------------------------------------------- proxy sistem macOS


def _ns(args, run=None, timeout=15):
    run = run or _run
    return run(["/usr/sbin/networksetup", *args], timeout=timeout)


def enabled_services(run=None):
    return parse_services(_ns(["-listallnetworkservices"], run).stdout)


def network_services(run=None):
    """(yang aktif, semua yang terdaftar). Gagal membaca = galat, bukan "tidak ada layanan": proxy yang masih menyala akan dikira sudah mati."""
    r = _ns(["-listallnetworkservices"], run)
    if r.returncode:
        raise WarpError("daftar layanan jaringan macOS tidak terbaca; tidak ada yang diubah, coba lagi")
    return parse_services(r.stdout), [ln.strip().removeprefix("*") for ln in r.stdout.splitlines()[1:] if ln.strip()]


def service_socks(svc, run=None):
    return parse_socks(_ns(["-getsocksfirewallproxy", svc], run).stdout)


def service_bypass(svc, run=None):
    out = _ns(["-getproxybypassdomains", svc], run).stdout.strip()
    if not out or "aren't any" in out.lower() or out.lower().startswith("there"):
        return []
    return [x.strip() for x in out.splitlines() if x.strip()]


def load_state(path=None):
    p = path or STATE
    try:
        d = json.loads(Path(p).read_text())
        return d if isinstance(d, dict) and isinstance(d.get("services"), dict) else {"services": {}}
    except (OSError, ValueError):
        return {"services": {}}


def save_state(d, path=None):
    p = Path(path or STATE)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".new")
    tmp.write_text(json.dumps(d))
    os.chmod(tmp, 0o600)
    os.replace(tmp, p)


def is_strict(state_path=None):
    return load_state(state_path).get("strict") is True


def _holding(run, state_path=None):
    return is_strict(state_path) and sysproxy_info(run)["enabled"]


def set_strict(on, state_path=None):
    """Mode ketat: koneksi yang mati tidak membuat proxy sistem dimatikan. Hanya pengaturan; proxy sistem sendiri tidak disentuh di sini.
    Dimatikan saat lalu lintas sedang ditahan: penjaga kembali ke perilaku biasa pada pemeriksaan berikutnya."""
    st = load_state(state_path)
    st["strict"] = bool(on)
    if not on:
        st.pop("held", None)
    save_state(st, state_path)


def sysproxy_info(run=None):
    rows = []
    for s in network_services(run)[0]:
        sk = service_socks(s, run)
        rows.append({"service": s, "enabled": is_ours(sk), "server": sk["server"], "port": sk["port"], "foreign": sk["enabled"] and not is_ours(sk)})
    st = load_state()
    auto = (st.get("guard") or {}).get("auto_off")
    lo, held = st.get("last_off"), st.get("held")
    num = lambda v: isinstance(v, (int, float)) and not isinstance(v, bool)  # noqa: E731
    return {
        "last_off": {"off_at": lo["off_at"], "on_at": lo["on_at"] if num(lo.get("on_at")) else None} if isinstance(lo, dict) and num(lo.get("off_at")) else None,
        "enabled": any(r["enabled"] for r in rows),
        "strict": st.get("strict") is True,
        "held": {"at": held["at"]} if isinstance(held, dict) and num(held.get("at")) and any(r["enabled"] for r in rows) else None,
        "services": rows,
        "guard": PLIST.exists(),
        "bypass": list(bypass_list()),
        "auto_off": {"at": auto["at"]} if isinstance(auto, dict) and isinstance(auto.get("at"), (int, float)) else None,
    }


def _set_bypass(svc, items, run):
    if items:
        return _ns(["-setproxybypassdomains", svc, *items], run)
    return _ns(["-setproxybypassdomains", svc, "Empty"], run)


def _original(svc, cur, run):
    """Pengaturan sebelum proxy panel dinyalakan. Proxy panel sendiri bukan pengaturan semula (catatannya hilang, atau layanannya diganti nama
    selagi menyala): dicatat apa adanya, mematikannya justru menyalakannya lagi."""
    bypass = service_bypass(svc, run)
    if not is_ours(cur):
        return {"prev_enabled": cur["enabled"], "prev_server": cur["server"], "prev_port": cur["port"], "prev_bypass": bypass}
    added = set(bypass_list()) - set(MACOS_BYPASS)
    return {"prev_enabled": False, "prev_server": "", "prev_port": 0, "prev_bypass": [x for x in bypass if x not in added]}


def _restore_socks(svc, server, port, enabled, run):
    """Tulis ulang alamat dan port lama (kosong pun), BARU atur menyala/mati. Urutan ini wajib: macOS menyalakan proxy setiap kali
    alamatnya diatur, jadi tanpa langkah terakhir proxy 'kosong' malah menyala."""
    _ns(["-setsocksfirewallproxy", svc, server, str(port)], run)
    _ns(["-setsocksfirewallproxystate", svc, "on" if enabled else "off"], run)


def sysproxy_on(run=None, state_path=None, wait=True, from_guard=False):
    """from_guard=True: dipanggil penjaga sendiri. Agennya jelas sudah termuat, dan memuat ulang (bootout) dari dalam berarti membunuh diri sendiri."""
    run = run or _run
    sid, port = active_source(run)
    if sid is None:
        raise WarpError(NONE_CHOSEN)
    if sid == "warp":
        info = warp_info(run)
        if info["state"] != "connected":
            raise WarpError("WARP belum tersambung; sambungkan dulu (lab warp connect)")
        if info["mode"] != "proxy":
            raise WarpError(f"proxy sistem hanya untuk mode 'proxy' (sekarang '{info['mode']}')")
        if not info["proxy_alive"]:
            raise WarpError(f"proxy WARP belum menjawab di {PROXY_HOST}:{info['proxy_port']}")
    elif not _port_serving(sid, port, probe=not from_guard):
        raise WarpError(f"sumber proxy '{sid}' belum menjawab di {PROXY_HOST}:{port}")
    live = network_services(run)[0]
    if not live:
        raise WarpError("tidak ada layanan jaringan yang aktif di macOS, jadi proxy sistem tidak bisa dinyalakan")
    state = load_state(state_path)
    done, moved = [], []
    try:
        for svc in live:
            cur = service_socks(svc, run)
            if is_ours(cur) and cur["port"] == port and svc in state["services"]:
                continue
            if svc not in state["services"]:
                state["services"][svc] = _original(svc, cur, run)
                save_state(state, state_path)
            if is_ours(cur):
                moved.append((svc, cur["port"]))
            r = _ns(["-setsocksfirewallproxy", svc, PROXY_HOST, str(port)], run)
            if r.returncode:
                raise WarpError(f"gagal mengatur proxy untuk {svc}: {(r.stderr or r.stdout).strip()[-120:]}")
            _ns(["-setsocksfirewallproxystate", svc, "on"], run)
            _set_bypass(svc, merge_bypass(state["services"][svc]["prev_bypass"]), run)
            if not is_ours(service_socks(svc, run)):
                raise WarpError(f"proxy untuk {svc} tidak tercatat setelah diatur")
            done.append(svc)
        state = load_state(state_path)
        stale = [state.pop(k, None) for k in ("guard", "held")]
        if any(x is not None for x in stale):  # dinyalakan (oleh Anda atau penjaga): tidak ada lagi yang menunggu atau ditahan
            save_state(state, state_path)
        if not from_guard:
            install_guard()  # gagal = ikut diurungkan: tanpa penjaga, koneksi yang mati nanti memutus internet tanpa batas waktu
    except WarpError:
        # Yang tadinya sudah lewat koneksi lama dikembalikan ke koneksi lama itu, bukan dimatikan: gagal pindah tidak boleh membuat aplikasi keluar tanpa proxy.
        for svc, old_port in moved:
            _ns(["-setsocksfirewallproxy", svc, PROXY_HOST, str(old_port)], run)
            _ns(["-setsocksfirewallproxystate", svc, "on"], run)
        back = {svc for svc, _ in moved}
        with contextlib.suppress(WarpError):  # alasan yang dilaporkan tetap kegagalan yang pertama
            sysproxy_off(run, state_path, only=[svc for svc in done if svc not in back], keep_guard=True)
        raise
    return done


def sysproxy_off(run=None, state_path=None, only=None, keep_guard=False):
    """Kembalikan proxy sistem persis seperti sebelum dinyalakan (termasuk daftar bypass lama). Idempoten. Yang ternyata masih menyala dilaporkan
    sebagai galat dan catatannya disimpan untuk percobaan berikutnya. Layanan yang dinonaktifkan ikut dikembalikan: proxynya tersimpan di sana.
    keep_guard=True (hanya dari penjaga sendiri): jangan batalkan rencana nyala ulang otomatis dan jangan copot penjaga."""
    run = run or _run
    live, known = network_services(run)
    state = load_state(state_path)
    restored, stuck = [], []
    for svc in known:
        if only is not None and svc not in only:
            continue
        prev = state["services"].get(svc)
        cur = service_socks(svc, run)
        if prev is None and not is_ours(cur):
            continue
        if prev is None or is_ours({"enabled": prev["prev_enabled"], "server": prev["prev_server"], "port": prev["prev_port"]}):
            prev = _original(svc, {**cur, "enabled": True, "server": PROXY_HOST, "port": PROXY_PORT}, run)
        _restore_socks(svc, prev["prev_server"], prev["prev_port"], prev["prev_enabled"] and bool(prev["prev_server"]), run)
        _set_bypass(svc, prev["prev_bypass"], run)
        if svc in live and is_ours(service_socks(svc, run)):
            stuck.append(svc)
            continue
        state["services"].pop(svc, None)
        restored.append(svc)
    if only is None:  # layanan yang sudah dihapus dari macOS: tidak ada lagi yang dikembalikan, dan penjaga tidak perlu menunggunya
        state["services"] = {k: v for k, v in state["services"].items() if k in known}
    if not keep_guard:
        state.pop("guard", None)  # dimatikan sengaja (Anda, putus WARP, copot): batalkan nyala ulang otomatis
        state.pop("last_off", None)
        state.pop("held", None)
    save_state(state, state_path)
    if stuck:
        raise WarpError(f"proxy sistem masih menyala untuk {', '.join(stuck)}; coba lagi, atau matikan di Pengaturan Sistem > Jaringan")
    if not state["services"] and not keep_guard:
        remove_guard()
    return restored


# ----------------------------------------------------------------- penjaga (LaunchAgent)


def guard_plist():
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(ROOT / "server/scripts/lab"), "warp", "guard"],
        "RunAtLoad": True,
        "StartInterval": GUARD_INTERVAL,
        "EnvironmentVariables": {"PATH": ENV["PATH"], "HOME": str(HOME)},
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    }


def _launchctl(*a):
    return subprocess.run(["/bin/launchctl", *a], capture_output=True, text=True, timeout=30)


def install_guard():
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(guard_plist()))
    uid = os.getuid()
    r = launchd.reload_job(_launchctl, f"gui/{uid}", LABEL, PLIST)
    if r.returncode:
        raise WarpError("penjaga proxy gagal dipasang: " + (r.stderr or r.stdout).strip()[-160:])


def remove_guard():
    try:  # berkas dulu: bila dipanggil penjaga sendiri, bootout mematikan proses ini saat itu juga
        PLIST.unlink()
    except OSError:
        pass
    _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")


def _glog(msg):
    print(time.strftime("%F %T"), msg, flush=True)


def guard_once(run=None, state_path=None, now=None):
    """Dipanggil tiap GUARD_INTERVAL dtk oleh LaunchAgent. Proxy sistem menyala tetapi koneksi aktif tidak melayani: tunggu GUARD_GRACE dtk (proxy lokal
    WARP sering menolak sebentar lalu pulih sendiri); bila masih gagal, matikan proxy sistem supaya internet tidak ikut mati dan CATAT di log. Penjaga tetap
    hidup: begitu sumber melayani stabil GUARD_RESTORE_STABLE dtk, proxy sistem dinyalakan lagi (maksimal GUARD_AUTO_MAX dtk). Dimatikan sengaja
    (panel, lab, putus WARP yang sedang dipakai) membatalkan nyala ulang itu. Mode ketat: proxy sistem tidak pernah dimatikan di sini, hanya dicatat
    bahwa lalu lintas ditahan. Hasil: ok | waiting | disabled | held | restored | idle | gave-up."""
    from labcli import proxysrc

    run = run or _run
    now = time.time() if now is None else now

    def serving():
        sid, port = active_source(run)
        if sid is None:  # tidak ada yang dipilih: tidak pernah jatuh ke WARP
            return False
        return warp_info(run)["proxy_alive"] if sid == "warp" else _port_serving(sid, port, probe=True)

    def chosen(st):
        """Pilihan pengguna yang membatalkan hasil pemeriksaan ini bila berubah: koneksinya, layanan yang diatur, dan rencana nyala ulang."""
        return proxysrc.active_id(), st["services"], (st.get("guard") or {}).get("auto_off")

    state = load_state(state_path)
    seen = chosen(state)
    g = state.setdefault("guard", {})

    def check():
        """(melayani, masih berlaku). Memeriksa koneksi yang mati bisa belasan detik; bila selagi itu proxy sistem dimatikan, rencananya dibatalkan,
        atau koneksinya diganti, hasilnya tidak boleh dipakai: putaran berikutnya mulai dari keadaan yang baru."""
        ok = serving()
        return ok, chosen(load_state(state_path)) == seen

    def keep():
        """Hanya catatan milik penjaga yang ditulis; sisanya dibaca ulang, supaya mode ketat yang baru diganti tidak tertimpa salinan lama."""
        nonlocal seen
        st = load_state(state_path)
        if chosen(st) != seen:
            return
        for k in ("guard", "held", "last_off"):
            if state.get(k):
                st[k] = state[k]
            else:
                st.pop(k, None)
        save_state(st, state_path)
        seen = chosen(st)

    def own_change():
        """sysproxy_on dan sysproxy_off yang dipanggil penjaga sendiri juga mengubah catatan layanan; itu bukan pembatalan oleh pengguna."""
        nonlocal seen
        now_there = chosen(load_state(state_path))
        if now_there[2] == seen[2]:
            seen = (seen[0], *now_there[1:])

    if not sysproxy_info(run)["enabled"]:
        if state.pop("held", None) is not None:  # dimatikan lewat Pengaturan Sistem: tidak ada lagi yang ditahan
            keep()
        auto = g.get("auto_off")
        if not isinstance(auto, dict):
            if not state["services"]:
                remove_guard()
            return "idle"
        if active_source(run)[0] is None:  # koneksinya dihapus: tidak ada lagi yang bisa dinyalakan ulang
            state.pop("last_off", None)
            g.clear()
            keep()
            remove_guard()
            return "idle"
        if now - auto.get("at", now) > GUARD_AUTO_MAX:
            g.clear()
            keep()
            _glog("menyerah menyalakan lagi proxy sistem: koneksi %s tidak pulih dalam %d jam" % (source_name(), GUARD_AUTO_MAX // 3600))
            remove_guard()
            return "gave-up"
        ok, valid = check()
        if not valid:
            return "idle"
        if not ok:
            if g.pop("ok_since", None) is not None:
                keep()
            return "waiting"
        g.setdefault("ok_since", now)
        if now - g["ok_since"] < GUARD_RESTORE_STABLE:
            keep()
            return "waiting"
        keep()
        try:
            done = sysproxy_on(run, state_path, from_guard=True)
        except WarpError as e:
            _glog("gagal menyalakan lagi proxy sistem: " + str(e))
            own_change()
            g.pop("ok_since", None)
            keep()
            return "waiting"
        _glog("koneksi %s sudah melayani stabil: proxy sistem dinyalakan lagi otomatis (%s)" % (source_name(), ", ".join(done)))
        return "restored"

    lo = state.get("last_off")
    if isinstance(lo, dict) and isinstance(lo.get("off_at"), (int, float)) and "on_at" not in lo:
        # Menyala lagi (oleh penjaga, panel, atau Pengaturan macOS): catat kapan, supaya lamanya mati terlihat di log dan di panel.
        lo["on_at"] = now
        by_guard = g.pop("auto_off", None) is None
        keep()
        _glog(
            "proxy sistem menyala lagi setelah mati %d menit%s; aplikasi yang sudah terbuka (browser) perlu dimulai ulang agar memakai proxy"
            % (max(0, int(now - lo["off_at"])) // 60, "" if by_guard else " (dinyalakan di luar penjaga)")
        )
    elif g.pop("auto_off", None) is not None:
        keep()
    ok, valid = check()
    if not valid:
        return "idle"
    strict = is_strict(state_path)
    if ok:
        held = state.pop("held", None)
        if held is not None:
            g.pop("fail_since", None)
            keep()
            _glog("koneksi %s menjawab lagi: lalu lintas tidak ditahan lagi" % source_name())
        elif g.pop("fail_since", None) is not None:
            keep()
            _glog("koneksi %s menjawab lagi sebelum batas %d dtk: tidak ada tindakan" % (source_name(), GUARD_GRACE))
        return "ok"
    since = g.get("fail_since")
    if not isinstance(since, (int, float)):
        g["fail_since"] = now
        keep()
        _glog("koneksi %s tidak menjawab; menunggu %d dtk sebelum %s" % (source_name(), GUARD_GRACE, "dicatat ditahan (mode ketat)" if strict else "proxy sistem dimatikan"))
        return "waiting"
    if now - since < GUARD_GRACE:
        return "waiting"
    if strict:
        if not isinstance(state.get("held"), dict):
            state["held"] = {"at": since}
            keep()
            _glog("koneksi %s tidak melayani selama %d dtk: mode ketat menahan lalu lintas, proxy sistem tetap menyala" % (source_name(), int(now - since)))
        return "held"
    before = state.get("last_off")
    g.pop("fail_since", None)
    g["auto_off"] = {"at": now}
    state["last_off"] = {"off_at": now}  # di luar "guard": bertahan setelah menyala lagi, supaya panel bisa bilang kapan dan berapa lama
    keep()
    try:
        sysproxy_off(run, state_path, keep_guard=True)
    except WarpError as e:  # belum mati: jangan mencatat seolah-olah sudah, dan coba lagi pada putaran berikutnya
        _glog("gagal mematikan proxy sistem: " + str(e))
        own_change()
        del g["auto_off"]
        g["fail_since"], state["last_off"] = since, before
        keep()
        return "waiting"
    _glog("koneksi %s tidak melayani selama %d dtk: proxy sistem dimatikan sementara, menyala lagi otomatis saat koneksi itu pulih" % (source_name(), int(now - since)))
    return "disabled"


# ----------------------------------------------------------------- pasang dan hapus (terpandu, password sudo lewat stdin)

BREW_BIN = "/opt/homebrew/bin/brew"
CASK = "cloudflare-warp"
INSTALLER = "/usr/sbin/installer"
PKGUTIL = "/usr/sbin/pkgutil"
SIGNER = re.compile(r"^\s*1\. Developer ID Installer: .*\(68WVV388M8\)$", re.M)  # Team ID Cloudflare; nama berkasnya saja sudah memuat "Cloudflare"
UPDATER = APP + "/Contents/Resources/warp-updater"  # jalur resmi Cloudflare: sama dengan uninstall.sh -f


def is_installed():
    return os.path.isdir(APP) or cli_path() is not None


def _put_package(runner, run):
    """Unduh, periksa, lalu pasang paketnya. Mengembalikan langkah yang selesai."""
    runner.say("Mengunduh paket resmi (Homebrew memeriksa checksum):")
    r = run([BREW_BIN, "fetch", "--cask", CASK], timeout=900)
    if r.returncode:
        raise WarpError("unduhan gagal: " + (r.stderr or r.stdout).strip()[-200:])
    pkg = run([BREW_BIN, "--cache", "--cask", CASK], timeout=30).stdout.strip()
    if not pkg.endswith(".pkg") or not os.path.isfile(pkg) or os.path.getsize(pkg) < 1_000_000:
        raise WarpError("paket hasil unduhan tidak ditemukan atau tidak masuk akal")
    sig = run([PKGUTIL, "--check-signature", pkg], timeout=60)
    if sig.returncode or not SIGNER.search(sig.stdout):
        raise WarpError("tanda tangan paket bukan dari Cloudflare; pemasangan dibatalkan")
    runner.sudo("pasang paket Cloudflare WARP", [INSTALLER, "-pkg", pkg, "-target", "/"])
    return ["unduh", "tanda tangan", "pasang"]


def warp_install(runner, run=None, sleep=time.sleep, tries=30):
    """Pasang WARP. Urutan: unduh paket (Homebrew memeriksa checksum, tanpa sudo) -> periksa tanda tangan -> satu langkah `installer`
    (sudo, password lewat stdin) -> daftar -> mode proxy. TIDAK menyambung: instalasi baru bawaannya terowongan penuh yang memutus Tailscale,
    jadi mode proxy dipasang lebih dulu dan menyambung adalah langkah terpisah."""
    run = run or _run
    there = is_installed()

    def finished():
        if there and warp_info(run)["registered"]:
            raise WarpError("WARP sudah terpasang; hapus dulu bila ingin memasang ulang")

    finished()
    if runner.dry:
        if there:
            runner.say("Rencana: WARP sudah terpasang tetapi belum terdaftar; daftar, lalu atur mode proxy.")
            return ["dry-run"]
        runner.say("Rencana: unduh paket resmi lewat Homebrew (checksum), periksa tanda tangan, pasang dengan installer, daftar, atur mode proxy.")
        runner.sudo("pasang paket Cloudflare WARP", [INSTALLER, "-pkg", "<paket hasil unduhan>", "-target", "/"])
        return ["dry-run"]
    steps = [] if there else _put_package(runner, run)  # pemasangan sebelumnya berhenti sebelum terdaftar: lanjutkan dari sana
    for _ in range(tries):
        p = cli_path()
        if p and parse_state(run([p, "status"], timeout=10).stdout)[0] != "unavailable":
            break
        sleep(2)
    else:
        raise WarpError("WARP terpasang tetapi daemon belum menjawab; coba lagi beberapa saat atau mulai ulang Mac")
    finished()  # baru terbaca sesudah daemonnya menjawab; modenya milik pengguna
    p = cli_path()
    if not warp_info(run)["registered"]:
        r = run([p, "--accept-tos", "registration", "new"], timeout=60)
        if r.returncode:
            raise WarpError("pendaftaran gagal: " + (r.stderr or r.stdout).strip()[-200:])
        steps.append("daftar")
    run([p, "disconnect"], timeout=15)  # jaga-jaga: pastikan tidak ada sambungan penuh sebelum mode diatur
    r = run([p, "mode", "proxy"], timeout=15)
    if r.returncode:
        raise WarpError("gagal mengatur mode proxy: " + (r.stderr or r.stdout).strip()[-200:])
    steps.append("mode proxy")
    return steps


def warp_uninstall(runner, run=None):
    """Hapus WARP lewat jalur resmi Cloudflare. Sama dengan menghapus koneksi lain: ditolak selama proxy sistem menyala lewat WARP,
    dan bila WARP yang dipilih, sesudahnya tidak ada koneksi yang dipilih."""
    from labcli import proxysrc, tun

    run = run or _run
    if not is_installed():
        raise WarpError("WARP tidak terpasang")
    if _carries_sysproxy(run) and sysproxy_info(run)["enabled"]:
        raise WarpError(proxysrc.CARRIES)
    tun.need_free(PROXY_PORT)
    if runner.dry:
        runner.say("Rencana: putuskan WARP, hapus registrasi, lalu jalankan penghapus resmi Cloudflare.")
        runner.sudo("copot WARP (penghapus resmi Cloudflare)", [UPDATER, "--uninstall-teardown"])
        return ["dry-run"]
    steps = []
    p = cli_path()
    if p:
        run([p, "disconnect"], timeout=15)
        run([p, "registration", "delete"], timeout=30)
        steps.append("registrasi")
    if not os.path.isfile(UPDATER):
        raise WarpError("penghapus resmi tidak ditemukan; hapus aplikasi WARP manual dari Applications")
    runner.sudo("copot WARP (penghapus resmi Cloudflare)", [UPDATER, "--uninstall-teardown"])
    steps.append("copot")
    for _ in range(10):
        if not os.path.isdir(APP):
            break
        time.sleep(1)
    if os.path.isdir(APP):
        raise WarpError("penghapus selesai tetapi aplikasi masih ada di Applications; pindahkan manual ke Sampah")
    if proxysrc.active_id() == "warp":
        proxysrc.clear_active()
    return steps


# ----------------------------------------------------------------- status gabungan dan perintah


def status(run=None):
    info = warp_info(run)
    info["sysproxy"] = sysproxy_info(run)  # juga tanpa WARP: proxy sistem bisa memakai koneksi lain
    info["safe_modes"] = list(SAFE_MODES)
    info["proxy_url"] = f"socks5://{PROXY_HOST}:{info['proxy_port']}"
    info["docker_proxy_url"] = f"socks5://host.docker.internal:{info['proxy_port']}"
    return info


def warp_cmd(a):
    from labcli import tun

    try:
        if a.act == "status":
            print(json.dumps(status(), ensure_ascii=False))
        elif a.act == "connect":
            warp_connect()
            print("OK: WARP tersambung")
        elif a.act == "disconnect":
            off = warp_disconnect()
            print("OK: WARP diputus")
            if _holding(None):
                print("PERINGATAN: mode ketat menahan lalu lintas; aplikasi yang memakai proxy sistem kehilangan internet")
            if off:
                print("OK: proxy sistem ikut dimatikan")
        elif a.act == "mode":
            warp_set_mode(a.value)
            print(f"OK: mode WARP = {a.value}")
        elif a.act == "ip":
            print(json.dumps(ip_check(), ensure_ascii=False))
        elif a.act == "sysproxy":
            if a.value == "on":
                print("OK: proxy sistem menyala untuk:", ", ".join(sysproxy_on()))
            elif a.value == "off":
                r = sysproxy_off()
                print("OK: proxy sistem dikembalikan ke semula" + (": " + ", ".join(r) if r else " (tidak ada yang perlu dikembalikan)"))
            else:
                print(json.dumps(sysproxy_info(), ensure_ascii=False))
        elif a.act == "strict":
            if a.value != "status":
                set_strict(a.value == "on")
                tun.sync()
                print("OK: mode ketat menyala" if a.value == "on" else "OK: mode ketat mati")
            else:
                print(json.dumps({"strict": is_strict()}))
        elif a.act == "guard":
            r = guard_once()
            if sys.stdout.isatty():  # LaunchAgent: log hanya berisi kejadian (guard_once menulisnya sendiri), bukan "ok" tiap 15 dtk
                print(r)
        elif a.act == "app":
            from labcli import appproxy

            if a.aact == "status":
                print(json.dumps(appproxy.apps_status(probe=not a.no_probe), ensure_ascii=False))
            else:
                print("OK:", appproxy.app_set(a.app, a.aact == "on"))
        elif a.act in ("install", "uninstall"):
            return _install_cmd(a)
        return 0
    except WarpError as e:
        print("lab:", e, file=sys.stderr)
        return 1


def _install_cmd(a):
    from labcli.firewall import EXIT_BAD_PASSWORD, Runner, check_sudo_password, read_password_stdin

    pw = None
    if getattr(a, "password_stdin", False):
        pw = read_password_stdin()
        if not check_sudo_password(pw):
            print("lab: password sudo salah", file=sys.stderr)
            return EXIT_BAD_PASSWORD
    runner = Runner(dry=getattr(a, "dry_run", False), password=pw)
    try:
        if not runner.dry and pw is None:
            r = subprocess.run(["sudo", "-v"])
            if r.returncode:
                raise WarpError("sudo gagal; jalankan dari terminal Anda sendiri (password diminta SEKALI di sini)")
        steps = warp_install(runner) if a.act == "install" else warp_uninstall(runner)
        if runner.dry:
            print("DRY-RUN: tidak ada yang dijalankan atau diubah.")
        elif a.act == "install":
            print("OK: WARP terpasang dan terdaftar, mode proxy. Belum tersambung. Langkah berikutnya: sambungkan dari panel atau `lab warp connect`;")
            print("    bila macOS meminta persetujuan (Pengaturan Sistem > Umum > Item Login & Ekstensi), setujui di layar Mac mini. Langkah:", ", ".join(steps))
        else:
            print("OK: WARP dicopot. Langkah:", ", ".join(steps))
        return 0
    finally:
        runner.cleanup()
