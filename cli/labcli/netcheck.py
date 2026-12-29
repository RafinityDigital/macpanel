"""macpanel sys net: connectivity (Tailscale, internet, DNS). All without sudo and without extra packages.

What is measured and what is not:
- Tailscale: the status from `tailscale status --json` (BackendState, Self.Online, number of online peers).
- Internet: one HTTP round trip inside a TLS connection to 1.1.1.1:443 and 8.8.8.8:443 (not an ICMP ping; it needs no special permission and gets through
  firewalls that block ping). A TCP connection alone proves nothing: while All apps is on, mihomo on this Mac accepts it within 1 ms, even when the connection
  is dead. Latency = the fastest one; the internet counts as down when BOTH fail.
- DNS: resolution of a local name (given by the panel, through the system resolver like a browser) and of one public name.
Values that could not be measured are reported as null/false, not made up. Everything is measured at the same time, with a single time limit.
"""

import json
import re
import shutil
import socket
import ssl
import subprocess
import threading
import time

from labcli.core import ENV

INTERNET_TARGETS = (("1.1.1.1", 443), ("8.8.8.8", 443))
PUBLIC_NAME = "example.com"
TS_FALLBACK = "/Applications/Tailscale.app/Contents/MacOS/Tailscale"
TS_DEAD = "layanan Tailscale tidak berjalan"
REPLY_S = 4  # per step: connecting, handshake, waiting for the reply
LIMIT_S = 12  # in total; the panel stops waiting after 30 seconds and the sample is lost


def parse_tailscale(text):
    """Output of `tailscale status --json` -> a summary, or None when it is not recognized JSON."""
    try:
        d = json.loads(text)
    except ValueError:
        return None
    if not isinstance(d, dict) or not isinstance(d.get("BackendState"), str):
        return None
    peers = d.get("Peer") if isinstance(d.get("Peer"), dict) else {}
    online = sum(1 for p in peers.values() if isinstance(p, dict) and p.get("Online") is True)
    me = d.get("Self") if isinstance(d.get("Self"), dict) else {}
    health = d.get("Health") if isinstance(d.get("Health"), list) else []
    return {
        "state": d["BackendState"],  # Running, Stopped, NeedsLogin, Starting, ...
        "self_online": me.get("Online") is True,
        "peers": len(peers),
        "peers_online": online,
        "health": [str(h)[:120] for h in health[:3]],
    }


def tailscale_status(run=None):
    exe = shutil.which("tailscale", path=ENV.get("PATH"))
    if not exe:
        import os

        exe = TS_FALLBACK if os.access(TS_FALLBACK, os.X_OK) else None
    if not exe:
        return None, "tailscale tidak ditemukan"
    try:
        r = (run or subprocess.run)([exe, "status", "--json"], env=ENV, capture_output=True, text=True, timeout=8)
    except subprocess.TimeoutExpired:
        return None, "tailscale status timeout"
    if r.returncode and re.search("failed to connect to local tailscale", r.stderr or "", re.I):
        return None, TS_DEAD
    d = parse_tailscale(r.stdout) if r.returncode == 0 else None
    return d, None if d else "tailscale status gagal atau keluarannya tidak dikenal"


def reply_ms(host, port):
    """Time of one round trip until that server's reply is back, in ms (1 decimal), or None when nothing comes back."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)  # this only measures; nothing secret is sent, so the certificate does not need to be checked
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    try:
        with socket.create_connection((host, port), timeout=REPLY_S) as raw, ctx.wrap_socket(raw) as s:
            t = time.monotonic()
            s.sendall(f"HEAD / HTTP/1.1\r\nHost: {host}\r\nConnection: close\r\n\r\n".encode())
            got = s.recv(1)
            return round((time.monotonic() - t) * 1000, 1) if got else None
    except OSError:
        return None


def together(jobs, limit):
    """The result of every job, run at the same time. None for a job that has not finished by the limit: getaddrinfo has no timeout of its own, and daemon
    threads do not keep this process from exiting."""
    out, end = [None] * len(jobs), time.monotonic() + limit

    def one(i, job):
        out[i] = job()

    ts = [threading.Thread(target=one, args=x, daemon=True) for x in enumerate(jobs)]
    for t in ts:
        t.start()
    for t in ts:
        t.join(max(0, end - time.monotonic()))
    return list(out)


def internet(targets=INTERNET_TARGETS, probe=reply_ms):
    got = together([lambda h=h, p=p: probe(h, p) for h, p in targets], LIMIT_S - 2)  # ends earlier: one hanging target does not throw away the others
    tried = [{"host": t[0], "ms": ms} for t, ms in zip(targets, got, strict=True)]
    ok = [t["ms"] for t in tried if t["ms"] is not None]
    return {"ok": bool(ok), "ms": min(ok) if ok else None, "tried": tried}


def resolve(name, getaddr=socket.getaddrinfo, clock=time.monotonic):
    t = clock()
    try:
        r = getaddr(name, None)
    except OSError:
        return {"name": name, "ok": False, "ms": None}
    if not r:
        return {"name": name, "ok": False, "ms": None}
    return {"name": name, "ok": True, "ms": round((clock() - t) * 1000, 1)}


def net_snapshot(local_name, ts=tailscale_status, inet=internet, dns=resolve, now=time.time):
    names = [n for n in (local_name, PUBLIC_NAME) if n]
    tail, net, *found = together([ts, inet, *(lambda n=n: dns(n) for n in names)], LIMIT_S)
    d, err = tail or (None, "tailscale status timeout")
    if err == TS_DEAD:  # a measurement, not a failure to measure: remote access is down
        d = {"state": "Stopped", "self_online": False, "peers": 0, "peers_online": 0, "health": []}
    found = [x or {"name": n, "ok": False, "ms": None} for n, x in zip(names, found, strict=True)]
    return {
        "at": int(now()),
        "tailscale": d,
        "internet": net or {"ok": False, "ms": None, "tried": []},
        "dns_local": found[0] if local_name else None,
        "dns_public": found[-1],
        "errors": [err] if err else [],
    }


def sys_net(local_name=""):
    print(json.dumps(net_snapshot(local_name)))
