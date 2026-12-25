"""WARP as a full tunnel (TCP and UDP) for "All apps" coverage, without cutting Tailscale off.

WARP's local proxy carries only TCP. Its full tunnel carries UDP as well, but it also holds back Tailscale's control servers and relays, so remote access is
lost (proven 2026-12-04). With those servers excluded from WARP, the two run side by side (proven 2026-12-24).

This module only runs as a normal account, through warp-cli. The strict mode fence and the trial time limit still belong to the root side (tunroot/tun.sh,
link 2). What puts WARP back into Proxy mode when the panel, the browser, or `lab` dies halfway is the guard (LaunchAgent, `lab tun guard`).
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
# Ranges that Tailscale owns for its control and log servers (tailscale.com/kb/1082). DNS returns only some of the addresses, in rotation, so excluding them one
# by one makes WARP reconnect every time the answer changes (proven 2026-12-24).
CONTROL_NETS = ("192.200.0.0/24", "199.165.136.0/24", "2606:b740:49::/48", "2606:b740:1::/48")
NEAR = 5  # nearest relay regions that are excluded too, besides the region in use
EVERY = 20  # seconds between two checks by the guard
READY_TRIES = 20  # seconds
GONE_S = 180  # seconds the coverage may stay silent before WARP is put back; longer than the recovery that tun.sh does by itself (HANG)
REFRESH_S = 6 * 3600  # the list of Tailscale servers can change
CALM_S = 60  # seconds the coverage must have been calm before a Tailscale disconnect changes the list; switching networks always drops it for a moment
RETRY_S = 300  # Tailscale is disconnected: the list is refreshed at most once in this time
STUN = (("stun.cloudflare.com", 3478), ("stun.l.google.com", 19302))


# ------------------------------------------------------------------ record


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
    """None when Tailscale is missing or the user has turned it off: there is nothing to guard."""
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
    """This address or range already lies within one of the ranges in nets."""
    a = ipaddress.ip_network(item)
    return any(a.version == n.version and a.subnet_of(n) for n in map(ipaddress.ip_network, nets))


def servers(nearby=True):
    """Addresses of Tailscale's control servers and of the relay in use, plus the nearest ones when asked for. Empty when there is no Tailscale."""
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
    """Exclude Tailscale's servers from WARP. The list only grows, nothing is ever removed here: when the network is gone, the names of the control servers do
    not resolve and the new list looks short (proven 2026-12-24: 60 addresses were removed and Tailscale was disconnected for five minutes).

    Every added address makes WARP reconnect (proven 2026-12-24: 30 changes at every switch of connection), and the order of the nearest relays always
    changes a little. So the nearest ones are looked up only once, and again when Tailscale is disconnected (renew)."""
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
    """Before the route moves: the exclusions, the record, and the guard must already be in place."""
    exclude(run)
    save({**load(), "on": True, "at": int(time.time()), "gone": None})
    install_guard()


def up(run=None):
    _mode("warp", run)


def restore(run=None, from_guard=False):
    """Back to Proxy mode. Safe to call at any time; does not touch WARP when the full tunnel did not come from here."""
    d = load()
    if d.get("on") is not True:
        return False
    wanted = bool(warp.cli_path()) and warp.warp_info(run)["state"] in ("connected", "connecting")  # one disconnected on purpose is not connected again
    if warp.cli_path():
        _mode("proxy", run, wanted)
    save({**d, "on": False, "gone": None})
    for i in range(READY_TRIES if wanted else 0):  # the proxy port opens only after WARP is connected again; the caller may need it right away
        now = warp.warp_info(run)
        if now["proxy_alive"]:
            break
        if now["state"] == "disconnected" and i % 5 == 4:  # a brief disconnect while the mode changes is normal; one that lasts is connected again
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


# ------------------------------------------------------------------ guard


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
    with contextlib.suppress(OSError):  # the file first: a bootout from inside the guard kills this process on the spot
        PLIST.unlink()
    warp._launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")


def guard_once(run=None, now=None):
    """idle | ok | waiting | refreshed | restored. WARP must not be left behind as a full tunnel after the coverage has stopped."""
    from labcli import tun

    now = time.time() if now is None else now
    d = load()
    if d.get("on") is not True:
        remove_guard(True)
        return "idle"
    st = tun.raw_status()
    held = bool(st) and st["link"] == 2 and st["state"] in (*tun.ACTIVE, "waiting") and now - st["beat"] <= GONE_S
    if not held and tun.setting_up():  # it will be on again in a moment; the setup itself puts WARP back when it fails
        return "waiting"
    if not held:
        gone = d.get("gone")
        if not isinstance(gone, (int, float)):
            # Clearly off (trial time over, turned off, failed) needs no waiting; one that has only just started has not had time to report yet.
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
    """One STUN request through SOCKS5 at 127.0.0.1:port. The destination is an IP address, as apps send it: some VPN servers answer a named destination with a
    name, and mihomo drops such answers."""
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
    """Does the connection on this port really carry UDP both ways? A promise in the configuration is not enough: the server can refuse."""
    for _ in range(2):
        for host, dport in STUN:
            try:
                if _stun(port, host, dport, timeout):
                    return True
            except OSError:
                continue
    return False
