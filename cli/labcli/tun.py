"""The "All apps" coverage (TUN): the side WITHOUT root. Builds the install script that the owner runs with sudo, reads the state, and writes requests.

This module and the panel never become root. Only tunroot/tun.sh and the copy of mihomo whose fingerprint is pinned in PINS run as root, both in a folder owned
by root. The only way in is the file box/request: one fixed command line plus the IP addresses of the VPN servers (see parse_request in tun.sh). Accounts,
passwords, and server names are never sent: the TUN only forwards to the SOCKS port of the connection on 127.0.0.1.

UDP (link): 1 = also goes through the connection, only when it is proven to carry UDP; 0 = refused; 2 = WARP uses its own full tunnel (warpfull).

The time limit of a trial, the return of the routes, and the hold of strict mode are enforced on the root side, not here: all of that keeps working even when
the panel is down.
"""

import contextlib
import hashlib
import ipaddress
import json
import os
import plistlib
import secrets
import socket
import stat
import subprocess
import sys
import time
from pathlib import Path

from labcli import mihomo, proxyacct, warp, warpfull
from labcli import proxysrc as P
from labcli.core import PROG

SRC = Path(__file__).with_name("tunroot")
DIR = Path("/Library/MacPanelTun")
LABEL = "com.macminiops.tun"
PLIST = f"/Library/LaunchDaemons/{LABEL}.plist"
ROOT_UID = 0
TRIAL_S = 180
MAX_EP = 32
STALE_S = 30
LINK = "utun233"  # the interface that tun.sh makes
VERSION = "1.19.35"
# macOS -> (SHA-256 of the Homebrew package, SHA-256 of bin/mihomo inside it). Updated with a MacPanel release, after the rules were tested with that version.
PINS = {
    "27": ("69ea635a71b952d7d91787d234346012c02fc343993bc20109c64b799e3ac6d9", "e98f360d6862318c198f439a6680653cadb55feb30378e79064123cc791c1b65"),
    "26": ("fc7b4b6fad9e6687ffbefb46be97c2cd194fa8bacd0d5f8fdbc838291555be98", "3a1a23641d66e62cbbe07ed03ab81ecb5e2b5ab7d5e3ad34c24c8fbad20c4dad"),
    "15": ("277d03bcf9dec4dc30b38758b52dd9d1a0025935695066de14340043bd8a712a", "39c660a7563c32e232634e3293b01fb7337370a35ede4a83191af9fa14c3810f"),
}
FAKE_NET = ipaddress.ip_network("198.18.0.0/15")

