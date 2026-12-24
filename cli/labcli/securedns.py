"""DNS terenkripsi (DoH) untuk Mac mini: jalur DNS biasa (port 53) bisa dicegat dan dialihkan operator jaringan.

Terukur 2026-12-05: pertanyaan ke 1.1.1.1:53 dijawab oleh resolver ISP (whoami.akamai.net melaporkan alamat ISP), sedangkan lewat DoH
yang terlihat adalah jaringan Cloudflare. Proxy WARP mode `proxy` menyelesaikan nama lewat resolver sistem, jadi nama situs ikut
dicegat. Rantai yang dipasang modul ini:

    resolver sistem macOS -> dnsmasq 127.0.0.1:53 (sudah ada, melayani *.lab) -> dnscrypt-proxy 127.0.0.1:5053 -> DoH

Hanya SATU langkah yang butuh sudo (mulai ulang dnsmasq, daemon sistem); password lewat stdin. Mengganti dan mengembalikan DNS
sistem lewat `networksetup` tidak butuh sudo. Penjaga (LaunchAgent) mengembalikan DNS sistem bila rantai berhenti menjawab,
supaya internet tidak mati hanya karena layanan ini rusak.
"""

import base64
import json
import os
import plistlib
import re
import socket
import struct
import subprocess
import sys
import time
from pathlib import Path

from labcli import launchd
from labcli.core import ENV, HOME, ROOT, tld


class DohError(Exception):
    pass


# penyedia: (IP, host, path). Tidak ada daftar yang diunduh: stamp dibuat dari tiga nilai ini.
PROVIDERS = {
    "cloudflare": ("1.1.1.1", "cloudflare-dns.com", "/dns-query"),
    "quad9": ("9.9.9.9", "dns.quad9.net", "/dns-query"),
    "google": ("8.8.8.8", "dns.google", "/dns-query"),
}

BREW_BIN = "/opt/homebrew/bin/brew"
BINARY = "/opt/homebrew/opt/dnscrypt-proxy/sbin/dnscrypt-proxy"
DNSMASQ_LABEL = "system/sh.brew.dnsmasq"
SNIPPET = Path("/opt/homebrew/etc/dnsmasq.d/macminiops-doh.conf")
LISTEN_HOST = "127.0.0.1"
UPSTREAM_PORT = 5053
SYSTEM_PORT = 53
LOCAL_CHECK_NAME = f"doh-check.{tld()}"  # semua *.<akhiran> dijawab dnsmasq lewat address=/<akhiran>/...
WHOAMI = "whoami.akamai.net"

DIR = HOME / ".config" / "macminiops" / "doh"
TOML = DIR / "dnscrypt-proxy.toml"
STATE = DIR / "state.json"
LABEL = "com.macminiops.doh"
GUARD_LABEL = "com.macminiops.doh-guard"
GRACE = 45  # detik rantai boleh diam sebelum DNS biasa dipakai sementara
AGENTS = HOME / "Library" / "LaunchAgents"
LOG = HOME / "Library" / "Logs" / "macminiops-doh.log"
GUARD_INTERVAL = 15
SVC_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._()/-]{0,59}$")
IP_RE = re.compile(r"^\d{1,3}(\.\d{1,3}){3}$")


