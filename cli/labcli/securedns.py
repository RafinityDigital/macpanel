"""Encrypted DNS (DoH) for a Mac mini: the network operator can intercept and redirect plain DNS (port 53).

Measured on 2026-12-05: a query to 1.1.1.1:53 was answered by a resolver of the ISP (whoami.akamai.net reported an address of the ISP), while through DoH the
Cloudflare network showed up. The WARP proxy in `proxy` mode resolves names through the system resolver, so website names are intercepted too. The chain that
this module installs:

    macOS system resolver -> dnsmasq 127.0.0.1:53 (already there, serves *.lab) -> dnscrypt-proxy 127.0.0.1:5053 -> DoH

Only ONE step needs sudo (restarting dnsmasq, a system daemon); the password goes through stdin. Changing and restoring the system DNS with `networksetup`
needs no sudo. The guard (LaunchAgent) restores the system DNS when the chain stops answering, so that the internet does not go down just because this service
is broken.
"""

import base64
import contextlib
import ipaddress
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

from labcli import dnslock, launchd
from labcli.core import ENV, HOME, PROG, ROOT, tld


class DohError(Exception):
    pass


# provider: (IP, host, path). No list is downloaded: the stamp is built from these three values.
PROVIDERS = {
    "cloudflare": ("1.1.1.1", "cloudflare-dns.com", "/dns-query"),
    "quad9": ("9.9.9.9", "dns.quad9.net", "/dns-query"),
    "google": ("8.8.8.8", "dns.google", "/dns-query"),
}

BREW_BIN = "/opt/homebrew/bin/brew"
BINARY = "/opt/homebrew/opt/dnscrypt-proxy/sbin/dnscrypt-proxy"
SNIPPET = dnslock.DOH_CONF  # only when not locked; while locked dnslock.change writes the forwarding
LISTEN_HOST = "127.0.0.1"
UPSTREAM_PORT = dnslock.DOH_PORT
SYSTEM_PORT = 53
LOCAL_CHECK_NAME = f"doh-check.{tld()}"  # dnsmasq answers every *.<suffix> through address=/<suffix>/...
WHOAMI = "whoami.akamai.net"

DIR = HOME / ".config" / "macminiops" / "doh"
TOML = DIR / "dnscrypt-proxy.toml"
STATE = DIR / "state.json"
LABEL = "com.macminiops.doh"
GUARD_LABEL = "com.macminiops.doh-guard"
GRACE = 45  # seconds the chain may be silent before plain DNS is used for the time being
AGENTS = HOME / "Library" / "LaunchAgents"
LOG = HOME / "Library" / "Logs" / "macminiops-doh.log"
GUARD_INTERVAL = 15


def _run(argv, timeout=30) -> "subprocess.CompletedProcess[str]":
    """The one place that runs programs (argument list, no shell). Replaced in tests."""
    try:
        return subprocess.run(argv, env=ENV, text=True, capture_output=True, timeout=timeout)
    except subprocess.TimeoutExpired as e:
        return subprocess.CompletedProcess(argv, 124, e.stdout or "", "timeout")
    except OSError as e:
        return subprocess.CompletedProcess(argv, 127, "", str(e))


# ----------------------------------------------------------------- minimal DNS packets (without dig)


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
    """The A addresses from a DNS reply, or None when the packet is broken or is not a successful reply to this query."""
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
                return None  # truncated address data: do not guess
            if typ == 1 and rdlen == 4:
                out.append(".".join(str(b) for b in data[i : i + 4]))
            i += rdlen
        return out
    except (ValueError, struct.error, IndexError):
        return None