NOTE = warp.STATE_DIR / "tun-setup.json"  # a new setup while it is on: in progress, or failed to turn it on again. Also read by internal/warp/outage.go
SETUP_S = 900  # seconds; a new setup that takes longer than this must have been interrupted
LOOKS, LOOK_S = 3, 4  # after setting up again, the trial is looked at this many times, this many seconds apart, before it is kept
MESSAGE_S = 600  # seconds that the message with the result of a trial is shown in the panel
ACTIVE = ("starting", "trial", "on", "held")
STATES = (*ACTIVE, "off", "waiting", "failed")
# Reasons from tun.sh and from preflight(). The panel translates them through the error catalog (err.tun.<code>).
WHY_TEXT = {
    "absent": "cakupan Semua aplikasi belum disiapkan di Mac ini",
    "outdated": "bagian root-nya dari versi lama; jalankan lagi penyiapannya",
    "unloaded": "bagian root-nya tidak berjalan sesudah dihentikan darurat; jalankan lagi penyiapannya atau mulai ulang Mac",
    "no_answer": "bagian root-nya tidak menjawab; tidak ada yang berubah",
    "warp_mode": "Cloudflare WARP tidak dalam mode Proxy, jadi keduanya akan berebut rute; ganti dulu mode WARP ke Proxy",
    "fake_ip": "DNS di jaringan ini menjawab dengan alamat pengganti (198.18.x.x) yang hanya dikenal router; nyalakan DNS terenkripsi dulu (tab DNS, atau `macpanel doh on`)",
    "health": "koneksi yang dipilih tidak bisa keluar ke internet",
    "no_network": "tidak ada rute internet di Mac ini",
    "other_vpn": "VPN lain sedang memegang rute internet Mac ini; matikan dulu",
    "process_unseen": "macOS tidak memberi tahu aplikasi pemilik sambungan, jadi Tailscale dan VPN Anda tidak bisa dikecualikan dengan aman",
    "fence": "rute penahan mode ketat tidak bisa dipasang",
    "tun_failed": "antarmuka TUN tidak bisa dibuat",
    "tailscale_moved": "rute Tailscale ikut berubah",
    "no_internet": "internet tidak jalan lewat koneksi ini",
    "crash": "program TUN berhenti sendiri",
    "dead": "koneksi yang dipilih tidak menjawab",
    "untrusted": "berkas bagian root berubah atau bukan milik root; jalankan lagi penyiapannya",
    "interrupted": "terhenti karena Mac atau layanannya dimulai ulang",
    "emergency": "dihentikan darurat dari Terminal",
    "carries": "semua aplikasi masih keluar lewat koneksi ini; matikan proxy dulu, baru hapus koneksinya",
    "tailscale_lost": "Tailscale terputus selama WARP memegang semua lalu lintas, jadi akses jarak jauh akan hilang; dibatalkan",
    "busy": "Semua aplikasi sedang menyala; matikan proxy dulu",
    "setup": "penyiapan ulangnya gagal",
    "setup_wait": "koneksi yang dipakai sedang tidak menjawab, jadi Semua aplikasi tidak bisa dinyalakan lagi sesudah disiapkan ulang; tunggu sampai pulih, atau matikan proxy dulu",
    "remote_lost": "Tailscale terputus sesudah disiapkan ulang, jadi akses jarak jauh akan hilang",
}
NOW_OFF = "Semua aplikasi sekarang MATI dan aplikasi di Mac ini keluar tanpa proxy; sebabnya: {reason}"


def fail(code):
    return P.SourceError(WHY_TEXT[code])


# ------------------------------------------------------------------ root scripts


def _part(name, over):
    fields = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "DIR": str(DIR),
        "PLIST": PLIST,
        "LABEL": LABEL,
        "TRIAL": str(TRIAL_S),
        "GRACE": str(warp.GUARD_GRACE),
        "PROBE": "15",
        "FUSE": "15",
        "SETTLE": "10",
        "HANG": "90",
        "VERSION": VERSION,
        "LOCAL": mihomo.BIN,
        "CLI": "macpanel",
        **over,
    }
    text = (SRC / name).read_text(encoding="utf-8").rstrip("\n")
    for k, v in fields.items():
        text = text.replace(f"@{k}@", v)
    return text


def daemon_plist(folder=None):
    """Starts at boot, but tun.sh exits at once when the mode was never confirmed. A new request wakes it up through WatchPaths."""
    d = str(folder or DIR)
    return {
        "Label": LABEL,
        "ProgramArguments": ["/bin/bash", f"{d}/tun.sh", "run"],
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "WatchPaths": [f"{d}/box/request"],
        "ThrottleInterval": 5,
        "ExitTimeOut": 30,
        "StandardOutPath": "/dev/null",
        "StandardErrorPath": "/dev/null",
    }


def script(kind, **over):
    """The text of the script for the owner: "install" (it contains the three root scripts) or "remove"."""
    if kind == "remove":
        return _part("remove.sh", over) + "\n"
    return _install(over).replace("@REV@", _rev(over))


def _install(over):
    inner = {f"{n.upper()}_SH": _part(f"{n}.sh", over) for n in ("tun", "stop", "remove")}
    pins = "\n".join(f"  {v}) BOTTLE={b} BIN={x} ;;" for v, (b, x) in PINS.items())
    xml = plistlib.dumps(daemon_plist(over.get("DIR"))).decode().rstrip("\n")
    return _part("install.sh", {**over, "PINS": pins, "PLIST_XML": xml, **inner}) + "\n"


def _digest(body):
    return hashlib.sha256(body.encode()).hexdigest()[:12]


def _rev(over):
    """The name of our command is only printed by the installer and is in none of the files it installs. So it counts as it was before 1.10.0: another name would ask
    everybody for the password of the Mac, and turn All apps off, to install the same files again."""
    return _digest(_install({**over, "CLI": "lab"}))