def _run(argv, timeout=30) -> "subprocess.CompletedProcess[str]":
    """Satu pintu menjalankan program (list argumen, tanpa shell). Diganti pada tes."""
    try:
        return subprocess.run(argv, env=ENV, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return subprocess.CompletedProcess(argv, 124, e.stdout or "", "timeout")
    except OSError as e:
        return subprocess.CompletedProcess(argv, 127, "", str(e))


# ----------------------------------------------------------------- paket DNS minimal (tanpa dig)


def build_query(name, ident, qtype=1):
    q = b"".join(bytes([len(p)]) + p.encode("ascii") for p in name.strip(".").split("."))
    return struct.pack(">HHHHHH", ident, 0x0100, 1, 0, 0, 0) + q + b"\x00" + struct.pack(">HH", qtype, 1)


def _skip_name(d, i):
    while i < len(d):
        n = d[i]
        if n == 0:
            return i + 1
        if n & 0xC0 == 0xC0:
            return i + 2
        i += 1 + n
    raise ValueError("nama terpotong")


def parse_a(data, ident):
    """Alamat A dari jawaban DNS, atau None bila paket rusak/bukan jawaban sukses untuk query ini."""
    try:
        if len(data) < 12:
            return None
        rid, flags, qd, an, _, _ = struct.unpack(">HHHHHH", data[:12])
        if rid != ident or not flags & 0x8000 or flags & 0x000F:
            return None
        i = 12
        for _ in range(qd):
            i = _skip_name(data, i) + 4
        out = []
        for _ in range(an):
            i = _skip_name(data, i)
            typ, _, _, rdlen = struct.unpack(">HHIH", data[i : i + 10])
            i += 10
            if i + rdlen > len(data):
                return None  # data alamat terpotong: jangan menebak
            if typ == 1 and rdlen == 4:
                out.append(".".join(str(b) for b in data[i : i + 4]))
            i += rdlen
        return out
    except (ValueError, struct.error, IndexError):
        return None


def query_a(host, port, name, timeout=2.5):
    """Satu pertanyaan A lewat UDP. None bila tidak ada jawaban sah; daftar (mungkin kosong) bila ada."""
    ident = int.from_bytes(os.urandom(2), "big")
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.settimeout(timeout)
    try:
        s.sendto(build_query(name, ident), (host, port))
        data, _ = s.recvfrom(2048)
        return parse_a(data, ident)
    except OSError:
        return None
    finally:
        s.close()


def make_stamp(ip, host, path):
    def lp(b):
        return bytes([len(b)]) + b

    raw = b"\x02" + struct.pack("<Q", 0) + lp(ip.encode()) + b"\x00" + lp(host.encode()) + lp(path.encode())
    return "sdns://" + base64.urlsafe_b64encode(raw).decode().rstrip("=")


def render_toml(provider):
    ip, host, path = PROVIDERS[provider]
    return (
        f"listen_addresses = ['{LISTEN_HOST}:{UPSTREAM_PORT}']\n"
        "server_names = ['doh']\n"
        "ipv6_servers = false\n"
        "dnscrypt_servers = false\n"
        "doh_servers = true\n"
        "require_dnssec = false\n"
        "require_nolog = false\n"
        "require_nofilter = false\n"
        "cache = true\n"
        "cache_size = 4096\n"
        f"bootstrap_resolvers = ['{ip}:53']\n"
        "ignore_system_dns = true\n"
        "[static.doh]\n"
        f"stamp = '{make_stamp(ip, host, path)}'\n"
    )


def render_snippet(provider="cloudflare"):
    """DoH lokal lebih dulu (strict-order); bila tidak menjawab, jatuh ke DNS biasa penyedia yang sama. Tanpa cadangan ini, reboot sebelum login
    (agen dnscrypt-proxy belum jalan) mematikan DNS sistem dan Tailscale bisa gagal tersambung, padahal akses jarak jauh bergantung padanya."""
    return (
        "# dikelola lab doh: nama selain .lab diteruskan ke dnscrypt-proxy lokal (DoH)\n"
        "strict-order\n"
        f"server={LISTEN_HOST}#{UPSTREAM_PORT}\n"
        "# cadangan tidak terenkripsi, hanya dipakai bila DoH lokal tidak menjawab (mis. setelah reboot sebelum login)\n"
        f"server={PROVIDERS[provider][0]}\n"
    )


# ----------------------------------------------------------------- state


def load_state(path=None):
    p = path or STATE
    try:
        d = json.loads(Path(p).read_text())
    except (OSError, ValueError):
        d = {}
    d.setdefault("enabled", False)
    d.setdefault("provider", "")
    d.setdefault("services", {})
    return d


def save_state(d, path=None):
    p = Path(path or STATE)
    p.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(p.parent, 0o700)
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=1))
    os.chmod(tmp, 0o600)
    tmp.replace(p)


