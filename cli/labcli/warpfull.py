"""WARP sebagai terowongan penuh (TCP dan UDP) untuk cakupan "Semua aplikasi", tanpa memutus Tailscale.

Proxy lokal WARP hanya membawa TCP. Terowongan penuhnya membawa UDP juga, tetapi ikut menahan server pusat dan relay Tailscale, sehingga akses
jarak jauh hilang (terbukti 2026-12-04). Dengan server itu dikecualikan dari WARP, keduanya jalan bersama (terbukti 2026-12-24).

Modul ini hanya berjalan sebagai akun biasa lewat warp-cli. Pagar mode ketat dan batas waktu percobaan tetap milik sisi root (tunroot/tun.sh, link 2).
Yang mengembalikan WARP ke mode Proxy bila panel, browser, atau `lab` mati di tengah jalan adalah penjaga (LaunchAgent, `lab tun guard`).
"""

import contextlib
import ipaddress
import json
import os
import plistlib
import socket
import struct
import subprocess
import sys
import time

from labcli import launchd, warp
from labcli.core import ENV, HOME, ROOT

REC = warp.STATE_DIR / "warp-full.json"
LABEL = "com.macminiops.warp-full"
PLIST = HOME / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG = HOME / "Library" / "Logs" / "macminiops-warp-full.log"
CONTROL = ("controlplane.tailscale.com", "login.tailscale.com", "log.tailscale.com")
# Rentang milik Tailscale untuk server pusat dan lognya (tailscale.com/kb/1082). DNS hanya memberi sebagian alamatnya, bergantian, jadi mengecualikan
# satu per satu membuat WARP menyambung ulang setiap kali jawabannya berubah (terbukti 2026-12-24).
CONTROL_NETS = ("192.200.0.0/24", "199.165.136.0/24", "2606:b740:49::/48", "2606:b740:1::/48")
NEAR = 5  # wilayah relay terdekat yang ikut dikecualikan, selain wilayah yang sedang dipakai
EVERY = 20  # detik antara dua pemeriksaan penjaga
READY_TRIES = 20  # detik
GONE_S = 180  # detik cakupannya boleh tidak memberi kabar sebelum WARP dikembalikan; lebih lama daripada pemulihan sendiri di tun.sh (HANG)
REFRESH_S = 6 * 3600  # daftar server Tailscale bisa berubah
CALM_S = 60  # detik cakupannya harus sudah tenang sebelum daftar diubah karena Tailscale terputus; saat pindah jaringan ia memang putus sebentar
RETRY_S = 300  # Tailscale terputus: daftar disegarkan paling sering sekali dalam waktu ini
STUN = (("stun.cloudflare.com", 3478), ("stun.l.google.com", 19302))


# ------------------------------------------------------------------ catatan


def load():
    try:
        d = json.loads(REC.read_text())
    except (OSError, ValueError):
        d = {}
    return d if isinstance(d, dict) else {}


def save(d):
    warp.save_state(d, REC)


def is_on():
    return load().get("on") is True


# ------------------------------------------------------------------ Tailscale


def _ask(*argv, timeout=8):
    from labcli.tailscale import find_cli

    exe = find_cli()
    if not exe:
        return {}
    try:
        d = json.loads(subprocess.run([exe, *argv], env=ENV, capture_output=True, text=True, timeout=timeout).stdout)
    except (OSError, ValueError, subprocess.SubprocessError):
        return {}
    return d if isinstance(d, dict) else {}


def tailscale_online():
    """None bila Tailscale tidak ada atau sedang dimatikan pemiliknya: tidak ada yang perlu dijaga."""
    st = _ask("status", "--json")
    if st.get("BackendState") != "Running":
        return None
    return (st.get("Self") or {}).get("Online") is True


def _public(text):
    try:
        a = ipaddress.ip_address(text)
    except ValueError:
        return None
    return str(a) if a.is_global and not a.is_multicast else None


def _covered(item, nets):
    """Alamat atau rentang ini sudah termasuk salah satu rentang di nets."""
    a = ipaddress.ip_network(item)
    return any(a.version == n.version and a.subnet_of(n) for n in map(ipaddress.ip_network, nets))


