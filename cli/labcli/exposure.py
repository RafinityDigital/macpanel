"""macpanel sys exposure: services that listen outside loopback and can really be reached from the home network.

Sources and their limits (honestly):
- `lsof` gives process names, but only for processes of this user. Services of root (e.g. SSH, Screen Sharing) are not visible. `netstat` on this macOS
  no longer lists listeners, so it is not used.
- To close that gap, ports 1-1024 and a few important ports are tried over the LAN IP of this machine. A port that is reachable but that lsof does not
  explain is reported without a process name, with a guess of the service name from its port number.
- "Reachable from the LAN" means that a TCP connection to the LAN IP succeeds. That does NOT mean that the service can be used: nginx answers but refuses (403)
  whatever does not come from the tailnet. The list of intended exceptions is on the side of the panel.
No sudo.
"""

import concurrent.futures
import glob
import ipaddress
import json
import os
import re
import socket
import subprocess
import time

from labcli.core import ENV

TAILNET4 = ipaddress.ip_network("100.64.0.0/10")
TAILNET6 = ipaddress.ip_network("fd7a:115c:a1e0::/48")
EXTRA_PORTS = (1025, 3000, 3001, 3306, 3307, 5000, 5432, 5900, 6379, 7000, 8025, 8080, 8443, 9100, 9101, 9119, 11211, 19999, 20128, 27017)
SYSTEM_PREFIXES = ("/System/", "/usr/libexec/", "/usr/sbin/", "/sbin/")
MAX_LISTENERS = 200


def classify_bind(bind):
    """loopback | tailnet | all (all interfaces) | lan (a specific address outside loopback/tailnet)."""
    b = (bind or "").strip().strip("[]")
    if b in ("*", "0.0.0.0", "::", ""):
        return "all"
    if b == "localhost":
        return "loopback"
    try:
        ip = ipaddress.ip_address(b.split("%")[0])
    except ValueError:
        return "lan"
    if ip.is_loopback:
        return "loopback"
    if (ip.version == 4 and ip in TAILNET4) or (ip.version == 6 and ip in TAILNET6):
        return "tailnet"
    return "lan"


def parse_lsof(text):
    """Output of `lsof +c 0 -nP -iTCP -sTCP:LISTEN -F pcn` -> [{pid, cmd, bind, port}], one row per (name, address, port)."""
    out, seen = [], {}
    pid, cmd = None, ""
    for line in text.splitlines():
        if not line:
            continue
        tag, val = line[0], line[1:]
        if tag == "p":
            pid, cmd = (int(val) if val.isdigit() else None), ""
        elif tag == "c":
            cmd = val
        elif tag == "n" and pid is not None and ":" in val:
            host, _, port = val.rpartition(":")
            if not port.isdigit() or not (1 <= int(port) <= 65535):
                continue
            key = (cmd, host, int(port))  # nginx has many workers on the same port: one row is enough (the lowest pid)
            if key not in seen:
                seen[key] = len(out)
                out.append({"pid": pid, "cmd": cmd, "bind": host, "port": int(port)})
            elif pid < out[seen[key]]["pid"]:
                out[seen[key]]["pid"] = pid
    return out


def is_system_path(path):
    return bool(path) and path.startswith(SYSTEM_PREFIXES)


def service_name(port):
    """Service name from the IANA table, only for registered ports (<1024: ssh, http, https...). Applications use high ports freely (9100 is listed as
    'hp-pdl-datastr', 9101 as 'bacula-dir'), so those names are misleading; the process name is already shown in the Process column."""
    if not 0 < port < 1024:
        return ""
    try:
        return socket.getservbyport(port, "tcp")
    except OSError:
        return ""


def lan_ip():
    """IP of the main interface (default route), or None."""
    r = subprocess.run(["/sbin/route", "-n", "get", "default"], capture_output=True, text=True, env=ENV, timeout=5)
    iface = next((ln.split(":", 1)[1].strip() for ln in r.stdout.splitlines() if ln.strip().startswith("interface:")), "")
    for cand in ([iface] if iface else []) + ["en0", "en1"]:
        g = subprocess.run(["/usr/sbin/ipconfig", "getifaddr", cand], capture_output=True, text=True, env=ENV, timeout=5)
        if g.returncode == 0 and g.stdout.strip():
            return g.stdout.strip()
    return None


