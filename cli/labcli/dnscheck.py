"""macpanel sys dns: checks whether the local site names are answered, on this Mac and on the tailnet devices. Only reads, no sudo.

Two different paths, checked separately and at the same time:
- This Mac: the file /etc/resolver/<suffix> points to a DNS server (here 127.0.0.1:5354, on other installations it can be 127.0.0.1:53 or the server
  of Tailscale). Without that file the system DNS answers.
- Tailnet devices: split DNS in the Tailscale console forwards <suffix> to dnsmasq on this Mac, which answers with its Tailscale IP.

Every DNS query is limited to QUERY_S and every command to CMD_S, so the page stays fast exactly when DNS is down.
Failures are reported as a code (`cause`) and steps (`steps`); the sentences belong to the UI. What cannot be proven from this Mac (e.g. the DNS settings
of a phone) is not claimed.
"""

import ipaddress
import json
import os
import plistlib
import re
import shlex
import socket
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from labcli import dnslock
from labcli.core import ENV, HOME, tld
from labcli.dnslock import TAILNET, TS_EXES
from labcli.domain import DNSMASQ_CONF, RESOLVER_DIR, local_names, site_files
from labcli.securedns import build_query, parse_a

QUERY_S = 1.0
CMD_S = 2.0
MAX_SITES = 200

DNSMASQ_D = Path("/opt/homebrew/etc/dnsmasq.d")
DNSMASQ_OPT = Path("/opt/homebrew/opt/dnsmasq")
HOSTS = Path("/etc/hosts")
AGENT = "com.macminiops.dns-local"  # resolver only for this Mac (optional)
AGENT_PLIST = HOME / "Library/LaunchAgents" / f"{AGENT}.plist"
KEEP = ("address", "listen-address", "port", "server", "no-resolv", "domain-needed")