# ----------------------------------------------------------------- DNS sistem (networksetup, tanpa sudo)


def list_services(run=None):
    run = run or _run
    r = run(["/usr/sbin/networksetup", "-listallnetworkservices"], timeout=15)
    out = []
    for ln in r.stdout.splitlines()[1:]:  # baris pertama = catatan
        ln = ln.strip()
        if ln and not ln.startswith("*") and SVC_RE.match(ln):
            out.append(ln)
    return out


def get_dns(svc, run=None):
    run = run or _run
    r = run(["/usr/sbin/networksetup", "-getdnsservers", svc], timeout=15)
    return [x for x in r.stdout.split() if IP_RE.match(x)] if r.returncode == 0 and "aren't any" not in r.stdout else []


def set_dns(svc, servers, run=None):
    if not SVC_RE.match(svc):
        raise DohError("nama layanan jaringan tidak valid")
    run = run or _run
    r = run(["/usr/sbin/networksetup", "-setdnsservers", svc, *(servers or ["Empty"])], timeout=15)
    if r.returncode:
        raise DohError(f"gagal mengatur DNS untuk {svc}: {(r.stderr or r.stdout).strip()[-120:]}")


# ----------------------------------------------------------------- LaunchAgent


def _launchctl(*a):
    return subprocess.run(["/bin/launchctl", *a], capture_output=True, text=True, timeout=30)


def agent_plist():
    return {
        "Label": LABEL,
        "ProgramArguments": [BINARY, "-config", str(TOML)],
        "RunAtLoad": True,
        "KeepAlive": True,
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    }


def guard_plist():
    return {
        "Label": GUARD_LABEL,
        "ProgramArguments": [sys.executable, str(ROOT / "server/scripts/lab"), "doh", "guard"],
        "RunAtLoad": True,
        "StartInterval": GUARD_INTERVAL,
        "EnvironmentVariables": {"PATH": ENV["PATH"], "HOME": str(HOME)},
        "StandardOutPath": str(LOG),
        "StandardErrorPath": str(LOG),
    }


def _install_agent(label, plist):
    f = AGENTS / f"{label}.plist"
    f.parent.mkdir(parents=True, exist_ok=True)
    LOG.parent.mkdir(parents=True, exist_ok=True)
    f.write_bytes(plistlib.dumps(plist))
    uid = os.getuid()
    # tunggu agen lama hilang lalu bootstrap dengan percobaan ulang (balapan launchd "Bootstrap failed: 5")
    r = launchd.reload_job(_launchctl, f"gui/{uid}", label, f)
    if r.returncode:
        raise DohError(f"agen {label} gagal dipasang: " + (r.stderr or r.stdout).strip()[-160:])


def _remove_agent(label):
    try:  # berkas dulu: bila penjaga melepas dirinya sendiri, bootout mematikan proses ini saat itu juga
        (AGENTS / f"{label}.plist").unlink()
    except OSError:
        pass
    _launchctl("bootout", f"gui/{os.getuid()}/{label}")


def agent_running(label=LABEL):
    return _launchctl("print", f"gui/{os.getuid()}/{label}").returncode == 0


# ----------------------------------------------------------------- menyalakan dan mematikan


def _wait(fn, tries, sleep):
    for _ in range(tries):
        v = fn()
        if v:
            return v
        sleep(1)
    return None


def ensure_binary(run, runner):
    if os.access(BINARY, os.X_OK):
        return
    runner.say("Memasang dnscrypt-proxy lewat Homebrew (tanpa sudo):")
    r = run([BREW_BIN, "install", "dnscrypt-proxy"], timeout=600)
    if r.returncode or not os.access(BINARY, os.X_OK):
        raise DohError("dnscrypt-proxy gagal dipasang: " + (r.stderr or r.stdout).strip()[-200:])