def revision():
    """A marker of what the install script contains; when it differs from the installed one, the root part has to be set up again."""
    return _rev({})


# ------------------------------------------------------------------ state


def _read(name):
    try:
        with open(DIR / name, encoding="utf-8") as f:
            return f.read(4096)
    except (OSError, UnicodeDecodeError):
        return ""


def raw_status():
    """status.json from the root side, or None when it is not installed. Unknown contents are not passed on."""
    try:
        d = json.loads(_read("box/status.json"))
    except ValueError:
        return None
    if not isinstance(d, dict) or d.get("state") not in STATES:
        return None
    num = lambda k: d[k] if isinstance(d.get(k), int) and not isinstance(d.get(k), bool) else 0  # noqa: E731
    out = {k: num(k) for k in ("port", "left", "since", "beat", "link")}
    out |= {"state": d["state"], "reason": str(d.get("reason", "")), "strict": d.get("strict") is True, "answers": d.get("answers") is not False}
    return out | {"nonce": str(d.get("nonce", "")), "changed": str(d.get("changed", "")), "kept": d.get("kept") is True}


def _expired(st):
    """The message of a failed or expired trial goes away by itself. A mode that was kept and failed later, and a network that is not back yet, do not."""
    told = st["state"] == "failed" or (st["state"] == "off" and st["reason"] not in ("", "stopped"))
    return told and not st["kept"] and not st["changed"] and time.time() - st["since"] > MESSAGE_S


def _silent(st):
    return abs(time.time() - st.get("beat", time.time())) > STALE_S


def _after_move(sleep=time.sleep):
    """The state after the switch in progress is done. Stuck = an error, not silently skipped."""
    st = raw_status()
    for _ in range(100):
        if not st or st["state"] != "starting" or _silent(st):
            break
        sleep(0.5)
        st = raw_status()
    if st and st["state"] == "starting":
        raise fail("no_answer")
    return st


def loaded():
    return P._run(["/bin/launchctl", "print", f"system/{LABEL}"]).returncode == 0


def active(st=None):
    """The traffic of all apps is going through the TUN (or is held by it)."""
    st = st or raw_status()
    return bool(st) and st["state"] in ACTIVE


def carrying():
    """A mode that was kept: switching the connection moves all apps with it (sync)."""
    st = raw_status()
    return bool(st) and st["state"] in ("on", "held", "waiting")


def loose():
    """All apps go through the proxy and it works, but other ways out are allowed. Not while strict mode promises that nothing leaves without the proxy: by what the
    owner chose and by what is in effect, because nothing else stops a socket that is bound to Wi-Fi."""
    st = raw_status()
    return bool(st) and st["state"] in ("trial", "on") and not st["strict"] and not warp.is_strict() and not _silent(st)


def in_the_way():
    """A dead old connection also blocks tests of others: the strict mode fence stands without a core, or WARP in full mode hangs and holds the routes."""
    st = raw_status()
    if not st or (st["link"] != 2 and st["state"] != "held"):
        return False
    return P.outside() is False if st["state"] != "held" else st["link"] == 2 or st["reason"] not in ("", "dead")  # "dead" other than WARP: core still running


def uses(port):
    """The All apps coverage is using the connection on this port, or is waiting for it to recover."""
    st = raw_status()
    return bool(st) and st["state"] in (*ACTIVE, "waiting") and st["port"] == port


def need_free(port):
    if uses(port):
        raise fail("carries")


def source_of(port, reg=None):
    if port == warp.PROXY_PORT:
        return "warp"
    return next((i for i, s in (reg or P.load())["sources"].items() if s["port"] == port), None) if port else None


def status():
    st = raw_status()
    if st is None:
        return {"installed": False, "state": "absent", "trial": TRIAL_S}
    st.pop("nonce")
    beat = st.pop("beat")
    st["udp"] = st.pop("link") in (1, 2)
    if _expired(st):
        st |= {"state": "off", "reason": ""}
    st["state"] = "unknown" if st["state"] in (*ACTIVE, "waiting") and abs(time.time() - beat) > STALE_S else st["state"]
    return {"installed": True, **st, "source": source_of(st["port"]), "outdated": _read("version").strip() != revision(), "loaded": loaded(), "trial": TRIAL_S, "folder": str(DIR)}