def probe(host, port, timeout=0.4):
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def scan(host, ports, timeout=0.4, workers=64):
    ports = sorted(set(ports))
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as ex:
        res = list(ex.map(lambda p: (p, probe(host, p, timeout)), ports))
    return {p for p, ok in res if ok}


PF_DIR = "/etc/pf.anchors"
PF_BLOCK = re.compile(r"^\s*block\b.*\bproto\s+tcp\b.*\bport\s+(\{[^}]*\}|\d+)", re.M)


def pf_guarded_ports(directory=None):
    """TCP ports that are covered by `block ... proto tcp ... port N` rules in the anchors of the panel (macminiops-*).
    Only reads configuration files: this proves that a rule is WRITTEN, not that it is ACTIVE (that needs sudo pfctl)."""
    ports = set()
    for fn in glob.glob(os.path.join(directory or PF_DIR, "macminiops-*")):
        try:
            text = open(fn, encoding="utf-8").read(20000)
        except OSError:
            continue
        for m in PF_BLOCK.finditer(text):
            ports.update(int(x) for x in re.findall(r"\d+", m.group(1)))
    return ports


def guarded_ports():
    """Ports whose block is proven to be ACTIVE according to the root helper. Without the helper, the only proof is the written rule."""
    from labcli import firewall

    written, h = pf_guarded_ports(), firewall.helper_info()
    if not h["reachable"]:
        return written
    if not h["pf_enabled"]:
        return set()
    try:
        listed = set(firewall.read_ports_file())
    except firewall.FirewallError:
        listed = written
    return set(h["active"]) | (written - listed)  # the old RustDesk lock has its own anchor, which the helper does not report


def build(lsof_rows, paths, reachable, ip, guarded=frozenset()):
    """Merge the lsof result, the process paths and the ports reachable from the LAN (a set) into the list of listeners. Pure."""
    rows, known_ports = [], set()
    for r in lsof_rows[:MAX_LISTENERS]:
        scope = classify_bind(r["bind"])
        known_ports.add(r["port"])
        path = paths.get(r["pid"], "")
        reach = None
        if scope in ("all", "lan") and ip:
            reach = r["port"] in reachable
        rows.append(
            {
                "proc": r["cmd"] or "?",
                "pid": r["pid"],
                "port": r["port"],
                "bind": r["bind"] or "*",
                "scope": scope,
                "system": is_system_path(path),
                "lan_reachable": reach,
                "service": service_name(r["port"]),
                "hidden": False,
                "pf_guarded": bool(reach) and r["port"] in guarded,
            }
        )
    for p in sorted(reachable - known_ports):
        rows.append({"proc": "?", "pid": None, "port": p, "bind": "?", "scope": "all", "system": False, "lan_reachable": True, "service": service_name(p), "hidden": True, "pf_guarded": False})
    rows.sort(key=lambda x: (x["scope"] == "loopback", x["port"], x["proc"]))
    return rows[:MAX_LISTENERS]


def sys_exposure():
    errors = []
    r = subprocess.run(["/usr/sbin/lsof", "+c", "0", "-nP", "-iTCP", "-sTCP:LISTEN", "-F", "pcn"], capture_output=True, text=True, env=ENV, timeout=20)
    rows = parse_lsof(r.stdout)
    if r.returncode not in (0, 1) or (not rows and r.stderr.strip()):
        errors.append(f"lsof gagal: {r.stderr.strip()[-120:]}")
    paths = {}
    for pid in {x["pid"] for x in rows}:
        p = subprocess.run(["/bin/ps", "-o", "comm=", "-p", str(pid)], capture_output=True, text=True, env=ENV, timeout=5)
        paths[pid] = p.stdout.strip()
    ip = lan_ip()
    reachable = set()
    if ip:
        ports = set(range(1, 1025)) | set(EXTRA_PORTS) | {x["port"] for x in rows}
        reachable = scan(ip, ports)
    else:
        errors.append("Alamat jaringan rumah Mac ini tidak terbaca, jadi port yang terbuka tidak bisa diperiksa. Periksa Wi-Fi atau kabel jaringannya, lalu tekan Muat ulang.")
    print(json.dumps({"at": int(time.time()), "lan_ip": ip, "listeners": build(rows, paths, reachable, ip, guarded_ports()), "errors": errors}))