def servers(nearby=True):
    """Alamat server pusat Tailscale serta relay yang dipakai, dan yang terdekat bila diminta. Kosong bila Tailscale tidak ada."""
    regions = _ask("debug", "derp-map").get("Regions") or {}
    if not regions:
        return []
    home = (_ask("status", "--json").get("Self") or {}).get("Relay")
    delay = (_ask("netcheck", "--format=json", timeout=15).get("RegionLatency") or {}) if nearby else {}
    near = sorted((k for k in delay if k in regions), key=lambda k: delay[k])[:NEAR]
    pick = [r for k, r in regions.items() if r.get("RegionCode") == home or k in near] or list(regions.values())
    found = [n.get(k, "") for r in pick for n in r.get("Nodes") or [] for k in ("IPv4", "IPv6")]
    for h in CONTROL:
        with contextlib.suppress(OSError):
            found += [x[4][0] for x in socket.getaddrinfo(h, 443, type=socket.SOCK_STREAM)]
    return [x for x in dict.fromkeys(map(_public, found)) if x and not _covered(x, CONTROL_NETS)] + list(CONTROL_NETS)


# ------------------------------------------------------------------ WARP


def _listed(run=None):
    r = warp._warp(["--no-paginate", "tunnel", "ip", "list"], run=run)
    out = set()
    for word in (r.stdout or "").split():
        with contextlib.suppress(ValueError):
            out.add(str(ipaddress.ip_network(word, strict=False)))
    return out


def exclude(run=None, renew=False):
    """Kecualikan server Tailscale dari WARP. Daftarnya hanya bertambah, tidak pernah dihapus di sini: saat jaringan hilang, nama server pusat tidak
    terjawab dan daftar barunya tampak pendek (terbukti 2026-12-24: 60 alamat terhapus dan Tailscale terputus lima menit).

    Tiap alamat yang ditambah membuat WARP menyambung ulang (terbukti 2026-12-24: 30 perubahan setiap kali pindah koneksi), dan urutan
    relay terdekat selalu sedikit berubah. Jadi yang terdekat hanya dicari sekali, lalu dicari lagi bila Tailscale terputus (renew)."""
    d = load()
    mine = set(d.get("added") or [])
    want = servers(nearby=renew or not mine)
    if not want:
        return 0
    have = _listed(run)
    new = [x for x in want if not _covered(x, have)]
    for x in new:
        if warp._warp(["tunnel", "ip", "add-range" if "/" in x else "add", x], run=run).returncode == 0:
            mine.add(x)
    save({**load(), "added": sorted(mine), "listed_at": int(time.time())})
    return len(new)


def _mode(mode, run=None, connect=True):
    now = warp.warp_info(run)
    if now["mode"] != mode:
        r = warp._warp(["mode", mode], run=run)
        if r.returncode:
            raise warp.WarpError("warp-cli mode gagal: " + (r.stderr or r.stdout).strip()[-200:])
        now = warp.warp_info(run)
        if now["mode"] != mode:
            raise warp.WarpError(f"mode tidak berubah (sekarang '{now['mode']}')")
    if connect and now["state"] == "disconnected":
        warp._warp(["connect"], run=run)


def begin(run=None):
    """Sebelum rutenya pindah: pengecualian, catatan, dan penjaga harus sudah ada."""
    exclude(run)
    save({**load(), "on": True, "at": int(time.time()), "gone": None})
    install_guard()


def up(run=None):
    _mode("warp", run)


def restore(run=None, from_guard=False):
    """Kembali ke mode Proxy. Aman dipanggil kapan saja; tidak menyentuh WARP bila terowongan penuhnya bukan dari sini."""
    d = load()
    if d.get("on") is not True:
        return False
    wanted = bool(warp.cli_path()) and warp.warp_info(run)["state"] in ("connected", "connecting")  # yang sengaja diputus tidak disambungkan
    if warp.cli_path():
        _mode("proxy", run, wanted)
    save({**d, "on": False, "gone": None})
    for i in range(READY_TRIES if wanted else 0):  # port proxynya baru dibuka sesudah WARP tersambung lagi; yang memanggil bisa langsung membutuhkannya
        now = warp.warp_info(run)
        if now["proxy_alive"]:
            break
        if now["state"] == "disconnected" and i % 5 == 4:  # sekejap terputus saat ganti mode itu wajar; yang menetap disambungkan lagi
            warp._warp(["connect"], run=run)
        time.sleep(1)
    remove_guard(from_guard)
    return True


def wait_tailscale(tries=20, sleep=time.sleep):
    for i in range(tries):
        if tailscale_online() is not False:
            return True
        if i < tries - 1:
            sleep(2)
    return False