# ------------------------------------------------------------------ requests


def tailscale_hosts(run=None):
    """Addresses of the devices and relays that Tailscale is using. The selected connection can go through Tailscale, so its sockets must not change routes."""
    from labcli.netcheck import ENV
    from labcli.tailscale import find_cli

    exe = find_cli()
    if not exe:
        return []

    def ask(*argv):
        try:
            return json.loads((run or subprocess.run)([exe, *argv], env=ENV, capture_output=True, text=True, timeout=8).stdout)
        except (OSError, ValueError, subprocess.SubprocessError):
            return {}

    st = ask("status", "--json")
    out = [(p.get("CurAddr") or "").rpartition(":")[0].strip("[]") for p in (st.get("Peer") or {}).values()]
    home = (st.get("Self") or {}).get("Relay")
    for r in (ask("debug", "derp-map").get("Regions") or {}).values() if home else ():
        if r.get("RegionCode") == home:
            out += [n.get(k, "") for n in r.get("Nodes") or [] for k in ("IPv4", "IPv6")]
    return [x for x in out if x]


def endpoints(sid, reg):
    """The public IP addresses of this connection's VPN servers; the one in use comes first. Only for the direct way around the TUN (prevents a loop)."""
    s = reg["sources"].get(sid) or {}
    hosts = []
    if s.get("kind") == "custom":
        hosts = [s["host"]]
    elif s.get("kind") == "proxy":
        doc, now = mihomo.load_doc(sid), mihomo.current(mihomo.snapshot(), sid)
        hosts = [x["proxy"]["server"] for x in sorted(mihomo.usable(doc), key=lambda x: x["key"] not in (now, s.get("pick")))]
    found = proxyacct.resolve(hosts[: MAX_EP * 2])
    out = []
    for h in dict.fromkeys(hosts[: MAX_EP * 2]):
        for a in map(ipaddress.ip_address, found.get(h, [])):
            text = a.exploded
            if a.is_global and not a.is_multicast and (a.version == 4 or text[0] in "23") and text not in out:
                out.append(text)
    out = out[: MAX_EP // 2]
    for h in tailscale_hosts():
        try:
            a = ipaddress.ip_address(h)
        except ValueError:
            continue
        if a.is_global and not a.is_multicast and (a.version == 4 or a.exploded[0] in "23") and a.exploded not in out:
            out.append(a.exploded)
    return out[:MAX_EP]


def request_text(act, port=0, strict=False, eps=(), nonce=None, now=None, link=0):
    head = f"v2 {nonce or secrets.token_hex(8)} {int(now or time.time())} {act} {int(port)} {int(bool(strict))} {int(link)}"
    return "\n".join([head, *(f"ep {e}" for e in eps), "end"]) + "\n"


def _write(text):
    """Fill the file that root has prepared. Never creates a file or follows a symlink; its folder must belong to root."""
    box = DIR / "box"
    try:
        if box.is_symlink() or box.stat().st_uid != ROOT_UID:
            raise fail("untrusted")
        fd = os.open(box / "request", os.O_WRONLY | os.O_NOFOLLOW)
        with os.fdopen(fd, "wb") as f:
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode) or st.st_uid != os.getuid():
                raise fail("untrusted")
            f.truncate(0)
            f.write(text.encode())
    except OSError:
        raise fail("no_answer") from None


def send(act, port=0, strict=False, eps=(), wait=50, sleep=time.sleep, link=0, then=None):
    """Send a request and wait for the state after it. `then` runs once the request is written, before the wait. No answer at all in 15 seconds = no_answer."""
    nonce = secrets.token_hex(8)
    _write(request_text(act, port, strict, eps, nonce, link=link))
    if then:
        then()
    for i in range(wait * 2):
        st = raw_status()
        if st and st["nonce"] == nonce and st["state"] != "starting":
            return st
        if i == 30 and not (st and st["nonce"] == nonce):
            break
        if act == "off" and nonce not in _read("box/request"):  # there is only one file; another request at the same time must not swallow the off command
            _write(request_text("off", nonce=nonce))
        sleep(0.5)
    raise fail("no_answer")