def _ask(host, port, query, timeout):
    """The raw reply to one UDP packet; empty when there is none."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
        s.settimeout(timeout)
        try:
            s.sendto(query, (host, port))
            return s.recv(2048)
        except OSError:
            return b""


def query_a(host, port, name, timeout=2.5):
    """One A query over UDP. None when there is no valid reply; a list when there is, empty when the name does not exist (NXDOMAIN)."""
    ident = int.from_bytes(os.urandom(2), "big")
    data = _ask(host, port, build_query(name, ident), timeout)
    if len(data) >= 12 and int.from_bytes(data[:2], "big") == ident and data[3] & 15 == 3:
        return []
    return parse_a(data, ident)


def answers(probe, host, port=53, timeout=2.5):
    """The server really forwards queries right now. The name is random: a fixed name is answered by the cache of dnscrypt-proxy (at least 40 minutes) and of
    dnsmasq, even after its provider has become unreachable."""
    return probe(host, port, f"{os.urandom(6).hex()}.example.com", timeout) is not None


def has_nsid(host, port=53, timeout=4.0):
    """The server gives its name (NSID, RFC 5001). All three providers do, an operator's resolver that intercepts port 53 does not (measured on 2026-12-24)."""
    q = build_query("example.com", int.from_bytes(os.urandom(2), "big"))
    d = _ask(host, port, q[:10] + b"\x00\x01" + q[12:] + b"\x00" + struct.pack(">HHIHHH", 41, 1232, 0, 4, 3, 0), timeout)
    try:
        if d[:2] != q[:2]:
            return False
        qd, *rest = struct.unpack(">HHHH", d[4:12])
        i = 12
        for _ in range(qd):
            i = _skip_name(d, i) + 4
        for _ in range(sum(rest)):
            i = _skip_name(d, i)
            typ, _, _, size = struct.unpack(">HHIH", d[i : i + 10])
            i += 10
            j = i
            while typ == 41 and j < i + size:
                code, n = struct.unpack(">HH", d[j : j + 4])
                if code == 3 and n:
                    return True
                j += 4 + n
            i += size
    except (ValueError, struct.error, IndexError):
        pass
    return False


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
    """The local DoH first (strict-order); when it does not answer, fall back to the plain DNS of the same provider. Without this fallback, a reboot before
    login (the dnscrypt-proxy agent is not running yet) takes the system DNS down and Tailscale can fail to connect, while remote access depends on it."""
    return (
        "# managed by lab doh: names other than .lab go to the local dnscrypt-proxy (DoH)\n"
        "strict-order\n"
        f"server={LISTEN_HOST}#{UPSTREAM_PORT}\n"
        "# fallback without encryption, only used when the local DoH does not answer (for example after a restart, before logging in)\n"
        f"server={PROVIDERS[provider][0]}\n"
    )


def upstreams(provider):
    """The same forwarding as render_snippet, for a locked dnsmasq."""
    return (f"{LISTEN_HOST}#{UPSTREAM_PORT}", f"{PROVIDERS[provider][0]}#{SYSTEM_PORT}")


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


# ----------------------------------------------------------------- system DNS (networksetup, no sudo)


def valid_service(name):
    """A service name is free text and follows the macOS language ("以太网", "Thunderbolt Ethernet Slot 1, Port 2"). Only what cannot be a single name argument is
    refused: empty, with control characters, or starting with '-' (an option) or '*' (the mark for disabled)."""
    return 0 < len(name) <= 128 and name.isprintable() and name == name.strip() and name[0] not in "-*"


def list_services(run=None):
    """The active network services, or None when they cannot be read."""
    run = run or _run
    r = run(["/usr/sbin/networksetup", "-listallnetworkservices"], timeout=15)
    if r.returncode:
        return None
    return [x for x in map(str.strip, r.stdout.splitlines()[1:]) if valid_service(x)]  # the first line is a note


def _is_ip(x):
    try:
        ipaddress.ip_address(x)
        return True
    except ValueError:
        return False


def get_dns(svc, run=None):
    run = run or _run
    r = run(["/usr/sbin/networksetup", "-getdnsservers", svc], timeout=15)
    return [x for x in r.stdout.split() if _is_ip(x)] if r.returncode == 0 and "aren't any" not in r.stdout else []


def set_dns(svc, servers, run=None):
    if not valid_service(svc):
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
    # wait until the old agent is gone, then bootstrap with retries (the launchd race "Bootstrap failed: 5")
    r = launchd.reload_job(_launchctl, f"gui/{uid}", label, f)
    if r.returncode:
        _remove_agent(label)  # a plist left behind would start again at the next login
        raise DohError(f"agen {label} gagal dipasang: " + (r.stderr or r.stdout).strip()[-160:])


def _remove_agent(label):
    try:  # the file first: when the guard removes itself, bootout kills this process at that very moment
        (AGENTS / f"{label}.plist").unlink()
    except OSError:
        pass
    _launchctl("bootout", f"gui/{os.getuid()}/{label}")


def agent_running(label=LABEL):
    return _launchctl("print", f"gui/{os.getuid()}/{label}").returncode == 0


# ----------------------------------------------------------------- turning on and off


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