def _unchain(runner, run, sleep):
    """Urungkan rantai: hapus terusan dnsmasq, mulai ulang dnsmasq, hentikan dnscrypt-proxy. Dipakai saat gagal dan saat `off` ber-password."""
    had = SNIPPET.exists()
    try:
        SNIPPET.unlink()
    except OSError:
        pass
    _remove_agent(LABEL)
    if had:
        runner.sudo("mulai ulang dnsmasq tanpa terusan DoH", ["/bin/launchctl", "kickstart", "-k", DNSMASQ_LABEL], tolerate=True)


def doh_on(runner, provider="cloudflare", run=None, sleep=time.sleep, probe=query_a, state_path=None):
    """Urutan: pasang dnscrypt-proxy -> jalankan di 127.0.0.1:5053 -> pastikan menjawab -> tulis terusan dnsmasq -> mulai ulang dnsmasq (sudo)
    -> pastikan rantai menjawab DAN *.lab tetap terjawab -> baru ganti DNS sistem. Gagal di tahap mana pun mengurungkan yang sudah dipasang
    dan DNS sistem tidak disentuh."""
    run = run or _run
    if provider not in PROVIDERS:
        raise DohError("penyedia tidak dikenal: " + provider)
    st = load_state(state_path)
    if st["enabled"]:
        raise DohError("DNS terenkripsi sudah menyala; matikan dulu bila ingin mengganti penyedia")
    if runner.dry:
        runner.say(f"Rencana: pasang dnscrypt-proxy bila belum ada, jalankan di {LISTEN_HOST}:{UPSTREAM_PORT} (DoH {provider}), tulis terusan dnsmasq,")
        runner.sudo("mulai ulang dnsmasq", ["/bin/launchctl", "kickstart", "-k", DNSMASQ_LABEL])
        runner.say("lalu arahkan DNS sistem ke 127.0.0.1 untuk semua layanan jaringan aktif, dengan penjaga otomatis.")
        return ["dry-run"]
    steps = []
    ensure_binary(run, runner)
    steps.append("paket")
    DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(DIR, 0o700)
    TOML.write_text(render_toml(provider))
    os.chmod(TOML, 0o600)
    _install_agent(LABEL, agent_plist())
    steps.append("dnscrypt-proxy")
    if not _wait(lambda: probe(LISTEN_HOST, UPSTREAM_PORT, "example.com"), 20, sleep):
        _remove_agent(LABEL)
        raise DohError("dnscrypt-proxy tidak menjawab lewat DoH (jaringan memblokir penyedia ini?); tidak ada yang diubah di DNS sistem")
    steps.append("doh menjawab")
    SNIPPET.parent.mkdir(parents=True, exist_ok=True)
    SNIPPET.write_text(render_snippet(provider))
    runner.sudo("mulai ulang dnsmasq (daemon sistem)", ["/bin/launchctl", "kickstart", "-k", DNSMASQ_LABEL])
    steps.append("dnsmasq")

    def chain_ok():
        return probe(LISTEN_HOST, SYSTEM_PORT, "example.com") and probe(LISTEN_HOST, SYSTEM_PORT, LOCAL_CHECK_NAME)

    if not _wait(chain_ok, 15, sleep):
        _unchain(runner, run, sleep)
        raise DohError("rantai DNS tidak menjawab, atau *.lab berhenti terjawab setelah dnsmasq dimulai ulang; semua diurungkan, DNS sistem tidak diubah")
    steps.append("rantai ok")
    prev = {}
    try:
        for svc in list_services(run):
            prev[svc] = get_dns(svc, run)
            set_dns(svc, [LISTEN_HOST], run)
    except DohError:
        for svc, old in prev.items():
            try:
                set_dns(svc, old, run)
            except DohError:
                pass
        _unchain(runner, run, sleep)
        raise
    st.update(enabled=True, provider=provider, services=prev)
    save_state(st, state_path)
    _install_agent(GUARD_LABEL, guard_plist())
    steps.append("dns sistem")
    return steps


