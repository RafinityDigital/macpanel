"""The IPv4 address that this home has on the internet. A phone at home that opens the public address of a site without Tailscale comes from there, and this Mac
cannot see that address by itself. For IPv6 it can: waf.here().

Cloudflare is asked, and the question holds nothing else. That happens right before somebody is blocked, when new lists of known bad addresses are about to be used or have
refused somebody (waflists.py), or when the owner presses the button: never on a schedule.
An answer only counts when it came over the connection of the home itself: behind a VPN or an exit node of Tailscale it is the address of somebody else, who could
then attack without ever being blocked. So whatever is not certain gives no address at all.

While the panel sends all apps through a proxy, this one question goes around it, to an address that needs no DNS. The owner chose that; in strict mode nothing goes
around the proxy, so nobody is asked.
"""

import http.client
import ipaddress
import re
import socket
import ssl
import subprocess
import threading

from labcli import tun
from labcli.core import sh

SERVERS = (("1.1.1.1", 443), ("www.cloudflare.com", 443))  # by its number first: that needs no DNS
PATH = "/cdn-cgi/trace"
TOTAL_S = 5  # for everything together, also a DNS that does not answer: somebody waits to be blocked
EACH_S = 2
MOST = 4096
# The connections of a home. Everything else (utun of a VPN or Tailscale, ipsec, ppp) leads somewhere else.
DIRECT = re.compile(r"(?:en|bridge|bond|vlan)\d+")
IP_BOUND_IF = 25  # of macOS, <netinet/in.h>: the socket uses this interface, whatever the routes say
# Not on the internet. 198.18.0.0/15 is what a proxy app gives out in the place of real addresses.
INSIDE = tuple(
    map(
        ipaddress.ip_network,
        ("0.0.0.0/8", "10.0.0.0/8", "100.64.0.0/10", "127.0.0.0/8", "169.254.0.0/16", "172.16.0.0/12", "192.0.0.0/24", "192.168.0.0/16", "198.18.0.0/15", "224.0.0.0/3"),
    )
)


class Elsewhere(Exception):
    """The question would leave through a VPN."""


def public(text):
    """The address when it is one of IPv4 on the internet, otherwise ""."""
    try:
        ip = ipaddress.IPv4Address(text)
    except ValueError:
        return ""
    return "" if any(ip in n for n in INSIDE) else str(ip)


def way(to):
    """The network interface that leads to this address, or to everything else ("default"); "" when there is none."""
    try:
        m = re.search(r"^\s*interface: (\S+)$", sh(["/sbin/route", "-n", "get", to], timeout=EACH_S).stdout, re.M)
    except subprocess.TimeoutExpired:
        return ""
    return m[1] if m else ""


def around():
    """The interface that the home itself is connected to, while the panel sends all apps through a proxy and allows other ways out; otherwise ""."""
    return way("default") if way(SERVERS[0][0]) == tun.LINK and tun.loose() else ""


def trace(host, port, past):
    """What one server says about this connection, as {name: value}. The connection is made to the very address whose way was looked at, by the socket itself:
    neither the proxy of macOS nor one in the environment has a part in it. past: the interface to use in spite of the routes, or ""."""
    ip = str(socket.getaddrinfo(host, port, socket.AF_INET, socket.SOCK_STREAM)[0][4][0])
    link = past or way(ip)
    if not link:
        raise OSError
    if not DIRECT.fullmatch(link):
        raise Elsewhere
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as raw:
        raw.settimeout(EACH_S)
        if past:
            raw.setsockopt(socket.IPPROTO_IP, IP_BOUND_IF, socket.if_nametoindex(past))
        raw.connect((ip, port))
        with ssl.create_default_context().wrap_socket(raw, server_hostname=host) as s:
            c = http.client.HTTPConnection(host)
            c.sock = s
            c.request("GET", PATH, headers={"User-Agent": "macpanel", "Connection": "close"})
            r = c.getresponse()
            text = r.read(MOST).decode("ascii", "replace") if r.status == 200 else ""
    return dict(x.split("=", 1) for x in text.splitlines() if "=" in x)


def ask():
    past = around()
    for host, port in SERVERS[:1] if past else SERVERS:  # looking up the name of the second one would be one more question, through the proxy
        try:
            said = trace(host, port, past)
        except Elsewhere:
            return "", "vpn"
        except (OSError, ValueError, http.client.HTTPException):
            continue
        if said.get("warp") in ("on", "plus"):
            return "", "vpn"
        if said.get("warp") == "off" and (ip := public(said.get("ip", ""))):
            return ip, ""
    return "", "offline"


def look():
    """(address, ""), or ("", why): vpn, or offline when nobody gave a usable answer."""
    got = []
    t = threading.Thread(target=lambda: got.append(ask()), daemon=True)  # the only thing that also ends a DNS lookup
    t.start()
    t.join(TOTAL_S)
    return got[0] if got else ("", "offline")