def need_ready():
    st = status()
    if not st["installed"]:
        raise fail("absent")
    if st["outdated"]:
        raise fail("outdated")
    if not st["loaded"]:
        raise fail("unloaded")
    return st


def _looked_up():
    """The addresses of one site according to macOS DNS; empty when DNS does not answer."""
    try:
        return {a[4][0] for a in socket.getaddrinfo("www.gstatic.com", 443, socket.AF_INET, socket.SOCK_STREAM)}
    except OSError:
        return set()


def _names_are_fake():
    return any(ipaddress.ip_address(x) in FAKE_NET for x in _looked_up())


def _startable(run=None, dead="dead"):
    """(id, port) of the selected connection, once it is certain that it can carry all apps. `dead` = the reason when the connection does not answer."""
    info = warp.warp_info(run)
    sid, port = warp.active_source(run)
    if sid is None:
        raise warp.WarpError(warp.NONE_CHOSEN)
    if sid == "warp":
        port = warp.PROXY_PORT
        if info["state"] != "connected":
            raise fail(dead)
    else:
        if info["cli"] and info["mode"] != "proxy":
            raise fail("warp_mode")
        if not warp.egress_info(run)["proxy_alive"]:
            raise fail(dead)
    if _names_are_fake():
        raise fail("fake_ip")
    return sid, port


def trial(run=None):
    """Start a trial. The checks here only serve to give a clear reason; the root side repeats the ones that decide."""
    st = need_ready()
    if st["state"] in ACTIVE:
        return st
    sid, port = _startable(run)
    if sid == "warp":
        return _trial_warp(run)
    st = send("trial", port, warp.is_strict(), endpoints(sid, P.load()), link=_udp_link(sid, port))
    return _tried(st)


def _udp_link(sid, port):
    """1 when the connection is proven to carry UDP, otherwise 0."""
    reg = P.load()
    if (reg["sources"].get(sid) or {}).get("kind") != "proxy":
        with contextlib.suppress(P.SourceError):
            P.own_dns(sid, reg["sources"].get(sid) or {})
        return int(warpfull.carries_udp(port))
    with contextlib.suppress(P.SourceError):
        mihomo.apply(reg)
    if warpfull.carries_udp(port):
        return 1
    # Proven on 2026-12-24: the file already allowed UDP, but the running mihomo still used the old contents.
    with contextlib.suppress(P.SourceError):
        mihomo.reload()
    return int(warpfull.carries_udp(port))


def _tried(st):
    if st["state"] != "trial":
        raise fail(st["reason"] if st["reason"] in WHY_TEXT else "no_answer")
    return st


def _drop_sysproxy(run=None):
    """WARP as a full tunnel has no proxy port, and all apps already go through it. A system proxy that stays on would cut off the apps that follow it."""
    if warp._carries_sysproxy(run):
        warp.sysproxy_off(run)


def _trial_warp(run=None):
    """WARP uses its own full tunnel. Whatever fails, WARP goes back to Proxy mode."""
    remote = warpfull.tailscale_online()
    try:
        warpfull.begin(run)
        st = _tried(send("trial", warp.PROXY_PORT, warp.is_strict(), endpoints("warp", P.load()), link=2, then=lambda: warpfull.up(run)))
        if remote and not warpfull.wait_tailscale():
            raise fail("tailscale_lost")
        _drop_sysproxy(run)
        return raw_status() or st
    except warp.WarpError:
        with contextlib.suppress(warp.WarpError):
            send("off")
        warpfull.restore(run)
        raise


def keep():
    st = send("confirm")
    if st["state"] not in ("on", "held"):
        raise fail("no_answer")
    _forget()
    sync()  # the connection or strict mode may have been changed during the trial
    return st


def off(run=None):
    """Safe to call at any time, also when it is not installed or already off. A new setup that is in progress will not turn it on again."""
    _forget()
    return _halt(run)


def _halt(run=None):
    """WARP is put back last, also when the root side does not answer."""
    try:
        return _off()
    finally:
        warpfull.restore(run)


def _off():
    st = raw_status()
    if st is None or (st["state"] == "off" and st["reason"] in ("", "stopped") and not st["changed"]):
        return st
    if st["state"] in ("off", "failed") and not loaded():
        return st
    # Already off but still carrying a message (failed, time ran out): this request clears it, also from the alerts of the panel.
    st = send("off")
    if st["state"] != "off":
        raise fail("no_answer")
    return st