def _unchain(runner, run, sleep, own=()):
    """Undo the chain: remove the dnsmasq forwarding, restart dnsmasq, stop dnscrypt-proxy. Used on failure and by an `off` with a password."""
    if dnslock.locked():
        _remove_agent(LABEL)
        with contextlib.suppress(dnslock.LockError):  # forwarding that stays behind falls back to the provider's plain DNS
            if dnslock.forwarding():
                dnslock.change(runner, servers=own)
        return
    had = SNIPPET.exists()
    try:
        SNIPPET.unlink()
    except OSError:
        pass
    _remove_agent(LABEL)
    if had:
        runner.sudo("mulai ulang dnsmasq tanpa terusan DoH", ["/bin/launchctl", "kickstart", "-k", dnslock.service()], tolerate=True)


def doh_on(runner, provider="cloudflare", run=None, sleep=time.sleep, probe=query_a, state_path=None):
    """Order: install dnscrypt-proxy -> run it on 127.0.0.1:5053 -> make sure it answers -> write the dnsmasq forwarding -> restart dnsmasq (sudo) -> make sure
    the chain answers AND *.lab is still answered -> only then change the system DNS. A failure at any stage undoes what was already installed and the
    system DNS is not touched."""
    from labcli.firewall import FirewallError

    run = run or _run
    if provider not in PROVIDERS:
        raise DohError("penyedia tidak dikenal: " + provider)
    st = load_state(state_path)
    if st["enabled"]:
        raise DohError("DNS terenkripsi sudah menyala; matikan dulu bila ingin mengganti penyedia")
    if runner.dry:
        runner.say(f"Rencana: pasang dnscrypt-proxy bila belum ada, jalankan di {LISTEN_HOST}:{UPSTREAM_PORT} (DoH {provider}), tulis terusan dnsmasq,")
        runner.sudo("mulai ulang dnsmasq", ["/bin/launchctl", "kickstart", "-k", dnslock.service()])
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
    services = list_services(run)
    if not services:
        _remove_agent(LABEL)
        raise DohError("layanan jaringan macOS yang aktif tidak ada atau tidak terbaca; tidak ada yang diubah di DNS sistem")
    own = ()  # the servers a locked dnsmasq forwards to now; `off` puts them back
    try:
        if dnslock.locked():
            # still forwarding to encrypted DNS = it was turned off without the password, so the servers remembered then are the real ones
            own = st.get("own", ()) if dnslock.forwarding() else dnslock.current().servers
            dnslock.change(runner, servers=upstreams(provider))
        else:
            SNIPPET.parent.mkdir(parents=True, exist_ok=True)
            SNIPPET.write_text(render_snippet(provider))
            runner.sudo("mulai ulang dnsmasq (daemon sistem)", ["/bin/launchctl", "kickstart", "-k", dnslock.service()])
    except dnslock.LockError as e:  # the locked configuration is already back as it was
        _unchain(runner, run, sleep)
        raise DohError(str(e)) from None
    except FirewallError:  # dnsmasq is not running as a system service yet, or sudo was refused
        _unchain(runner, run, sleep)
        raise DohError("dnsmasq tidak bisa dimulai ulang (belum berjalan sebagai layanan sistem?); semua diurungkan, DNS sistem tidak diubah") from None
    steps.append("dnsmasq")

    def chain_ok():
        return probe(LISTEN_HOST, SYSTEM_PORT, "example.com") and probe(LISTEN_HOST, SYSTEM_PORT, LOCAL_CHECK_NAME)

    if not _wait(chain_ok, 15, sleep):
        _unchain(runner, run, sleep, own)
        raise DohError("rantai DNS tidak menjawab, atau *.lab berhenti terjawab setelah dnsmasq dimulai ulang; semua diurungkan, DNS sistem tidak diubah")
    steps.append("rantai ok")
    prev = {}
    try:
        for svc in services:
            prev[svc] = get_dns(svc, run)
            set_dns(svc, [LISTEN_HOST], run)
        # Recorded before the guard is started: a guard that reads "off" removes itself.
        save_state(st | {"enabled": True, "provider": provider, "services": prev, "own": own}, state_path)
        _install_agent(GUARD_LABEL, guard_plist())
    except DohError:
        save_state(st, state_path)
        for svc, old in prev.items():
            try:
                set_dns(svc, old, run)
            except DohError:
                pass
        _unchain(runner, run, sleep, own)
        raise
    steps.append("dns sistem")
    return steps


