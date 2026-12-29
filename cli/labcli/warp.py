"""Cloudflare WARP on the Mac mini (status, on/off, safe modes) and the macOS system proxy with its guard and exit IP test.

The system proxy, the guard, and the IP test apply to the ACTIVE CONNECTION (WARP, Tor, account, custom proxy; see proxysrc), not only to WARP.

Core rule (proven 2026-12-04): mode `warp` (full tunnel) cuts Tailscale off (UDP dead, node offline), so remote access is lost. Mode `proxy` (SOCKS5
127.0.0.1:40000) is used only by apps that are pointed at the proxy and does not touch the system's routes or DNS. That is why this module REFUSES modes that
create a full tunnel. The only exception: All apps coverage, which excludes the Tailscale servers first and puts the mode back itself (warpfull).

No sudo: `warp-cli` and `networksetup` run as this user (a member of the admin group). No shell from a string.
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
from labcli.core import ENV, HOME, PROG, ROOT, active_tlds

APP = "/Applications/Cloudflare WARP.app"
CLI_CANDIDATES = ("/usr/local/bin/warp-cli", "/opt/homebrew/bin/warp-cli", APP + "/Contents/Resources/warp-cli")
PROXY_HOST = "127.0.0.1"
PROXY_PORT = 40000
TRACE_URL = "https://www.cloudflare.com/cdn-cgi/trace"

SAFE_MODES = ("proxy", "doh", "dot")
UNSAFE_REASON = "mode itu membuat terowongan penuh dan memutus Tailscale (akses jarak jauh) di Mac ini; pakai 'proxy'"

MACOS_BYPASS = ("*.local", "169.254/16")  # macOS defaults


def bypass_list():
    """Addresses that must not go through the system proxy: local, LAN, tailnet, and the .lab domain. Without this, Chrome/Safari cannot open panel.lab. Read
    when used: the local domain suffix can change in the middle of a command (`lab domain set`)."""
    return (*MACOS_BYPASS, *(f"*.{t}" for t in active_tlds()), "localhost", "127.0.0.1", "10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "100.64.0.0/10", "*.ts.net")


STATE_DIR = HOME / ".config" / "macminiops"
STATE = STATE_DIR / "warp-sysproxy.json"
LABEL = "com.macminiops.warp-guard"
PLIST = HOME / "Library" / "LaunchAgents" / f"{LABEL}.plist"
LOG = HOME / "Library" / "Logs" / "macminiops-warp-guard.log"
GUARD_INTERVAL = 15
# WARP's local proxy often refuses connections for a few seconds and then recovers by itself (proven: log 2026-12-07, 22:27, 22:58, 23:01, 23:03). Two checks
# 3 s apart were too sensitive and turned the system proxy off again and again. Now: GUARD_GRACE s of continuous failure are tolerated, and afterwards it turns
# back on by itself.
GUARD_GRACE = 45  # seconds of continuous failure before the system proxy is turned off
GUARD_RESTORE_STABLE = 30  # seconds the active connection must keep serving before the system proxy is turned back on automatically
GUARD_AUTO_MAX = 12 * 3600  # after this the guard stops trying to turn it back on


class WarpError(Exception):
    pass


def _run(argv, timeout=20) -> "subprocess.CompletedProcess[str]":
    """The single place that runs programs (list of arguments, no shell). Replaced in tests."""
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


# ----------------------------------------------------------------- parsing (pure, tested)


def parse_mode(settings_text):
    """The mode from the output of `warp-cli settings`. Returns (mode, raw). An unknown mode counts as unsafe."""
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
    """Mask an address for display: IPv4 a.b.*.*, IPv6 the first two groups. The full address never leaves this module."""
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
    """Ports of all known proxy sources (WARP + registered sources). Cheap: does not call warp-cli."""
    from labcli import proxysrc

    return {PROXY_PORT, *(s["port"] for s in proxysrc.load()["sources"].values())}


# Every port the panel can hand out: WARP 40000, other sources from proxysrc.BASE_PORT on.
PANEL_PORTS = range(40000, 40400)


def panel_port(port):
    """Does this port belong to the panel? Also true for a source no longer active or already removed, so that apps still pointing there can be restored."""
    return port in PANEL_PORTS or port in _source_ports()


NONE_CHOSEN = "belum ada koneksi yang dipilih; pilih salah satu dulu"


def source_name():
    """Name of the chosen connection, for messages and logs."""
    from labcli import proxysrc

    reg = proxysrc.load()
    sid = proxysrc.active_id(reg)
    if sid is None:
        return "(tidak ada yang dipilih)"
    if sid == "warp":
        return "Cloudflare WARP"
    return proxysrc.display(sid, reg["sources"][sid])


def not_serving(info):
    """Why the proxy cannot be used yet, from egress_info()."""
    return f"koneksi {source_name()} belum melayani; sambungkan dulu" if info.get("source", "warp") else NONE_CHOSEN


def active_source(run=None):
    """(id, port) of the chosen connection; (None, None) when there is none."""
    from labcli import proxysrc

    sid = proxysrc.active_id()
    if sid is None:
        return None, None
    return sid, (warp_info(run)["proxy_port"] if sid == "warp" else proxysrc.port_of(sid))


def _port_serving(sid, port, probe=False):
    """Is a connection other than WARP serving? An open local port alone is not enough: the server in use must answer too. probe=True tests it now."""
    from labcli import proxysrc

    s = proxysrc.load()["sources"].get(sid) or {}
    if s.get("kind") == "proxy":
        from labcli import mihomo

        return mihomo.serving(sid, s, probe)
    return proxy_alive(PROXY_HOST, port) and (not probe or proxysrc.upstream_up(s))


def egress_info(run=None):
    """Like warp_info(), for what app proxies need: the port and liveness of the ACTIVE SOURCE (WARP or another source)."""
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
    """The active network services (a line with an asterisk = disabled, the first line = explanation)."""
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
    info["full"] = info["mode"] == "warp" and _full_is_ours()  # the full tunnel set up by All apps coverage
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
    if _full_is_ours():  # the mode may have been changed in the WARP app while All apps was on
        from labcli import warpfull

        warpfull.up(run)
    r = _warp(["connect"], run=run)
    if r.returncode:
        raise WarpError("warp-cli connect gagal: " + (r.stderr or r.stdout).strip()[-200:])


def _carries_sysproxy(run):
    """Does the system proxy (or the guard's plan to turn it back on) rely on WARP? With another connection active, disconnecting WARP must not turn it off."""
    if active_source(run)[0] == "warp":
        return True
    port = warp_info(run)["proxy_port"]
    return any(s["enabled"] and s["port"] == port for s in sysproxy_info(run)["services"])


def warp_disconnect(run=None, state_path=None):
    """Returns the list of network services whose system proxy was turned off along with it."""
    run = run or _run
    # Always, not only while the system proxy is on: when the guard has already turned it off (WARP stopped serving), the plan to "turn it back on once WARP
    # recovers" and the last_off record must still be canceled. Otherwise a stale alert stays behind and the system proxy turns on by itself as soon as WARP is
    # connected again. sysproxy_off is idempotent (nothing is restored when it is already off).
    # Strict mode: the system proxy is left pointing at the disconnected WARP on purpose, so traffic is held and does not go out without a proxy.
    restored = sysproxy_off(run, state_path) if _carries_sysproxy(run) and not _holding(run, state_path) else []  # first: a system proxy pointing at a dead WARP cuts the internet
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
        sysproxy_off(run)  # the system proxy must not point at a proxy that is about to disappear
    r = _warp(["mode", mode], run=run)
    if r.returncode:
        raise WarpError("warp-cli mode gagal: " + (r.stderr or r.stdout).strip()[-200:])
    after = warp_info(run)
    if after["mode"] != mode:
        raise WarpError(f"mode tidak berubah (sekarang '{after['mode']}')")
    if before["state"] == "connected" and after["state"] != "connected":
        _warp(["connect"], run=run)  # changing the mode disconnects; connect again as before


# ----------------------------------------------------------------- exit IP test


# Common curl exit codes when the network or the proxy is stalling, in the user's language.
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
    """port = local port of the connection under test; None = direct, without a proxy."""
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
    """One retry after a short pause: a proxy network stalls for a few seconds now and then (RTT goes up, connections are reset one after another), so an
    immediate retry often runs into the same trouble."""
    run = run or _run
    d, err = _trace_once(port, run)
    if err:
        sleep(RETRY_PAUSE_S)
        d, err = _trace_once(port, run)
    return d, err


def ip_check(run=None):
    """The IP the outside world sees: direct vs through the active connection. Full addresses are not returned, only masked ones. Both paths are checked at the
    same time so that a retry still fits in the panel's time limit (45 s)."""
    from concurrent.futures import ThreadPoolExecutor

    from labcli import tun

    sid, port = active_source(run)
    covered = tun.active()
    if covered and sid == "warp" and _full_is_ours():
        port = None  # a full tunnel has no proxy port: the normal path of this Mac already goes through WARP
    # all apps go through the connection, this curl too: the IP without a proxy cannot be measured
    with ThreadPoolExecutor(2) as ex:
        fd, fv = ex.submit(lambda: ({}, NO_DIRECT)) if covered else ex.submit(_trace, None, run), ex.submit(_trace, port, run) if sid else ex.submit(lambda: ({}, NONE_CHOSEN))
        (direct, derr), (via, verr) = fd.result(), fv.result()
    out = {
        "source": sid,
        "direct": {"ip": mask_ip(direct.get("ip")), "colo": direct.get("colo", ""), "warp": direct.get("warp", ""), "error": derr},
        "proxy": {"ip": mask_ip(via.get("ip")), "colo": via.get("colo", ""), "warp": via.get("warp", ""), "error": verr},
    }
    # WARP itself reports whether traffic really goes through its network; for other connections a different IP is proof enough.
    out["hidden"] = bool(direct.get("ip") and via.get("ip") and direct["ip"] != via["ip"] and (sid != "warp" or via.get("warp") in ("on", "plus")))
    # One of the paths failed: they cannot be compared. That is no proof of a leaking IP, so do not report "not hidden".
    out["unknown"] = not (direct.get("ip") and via.get("ip"))
    out["at"] = int(time.time())
    if sid and not out["unknown"]:
        _remember_check(sid, via, direct, out["at"])
    return out


def _remember_check(sid, via, direct, at):
    """The result of Check IP is also used by the row of the connection, so that the two never disagree."""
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
    """(the active ones, all registered ones). A failed reading = an error, not "no services": a proxy that is still on would be taken for off."""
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
    """Strict mode: a dead connection does not cause the system proxy to be turned off. Only the setting; the system proxy itself is not touched here. Turned
    off while traffic is being held: the guard goes back to its normal behavior at the next check."""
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
    """The settings from before the panel's proxy was turned on. The panel's own proxy is not an original setting (its record was lost, or the service was
    renamed while it was on): if it were recorded as it is, turning it off would turn it on again."""
    bypass = service_bypass(svc, run)
    if not is_ours(cur):
        return {"prev_enabled": cur["enabled"], "prev_server": cur["server"], "prev_port": cur["port"], "prev_bypass": bypass}
    added = set(bypass_list()) - set(MACOS_BYPASS)
    return {"prev_enabled": False, "prev_server": "", "prev_port": 0, "prev_bypass": [x for x in bypass if x not in added]}


def _restore_socks(svc, server, port, enabled, run):
    """Write the old address and port back (even when empty), and only THEN set on/off. This order is mandatory: macOS turns the proxy on every time its
    address is set, so without the last step an 'empty' proxy would end up on."""
    _ns(["-setsocksfirewallproxy", svc, server, str(port)], run)
    _ns(["-setsocksfirewallproxystate", svc, "on" if enabled else "off"], run)


def sysproxy_on(run=None, state_path=None, wait=True, from_guard=False):
    """from_guard=True: called by the guard itself. Its agent is clearly loaded already, and reloading it (bootout) from inside would mean killing itself."""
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
        if any(x is not None for x in stale):  # turned on (by you or the guard): nothing is waiting or held anymore
            save_state(state, state_path)
        if not from_guard:
            install_guard()  # failure = undone as well: without the guard, a connection that dies later cuts the internet with no time limit
    except WarpError:
        # Services that already went through the old connection are put back on it, not turned off: a failed switch must not make apps go out without a proxy.
        for svc, old_port in moved:
            _ns(["-setsocksfirewallproxy", svc, PROXY_HOST, str(old_port)], run)
            _ns(["-setsocksfirewallproxystate", svc, "on"], run)
        back = {svc for svc, _ in moved}
        with contextlib.suppress(WarpError):  # the reported reason stays the first failure
            sysproxy_off(run, state_path, only=[svc for svc in done if svc not in back], keep_guard=True)
        raise
    return done


def sysproxy_off(run=None, state_path=None, only=None, keep_guard=False):
    """Put the system proxy back exactly as it was before it was turned on (including the old bypass list). Idempotent. Whatever turns out to be still on is
    reported as an error and its record is kept for the next attempt. Disabled services are put back too: their proxy is stored there.
    keep_guard=True (only from the guard itself): do not cancel the plan to turn it back on automatically, and do not remove the guard."""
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
    if only is None:  # services that were removed from macOS: nothing is left to put back, and the guard does not have to wait for them
        state["services"] = {k: v for k, v in state["services"].items() if k in known}
    if not keep_guard:
        state.pop("guard", None)  # turned off on purpose (by you, by disconnecting WARP, by uninstalling): cancel the automatic turn-on
        state.pop("last_off", None)
        state.pop("held", None)
    save_state(state, state_path)
    if stuck:
        raise WarpError(f"proxy sistem masih menyala untuk {', '.join(stuck)}; coba lagi, atau matikan di Pengaturan Sistem > Jaringan")
    if not state["services"] and not keep_guard:
        remove_guard()
    return restored


# ----------------------------------------------------------------- guard (LaunchAgent)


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
    try:  # the file first: when the guard itself calls this, bootout kills this process on the spot
        PLIST.unlink()
    except OSError:
        pass
    _launchctl("bootout", f"gui/{os.getuid()}/{LABEL}")


def _glog(msg):
    print(time.strftime("%F %T"), msg, flush=True)


def _no_port_to_guard(run, state_path):
    """All apps coverage runs WARP as a full tunnel. That has no proxy port, so a port that does not answer is not a dead connection: the system proxy goes off for
    good, without a record of an outage and without a plan to turn it back on. Also clears the record that an older version left behind."""
    if sysproxy_info(run)["enabled"]:  # logged first: removing the guard ends this process
        _glog("semua aplikasi sudah lewat terowongan Cloudflare WARP: proxy sistem tidak dipakai dan dimatikan")
    try:
        sysproxy_off(run, state_path)
    except WarpError as e:
        _glog("gagal mematikan proxy sistem: " + str(e))
        return "waiting"
    return "idle"


def guard_once(run=None, state_path=None, now=None):
    """Called every GUARD_INTERVAL s by the LaunchAgent. The system proxy is on but the active connection does not serve: wait GUARD_GRACE s (WARP's local
    proxy often refuses for a moment and then recovers by itself); if it still fails, turn the system proxy off so that the internet does not die with it
    and RECORD it in the log. The guard stays alive: once the source has served steadily for GUARD_RESTORE_STABLE s, the system proxy is turned back on
    (for at most GUARD_AUTO_MAX s). Turning it off on purpose (panel, lab, disconnecting the WARP in use) cancels that. Strict mode: the system proxy is
    never turned off here, it is only recorded that traffic is held. Result: ok | waiting | disabled | held | restored | idle | gave-up."""
    from labcli import proxysrc

    run = run or _run
    now = time.time() if now is None else now

    if proxysrc.active_id() == "warp" and _full_is_ours() and warp_info(run)["full"]:
        return _no_port_to_guard(run, state_path)

    def serving():
        sid, port = active_source(run)
        if sid is None:  # none chosen: never fall back to WARP
            return False
        return warp_info(run)["proxy_alive"] if sid == "warp" else _port_serving(sid, port, probe=True)

    def chosen(st):
        """The user's choices that void the result of this check when they change: the connection, the configured services, and the plan to turn it back on."""
        return proxysrc.active_id(), st["services"], (st.get("guard") or {}).get("auto_off")

    state = load_state(state_path)
    seen = chosen(state)
    g = state.setdefault("guard", {})

    def check():
        """(serving, still valid). Checking a dead connection can take more than ten seconds; if in the meantime the system proxy is turned off, the plan is
        canceled, or the connection is changed, the result must not be used: the next round starts from the new state."""
        ok = serving()
        return ok, chosen(load_state(state_path)) == seen

    def keep():
        """Only the guard's own records are written; the rest is read again, so that a strict mode changed just now is not overwritten by an old copy."""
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
        """sysproxy_on and sysproxy_off called by the guard itself change the service records too; that is not a cancellation by the user."""
        nonlocal seen
        now_there = chosen(load_state(state_path))
        if now_there[2] == seen[2]:
            seen = (seen[0], *now_there[1:])

    if not sysproxy_info(run)["enabled"]:
        if state.pop("held", None) is not None:  # turned off in System Settings: nothing is held anymore
            keep()
        auto = g.get("auto_off")
        if not isinstance(auto, dict):
            if not state["services"]:
                remove_guard()
            return "idle"
        if active_source(run)[0] is None:  # the connection was removed: there is nothing left to turn back on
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
        # On again (by the guard, the panel, or macOS Settings): record when, so that the log and the panel show how long it was off.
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
    state["last_off"] = {"off_at": now}  # outside "guard": it survives turning on again, so that the panel can say when and for how long
    keep()
    try:
        sysproxy_off(run, state_path, keep_guard=True)
    except WarpError as e:  # not off yet: do not record it as if it were, and try again in the next round
        _glog("gagal mematikan proxy sistem: " + str(e))
        own_change()
        del g["auto_off"]
        g["fail_since"], state["last_off"] = since, before
        keep()
        return "waiting"
    _glog("koneksi %s tidak melayani selama %d dtk: proxy sistem dimatikan sementara, menyala lagi otomatis saat koneksi itu pulih" % (source_name(), int(now - since)))
    return "disabled"


# ----------------------------------------------------------------- install and remove (guided, sudo password through stdin)

BREW_BIN = "/opt/homebrew/bin/brew"
CASK = "cloudflare-warp"
INSTALLER = "/usr/sbin/installer"
PKGUTIL = "/usr/sbin/pkgutil"
SIGNER = re.compile(r"^\s*1\. Developer ID Installer: .*\(68WVV388M8\)$", re.M)  # Cloudflare's Team ID; the file name alone already contains "Cloudflare"
UPDATER = APP + "/Contents/Resources/warp-updater"  # Cloudflare's official way: the same as uninstall.sh -f


def is_installed():
    return os.path.isdir(APP) or cli_path() is not None


def _put_package(runner, run):
    """Download, check, then install the package. Returns the steps that were completed."""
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
    """Install WARP. Order: download the package (Homebrew verifies the checksum, no sudo) -> check the signature -> a single `installer` step (sudo, password
    through stdin) -> register -> proxy mode. It does NOT connect: a new installation defaults to the full tunnel, which cuts Tailscale off, so proxy mode
    is set first and connecting is a separate step."""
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
    steps = [] if there else _put_package(runner, run)  # the previous installation stopped before registering: continue from there
    for _ in range(tries):
        p = cli_path()
        if p and parse_state(run([p, "status"], timeout=10).stdout)[0] != "unavailable":
            break
        sleep(2)
    else:
        raise WarpError("WARP terpasang tetapi daemon belum menjawab; coba lagi beberapa saat atau mulai ulang Mac")
    finished()  # readable only once the daemon answers; the mode belongs to the user
    p = cli_path()
    if not warp_info(run)["registered"]:
        r = run([p, "--accept-tos", "registration", "new"], timeout=60)
        if r.returncode:
            raise WarpError("pendaftaran gagal: " + (r.stderr or r.stdout).strip()[-200:])
        steps.append("daftar")
    run([p, "disconnect"], timeout=15)  # just in case: make sure there is no full connection before the mode is set
    r = run([p, "mode", "proxy"], timeout=15)
    if r.returncode:
        raise WarpError("gagal mengatur mode proxy: " + (r.stderr or r.stdout).strip()[-200:])
    steps.append("mode proxy")
    return steps


def warp_uninstall(runner, run=None):
    """Remove WARP the official Cloudflare way. Same as removing any other connection: refused while the system proxy is on through WARP, and when WARP was
    the chosen one, no connection is chosen afterwards."""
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


# ----------------------------------------------------------------- combined status and commands


def status(run=None):
    info = warp_info(run)
    info["sysproxy"] = sysproxy_info(run)  # also without WARP: the system proxy can use another connection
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
            if sys.stdout.isatty():  # LaunchAgent: the log holds only events (guard_once writes them itself), not an "ok" every 15 s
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
        print(f"{PROG}:", e, file=sys.stderr)
        return 1


def _install_cmd(a):
    from labcli.firewall import EXIT_BAD_PASSWORD, Runner, check_sudo_password, read_password_stdin

    pw = None
    if getattr(a, "password_stdin", False):
        pw = read_password_stdin()
        if not check_sudo_password(pw):
            print(f"{PROG}: password sudo salah", file=sys.stderr)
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
            print("    bila macOS meminta persetujuan (Pengaturan Sistem > Umum > Item Login & Ekstensi), setujui di layar Mac ini. Langkah:", ", ".join(steps))
        else:
            print("OK: WARP dicopot. Langkah:", ", ".join(steps))
        return 0
    finally:
        runner.cleanup()
