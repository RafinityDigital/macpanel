"""Which nameservers a domain has on the public internet.

The DNS of this Mac may point to dnsmasq, to encrypted DNS, or to the fake addresses of All apps mode, and none of those is an answer about the real internet.
So the question goes to public resolvers over HTTPS, by their IP address: no name has to be looked up first, and port 53 is not used.
"""

import http.client
import json
import re
import urllib.error
import urllib.parse
import urllib.request

RESOLVERS = ("https://1.1.1.1/dns-query", "https://8.8.8.8/resolve", "https://1.0.0.1/dns-query")
SECS = 6
SUFFIX = ".ns.cloudflare.com"
NS = 2  # record type
NAME = re.compile(r"([a-z0-9_]([a-z0-9_-]{0,61}[a-z0-9_])?\.)+[a-z0-9-]{2,63}")


def ask(url, domain):
    """The JSON answer of one resolver, or None when it cannot be reached or says something else."""
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode({'name': domain, 'type': 'NS'})}", headers={"Accept": "application/dns-json"})
    try:
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=SECS) as r:
            d = json.loads(r.read(1 << 16))
    except (OSError, ValueError, http.client.HTTPException):
        return None
    return d if isinstance(d, dict) and isinstance(d.get("Status"), int) else None


def judge(d, domain):
    """(state, nameservers) of one answer: cloudflare, other, unregistered, inside (a name inside a domain, or without nameservers), silent."""
    if d["Status"] == 3:
        return "unregistered", []
    if d["Status"] != 0:
        return "silent", []
    rows = [r for r in d.get("Answer") or [] if isinstance(r, dict) and r.get("type") == NS and str(r.get("name", "")).rstrip(".").lower() == domain]
    found = sorted({str(r.get("data", "")).rstrip(".").lower() for r in rows})
    found = [n for n in found if NAME.fullmatch(n)]
    if not found:
        return "inside", []
    return ("cloudflare" if all(n.endswith(SUFFIX) for n in found) else "other"), found


def look_up(domain):
    """The verdict of the public DNS; `offline` when no resolver can be reached. A resolver can still remember the nameservers from before a move, so anything
    but Cloudflare is asked once more elsewhere."""
    best = ("offline", [])
    asked = 0
    for url in RESOLVERS:
        d = ask(url, domain)
        if d is None:
            continue
        got = judge(d, domain)
        if got[0] == "cloudflare":
            return got
        best = got if best[0] in ("offline", "silent") else best
        asked += 1
        if asked == 2:
            break
    return best