def doh_off(run=None, runner=None, state_path=None, sleep=time.sleep):
    """Put the system DNS back to its original value (no sudo) and stop the agents. With a runner that has the password, the dnsmasq forwarding is removed too.
    When a service cannot be put back, the chain stays up: the DNS of that service still points to it."""
    run = run or _run
    st = load_state(state_path)
    restored, stuck = [], []
    for svc, old in list(st["services"].items()):
        try:
            set_dns(svc, old, run)
            restored.append(svc)
        except DohError:
            active = list_services(run)
            if active is None or svc in active:
                stuck.append(svc)
                continue
            # the service was removed or disabled: there is no traffic on it
        st["services"].pop(svc, None)
    if stuck:
        save_state(st, state_path)
        raise DohError(f"DNS untuk {', '.join(stuck)} tidak bisa dikembalikan, jadi DNS terenkripsi tetap berjalan di sana; coba lagi")
    st.update(enabled=False)
    for k in ("held", "since", "through"):
        st.pop(k, None)
    save_state(st, state_path)
    _remove_agent(GUARD_LABEL)
    if runner is not None and runner.password is not None:
        _unchain(runner, run, sleep, st.get("own", ()))
    else:
        _remove_agent(LABEL)
    return restored


def _say(msg):
    print(time.strftime("%F %T"), msg, flush=True)


def _tunneled():
    """All apps is, or should be, going through the connection. The DNS of the network itself (the router) is outside that connection."""
    from labcli import tun

    st = tun.raw_status()
    return bool(st) and st["state"] in (*tun.ACTIVE, "waiting")


def _network_dns(run):
    """The DNS servers that this network hands out (DHCP)."""
    devs = re.findall(r"\ben\d+\b", run(["/sbin/ifconfig", "-l"], timeout=5).stdout or "")
    return [ip for d in devs if (ip := (run(["/usr/sbin/ipconfig", "getoption", d, "domain_name_server"], timeout=5).stdout or "").strip())]


def _plain_works(st, through, run, probe):
    """The internet is up and there is a plain DNS that can be used for now. Offices and hotels often allow only their own DNS."""
    if answers(probe, PROVIDERS[st["provider"]][0]):
        return True
    own = [] if through else [*(ip for old in st["services"].values() for ip in old), *_network_dns(run)]
    return any(answers(probe, ip, timeout=1.5) for ip in dict.fromkeys(own))


def _fall_back(st, run):
    """Plain DNS for the time being: the original one, or while All apps is on the DNS of the provider, which goes through the connection too."""
    ip = PROVIDERS[st["provider"]][0]
    _point(st["services"], lambda old: [ip] if st.get("through") else old, run)


def _adopt(st, run, state_path):
    """New network services (USB adapter, hotspot) are redirected too; without this, names are looked up unencrypted there while the panel says it is on."""
    for svc in [x for x in list_services(run) or [] if x not in st["services"]]:
        old = get_dns(svc, run)
        st["services"][svc] = [] if old == [LISTEN_HOST] else old  # already points here: an old service that was renamed
        if not _save_if_on(st, state_path):
            return
        try:
            set_dns(svc, [LISTEN_HOST], run)
            _say(f"layanan jaringan baru ikut memakai DNS terenkripsi: {svc}")
        except DohError:  # tried again in the next round
            del st["services"][svc]
            _save_if_on(st, state_path)


def guard_once(run=None, state_path=None, probe=query_a, sleep=time.sleep, now=time.time):
    """Called every 15 seconds while encrypted DNS is on. The user's choice is never changed: when the chain is down for longer than GRACE although the
    internet is up, plain DNS is used TEMPORARILY, and the system DNS is pointed at the chain again as soon as it answers. A network that is not ready yet
    (boot, wake from sleep, internet down) is no reason to change anything."""
    run = run or _run
    st = load_state(state_path)
    if not st["enabled"]:
        _remove_agent(GUARD_LABEL)
        return "idle"

    def chain():
        return answers(probe, LISTEN_HOST, SYSTEM_PORT)

    if chain() or (sleep(3) or chain()):  # try once more: dnsmasq or dnscrypt-proxy may have just restarted
        if not st.get("held") and not st.get("since"):
            _adopt(st, run, state_path)
            return "ok"
        held = st.pop("held", None)
        st.pop("since", None)
        st.pop("through", None)
        if not load_state(state_path)["enabled"]:  # turned off during the check: the chain is already stopped, do not point anything at it again
            return "idle"
        if held:
            _point(st["services"], lambda old: [LISTEN_HOST], run)
            _say("rantai DNS terenkripsi menjawab lagi: DNS sistem kembali terenkripsi")
        _save_if_on(st, state_path)
        return "restored" if held else "ok"
    through = _tunneled()
    if st.get("held"):
        if through != bool(st.get("through")):  # All apps was turned on or off while held
            st["through"] = through
            if _save_if_on(st, state_path):
                _fall_back(st, run)
        return "held"
    if not _plain_works(st, through, run, probe):
        if st.pop("since", None):
            _save_if_on(st, state_path)
        return "offline"
    if not st.get("since"):
        st["since"] = int(now())
        _save_if_on(st, state_path)
        return "waiting"
    if 0 <= now() - st["since"] < GRACE:
        return "waiting"
    st["held"], st["through"] = int(now()), through
    if not _save_if_on(st, state_path):
        return "idle"
    _fall_back(st, run)
    _say("rantai DNS terenkripsi tidak menjawab: DNS biasa dipakai sementara, kembali terenkripsi otomatis saat pulih")
    return "held"