def run_quick(argv, timeout=CMD_S):
    """Output of the command, or None when it fails, does not exist or takes too long."""
    try:
        r = subprocess.run(argv, env=dict(ENV, HOME=str(HOME), USER=HOME.name), text=True, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return r.stdout if r.returncode == 0 else None


def ask(server, port, name, timeout=QUERY_S):
    """The first A address from that server; "" when it answers without an address; None when it does not answer.
    The socket is connected first so that a closed port is refused at once instead of waiting for the time limit."""
    ident = int.from_bytes(os.urandom(2), "big")
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.settimeout(timeout)
            s.connect((server, port))
            s.send(build_query(name, ident))
            data = s.recv(2048)
    except (OSError, ValueError):
        return None
    if len(data) >= 4 and int.from_bytes(data[:2], "big") == ident and data[3] & 0x0F in (3, 5):
        return ""  # NXDOMAIN or REFUSED: the server is alive, but it does not know this name
    ips = parse_a(data, ident)
    return None if ips is None else (ips[0] if ips else "")


def system_lookup(name, run=run_quick):
    """Answer of the macOS system DNS (including /etc/hosts), as browsers use it. None when it cannot be read in time."""
    out = run(["/usr/bin/dscacheutil", "-q", "host", "-a", "name", name])
    if out is None:
        return None
    m = re.search(r"^ip_address:\s*([0-9.]+)\s*$", out, re.M)
    return m.group(1) if m else ""


def read(path):
    try:
        return Path(path).read_text(errors="replace")
    except OSError:
        return None


def parse_resolver(text):
    """Content of the file /etc/resolver/<suffix> -> (IPv4 server, port)."""
    servers, port = [], 53
    for ln in (text or "").splitlines():
        p = ln.split("#")[0].split()
        if len(p) < 2:
            continue
        if p[0] == "nameserver" and re.fullmatch(r"\d{1,3}(\.\d{1,3}){3}", p[1]):
            servers.append(p[1])
        elif p[0] == "port" and p[1].isdigit():
            port = int(p[1])
    return servers, port


def dnsmasq_lines(paths):
    out = []
    for p in paths:
        out += [ln.strip() for ln in (read(p) or "").splitlines() if ln.strip() and not ln.strip().startswith("#")]
    return [ln for ln in out if ln.split("=")[0].strip() in KEEP]


def wildcard(lines, zone):
    for ln in lines:
        m = re.match(r"address\s*=\s*/(.+)/([0-9.]+)$", ln)
        if m and zone in [z.strip(".") for z in m.group(1).split("/")]:
            return m.group(2)
    return None


def listens(lines):
    return [a.strip() for ln in lines if ln.startswith("listen-address") for a in ln.partition("=")[2].split(",") if a.strip()]


def hosts_file(text):
    out = {}
    for ln in (text or "").splitlines():
        p = ln.split("#")[0].split()
        for n in p[1:]:
            if "." in p[0]:
                out.setdefault(n.lower(), p[0])
    return out


def parse_tailscale(status, dns, zone):
    """(state, ip, route) from `tailscale status --json` and `tailscale dns status --json`.
    route: list of the split DNS servers for zone, [] when it is readable but there are none, None when it is not readable (old version)."""
    try:
        d = json.loads(status or "")
        me = d.get("Self") or {}
        ip = next((x for x in me.get("TailscaleIPs") or d.get("TailscaleIPs") or [] if "." in x), None)
        state = "running" if d.get("BackendState") == "Running" and ip else "stopped"
    except (ValueError, AttributeError, TypeError):
        return "stopped", None, None
    try:
        q = json.loads(dns or "")
        split = q["SplitDNSRoutes"] or {}
        hit = split.get(zone) or split.get(zone + ".") or q.get("Resolvers") or []
        route = [str(r["Addr"]).removesuffix(":53") for r in hit]
    except (ValueError, KeyError, AttributeError, TypeError):
        route = None
    return state, ip, route


def tailscale(zone, run=run_quick):
    exe = next((e for e in TS_EXES if os.access(e, os.X_OK)), None)
    if not exe:
        return "absent", None, None
    with ThreadPoolExecutor(2) as ex:
        st, dns = ex.submit(run, [exe, "status", "--json"]), ex.submit(run, [exe, "dns", "status", "--json"])
        return parse_tailscale(st.result(), dns.result(), zone)


def own_ips(run=run_quick):
    return set(re.findall(r"\binet ([0-9.]+)", run(["/sbin/ifconfig"]) or ""))


def is_here(ip, mine):
    return ip.startswith("127.") or ip in mine


# ---------------------------------------------------------------- repair steps (run by the user, not by the panel)


def edit_step(conf, zone, ip, listen=None):
    """Replace the address in the dnsmasq file. The real path is used: `sed -i` on a symlink would replace the symlink."""
    cmd = ["sed", "-i", "", "-e", f"s|^address=/{zone}/.*|address=/{zone}/{ip}|"]
    if listen:
        cmd += ["-e", f"s|^listen-address=.*|listen-address={listen}|"]
    return dict(code="edit", cmd=shlex.join([*cmd, os.path.realpath(conf)]))


def record_step(zone, ip):
    """The rule for <suffix> is not in dnsmasq.conf yet: add one line."""
    return dict(code="edit", cmd=f"echo {shlex.quote(f'address=/{zone}/{ip}')} >> {shlex.quote(os.path.realpath(DNSMASQ_CONF))}")


def by_lock():
    """`macpanel dns lock` is the way: dnsmasq is locked already, or was never started on this Mac."""
    return dnslock.locked() or not dnslock.old_installed()


def restart_main():
    return dict(code="lock", cmd="macpanel dns lock") if by_lock() else dict(code="restart", cmd="sudo brew services restart dnsmasq")


def lock_step(ip):
    """Writes the address and restarts dnsmasq in one go; on a new Mac also the /etc/resolver file."""
    return dict(code="lock", cmd="macpanel dns lock " + ("--local" if ip.startswith("127.") else "--tailnet"))


def answer_steps(zone, ip, listen=None, new=False):
    """dnsmasq must answer with this address. The Homebrew way: edit its file (or add one line), then restart it."""
    if by_lock():
        return [lock_step(ip)]
    return [record_step(zone, ip) if new else edit_step(DNSMASQ_CONF, zone, ip, listen), restart_main()]


def gone():
    return not DNSMASQ_OPT.exists() and not dnslock.locked()


def agent_conf():
    try:
        args = plistlib.loads(AGENT_PLIST.read_bytes())["ProgramArguments"]
        return args[args.index("-C") + 1]
    except Exception:  # plistlib raises ExpatError for truncated XML, and that is not a ValueError
        return None


def restart_agent(run=run_quick):
    if run(["/bin/launchctl", "print", f"gui/{os.getuid()}/{AGENT}"]) is None:
        return dict(code="restart", cmd=f"launchctl bootstrap gui/$(id -u) {shlex.quote(str(AGENT_PLIST))}")
    return dict(code="restart", cmd=f"launchctl kickstart -k gui/$(id -u)/{AGENT}")


# ---------------------------------------------------------------- two paths


def side(state, **kw):
    return dict(dict(state=state, ip=None, server=None, port=None, cause=None, steps=[]), **kw)


def fresh_steps(ip):
    """dnsmasq is not installed yet: install it, then one command for the rule, the resolver and the service."""
    return [dict(code="install", cmd="brew install dnsmasq"), lock_step(ip)]


def resolver_step(zone, port):
    line = "nameserver 127.0.0.1" + (f"\\nport {port}" if port != 53 else "")
    return dict(code="resolver", cmd=f"sudo mkdir -p /etc/resolver && printf '{line}\\n' | sudo tee /etc/resolver/{zone}")


def check_mac(zone, probe, resolver, mine, main_port=53, ask=ask, lookup=system_lookup, run=run_quick):
    """The path of this Mac. state: ok, down (not answered), wrong (the address of another computer)."""
    servers, port = parse_resolver(resolver)
    server = ip = None
    for s in servers:
        server, ip = s, ask(s, port, probe)
        if ip is not None:
            break
    local = bool(server) and server.startswith("127.")
    agent = local and port != main_port and AGENT_PLIST.exists()
    at = dict(server=server, port=port if server else None)
    want = "127.0.0.1" if agent else next((x for x in sorted(mine) if ipaddress.ip_address(x) in TAILNET), "127.0.0.1")
    if server and ip is None:
        if agent:
            return side("down", **at, cause="local", steps=[restart_agent(run)])
        if local and gone():
            return side("down", **at, cause="nodnsmasq", steps=fresh_steps(want))
        return side("down", **at, cause="local" if local else "remote", steps=[restart_main()] if local else [])
    seen = lookup(probe)
    if not server:
        if seen and is_here(seen, mine):
            return side("ok", ip=seen)
        if gone():
            return side("wrong" if seen else "down", ip=seen or None, cause="nodnsmasq", steps=fresh_steps(want))
        steps = [resolver_step(zone, main_port) if dnslock.locked() or dnslock.old_installed() else lock_step(want)]
        return side("wrong" if seen else "down", ip=seen or None, cause="elsewhere" if seen else "noresolver", steps=steps)
    if not ip:
        return side("down", **at, cause="norecord", steps=answer_steps(zone, want, new=True) if local and not agent else [])
    if not is_here(ip, mine):
        steps = []
        if agent and (conf := agent_conf()):
            steps = [edit_step(conf, zone, want), restart_agent(run)]
        elif local and not agent:
            steps = answer_steps(zone, want)
        return side("wrong", **at, ip=ip, cause="address", steps=steps)
    if seen == "":
        return side("down", **at, ip=ip, cause="cache", steps=[dict(code="flush", cmd="sudo dscacheutil -flushcache; sudo killall -HUP mDNSResponder")])
    if seen and not is_here(seen, mine):
        return side("wrong", **at, ip=seen, cause="hosts")
    return side("ok", **at, ip=seen or ip)


def check_tailnet(zone, probe, ts, lines, ask=ask):
    """The path of the tailnet devices, queried on the server that they would really query. state: off, ok, down, wrong.
    route: set, none (there is no split DNS yet), unknown (not readable)."""
    state, me, route = ts
    if state != "running":
        return side("off", cause=state, route="unknown")
    server = me if not route or me in route else route[0]
    ip = ask(server, 53, probe)
    info = dict(server=server, port=53, ip=ip or None, route="unknown" if route is None else "set" if route else "none")
    steps, cause = [], None
    here = server == me
    if ip != me:
        conf_ip, listen = wildcard(lines, zone), listens(lines)
        if not here:
            cause = "otherserver"
        elif gone():
            cause, steps = "nodnsmasq", fresh_steps(me)
        else:
            stale, deaf = conf_ip not in (None, me), bool(listen) and me not in listen
            cause = "stale" if stale or deaf else "norecord" if conf_ip is None else "local"
            steps = [restart_main()] if cause == "local" else answer_steps(zone, me, f"127.0.0.1,{me}" if deaf else None, new=cause == "norecord")
    if route == [] or not here:
        cause = cause or "noroute"
        if route == [] or ip != me:
            steps.append(dict(code="route", ip=me, zone=zone))
    if ip == me and route != []:
        return side("ok", **info)
    return side("wrong" if ip and ip != me else "down", **info, cause=cause, steps=steps)


def site_hosts(zone):
    out = []
    for f in site_files():
        out += [n for n in local_names(read(f) or "", [zone]) if not n.startswith("*") and n not in out]
    return out[:MAX_SITES]


def check_sites(hosts, mac, net, mine, me, hosts_map, ask=ask):
    """Sites with a wrong address, only over a path that does answer (a dead path is already reported once, not per site)."""
    jobs = [("mac", h) for h in hosts if mac["state"] == "ok"] + [("tailnet", h) for h in hosts if net["state"] == "ok"]

    def one(j):
        where, h = j
        if where == "mac" and h in hosts_map:
            return where, h, hosts_map[h]
        s = mac if where == "mac" else net
        return where, h, ask(s["server"], s["port"], h) if s["server"] else system_lookup(h)

    with ThreadPoolExecutor(32) as ex:
        got = list(ex.map(one, jobs))
    return [dict(name=h, where=w, ip=ip or None) for w, h, ip in got if not ip or not (is_here(ip, mine) if w == "mac" else ip == me)]


def dns_report():
    zone = tld()
    probe = f"panel.{zone}"
    resolver = read(RESOLVER_DIR / zone)
    own = dnslock.conf_file()
    lines = dnsmasq_lines([own] if own else [DNSMASQ_CONF, *sorted(DNSMASQ_D.glob("*.conf"))])
    port = next((int(ln.partition("=")[2]) for ln in lines if re.fullmatch(r"port=\d+", ln)), 53)
    mine = own_ips()
    with ThreadPoolExecutor(2) as ex:
        mac_job = ex.submit(check_mac, zone, probe, resolver, mine, port)
        ts = tailscale(zone)
        net = check_tailnet(zone, probe, ts, lines)
        mac = mac_job.result()
    hosts = site_hosts(zone)
    me, wild = ts[1], wildcard(lines, zone)
    bad = check_sites(hosts, mac, net, mine, me, hosts_file(read(HOSTS)))
    off = {b["name"] for b in bad}
    return dict(
        tld=zone,
        mac=mac,
        tailnet=net,
        sites=dict(total=len(hosts), bad=bad),
        config=lines,
        resolver=(resolver or "").strip() or None,
        # Old keys, for API clients and UIs that are not updated yet.
        wildcard=wild,
        tailscale_ip=me,
        wildcard_matches_tailscale=(me == wild) if me and wild else None,
        responding=net["ip"] is not None or mac["state"] == "ok",
        rows=[dict(name=h, ip=next((b["ip"] for b in bad if b["name"] == h), net["ip"] or mac["ip"]), ok=h not in off and "ok" in (mac["state"], net["state"])) for h in hosts],
    )


def sys_dns():
    print(json.dumps(dns_report()))