def doh_off(run=None, runner=None, state_path=None, sleep=time.sleep):
    """Kembalikan DNS sistem ke nilai semula (tanpa sudo) dan hentikan agen. Dengan runner ber-password, terusan dnsmasq ikut dihapus."""
    run = run or _run
    st = load_state(state_path)
    restored = []
    for svc, old in list(st["services"].items()):
        try:
            set_dns(svc, old, run)
            restored.append(svc)
        except DohError:
            continue  # layanan hilang (adaptor dicabut): tidak ada yang perlu dipulihkan
        st["services"].pop(svc, None)
    st.update(enabled=False)
    st.pop("held", None)
    st.pop("since", None)
    save_state(st, state_path)
    _remove_agent(GUARD_LABEL)
    if runner is not None and runner.password is not None:
        _unchain(runner, run, sleep)
    else:
        _remove_agent(LABEL)
    return restored


def _say(msg):
    print(time.strftime("%F %T"), msg, flush=True)


def guard_once(run=None, state_path=None, probe=query_a, sleep=time.sleep, now=time.time):
    """Dipanggil tiap 15 detik selama DNS terenkripsi menyala. Pilihan pengguna tidak pernah diubah: bila rantai mati lebih lama dari GRACE
    padahal internet hidup, DNS sistem dikembalikan SEMENTARA, dan diarahkan lagi ke rantai begitu ia menjawab. Jaringan yang belum siap
    (boot, bangun tidur, internet putus) bukan alasan mengubah apa pun."""
    run = run or _run
    st = load_state(state_path)
    if not st["enabled"]:
        _remove_agent(GUARD_LABEL)
        return "idle"

    def chain():
        return probe(LISTEN_HOST, SYSTEM_PORT, "example.com")

    if chain() or (sleep(3) or chain()):  # coba sekali lagi: dnsmasq atau dnscrypt-proxy mungkin baru restart
        if not st.get("held") and not st.get("since"):
            return "ok"
        held = st.pop("held", None)
        st.pop("since", None)
        if held:
            _point(st["services"], lambda old: [LISTEN_HOST], run)
            _say("rantai DNS terenkripsi menjawab lagi: DNS sistem kembali terenkripsi")
        _save_if_on(st, state_path)
        return "restored" if held else "ok"
    if st.get("held"):
        return "held"
    if not probe(PROVIDERS[st["provider"]][0], 53, "example.com"):
        if st.pop("since", None):
            _save_if_on(st, state_path)
        return "offline"
    if not st.get("since"):
        st["since"] = int(now())
        _save_if_on(st, state_path)
        return "waiting"
    if 0 <= now() - st["since"] < GRACE:
        return "waiting"
    st["held"] = int(now())
    if not _save_if_on(st, state_path):
        return "idle"
    _point(st["services"], lambda old: old, run)
    _say("rantai DNS terenkripsi tidak menjawab: DNS biasa dipakai sementara, kembali terenkripsi otomatis saat pulih")
    return "held"


def _save_if_on(st, state_path):
    """Pengguna bisa mematikan DNS terenkripsi selagi penjaga memeriksa; keadaan lama tidak boleh menyalakannya lagi."""
    if not load_state(state_path)["enabled"]:
        return False
    save_state(st, state_path)
    return True


def _point(services, value, run):
    for svc, old in services.items():
        try:
            set_dns(svc, value(old), run)
        except DohError:
            continue  # adaptor dicabut


# ----------------------------------------------------------------- status dan uji


def taken_by(run=None):
    """ "warp" bila DNS yang benar-benar dipakai macOS sekarang milik WARP (terowongan penuh menggantinya), selain itu ""."""
    m = re.search(r"nameserver\[0\] : (\S+)", (run or _run)(["/usr/sbin/scutil", "--dns"]).stdout or "")
    return "warp" if m and m[1].startswith("127.0.2.") else ""