def _save_if_on(st, state_path):
    """The user can turn encrypted DNS off while the guard is checking; the old state must not turn it on again."""
    if not load_state(state_path)["enabled"]:
        return False
    save_state(st, state_path)
    return True


def _point(services, value, run):
    for svc, old in services.items():
        try:
            set_dns(svc, value(old), run)
        except DohError:
            continue  # the adapter was unplugged


# ----------------------------------------------------------------- status and test


def taken_by(run=None):
    """ "warp" when the DNS that macOS really uses now belongs to WARP (the full tunnel replaces it), otherwise ""."""
    m = re.search(r"nameserver\[0\] : (\S+)", (run or _run)(["/usr/sbin/scutil", "--dns"]).stdout or "")
    return "warp" if m and m[1].startswith("127.0.2.") else ""


def status(run=None, state_path=None, probe=query_a):
    run = run or _run
    st = load_state(state_path)
    svcs = []
    for s in list_services(run) or []:
        dns = get_dns(s, run)
        svcs.append({"name": s, "dns": dns, "ours": dns == [LISTEN_HOST]})

    def up(port):  # nothing sends a lost UDP packet again, so one question without an answer does not prove that DNS is down
        return answers(probe, LISTEN_HOST, port) or answers(probe, LISTEN_HOST, port)

    return {
        "installed": os.access(BINARY, os.X_OK),
        "enabled": st["enabled"],
        "held": bool(st["enabled"] and st.get("held")),
        "provider": st["provider"],
        "providers": list(PROVIDERS),
        "agent": agent_running(),
        "guard": agent_running(GUARD_LABEL),
        "snippet": dnslock.forwarding() if dnslock.locked() else SNIPPET.exists(),
        "upstream_ok": up(UPSTREAM_PORT) if st["enabled"] else False,
        "system_ok": up(SYSTEM_PORT),
        "services": svcs,
        "taken_by": taken_by(run),
    }


def _mask(ip):
    from labcli.warp import mask_ip

    return mask_ip(ip) if ip else ""


def test(provider=None, state_path=None, probe=query_a, nsid=has_nsid):
    """Compare the resolver that an outside site SEES: through plain DNS to the provider (the ISP can intercept it) vs through the local DoH. Intercepted =
    they differ, and what answers plain DNS does not identify itself as that provider: one provider can go out through several addresses."""
    prov = provider or load_state(state_path)["provider"] or "cloudflare"
    if prov not in PROVIDERS:
        raise DohError("penyedia tidak dikenal: " + prov)

    def first(v):
        return v[0] if v else ""

    carried = _tunneled()  # All apps answers plain DNS through the connection, not through the operator of this network
    plain = "" if carried else first(probe(PROVIDERS[prov][0], 53, WHOAMI, 4.0))
    doh = first(probe(LISTEN_HOST, UPSTREAM_PORT, WHOAMI, 6.0))
    system = first(probe(LISTEN_HOST, SYSTEM_PORT, WHOAMI, 6.0))
    return {
        "provider": prov,
        "plain": _mask(plain),
        "doh": _mask(doh),
        "system": _mask(system),
        "intercepted": bool(plain and doh and plain != doh) and not nsid(PROVIDERS[prov][0]),
        "carried": carried,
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
            guard_once()  # _say has already logged the events; printing the result every 15 seconds would fill the log and hide them
            return 0
        pw = None
        if getattr(a, "password_stdin", False):
            pw = read_password_stdin()
            if not check_sudo_password(pw):
                print(f"{PROG}: password sudo salah", file=sys.stderr)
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
        print(f"{PROG}:", e, file=sys.stderr)
        return 1