def sync(run=None, udp=False):
    """The selected connection or strict mode changed: adapt what was already confirmed. Nothing is sent during a trial or while it is off.
    udp=True: the server within the same connection changed, so its UDP support is checked again."""
    st = _after_move()
    if not st or st["state"] not in ("on", "held", "waiting"):
        return False
    sid, port = warp.active_source(run)
    strict = warp.is_strict()
    if sid is None:
        return False
    same = port == st["port"]
    link = 2 if sid == "warp" else st["link"] if same and not udp else _udp_link(sid, port)
    if same and strict == st["strict"] and link == st["link"]:
        return False
    was, then = st["link"], None
    if link == 2 and was != 2:
        warpfull.begin(run)
        then = lambda: warpfull.up(run)  # noqa: E731
    elif was == 2 and link != 2:
        then = lambda: warpfull.restore(run)  # noqa: E731
    send("set", port, strict, endpoints(sid, P.load()), link=link, then=then)
    if link == 2:
        _drop_sysproxy(run)
    return True


LATE_S = 30  # a periodic test on the root side that began through the old connection (up to 12 seconds), then one more round of tests (15 seconds)


def follow(sleep=time.sleep):
    """sync() after another connection was selected. An error when it does not come on there, so that the caller goes back to the old connection."""
    if not sync():
        return False
    st = raw_status()
    for _ in range(LATE_S * 2):  # strict mode: a "dead" result of the OLD connection may be read only after the switch, and is gone with the next test
        if not st or (st["state"], st["reason"]) != ("held", "dead"):
            break
        sleep(0.5)
        st = raw_status()
    if not st or st["state"] != "on":
        raise fail(st["reason"] if st and st["reason"] in WHY_TEXT else "no_answer")
    return True


# ------------------------------------------------------------------ setting up again while it is on
#
# install.sh stops the old one and always ends up off. If it was on before, this is where it is turned on again; if that is not possible, this is said plainly
# and stays visible in the panel. The reply of the command alone is not enough: the browser on this Mac loses its connection when the routes move.


def _note():
    try:
        d = json.loads(NOTE.read_text())
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) and isinstance(d.get("at"), (int, float)) else {}


def _forget():
    NOTE.unlink(missing_ok=True)


def setting_up():
    """It is being set up again, and the process that will turn it on again is still alive."""
    n = _note()
    if not isinstance(n.get("pid"), int) or time.time() - n["at"] > SETUP_S:
        return False
    try:
        os.kill(n["pid"], 0)
    except (OSError, OverflowError):
        return False
    return True


def shown():
    """The state for the panel: status(), except when the root side can only say "off" while it is being set up again or failed to come back on."""
    st, n = status(), _note()
    if not n or st["state"] in (*ACTIVE, "waiting"):
        return st
    if setting_up():
        return st | {"state": "starting", "reason": ""}
    if st["state"] == "unknown":
        return st
    return st | {"state": "failed", "reason": n.get("why") or "interrupted", "kept": True, "since": int(n["at"])}


def _was_on(act):
    """On and confirmed, so it must be on again after a new setup. While it is on, everything else is refused BEFORE anything is stopped: removing it, a trial
    that is not confirmed yet, and a connection that would not be able to come on again (strict mode, if it is holding traffic, would open)."""
    st = raw_status()
    if not st or st["state"] not in (*ACTIVE, "waiting"):
        return False
    kept = act == "setup" and st["state"] in ("on", "held", "waiting")
    if _silent(st):  # one that is stuck is exactly the case where a new install must be possible
        return kept
    if not kept:
        raise fail("busy")
    if st["state"] != "on" or not st["answers"]:
        raise fail("setup_wait")
    _startable(dead="setup_wait")
    return True


def _calm():
    """Right after the install, launchd runs the service once without a request (a request that arrives at that moment can be missed), and DNS can be silent
    for a few seconds because the routes have just moved."""
    end = time.monotonic() + 40
    while time.monotonic() < end and ("pid = " in P._run(["/bin/launchctl", "print", f"system/{LABEL}"]).stdout or not _looked_up()):
        time.sleep(1)