def status(run=None, state_path=None, probe=query_a):
    run = run or _run
    st = load_state(state_path)
    svcs = []
    for s in list_services(run):
        dns = get_dns(s, run)
        svcs.append({"name": s, "dns": dns, "ours": dns == [LISTEN_HOST]})
    return {
        "installed": os.access(BINARY, os.X_OK),
        "enabled": st["enabled"],
        "held": bool(st["enabled"] and st.get("held")),
        "provider": st["provider"],
        "providers": list(PROVIDERS),
        "agent": agent_running(),
        "guard": agent_running(GUARD_LABEL),
        "snippet": SNIPPET.exists(),
        "upstream_ok": bool(probe(LISTEN_HOST, UPSTREAM_PORT, "example.com", 1.5)) if st["enabled"] else False,
        "system_ok": bool(probe(LISTEN_HOST, SYSTEM_PORT, "example.com", 1.5)),
        "services": svcs,
        "taken_by": taken_by(run),
    }


def _mask(ip):
    from labcli.warp import mask_ip

    return mask_ip(ip) if ip else ""


def test(provider=None, state_path=None, probe=query_a):
    """Bandingkan resolver yang DILIHAT situs luar: lewat DNS biasa ke penyedia (bisa dicegat ISP) vs lewat DoH lokal. Berbeda = dicegat."""
    prov = provider or load_state(state_path)["provider"] or "cloudflare"
    if prov not in PROVIDERS:
        raise DohError("penyedia tidak dikenal: " + prov)

    def first(v):
        return v[0] if v else ""

    plain = first(probe(PROVIDERS[prov][0], 53, WHOAMI, 4.0))
    doh = first(probe(LISTEN_HOST, UPSTREAM_PORT, WHOAMI, 6.0))
    system = first(probe(LISTEN_HOST, SYSTEM_PORT, WHOAMI, 6.0))
    return {
        "provider": prov,
        "plain": _mask(plain),
        "doh": _mask(doh),
        "system": _mask(system),
        "intercepted": bool(plain and doh and plain != doh),
        "system_uses_doh": bool(doh and system and system == doh),
    }


def doh_cmd(a):
    from labcli.firewall import EXIT_BAD_PASSWORD, Runner, check_sudo_password, read_password_stdin

    try:
        if a.act == "status":
            print(json.dumps(status(), ensure_ascii=False))
            return 0
        if a.act == "test":
            print(json.dumps(test(getattr(a, "provider", None)), ensure_ascii=False))
            return 0
        if a.act == "guard":
            guard_once()  # kejadian sudah dicatat _say; mencetak hasil tiap 15 detik memenuhi log dan menyembunyikannya
            return 0
        pw = None
        if getattr(a, "password_stdin", False):
            pw = read_password_stdin()
            if not check_sudo_password(pw):
                print("lab: password sudo salah", file=sys.stderr)
                return EXIT_BAD_PASSWORD
        runner = Runner(dry=getattr(a, "dry_run", False), password=pw)
        try:
            if a.act == "on":
                if not runner.dry and pw is None:
                    if subprocess.run(["sudo", "-v"]).returncode:
                        raise DohError("sudo gagal; jalankan dari terminal Anda sendiri (password diminta SEKALI di sini)")
                steps = doh_on(runner, getattr(a, "provider", "cloudflare"))
                if not runner.dry:
                    print("OK: DNS terenkripsi menyala. Langkah:", ", ".join(steps))
            else:
                r = doh_off(runner=runner)
                print("OK: DNS sistem dikembalikan ke semula" + (": " + ", ".join(r) if r else " (tidak ada yang perlu dikembalikan)"))
        finally:
            runner.cleanup()
        return 0
    except DohError as e:
        print("lab:", e, file=sys.stderr)
        return 1