# ------------------------------------------------------------------ penjaga


def guard_plist():
    return {
        "Label": LABEL,
        "ProgramArguments": [sys.executable, str(ROOT / "server/scripts/lab"), "tun", "guard"],
        "RunAtLoad": True,
        "StartInterval": EVERY,
        "EnvironmentVariables": {"PATH": ENV["PATH"], "HOME": str(HOME)},
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    }


def install_guard():
    PLIST.parent.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    PLIST.write_bytes(plistlib.dumps(guard_plist()))
    r = launchd.reload_job(warp._launchctl, f"gui/{os.getuid()}", LABEL, PLIST)
    if r.returncode:
        raise warp.WarpError("penjaga WARP gagal dipasang: " + (r.stderr or r.stdout).strip()[-160:])


def remove_guard(from_guard=False):
    with contextlib.suppress(OSError):  # berkas dulu: bootout dari dalam penjaga mematikan proses ini saat itu juga
        PLIST.unlink()
    warp._launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")


def guard_once(run=None, now=None):
    """idle | ok | waiting | refreshed | restored. WARP tidak boleh tertinggal sebagai terowongan penuh sesudah cakupannya mati."""
    from labcli import tun

    now = time.time() if now is None else now
    d = load()
    if d.get("on") is not True:
        remove_guard(True)
        return "idle"
    st = tun.raw_status()
    held = bool(st) and st["link"] == 2 and st["state"] in (*tun.ACTIVE, "waiting") and now - st["beat"] <= GONE_S
    if not held and tun.setting_up():  # sebentar lagi menyala lagi; yang menyiapkannya sendiri mengembalikan WARP bila gagal
        return "waiting"
    if not held:
        gone = d.get("gone")
        if not isinstance(gone, (int, float)):
            # Mati dengan jelas (waktu percobaan habis, dimatikan, gagal) tidak perlu ditunggu; yang baru dimulai belum sempat memberi kabar.
            ended = bool(st) and st["state"] in ("off", "failed") and st["since"] >= d.get("at", 0)
            if not ended:
                save({**d, "gone": now})
                return "waiting"
        elif now - gone < GONE_S:
            return "waiting"
        warp._glog("Semua aplikasi tidak lagi menyala: WARP dikembalikan ke mode Proxy")
        restore(run, from_guard=True)
        return "restored"
    if d.get("gone") is not None:
        d = {**d, "gone": None}
        save(d)
    age = now - (d.get("listed_at") or 0)
    calm = st["state"] == "on" and now - st["since"] >= CALM_S
    lost = calm and age > RETRY_S and tailscale_online() is False
    if lost or age > REFRESH_S:
        n = exclude(run, renew=lost)
        save({**load(), "listed_at": int(now)})
        if n:
            warp._glog(f"{n} alamat server Tailscale baru dikecualikan dari WARP")
        return "refreshed"
    return "ok"


# ------------------------------------------------------------------ UDP


def _stun(port, host, dport, timeout):
    """Satu permintaan STUN lewat SOCKS5 di 127.0.0.1:port. Tujuannya alamat IP, seperti yang dikirim aplikasi: sebagian server VPN membalas
    tujuan bernama dengan nama, dan mihomo membuang balasan seperti itu."""
    ip = socket.gethostbyname(host)
    with socket.create_connection((warp.PROXY_HOST, port), timeout) as t, socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as u:
        t.settimeout(timeout)
        t.sendall(b"\x05\x01\x00")
        if t.recv(2) != b"\x05\x00":
            return False
        t.sendall(b"\x05\x03\x00\x01" + bytes(6))
        r = t.recv(64)
        if len(r) < 10 or r[1] != 0 or r[3] != 1:
            return False
        mark = os.urandom(12)
        u.settimeout(timeout)
        u.sendto(b"\x00\x00\x00\x01" + socket.inet_aton(ip) + struct.pack("!H", dport) + struct.pack("!HHI", 1, 0, 0x2112A442) + mark, (warp.PROXY_HOST, struct.unpack("!H", r[8:10])[0]))
        return mark in u.recv(2048)


def carries_udp(port, timeout=4):
    """Koneksi di port ini benar-benar membawa UDP pulang pergi? Janji di konfigurasi tidak cukup: servernya bisa menolak."""
    for _ in range(2):
        for host, dport in STUN:
            try:
                if _stun(port, host, dport, timeout):
                    return True
            except OSError:
                continue
    return False