def _back_on(remote):
    """Turn it on again the same way as the button: a trial, looked at a few times, then kept. Normally the user's browser does the looking; here there is
    none, so Tailscale (`remote`) proves that remote access is still there. False when the user turns it off halfway."""
    try:
        _calm()
        if not _note():
            return False
        trial()
        for _ in range(LOOKS):
            time.sleep(LOOK_S)
            st = raw_status()
            if not _note() or not st or st["state"] != "trial" or not st["answers"]:
                raise fail(st["reason"] if st and st["reason"] in WHY_TEXT else "dead")
        if remote and not warpfull.wait_tailscale():
            raise fail("remote_lost")
        keep()
    except warp.WarpError as e:
        if _note():
            raise _now_off(e) from None
        _halt()
        return False
    return True


def _now_off(e):
    with contextlib.suppress(warp.WarpError):  # a trial that is not kept still ends by itself
        _halt()
    warp.save_state({"at": int(time.time()), "why": next((k for k, v in WHY_TEXT.items() if v == str(e)), "setup")}, NOTE)
    return P.SourceError(NOW_OFF.format(reason=e))


def root_cmd(a, run=subprocess.run):
    """Install or remove the root part. The password only goes through the stdin of sudo."""
    from labcli.firewall import EXIT_BAD_PASSWORD, check_sudo_password, read_password_stdin

    pw = None
    if a.password_stdin:
        pw = read_password_stdin()
        if not check_sudo_password(pw):
            print(f"{PROG}: password sudo salah", file=sys.stderr)
            return EXIT_BAD_PASSWORD
    on = _was_on(a.act)
    remote = on and warpfull.tailscale_online()
    if on:
        warp.save_state({"at": int(time.time()), "pid": os.getpid()}, NOTE)
    try:
        _as_root(a.act, pw, run)
    except P.SourceError as e:
        st = raw_status()
        if on and not (st and st["state"] in (*ACTIVE, "waiting")):
            raise _now_off(e) from None
        if on:  # fail before the old one is stopped
            _forget()
        raise
    on = on and _back_on(remote)
    _forget()
    if a.act == "remove":
        print("OK: Semua aplikasi dihapus dari Mac ini")
    else:
        print(f"OK: Semua aplikasi siap dan menyala lagi lewat {warp.source_name()}" if on else "OK: Semua aplikasi siap dan masih mati")
    return 0


def _as_root(act, pw, run):
    """The script is passed in full as a bash argument, not as a file: another program could replace a file in a folder of an ordinary account right before
    root runs it. The script itself gets no stdin."""
    text = "exec </dev/null\n" + script("install" if act == "setup" else "remove")
    sudo = ["sudo"] if pw is None else ["sudo", "-S", "-p", ""]
    r = run([*sudo, "/bin/bash", "-c", text], input=None if pw is None else pw + "\n", stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    out = (r.stdout or "").strip()
    if r.returncode:
        last = (out.splitlines() or [f"kode {r.returncode}"])[-1]
        raise P.SourceError(last.removeprefix("BATAL: ").replace(pw or "\0", "***"))


def tun_cmd(a):
    try:
        if a.act in ("setup", "remove"):
            return root_cmd(a)
        if a.act == "status":
            print(json.dumps(shown(), ensure_ascii=False))
        elif a.act == "script":
            print(script(a.kind), end="")
        elif a.act == "guard":
            r = warpfull.guard_once()
            if sys.stdout.isatty():
                print(r)
        elif a.act == "trial":
            print(f"OK: percobaan berjalan; mati sendiri dalam {trial()['left'] or TRIAL_S} detik bila tidak dipertahankan (macpanel tun keep)")
        elif a.act == "keep":
            keep()
            print("OK: semua aplikasi keluar lewat koneksi yang dipilih, juga sesudah Mac dimulai ulang")
        else:
            st = off()
            print("OK: cakupan Semua aplikasi mati")
            if st and st["changed"]:
                print("PERINGATAN: rute atau DNS Mac berbeda dari sebelum dinyalakan; periksa jaringan Anda")
        return 0
    except warp.WarpError as e:
        print(f"{PROG}:", e, file=sys.stderr)
        return 1
