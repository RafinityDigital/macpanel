"""macpanel waf: request log, statistics source, IP list, request rules and rate limits for every site, in plain nginx.

Two generated files in server/nginx/guard/:
  http.conf    maps, zones and the log format; loaded by nginx.conf in front of the sites
  server.conf  loaded inside every site through snippets/tailnet_only.conf (and by the copy of a site that `macpanel public` opens)
Sites load it that way without a change. Only a site that has its own access list instead of that snippet, or none, gets one line in its configuration, so that
every site is covered. The settings are in guard/guard.json.
The same two files carry the pages that nginx shows itself (pages.py), and guard.json also keeps what `macpanel public https`, `auth` and `emergency` were set to. The patterns look at the address and
the browser name only: this stops scanners and careless attacks, it does not make an unsafe app safe. What is sent in a form has settings of its own (wafbody.py).

What the owner blocks (addresses, browser names, pages, countries) holds for all sites or for the ones that were chosen, whatever the mode of a site is: the
mode is about the rules only. What was decided for one site goes before what was decided for all of them.

`macpanel waf auto` blocks an address for a while. The panel counts the signs of an attack in the log and names the address; who may never be blocked is
decided here, so that nothing that calls this command can lock the owner out. That includes the IPv4 address of the home, for as long as it is known (homeip.py)."""

import contextlib
import fcntl
import hashlib
import http.client
import ipaddress
import json
import os
import re
import secrets
import shutil
import socket
import ssl
import sys
import time
from urllib.parse import unquote

from labcli import attackset, badlists, formset, homeip, nginx, pages, public, publicdomain, undo
from labcli.core import OPS, die, sh, tld
from labcli.public import access_list_include, included, statements
from labcli.publicdomain import Problem

NG = OPS / "nginx"
DIR = nginx.GUARD
STATE = DIR / "guard.json"
LOG = "/opt/homebrew/var/log/nginx/macpanel-sites.log"
SITE_RE = re.compile(nginx.LABEL)
SIGN_RE = re.compile(r"[a-z]{0,16}")  # what an address was blocked for: a rule, or path, login, missing, form
MODES = ("log", "block", "off")  # of the rules; a site where nothing at all is looked at (the panel, a paused site) is "out" in the generated file
RATES = (2, 5, 10, 20, 50)  # requests per second and visitor; nginx needs one zone for each
MAX_IPS = 1000
COPY_RE = re.compile(r"guard\.json\.rusak-[0-9-]+")  # a settings file that could not be read
KINDS = ("ua", "path", "country")  # what can be blocked besides addresses
MAX_BLOCKS = 200
LIMITS = (20, 10, 50)  # signs of an attack within five minutes before an address is blocked automatically; the first one is the usual one
MAX_BANS = 1000
MAX_MINUTES = 1440
# Never blocked automatically: this Mac, the tailnet, private and link-local networks, and what cannot be the address of a visitor.
OWN = (*homeip.INSIDE, *map(ipaddress.ip_network, ("::/127", "fc00::/7", "fe80::/10", "ff00::/8")))
HOME_FRESH = 600  # seconds. The address of the home is asked for again before somebody is blocked when it was found longer ago than this
HOME_LASTS = 3600  # after this without an answer it counts no more: the provider may have given it to somebody else
UNASKED = {"on": True, "ip": "", "at": 0, "why": "never"}
# The panel is never covered: a rule or a blocked address must not lock its owner out.
UNTOUCHED = ("panel",)

W = r"(?:\s|\+|%20|%09|%0a|/\*[^*]*\*/)"  # a space in an address
# (id, what is looked at, pattern). The id is stored with every hit and has a text in the UI (waf.rule.<id>).
RULES = [
    ("scanner", "$http_user_agent", r"sqlmap|nikto|nuclei|masscan|zgrab|wpscan|acunetix|nessus|dirbuster|gobuster|feroxbuster|\bffuf\b|wfuzz|nmap scripting|openvas"),
    ("secret", "$request_uri", r"(?:/|%2f)\.(?:env|git|svn|hg|aws|ssh|htpasswd|npmrc|docker)(?:[/?._-]|%2f|$)|/(?:id_rsa|wp-config\.php[._~])"),
    ("traversal", "$request_uri", r"(?:\.|%2e|%252e){2}(?:/|\\|%2f|%5c|%252f)|(?:/|%2f)etc(?:/|%2f)(?:passwd|shadow)"),
    ("sqli", "$request_uri", rf"union{W}+(?:all{W}+)?select|(?:\x27|%27|\x22|%22){W}*(?:or|and){W}+[^&]{{1,40}}(?:=|%3d|like)|(?:sleep|benchmark|pg_sleep)(?:\(|%28)[0-9]|information_schema"),
    ("xss", "$request_uri", r"(?:<|%3c)(?:/|%2f)?script|(?:<|%3c)[a-z]+[^&]{0,80}on(?:error|load|click|mouseover)(?:=|%3d)|[?&][^&]*(?:=|%3d)javascript(?::|%3a)"),
    ("code", "$request_uri", rf"(?:php|phar|expect)(?::|%3a)(?://|%2f%2f)|(?:\$|%24)(?:\{{|%7b)jndi(?::|%3a)|allow_url_include|eval-stdin\.php|(?:;|%3b|\||%7c|`|%60){W}*(?:wget|curl|bash|nc){W}"),
]
LOGIN_PAGE = r"(?:login|log-in|signin|sign-in|masuk|wp-login\.php)/?"
LOGIN = rf"^POST\|[^?]*/{LOGIN_PAGE}(?:\?|$)"
SELF = r"(?:127\.0\.0\.1|::1)"  # this Mac, as $mp_client has it
# The logs keep an address without what opens something: the value of a field that is named like a secret, and a one-time key in the path, such as the one in
# /reset-password/<key>. A name that only looks like one (keyword, postcode) keeps its value. SECRET_PART stands anywhere in the name, SECRET_NAME is all of it or
# its last word (user[pin], app_key).
HIDDEN = "***"
SECRET_PART = "token|passw|passphrase|secret|signature|credential|api_?key|jwt|csrf|xsrf"
SECRET_NAME = "key|code|pass|pwd|pin|otp|auth|sig|sid|session|session_?id"
SECRET_FIELD = rf"(?:[^=&]*(?:{SECRET_PART})[^=&]*+|(?:[^=&]*(?:[_.\[-]|%5b))?(?:{SECRET_NAME})(?:\]|%5d)?)="
SECRET_PAGE = "reset|verif|confirm|activat|invit|magic|token"
MASKS = 4  # nginx replaces one thing per map; an address with more secrets than this loses everything after the question mark
LONGEST = 1000  # what is kept of an address. Without this one that was made for it keeps nginx busy for tens of milliseconds
PROBE = "panel-probe"  # the browser name of the panel itself
TEST = "X-MacPanel-Test"  # a request with this header is a sample of `macpanel waf test`
# One harmless sample for every rule: (what comes after "?x=", the browser name).
SAMPLES = {
    "scanner": ("1", "sqlmap"),
    "secret": ("/.env", ""),
    "traversal": ("../../etc/passwd", ""),
    "sqli": ("1+union+select+1", ""),
    "xss": ("%3Cscript%3E", ""),
    "code": ("php://input", ""),
}
ANSWER = "macpanel-test"
HTTPS = 443


def load():
    s, _ = read()
    told = s["damaged"]
    return s | {"damaged": damaged() or (told if COPY_RE.fullmatch(told) and (DIR / told).exists() else "")}


def read():
    """(the settings, whether the file holds something that cannot be used). The file is not trusted: what is wrong becomes empty, and everything next to it stays. An
    entry without a usable address, value, decision or list of sites goes as a whole: it must not block more than was asked for."""
    wrong = []

    def want(v, kind):
        """The value when it is of this kind, otherwise an empty one. A part that is absent never gets here: older versions did not write every part."""
        if type(v) is kind and not (kind is str and re.search(r"[\ud800-\udfff]", v)):  # half a character, which cannot be written to a file
            return v
        wrong.append(v)
        return kind()

    def one_of(v, allowed):
        """The value when it is allowed, otherwise the first one."""
        if type(v) is type(allowed[0]) and v in allowed:
            return v
        wrong.append(v)
        return allowed[0]

    def usable(rows, f):
        for x in rows:
            try:
                yield f(x)
            except (ValueError, TypeError, KeyError):
                wrong.append(x)

    def text(x, k):
        if type(x[k]) is not str:
            raise ValueError(k)
        return x[k]

    def act(x, *allowed):
        if "act" in x and text(x, "act") not in allowed:
            raise ValueError("act")
        return x.get("act", "deny")

    def about(x):
        """Where an entry holds (no names = all sites), its note and its date. ValueError when none of its sites has a usable name: it must not turn into one for all."""
        sites, at = x.get("sites", []), want(x.get("at", 0), int)
        if type(sites) is not list:
            raise ValueError("sites")
        names_ = sorted({n for n in sites if isinstance(n, str) and SITE_RE.fullmatch(n)})
        if any(n not in names_ for n in sites):
            wrong.append(sites)
        if sites and not names_:
            raise ValueError("sites")
        return {"sites": names_, "note": note(want(x.get("note", ""), str)), "at": at if 0 <= at < 10**11 else 0}

    def ban(x):
        """An address that is blocked for a while. Where it was seen and why is only for people to read, so that does not cost the entry."""
        ip, at, until = visitor(text(x, "ip")), x["at"], x["until"]
        if type(at) is not int or type(until) is not int or at < 0 or not 0 < until - at <= MAX_MINUTES * 60 or meets(ip, OWN):
            raise ValueError(ip)
        sites, why = want(x.get("sites", []), list), want(x.get("why", ""), str)
        names_ = sorted({n for n in sites if isinstance(n, str) and SITE_RE.fullmatch(n)})
        if any(n not in names_ for n in sites) or not SIGN_RE.fullmatch(why):
            wrong.append(x)
        return {"ip": ip, "at": at, "until": until, "again": want(x.get("again", False), bool), "why": why if SIGN_RE.fullmatch(why) else "", "sites": names_}

    def home(x):
        """The address of the home, or why it is not known. Whatever is wrong with it must not become an address that is never blocked."""
        ip, at, why = want(x.get("ip", ""), str), want(x.get("at", 0), int), want(x.get("why", ""), str)
        if not one_of(x.get("on", True), (True, False)):
            return {"on": False, "ip": "", "at": 0, "why": ""}
        if ip != homeip.public(ip) or not 0 <= at < 10**11 or why not in ("", "vpn", "offline", "never"):
            wrong.append(x)
            return dict(UNASKED)
        return {"on": True, "ip": ip, "at": at, "why": "" if ip else why} if ip or why in ("vpn", "offline") else dict(UNASKED)

    def own_page(code, html):
        if code not in pages.OWN_CODES or type(html) is not str:
            raise ValueError(code)
        return code, pages.own_html(html)

    def form(v):
        """The contents of forms. Without a mode the owner has not chosen one."""
        rows = [*usable(want(v.get("allow", []), list), formset.allowed)]
        mode = {"mode": one_of(v["mode"], formset.MODES)} if "mode" in v else {}
        return mode | {"allow": [x for i, x in enumerate(rows) if x not in rows[:i]][: formset.MAX_ALLOWED]}

    def known_bad(v):
        """Which lists of known bad addresses are used, and the addresses of the home that they never refuse. Without a usable source they are off: another one is not chosen here."""
        said, kept = want(v.get("sources", []), list), want(v.get("home", []), list)
        sources, home_ = [x for x in badlists.SOURCES if x in said], [*usable(kept, at_home)]
        if any(x not in sources for x in said):
            wrong.append(said)
        return {"on": one_of(v.get("on", False), (False, True)) and bool(sources), "sources": sources or [*badlists.SOURCES][:1], "home": home_}

    def at_home(ip):
        if type(ip) is not str or visitor(ip) != ip or meets(ip, OWN):
            raise ValueError(ip)
        return ip

    def by_site(part, d):
        for k, v in want(d.get(part, {}), dict).items():
            if SITE_RE.fullmatch(k) and isinstance(v, dict):
                yield k, v
            else:
                wrong.append(k)

    gone = False
    try:
        d = want(json.loads(STATE.read_text()), dict)
    except OSError:
        d, gone = {}, True
    except (ValueError, RecursionError) as e:
        d = {}
        wrong.append(e)
    auto = want(d.get("auto", {}), dict)
    s = {
        "sites": {k: {"mode": one_of(v.get("mode", "log"), MODES), "rate": one_of(v.get("rate", 0), (0, *RATES)), "login": want(v.get("login", False), bool)} for k, v in by_site("sites", d)},
        "ips": settled(usable(want(d.get("ips", []), list), lambda x: {"ip": address(text(x, "ip")), "act": act(x, "deny", "allow"), **about(x)})),
        "blocks": settled(usable(want(d.get("blocks", []), list), lambda x: block(text(x, "kind"), text(x, "value"), act(x, "deny", "only") == "only") | about(x))),
        "pages": {
            k: {
                "maint": want(v.get("maint", False), bool),
                "note": pages.notice(want(v.get("note", ""), str)),
                "html": dict(usable(want(v.get("html", {}), dict).items(), lambda x: own_page(*x))),
            }
            for k, v in by_site("pages", d)
        },
        "auto": {
            "on": one_of(auto.get("on", True), (True, False)),
            "limit": one_of(auto.get("limit", LIMITS[0]), LIMITS),
            "bans": [*{x["ip"]: x for x in usable(want(auto.get("bans", []), list), ban)}.values()],
            "home": home(want(auto.get("home", {}), dict)),
        },
        "public": {k: {"https": one_of(v.get("https", True), (True, False)), "auth": one_of(v.get("auth", False), (True, False))} for k, v in by_site("public", d)},
        "lists": known_bad(want(d.get("lists", {}), dict)),
        "body": {"sites": {k: form(v) for k, v in by_site("sites", want(d.get("body", {}), dict))}},
        "attack": attackset.read(d.get("attack", {}), wrong),
        "urgent": publicdomain.stricter(d.get("urgent", publicdomain.OPEN)),
        "damaged": want(d.get("damaged", ""), str),
    }
    if "urgent" in d and publicdomain.valid_level(d["urgent"]) is None:
        wrong.append(d["urgent"])
    if wrong or gone:  # what was lost with the file: an address that asks for a password now goes on asking
        for n in public.asking():
            s["public"].setdefault(n, {"https": True, "auth": True})
        for n in public.refusing():  # and one that refuses forms goes on refusing
            s["body"]["sites"].setdefault(n, {"mode": "block", "allow": []})
    return s, bool(wrong)


def block(kind, value, only=False):
    """One entry of the block list, written one way. ValueError with the reason when it cannot be used."""
    v = str(value or "").strip()
    if not v.isprintable():
        raise ValueError("isinya memuat karakter yang tidak bisa dipakai")
    if kind == "ua":
        if not re.fullmatch(r"[ -~]{3,120}", v):
            raise ValueError("nama browser: 3-120 karakter biasa, misalnya AhrefsBot")
    elif kind == "path":
        if not re.fullmatch(r"/[^?#]{0,199}", v):
            raise ValueError("alamat halaman diawali / dan tanpa tanda tanya, misalnya /admin atau /*.sql")
        v = re.sub(r"/{2,}", "/", v).rstrip("/")
        if not v.strip("*/"):
            raise ValueError("itu akan menutup seluruh situs")
    elif kind == "country":
        v = v.upper()
        if not re.fullmatch(r"[A-Z]{2}|T1", v):
            raise ValueError("kode negara dua huruf, misalnya ID")
    else:
        raise ValueError("jenis blokir: ua, path, atau country")
    act = "only" if only and kind == "country" else "deny"
    return {"id": hashlib.sha256(f"{kind}|{act}|{v.lower()}".encode()).hexdigest()[:12], "kind": kind, "act": act, "value": v}


def settled(entries):
    """The list with one decision per site for the same address, browser, page or country: the last one. An entry for all sites and those for chosen sites stand
    next to each other; the ones for chosen sites that say the same become one."""
    out = {}
    for new in entries:
        key = (new.get("kind"), (new.get("value") or new["ip"]).lower())
        chosen, rows = {*new["sites"]}, []
        for x in out.pop(key, []):
            if bool(x["sites"]) != bool(chosen):
                rows.append(x)
            elif x["sites"] and x["act"] == new["act"]:
                new = new | {"sites": sorted({*x["sites"], *new["sites"]}), "note": new["note"] or x["note"]}
            elif left := [n for n in x["sites"] if n not in chosen]:
                rows.append(x | {"sites": left})
        out[key] = [*rows, new]
    return [x for rows in out.values() for x in rows]


def site(state, name):
    return state["sites"].get(name, {"mode": "log", "rate": 0, "login": False})


def note(s):
    return re.sub(r"[^\w .,:()/@+-]", "", str(s or ""))[:80]


def address(s):
    """One address or a range, written the one way that nginx and the list use. ValueError when it is none."""
    n = ipaddress.ip_network(str(s).strip(), strict=False)
    if n.version == 6 and n.prefixlen == 128 and n.network_address.ipv4_mapped:
        n = ipaddress.ip_network(n.network_address.ipv4_mapped)
    return str(n.network_address) if n.prefixlen == n.max_prefixlen else str(n)


def visitor(s):
    """An address that can be blocked automatically: one of IPv4, or at most the /64 that one visitor has with IPv6. ValueError for anything else."""
    ip = address(s)
    n = ipaddress.ip_network(ip)
    if n.prefixlen < (32 if n.version == 4 else 64):
        raise ValueError(ip)
    return ip


def meets(ip, networks):
    n = ipaddress.ip_network(ip)
    return any(n.version == p.version and n.overlaps(p) for p in networks)


def within(ip, networks):
    n = ipaddress.ip_network(ip)
    return any(n.version == p.version and n.subnet_of(p) for p in networks)


def here():
    """The networks that the interfaces of this Mac are in. At home every device has an IPv6 address from the same /64, and visits the public address with it."""
    try:
        text = sh(["/sbin/ifconfig"]).stdout
    except OSError:
        return []
    out = []
    for kind, ip in re.findall(r"^\s+(inet6?) ([0-9a-fA-F.:]+)", text, re.M):
        with contextlib.suppress(ValueError):
            out.append(ipaddress.ip_network(f"{ip}/64" if kind == "inet6" else ip, strict=False))
    return out


def refused(ip):
    """Why this address may not be blocked, or ""."""
    n = ipaddress.ip_network(ip)
    if n.prefixlen < (8 if n.version == 4 else 16):
        return "rentang ini terlalu besar untuk diblokir"
    if any(n.version == p.version and n.overlaps(p) for p in map(ipaddress.ip_network, ("127.0.0.0/8", "::1/128"))):
        return "alamat Mac ini sendiri tidak bisa diblokir"
    return ""


def names(*sites):
    """Pattern for $server_name of these sites. That is always the first name in the site's configuration, <site>.<suffix>, whatever name was asked for; so a
    change of the domain suffix needs nothing here."""
    return f"(?:{'|'.join(sorted(map(re.escape, sites)))})\\."


def groups(sites):
    """names() for many sites, in parts: nginx reads at most 4096 bytes as one parameter."""
    every = sorted(sites)
    return [names(*every[i : i + 40]) for i in range(0, len(every), 40)]


def scoped(entries):
    """{site: its own entries}; the ones for all sites are under ""."""
    out = {}
    for x in entries:
        for n in x["sites"] or [""]:
            if n not in UNTOUCHED:
                out.setdefault(n, []).append(x)
    return out


def ip_maps(ips):
    """$mp_ip: deny, allow or none. What was set for the site itself goes before the list for all sites; inside a list the narrowest range decides."""
    lists = scoped(ips)
    geo = lambda var, rows: [f"geo $mp_client {var} {{", "    default none;", *(f"    {x['ip']} {x['act']};" for x in rows), "}"]
    out = geo("$mp_ipall", lists.pop("", []))
    own = sorted(lists)
    for i, n in enumerate(own):
        out += geo(f"$mp_ip{i}", lists[n])
    out += ["map $server_name $mp_ipown {", "    default none;", *(f'    "~^{names(n)}" $mp_ip{i};' for i, n in enumerate(own)), "}"]
    return [*out, "map $mp_ipown $mp_ip { default $mp_ipown; none $mp_ipall; }"]


def block_maps(blocks):
    """$mp_b: country, path, ua, or nothing."""
    of = lambda kind, act="deny": [x for x in blocks if x["kind"] == kind and x["act"] == act]
    where = lambda x: [rf"^{g}[^|]*\|" for g in groups(x["sites"])] or [r"^[^|]*\|"]
    out = [
        # Cloudflare names the country and replaces what a visitor claims. Only the listener of `macpanel public` is behind Cloudflare for certain.
        'map "$server_name|$http_cf_ipcountry" $mp_cc { default ""; "~\\.public\\.invalid\\|(?<mp_c2>[A-Z][A-Z0-9])$" $mp_c2; }',
        'map "$server_name|$mp_cc" $mp_bc {',
        '    default "";',
    ]
    # nginx takes the first line that fits, so what was decided for a site itself is written before what holds for all of them.
    refuse = lambda chosen: [f'    "~{w}{x["value"]}$" country;' for x in of("country") if bool(x["sites"]) == chosen for w in where(x)]
    out += refuse(True)
    lists = {n: "|".join(sorted({x["value"] for x in rows})) for n, rows in scoped(of("country", "only")).items()}
    everywhere = lists.pop("", "")
    for n, own in sorted(lists.items()):  # a site with a list of its own goes by that one
        out.append(f'    "~^{names(n)}[^|]*\\|(?!(?:{own})$)." country;')
    out += [f'    "~^{g}" "";' for g in groups(lists)]
    out += refuse(False)
    if everywhere:
        out.append(f'    "~^[^|]*\\|(?!(?:{everywhere})$)." country;')
    # $uri is the address as nginx resolves it: decoded, without // and /../. Files on a Mac are found in capitals too, and /index.php/admin is /admin for Laravel.
    page = lambda v: ".*".join(re.escape(decoded(p)) for p in v.split("*"))
    out += ["}", 'map "$server_name|$uri" $mp_bp {', "    default $mp_bc;"]
    out += [f'    "~*(?s){quoted(w)}(?:/index\\.php)?{quoted(page(x["value"]))}(?:/|$)" path;' for x in of("path") for w in where(x)]
    out += ["}", 'map "$server_name|$http_user_agent" $mp_b {', "    default $mp_bp;"]
    out += [f'    "~*{quoted(w)}.*{quoted(re.escape(x["value"]))}" ua;' for x in of("ua") for w in where(x)]
    return [*out, "}"]


def decoded(page):
    """/a%20b, as a browser shows and copies it, is /a b for nginx. The same in plain() of internal/traffic/visitors.go."""
    s = unquote(page)
    return s if s.isprintable() and "\ufffd" not in s else page


def without_secrets(var, name):
    """The maps that make $mp_<name> out of an address in var, or out of the address of the page that a visitor came from: the same without its secrets."""
    page = rf"^(?<mp_{name}_pa>(?:https?://[^/?]*)?/(?:[^?]*/)?[^/?]*(?:{SECRET_PAGE})[^/?]*/(?:[^/?]+/)*?)(?=[^/?]*[0-9])[^/?]{{16,}}(?<mp_{name}_pz>.*)$"
    steps = [("~", rf"^(?<mp_{name}_cut>.{{{LONGEST}}}).", f"$mp_{name}_cut..."), ("~*", page, f"$mp_{name}_pa{HIDDEN}$mp_{name}_pz")]
    still = rf"(?!{re.escape(HIDDEN)}(?:&|$))"
    steps += [("~*", rf"^(?<mp_{name}_a{i}>[^?]*\?(?:.*&)?{SECRET_FIELD}){still}[^&]*(?<mp_{name}_z{i}>.*)$", f"$mp_{name}_a{i}{HIDDEN}$mp_{name}_z{i}") for i in range(MASKS)]
    steps.append(("~*", rf"^(?<mp_{name}_all>[^?]*)\?(?:.*&)?{SECRET_FIELD}{still}", f"$mp_{name}_all?{HIDDEN}"))
    out = []
    for i, (how, rx, to) in enumerate(steps, 1):
        now = f"$mp_{name}" if i == len(steps) else f"$mp_{name}_{i}"
        out += [f"map {var} {now} {{", f"    default {var};", f'    "{how}{quoted(rx)}" "{to}";', "}"]
        var = now
    return out


def door_key():
    """The key between the two blocks of a public site that refuses forms: the one that is in use, or a new one."""
    with contextlib.suppress(OSError):
        if m := formset.KEY.search((DIR / "logs.conf").read_text()):
            return m[1]
    return secrets.token_hex(16)


def logs_conf():
    """guard/logs.conf: addresses without their secrets, the log format of the sites, and what the public blocks name. A file of its own that is loaded before http.conf and that an older version
    of MacPanel leaves alone: the configurations of the sites name this format, so going back to that version must not take it away."""
    line = '$remote_addr - $remote_user [$time_local] "$request_method $mp_uri $server_protocol" $status $body_bytes_sent "$mp_referer" "$http_user_agent"'
    return "\n".join(
        [
            "# Written by `macpanel waf`; changes made here are lost.",
            *without_secrets("$request_uri", "uri"),
            *without_secrets("$http_referer", "referer"),
            f"log_format {nginx.SITE_LOG} '{line}';",
            *formset.http_lines(door_key()),
            "",
        ]
    )


def http_conf(state, paused=None, listed=None):
    """paused: {site: (names, access lines, certificate, key)}. listed: whether the file with the known bad addresses will be there; None = as it is now."""
    lists = DIR / badlists.FOLDER
    paused = paused or {}
    often, more = attackset.often(state.get("attack"))
    pick = lambda f: [n for n, s in state["sites"].items() if f(s) and n not in UNTOUCHED]
    out = [
        "# Written by `macpanel waf`; changes made here are lost. Settings: guard.json.",
        # Behind a tunnel or Tailscale Funnel everyone seems to come from this Mac; the last address in X-Forwarded-For was added by the tunnel itself.
        'map "$remote_addr|$http_x_forwarded_for" $mp_client {',
        "    default $remote_addr;",
        r'    "~^(?:127\.0\.0\.1|::1)\|(?:.*[,\s])?(?<mp_last>[0-9a-fA-F.:]+)$" $mp_last;',
        "}",
        *ip_maps(state["ips"]),
        "geo $mp_client $mp_auto {",
        "    default 0;",
        *(f"    {x['ip']} 1;" for x in state["auto"]["bans"] if state["auto"]["on"]),
        "}",
        *badlists.http_lines(state.get("lists"), lists, (lists / badlists.ALL).exists() if listed is None else listed),
        *block_maps(state["blocks"]),
        "map $server_name $mp_mode {",
        "    default log;",
        *(f'    "~^{g}" out;' for g in groups([*UNTOUCHED, *paused])),  # someone who sees that a site is paused is no visit
        *(f'    "~^{g}" {m};' for m in ("block", "off") for g in groups(pick(lambda s, m=m: s["mode"] == m))),
        "}",
    ]
    # A map looks at one thing, so the rules are a chain: each one falls back on the answer of the rule before it, and the last one holds the result.
    before = '""'
    for i, (rid, var, rx) in enumerate(RULES):
        out += [f"map {var} $mp_r{i} {{", f"    default {before};", f'    "~*{quoted(rx)}" {rid};', "}"]
        before = f"$mp_r{i}"
    out += [
        # What a visitor gets who is on no list of addresses. `macpanel waf test` asks for this one: to nginx it is this Mac, which can be allowed everywhere.
        'map "$mp_mode|$mp_b|$mp_r%d" $mp_seen {' % (len(RULES) - 1),
        '    default "";',
        r'    "~^[a-z]+\|(?<mp_kind>country|path|ua)\|" $mp_kind;',
        r'    "~^block\|\|." block;',
        r'    "~^log\|\|." log;',
        "}",
        'map "$mp_mode|$mp_ip|$mp_auto|$mp_list" $mp_verdict {',
        "    default $mp_seen;",
        r'    "~^out\|" "";',
        r'    "~\|allow\|" "";',
        r'    "~\|deny\|" ip;',
        r'    "~\|1\|" auto;',
        r'    "~\|1$" list;',
        "}",
        'map $mp_verdict $mp_stop { default 1; "" ""; log ""; }',
        # Not for a visitor of a public address, whatever that request says about itself.
        f'map "$mp_client|$server_name|$http_{TEST.lower().replace("-", "_")}" $mp_test {{ default ""; "~^{quoted(SELF)}\\|(?![^|]*\\.public\\.invalid\\|)[^|]*\\|1$" 1; }}',
        # For the statistics: the site that a visitor came from, without the page there, and whether a page was sent (not a picture or a script).
        'map $http_referer $mp_from { default ""; "~*^https?://(?<mp_rh>[a-z0-9.-]{1,100})(?:[:/?#]|$)" $mp_rh; }',
        'map "$host|$mp_from" $mp_ref { default $mp_from; "~*^([^|]+)\\|\\1$" ""; }',
        # Inertia sends the next page as JSON; its partial reloads are no new page.
        'map "$sent_http_content_type|$sent_http_x_inertia|$http_x_inertia_partial_component" $mp_html { default 0; "~*^text/html" 1; "~*\\|true\\|$" 1; }',
        # Port 80 only sends people on to https, the panel looks at every site twice a minute, and the owner looks at an error page: none of them is a visit.
        # The name of a browser is what a visitor makes of it, so that one counts from this Mac only: otherwise anyone could stay out of the log with it.
        *more,
        'map "$mp_test$mp_peek|$mp_mode|$server_port|$mp_client|$http_user_agent" $mp_log {',
        f"    default {often};",
        '    "~^[^|]" 0; "~^\\|out\\|" 0; "~^\\|[a-z]+\\|80\\|" 0;',
        rf'    "~^\|[a-z]+\|[0-9]+\|{SELF}\|{PROBE}$" 0;',
        "}",
        *pages.http_lines(names, groups, state.get("pages") or {}, list(paused), bool((state.get("urgent") or {}).get("level"))),
    ]
    real = r"\|(?!127\.0\.0\.1$|::1$).+$"  # what runs on this Mac is never slowed down
    for r in RATES:
        on = [f'    "~^none\\|{g}[^|]*{real}" "$server_name $mp_client";' for g in groups(pick(lambda s, r=r: s["rate"] == r and s["mode"] != "off"))]
        out += [f'map "$mp_ip|$server_name|$mp_client" $mp_k{r} {{', '    default "";', *on, "}", f"limit_req_zone $mp_k{r} zone=mp_{r}:2m rate={r}r/s;"]
    out += ['map "$request_method|$request_uri" $mp_login {', "    default 0;", f'    "~*{quoted(LOGIN)}" 1;', "}"]
    # A login that failed: refused, or the form is shown again. Only read when the line for the log is written, because the answer is not known before that.
    out += [
        "map $sent_http_location $mp_again {",
        "    default 0;",
        rf'    "~*^(?:https?://[^/?#]+)?(?:[^?#]*/)?{LOGIN_PAGE}(?:[?#]|$)" 1;',
        "}",
        'map "$mp_stop|$mp_login|$status|$mp_again|$sent_http_content_type" $mp_fail {',
        "    default 0;",
        r'    "~^\|1\|(?:401|403|419|422|429)\|" 1;',
        r'    "~*^\|1\|200\|[01]\|text/html" 1;',
        r'    "~^\|1\|30[123]\|1\|" 1;',
        "}",
    ]
    on = [f'    "~^1\\|none\\|{g}[^|]*{real}" "$server_name $mp_client";' for g in groups(pick(lambda s: s["login"] and s["mode"] != "off"))]
    out += ['map "$mp_login|$mp_ip|$server_name|$mp_client" $mp_kl {', '    default "";', *on, "}", "limit_req_zone $mp_kl zone=mp_login:2m rate=10r/m;"]
    fields = '{"t":$msec,"h":"$server_name","ip":"$mp_client","m":"$request_method","u":"$mp_uri","s":$status,"b":$body_bytes_sent,"d":$request_time,"a":"$http_user_agent","r":"$mp_r%d","v":"$mp_verdict","l":"$limit_req_status","f":"$mp_ref","c":"$mp_cc","p":$mp_html,"q":$mp_fail,"i":"$mp_rid"}'
    out += ["log_format macpanel escape=json '" + fields % (len(RULES) - 1) + "';", *pages.paused_servers(paused.values()), ""]
    return "\n".join(out)


def quoted(rx):
    """A pattern inside double quotes in an nginx file: nginx itself turns two backslashes into one there, and a double quote would end it."""
    return rx.replace(r"\\", r"\\\\").replace('"', r"\x22")


def inside_conf():
    """guard/inside.conf: for the second block of a public site that refuses forms (public.py). The first one has done the rest, and what it lets through is logged here."""
    return "\n".join(["# Written by `macpanel waf`; changes made here are lost.", f"access_log {LOG} macpanel if=$mp_log;", *pages.server_lines(nginx.version()), ""])


def server_conf():
    return "\n".join(
        [
            "# Written by `macpanel waf`; changes made here are lost.",
            f"access_log {LOG} macpanel if=$mp_log;",
            # `macpanel waf test`: nginx says what it would do. First of all, so that a sample never gets to the app, also where the rules only watch.
            f'if ($mp_test) {{ return 200 "{ANSWER}|$mp_mode|$mp_seen|$mp_r{len(RULES) - 1}"; }}',
            "if ($mp_stop) { return 403; }",
            "limit_req_status 429;",
            *(f"limit_req zone=mp_{r} burst={r * 4} nodelay;" for r in RATES),
            "limit_req zone=mp_login burst=5 nodelay;",
            *pages.server_lines(nginx.version()),
            "",
        ]
    )


INCLUDE_HTTP = f"include {DIR}/http[.]conf;"
INCLUDE_SERVER = nginx.GUARD_SERVER
# Word for word as in the repo's nginx/ files: install.sh replaces a file with a newer one only when it equals a released version.
NOTE_HTTP = "# Log format, maps and limits for all sites, written by `lab waf`. The brackets make it a pattern, so it may be absent."
NOTE_LOGS = "# Logs without passwords and keys in the addresses, written by `macpanel waf`. It has to stand in front of the sites, which use this format."
NOTE_SERVER = "# The log for the statistics, blocked addresses and request rules (`lab waf`)."


LISTS = ("snippets/tailnet_only.conf", "snippets/panel_devices.conf")  # the access lists of the panel; apply() puts the guard in them


def guarded(body):
    """Whether this server block loads the guard: itself, or through a file that it includes."""
    lists = [os.path.realpath(NG / x) for x in LISTS]
    for raw, name, _ in statements(body):
        if name != "include":
            continue
        if INCLUDE_SERVER in raw:
            return True
        for path in included(raw, NG):
            if path in lists:
                return True
            with contextlib.suppress(OSError, UnicodeDecodeError):
                if INCLUDE_SERVER in open(path).read():
                    return True
    return False


def serves(body):
    """A block that answers visitors. One on port 80 that only sends them on to https is no visit."""
    found = list(statements(body))
    ports = [m[1] for raw, n, _ in found if n == "listen" and (m := re.search(r"\blisten\s+(?:\S*:)?(\d+)[\s;]", raw))]
    return bool(ports) and (any(p != "80" for p in ports) or all(n != "return" for _, n, _ in found))


def with_guard(text):
    """The configuration of a site with the guard once in every block; the same text when nothing has to change. nginx refuses a block that loads it twice:
    that happens to a site that got a line of its own while its access list did not bring the guard yet."""
    out, end = "", 0
    for raw, name, body in statements(text):
        end += len(raw)
        if name == "server" and body is not None:
            at, rest = len(raw) - 1 - len(body), "".join(r for r, n, _ in statements(body) if not (n == "include" and INCLUDE_SERVER in r))
            if serves(body) and not guarded(body):
                raw = f"{raw[:at]}\n    {NOTE_SERVER}\n    {INCLUDE_SERVER}{raw[at:]}"
            elif INCLUDE_SERVER in body and guarded(rest):
                raw = raw[:at] + re.sub(rf"[ \t]*(?:{re.escape(NOTE_SERVER)}|{re.escape(INCLUDE_SERVER)})[ \t]*\n?", "", body) + "}"
        out += raw
    return out + text[end:]


def own_first(text):
    """An `error_page` of the site itself goes in front of the guard: nginx uses the first one for a code, and the site's own page has to win."""
    out, end = "", 0
    for raw, name, body in statements(text):
        end += len(raw)
        if name == "server" and body is not None:
            parts, seen, late = [r for r, _, _ in statements(body)], False, []
            for r, n, _ in statements(body):
                if n == "error_page" and seen:
                    late.append(r)
                seen = seen or (n == "include" and guarded(r))
            if late:
                at = len(raw) - 1 - len(body)
                raw = raw[:at] + "".join(late) + "".join(r for r in parts if r not in late) + body[sum(map(len, parts)) :] + "}"
        out += raw
    return out + text[end:]


def own_log(text):
    """The log that the panel gave a site keeps no secrets either. Only that line: a log that the owner put elsewhere or gave a format stays what it is."""
    where = re.escape(os.path.dirname(LOG))
    return re.sub(rf"(?m)^([ \t]*access_log[ \t]+{where}/(?:sites/)?[\w.-]+\.log)[ \t]*;", rf"\1 {nginx.SITE_LOG};", text)


def logs_line():
    return f"include {DIR}/logs[.]conf;"


def with_logs(text):
    """nginx.conf with the line for logs.conf, in front of the one for http.conf and its note."""
    if logs_line() in text:
        return text
    lines = text.split("\n")
    at = next(i for i, x in enumerate(lines) if INCLUDE_HTTP in x)
    space = re.match(r"[ \t]*", lines[at])[0]
    at -= at > 0 and NOTE_HTTP in lines[at - 1]
    return "\n".join([*lines[:at], space + NOTE_LOGS, space + logs_line(), *lines[at:]])


def names_in(found):
    """The server names among these statements of a server block."""
    return [h for raw, n, _ in found if n == "server_name" for h in re.sub(r"#.*", "", raw).split("server_name", 1)[1].rstrip("; \n").split()]


def paused_sites():
    """{site: (names, access lines, certificate, key)} for the sites whose configuration nginx does not read."""
    out = {}
    for p in site_files():
        name = p.name.split(".conf")[0]
        if not p.name.endswith(".disabled") or p.with_name(f"{name}.conf").exists():
            continue
        with contextlib.suppress(OSError, UnicodeDecodeError):
            for _, kind, body in statements(p.read_text()):
                found = list(statements(body)) if kind == "server" and body is not None else []
                one = lambda d, found=found: next((m[1] for raw, n, _ in found if n == d and (m := re.search(rf"\b{d}\s+(/[^\s;$\"']+)\s*;", raw))), "")
                hosts = names_in(found)
                pem, key = one("ssl_certificate"), one("ssl_certificate_key")
                if pem and key and hosts and all(re.fullmatch(r"[a-zA-Z0-9.*-]+", h) for h in hosts):
                    access = [
                        " ".join(re.sub(r"#.*", "", raw).split())
                        for raw, n, _ in found
                        if n in ("allow", "deny") or (n == "include" and INCLUDE_SERVER not in raw and (access_list_include(raw, NG) or guarded(raw)))
                    ]
                    if not guarded("\n".join(access)):
                        access.append(INCLUDE_SERVER)
                    out[name] = (" ".join(hosts), access, pem, key)
                    break
    return out


def site_files():
    """Every site except the panel, also the paused ones: they must be covered when they come back."""
    return [p for p in sorted((NG / "sites").glob("*.conf*")) if p.name.endswith((".conf", ".conf.disabled")) and p.name.split(".conf")[0] not in UNTOUCHED]


def uncovered(fix=with_guard):
    """{file: what it should be} for the sites that the WAF does not see."""
    out = {}
    for p in site_files():
        with contextlib.suppress(OSError, UnicodeDecodeError):
            text = p.read_text()
            if (new := fix(text)) != text:
                out[p] = new
    return out


@contextlib.contextmanager
def locked():
    DIR.mkdir(parents=True, exist_ok=True)
    with (DIR / ".lock").open("w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield


def stage(part, text):
    with part.open("w") as w:
        w.write(text)
        w.flush()
        os.fsync(w.fileno())  # a power cut must not leave an empty file under the real name


def keep(state):
    """Write the settings alone, for a change that nginx does not have to know about."""
    text = json.dumps(state, indent=1)
    if not STATE.exists() or STATE.read_text() == text:
        return
    part = STATE.with_name(f".{STATE.name}.tmp")
    try:
        stage(part, text)
        part.replace(STATE)
    finally:
        part.unlink(missing_ok=True)


def apply(state, always=False, also=None, listed=None):
    """Write everything, let nginx check it, and load it. "" when done; otherwise the reason, and every file is what it was before. always: load it as well
    when nothing here changed, for a caller that changed something else. also: {file: text} of public addresses that change in the same step (attack.py).
    listed: a new text for the file with the known bad addresses (waflists.py)."""
    state = {**state, "auto": {**state["auto"], "bans": lasting(state["auto"]["bans"], int(time.time()))}}
    marks = public.attacks(also)
    state["attack"] = attackset.settled(state["attack"], marks)
    main = nginx.NGINX_CONF
    text = main.read_text()
    # In front of http.conf, which names it: nginx must not find one without the other when the power fails in between.
    new = {} if listed is None else {DIR / badlists.FOLDER / badlists.ALL: listed}
    new |= {DIR / "logs.conf": logs_conf(), DIR / "http.conf": http_conf(state, paused_sites(), True if new else None), DIR / "server.conf": server_conf(), DIR / "inside.conf": inside_conf()}
    new[STATE] = json.dumps(state, indent=1)
    if marks or public.attack_file().exists():
        new[public.attack_file()] = attackset.http_conf(state["attack"], marks, formset.KEY.search(new[DIR / "logs.conf"])[1])
    new |= also or {}  # behind the file that they name: the power can fail in between
    if INCLUDE_HTTP not in text:
        m = re.search(r"^([ \t]*)include\s+\S*/nginx/sites/\*\.conf;", text, re.M)
        if not m:
            return f"nginx.conf tidak memuat nginx/sites/*.conf; tambahkan sendiri di atasnya: {INCLUDE_HTTP}"
        text = text[: m.start()] + f"{m[1]}{NOTE_HTTP}\n{m[1]}{INCLUDE_HTTP}\n" + text[m.start() :]
    if (text := with_logs(text)) != main.read_text():
        new[main] = text
    for snip in (NG / x for x in LISTS):
        if snip.exists() and INCLUDE_SERVER not in (s := snip.read_text()):
            new[snip] = s.rstrip("\n") + f"\n{NOTE_SERVER}\n{INCLUDE_SERVER}\n"
    late = uncovered(lambda text: own_log(own_first(with_guard(text))))
    new |= late
    old = {f: f.read_bytes() if f.exists() else None for f in new}
    if all(old[f] == t.encode() for f, t in new.items()):
        return nginx.reload_error() if always else ""

    # Nothing is replaced before everything is written, and going back only renames: a full disk can stop this halfway, and has no room to write the old text.
    staged, kept = ({f: f.with_name(f".{f.name}.{x}") for f in new} for x in ("tmp", "lama"))

    def tidy():
        for f in (*staged.values(), *kept.values()):
            f.unlink(missing_ok=True)

    def back():
        for f, b in reversed(old.items()):
            if b is None:
                f.unlink(missing_ok=True)
            elif kept[f].exists():
                kept[f].replace(f)

    now = time.strftime("%Y%m%d-%H%M%S")
    keep_damaged()
    if main in new:
        main.with_name(f"nginx.conf.bak.{now}").write_bytes(old[main])
    for f in late:  # next to nginx.conf: everything in sites/ that ends in .conf is loaded
        (NG / f"{f.name}.bak-{now}").write_bytes(old[f])
    tidy()
    try:
        with undo.on_failure(back, "dibatalkan; pengaturan nginx dikembalikan"):
            for f, t in new.items():
                if f in (DIR / "logs.conf", public.attack_file()):
                    staged[f].touch(mode=0o600)  # they hold door_key(), and the keys made of it
                stage(staged[f], t)
            for f in new:
                if old[f] is not None:
                    try:
                        os.link(f, kept[f])
                    except OSError:  # a disk without hard links
                        shutil.copy2(f, kept[f])
                staged[f].replace(f)
            r = nginx.nginx_test()
            why = (r.stdout + r.stderr).strip()[-300:] if r.returncode else nginx.reload_error()
        if why:
            back()
            if not r.returncode:
                nginx.reload_error()
    finally:
        tidy()
    return why


def damaged():
    """guard.json holds something that read() cannot use, so the next change would lose it. Returns the name for a copy of it, with the time of the file, or ""."""
    with contextlib.suppress(OSError):
        if read()[1]:
            return time.strftime("guard.json.rusak-%Y%m%d-%H%M%S", time.localtime(STATE.stat().st_mtime))
    return ""


def keep_damaged():
    """Under its own name only when it is whole: half a copy on a full disk would pass for one, and the next change replaces the original."""
    if (name := damaged()) and not (DIR / name).exists():
        part = DIR / f".{name}.{os.getpid()}"
        try:
            shutil.copy2(STATE, part)
            part.replace(DIR / name)
        finally:
            part.unlink(missing_ok=True)


def refilled(s):
    """The owner fills the list again, so the warning about the damaged file has done its work. No copy yet means that this very change found the damage: status()
    makes one when it shows the warning, and without that nobody would hear of it."""
    if (DIR / s["damaged"]).exists():
        s["damaged"] = ""


def install(always=False):
    """`macpanel setup upgrade` and a first install: switch the log on, with the rules only watching. Without nginx there is nothing to do."""
    if not nginx.NGINX_CONF.exists():
        return ""
    with locked():
        try:
            return apply(load(), always)
        except OSError as e:
            return "" if (e.filename or "").endswith("/nginx") else str(e)


def refresh():
    """After a site was paused or switched on: loads that change and the page of the site in one step, so that nobody meets the moment in between, when neither
    is there. None when nginx.conf does not load the guard: such a configuration of one's own has no pages, and the caller reloads nginx itself."""
    try:
        return install(always=True) if INCLUDE_HTTP in nginx.NGINX_CONF.read_text() else None
    except OSError:
        return None


def loaded(s):
    """What nginx knows of the settings that the panel changes by itself."""
    return list(s["auto"]["bans"]), dict(s["lists"])


def change(f, alone=False):
    """alone: the panel does this by itself. Then nginx only loads something when other addresses are blocked or spared, and nothing at all happens to damaged settings."""
    with locked():
        if alone:
            whole()
        s = load()
        old = loaded(s)
        f(s)
        why = keep(s) if alone and loaded(s) == old else apply(s)
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")


def known(name):
    """A site that the WAF covers, or an end with the reason."""
    if not SITE_RE.fullmatch(name or "") or not any((NG / f"sites/{name}.conf{x}").exists() for x in ("", ".disabled")):
        die(f"situs '{name}' tidak ada")
    if name in UNTOUCHED:
        die("panel tidak dijaga WAF, supaya Anda tidak terkunci di luar")
    return name


def set_site(a):
    known(a.name)

    def f(s):
        v = dict(site(s, a.name))
        if a.mode:
            v["mode"] = a.mode
        if a.rate is not None:
            v["rate"] = a.rate
        if a.login:
            v["login"] = a.login == "on"
        s["sites"][a.name] = v

    change(f)
    print(f"OK: WAF situs '{a.name}' diatur")


def entry(a):
    """A site that is gone can still be named in the list, and has to come off it."""
    return {"sites": sorted({n if a.what == "remove" else known(n) for n in a.site or []}), "note": note(a.note), "at": int(time.time())}


def lasting(bans, now):
    """Those whose time is not up. One that begins later than now was made while the clock was wrong, and could stay for years."""
    return [b for b in bans if b["until"] > now and b["at"] <= now + 3600]


def everywhere(s, act):
    """The addresses that the owner allows or blocks for all sites."""
    return [ipaddress.ip_network(x["ip"]) for x in s["ips"] if x["act"] == act and not x["sites"]]


def asked(text):
    """The list for `macpanel waf auto ban`: [(address, minutes, the rest of its entry)]. All or nothing, because only a mistake in the caller makes one entry wrong."""
    i = 0
    try:
        rows = json.loads(text)
        if type(rows) is not list:
            raise ValueError
        out = []
        for x in rows:
            i += 1
            minutes, again, why, sites = x["minutes"], x.get("again", False), x.get("why", ""), x.get("sites", [])
            if type(minutes) is not int or not 1 <= minutes <= MAX_MINUTES or type(again) is not bool or not SIGN_RE.fullmatch(why):
                raise ValueError
            if type(sites) is not list or not all(isinstance(n, str) and SITE_RE.fullmatch(n) for n in sites) or type(x["ip"]) is not str:
                raise ValueError
            out.append((visitor(x["ip"]), minutes, {"again": again, "why": why, "sites": sites}))
        return out
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        die(f"daftar blokir otomatis di stdin tidak valid (butir {i})")


def whole():
    """The panel does this by itself, every few seconds. Who is always allowed can be missing in a damaged file, and nginx still goes by the old one: that stays so
    until the owner changes something."""
    if damaged():
        die("pengaturan WAF rusak, jadi blokir otomatis menunggu. Simpan satu pengaturan WAF untuk memperbaikinya")


def home_now(s, now):
    """What is known about the address of the home at this moment."""
    h = s["auto"]["home"]
    return h if not h["on"] or abs(now - h["at"]) < HOME_LASTS else dict(UNASKED)


def learn(s, now, got):
    """Keep the answer of homeip.look(); None = nobody was asked. A network that fails for a moment does not make the address another one. Whoever is at home is let in
    again. What the owner blocked himself is not touched. Returns the address."""
    h = s["auto"]["home"]
    if got and h["on"] and not (got[1] == "offline" and home_now(s, now)["ip"]):
        h = s["auto"]["home"] = {"on": True, "ip": got[0], "at": now, "why": got[1]}
    ip = home_now(s, now)["ip"]
    if ip:
        s["auto"]["bans"] = [b for b in s["auto"]["bans"] if b["ip"] != ip]
    spare(s, ip)
    return ip


def spare(s, ip=""):
    """Keep the addresses of the home for the lists of known bad addresses, which never refuse it. Those refuse at any moment, not only right after somebody asked for the
    address. So the last one that was found counts until there is another one, also when it is old or a VPN hides it now. ip: what was found out just now."""
    v = s["lists"]
    if not v["on"]:
        v["home"] = []
        return
    now = {*([ip] if ip else []), *(address(n) for n in here() if not meets(str(n), OWN))}
    last = [x for x in v["home"] if not any((":" in x) == (":" in y) for y in now) and (":" in x or s["auto"]["home"]["on"])]
    v["home"] = sorted({*now, *last})


def old_home(now):
    """Whether the address of the home has to be asked for before somebody is blocked. Looked at before the lock is taken: an answer can take seconds, and the owner
    must not wait for it."""
    s = load()
    return STATE.exists() and not damaged() and s["auto"]["on"] and s["auto"]["home"]["on"] and not 0 <= now - s["auto"]["home"]["at"] < HOME_FRESH


def auto_ban(_):
    rows, mine, now = asked(sys.stdin.read(1 << 20)), (*OWN, *here()), int(time.time())
    added, skipped = {}, []
    got = homeip.look() if any(":" not in ip and not meets(ip, mine) for ip, _, _ in rows) and old_home(now) else None

    def f(s):
        home = learn(s, now, got)
        bans = {b["ip"]: b for b in lasting(s["auto"]["bans"], now)}
        allowed, listed = everywhere(s, "allow"), everywhere(s, "deny")
        for ip, minutes, more in rows:
            if meets(ip, mine):
                why = "own"
            elif not s["auto"]["on"]:
                why = "off"
            elif ip == home:
                why = "home"
            elif meets(ip, allowed):
                why = "allowed"
            elif within(ip, listed):
                why = "listed"
            else:
                why = "full" if ip not in bans and len(bans) >= MAX_BANS else ""
            if why:
                skipped.append({"ip": ip, "why": why})
                continue
            old = bans.get(ip, {"until": 0, "again": False, "sites": []})
            until, sites = max(old["until"], now + minutes * 60), sorted({*old["sites"], *more["sites"]})
            added[ip] = bans[ip] = {"ip": ip, "at": now, "until": until, "again": more["again"] or old["again"], "why": more["why"], "sites": sites}
        s["auto"]["bans"] = [*bans.values()]

    change(f, alone=True)
    print(json.dumps({"added": [*added.values()], "skipped": skipped}))


def auto_look(_):
    """`macpanel waf auto look`: ask for the address of the home now, because the owner wants to see it. Before somebody is blocked, auto_ban() asks."""
    whole()
    s, home, opened = load(), {}, False
    if not STATE.exists() or not (s["auto"]["on"] or s["lists"]["on"]) or not s["auto"]["home"]["on"]:
        print("OK: tidak diperiksa, karena blokir otomatis atau pengecualian internet rumah sedang mati")
        return
    got, now = homeip.look(), int(time.time())

    def f(s):
        nonlocal home, opened
        bans = len(s["auto"]["bans"])
        learn(s, now, got)
        home, opened = home_now(s, now), len(s["auto"]["bans"]) < bans

    change(f, alone=True)
    if home["why"] == "vpn":
        print("PERINGATAN: alamat internet rumah tidak bisa diperiksa selama VPN lain, WARP untuk semua aplikasi, atau mode ketat menyala")
    elif home["why"]:
        print("PERINGATAN: alamat internet rumah tidak diketahui, karena Cloudflare tidak bisa ditanya")
    else:
        print(f"OK: alamat internet rumah {home['ip']}")
    if opened:
        print(f"OK: blokir otomatis {home['ip']} dibuka")


def auto_set(a):
    if a.on is None and a.limit is None and a.home is None:
        die("sebutkan --on, --off, --limit, atau --home")
    opened = 0

    def f(s):
        nonlocal opened
        v = s["auto"]
        v["on"] = v["on"] if a.on is None else a.on
        v["limit"] = a.limit or v["limit"]
        if not v["on"]:
            opened, v["bans"] = len(v["bans"]), []
        if a.home and (a.home == "on") != v["home"]["on"]:
            v["home"] = dict(UNASKED) if a.home == "on" else {"on": False, "ip": "", "at": 0, "why": ""}
            spare(s)

    change(f)
    if a.on:
        print("OK: blokir otomatis dinyalakan")
    elif a.on is not None:
        print(f"OK: blokir otomatis dimatikan, {opened} alamat dibuka lagi")
    if a.limit:
        print(f"OK: alamat diblokir otomatis sesudah {a.limit} tanda serangan dalam 5 menit")
    if a.home == "on":
        print("OK: internet rumah ini tidak ikut diblokir otomatis selama alamatnya diketahui")
    elif a.home:
        print("OK: internet rumah ini tidak dikecualikan lagi, dan alamatnya dihapus")


def auto_tidy(_):
    with locked():
        whole()
        s = load()
        bans = s["auto"]["bans"]
        over = len(bans) - len(lasting(bans, int(time.time())))
        why = apply(s) if over else ""  # which leaves them out
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")
    if over:
        print(f"OK: {over} blokir otomatis yang sudah lewat waktunya dibuang")
    else:
        print("OK: tidak ada blokir otomatis yang lewat waktunya")


def auto_release(a):
    ip = typed(a.ip)

    def f(s):
        bans = s["auto"]["bans"]
        s["auto"]["bans"] = [b for b in bans if not meets(ip, [ipaddress.ip_network(b["ip"])])]
        if s["auto"]["bans"] == bans:
            die(f"{ip} tidak sedang terblokir otomatis")

    change(f)
    print(f"OK: blokir otomatis {ip} dibuka")


def auto(a):
    return {"set": auto_set, "ban": auto_ban, "look": auto_look, "tidy": auto_tidy, "release": auto_release}[a.do](a)


def without(entries, kind, value, sites):
    """The list without this one: what holds for these sites by name, or without names the entry for all sites. Never another one in its place: that would open a
    site that nobody asked about."""
    found = [x for x in entries if (x.get("kind"), (x.get("value") or x["ip"]).lower()) == (kind, value.lower())]
    hit = [x for x in found if ({*sites} & {*x["sites"]} if sites else not x["sites"])]
    if found and not hit and not sites:
        die(f"{value} hanya ada di daftar untuk situs tertentu; sebutkan situsnya: {', '.join(sorted({n for x in found for n in x['sites']}))}")
    if not hit:
        die(f"{value} tidak ada di daftar")
    out = []
    for x in entries:
        if x not in hit:
            out.append(x)
        elif left := [n for n in x["sites"] if n not in sites]:
            out.append(x | {"sites": left})
    return out


def typed(ip):
    try:
        return address(ip)
    except ValueError:
        die("alamat IP tidak valid (contoh: 203.0.113.7 atau 203.0.113.0/24)")


def set_ip(a):
    ip = typed(a.ip)
    if a.what == "block" and (why := refused(ip)):
        die(why)
    new = {"ip": ip, "act": "allow" if a.what == "allow" else "deny", **entry(a)}

    def f(s):
        if a.what == "remove":
            s["ips"] = without(s["ips"], None, ip, new["sites"])
            return
        s["ips"] = settled([*s["ips"], new])
        if len(s["ips"]) > MAX_IPS:
            die(f"daftar IP penuh (maksimal {MAX_IPS})")
        # What he decides for all sites takes the place of the automatic block. For chosen sites nginx puts his decision first, and the block stays for the others.
        if not new["sites"]:
            its = [ipaddress.ip_network(ip)]
            over = meets if a.what == "allow" else within
            s["auto"]["bans"] = [b for b in s["auto"]["bans"] if not over(b["ip"], its)]
        refilled(s)

    change(f)
    if a.what == "block":
        print(f"OK: {ip} diblokir")
    elif a.what == "allow":
        print(f"OK: {ip} selalu diizinkan")
    else:
        print(f"OK: {ip} dikeluarkan dari daftar")


def set_rule(a):
    try:
        new = block(a.kind, a.value, a.only)
    except ValueError as e:
        die(str(e))
    new |= entry(a)

    def f(s):
        if a.what == "remove":
            s["blocks"] = without(s["blocks"], new["kind"], new["value"], new["sites"])
            return
        s["blocks"] = settled([*s["blocks"], new])
        if len(s["blocks"]) > MAX_BLOCKS:
            die(f"daftar blokir penuh (maksimal {MAX_BLOCKS})")
        refilled(s)

    change(f)
    if a.what == "remove":
        print(f"OK: {new['value']} dikeluarkan dari daftar")
    elif new["act"] == "only":
        print(f"OK: hanya negara yang dipilih yang boleh masuk, termasuk {new['value']}")
    else:
        print(f"OK: {new['value']} diblokir")


def public_https(a):
    """`macpanel public https`: whether visitors over http are sent to https at the public address. Kept with the settings here, so that it outlives the address and goes
    with the site."""
    name, on = a.name, a.value == "on"
    for_public(name)
    if not on and name in public.locked_sites():
        die(f"alamat publik ini meminta kata sandi, jadi selalu memakai https. Matikan dulu kata sandinya: macpanel public auth {name} off")
    choose(name, https=on)
    if on:
        print(f"OK: alamat publik {name} selalu memakai https")
    else:
        print(f"OK: alamat publik {name} juga bisa dibuka lewat http")


def public_auth(a):
    """`macpanel public auth`: whether the public address asks for the password of the site. The other addresses of the site stay as they are."""
    name, on = a.name, a.value == "on"
    for_public(name)
    if on and not public.users(name):
        die("situs ini belum punya pengguna. Tambahkan dulu satu nama dan kata sandi di halaman situsnya")
    choose(name, auth=on)
    if on:
        print(f"OK: alamat publik {name} meminta kata sandi")
    else:
        print(f"OK: alamat publik {name} tidak lagi meminta kata sandi tambahan")


def lock_public(name, users):
    """The public address of a site that was just made from another one asks for a password, because the other one did. users: the text of that password file; without
    it nobody gets in, which is better than everybody. Problem with the reason when it cannot be saved."""
    f = public.auth_file(name)
    conf = next((p.read_text(errors="replace") for x in ("", ".disabled") if (p := NG / f"sites/{name}.conf{x}").exists()), "")
    if f"auth_basic_user_file {f};" not in conf:  # then it is the password of every address, and came along already
        f.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        f.unlink(missing_ok=True)
        with os.fdopen(os.open(f, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as w:
            w.write(users)
    why = _choose(name, {"auth": True})
    if why:
        raise Problem(why)


def follow_public(src, dst):
    """Whether the public address of dst, made from src, now asks for the password that src asks for."""
    if src not in public.locked_sites():
        return False
    try:
        users = public.auth_file(src).read_text()
    except (OSError, ValueError):
        users = ""
    lock_public(dst, users)
    return True


def follow_forms(src, dst):
    """dst was made from src, so the same forms are mistaken for an attack there, and the same addresses are for programs (attackset.py): the exceptions come along. Refusing
    does not: the owner chooses that for each site. A copy without them only has more findings, so that is no reason to stop making it."""
    with contextlib.suppress(OSError), locked():
        s = load()
        x, free = s["body"]["sites"].get(src), s["attack"]["sites"].get(src, {}).get("free")
        if x:
            s["body"]["sites"][dst] = ({"mode": "off"} if x.get("mode") == "off" else {}) | {"allow": x["allow"]}
        if free:
            s["attack"]["sites"][dst] = {"since": 0, "until": 0, "free": free}
        if (x or free) and not s["damaged"]:
            keep(s)


def free_before(text, name):
    """Take over the addresses that a guard.json from a backup excludes from the check, unless there are some now. True when that was done."""
    try:
        free = attackset.read(json.loads(text).get("attack", {}), []).get("sites", {}).get(name, {}).get("free")
    except (ValueError, TypeError, AttributeError, RecursionError):
        return False
    with locked():
        s = load()
        if not free or s["attack"]["sites"].get(name) or s["damaged"] or not STATE.exists():
            return False
        s["attack"]["sites"][name] = {"since": 0, "until": 0, "free": free}
        keep(s)
    return True


def forms_before(text, name):
    """Take over what a guard.json from a backup says about the forms of a site, unless something is chosen now. True when that was done."""
    try:
        x = json.loads(text)["body"]["sites"][name]
        new = ({"mode": x["mode"]} if x.get("mode") in formset.MODES else {}) | {"allow": formset.usable(x.get("allow"))}
    except (ValueError, TypeError, KeyError, AttributeError, RecursionError):
        return False
    with locked():
        s = load()
        if name in s["body"]["sites"] or s["damaged"] or not STATE.exists() or new == {"allow": []}:
            return False
        s["body"]["sites"][name] = new
        keep(s)
    return True


def asked_before(text):
    """The sites whose public address asked for a password in a guard.json from a backup; None when that cannot be read."""
    try:
        return {n for n, v in json.loads(text).get("public", {}).items() if v.get("auth", False) is not False}
    except (ValueError, TypeError, AttributeError, RecursionError):
        return None


def for_public(name):
    """A site that can have a public address, or an end with the reason."""
    if name in public.DENY:
        die(f"situs sistem '{name}' tidak boleh dibuka ke publik")
    known(name)


def choose(name, **change):
    """Save what was chosen for the public address of a site and bring its open listener in line. Ends with the reason when nginx refuses or another command is changing
    the fixed addresses; everything is what it was before then."""
    try:
        why = _choose(name, change)
    except Problem as e:
        die(str(e))
    if why:
        die(f"nginx menolak, pengaturan lama dikembalikan: {why}")


def _choose(name, change, form=None):
    """form: what happens to the contents of forms from now on (wafbody.py)."""
    p = public.conf_path(name)
    with public.alone(), locked():
        s = load()
        was = {"https": True, "auth": False} | s["public"].get(name, {})
        now, forms = was | change, s["body"]["sites"].get(name, {"allow": []})
        same = now == was and form in (None, forms.get("mode"))
        if change:
            s["public"][name] = now
        if form:
            s["body"]["sites"][name] = forms | {"mode": form}
        old = p.read_text() if p.exists() else None
        new = public.rebuilt(name, public.listens_on(name), now["https"], now["auth"], form) if old is not None else None

        def back():
            if new is not None:
                p.write_text(old)

        with undo.on_failure(back, "dibatalkan; pengaturan nginx dikembalikan"):
            if new is not None:
                p.write_text(new)
            if not same:
                why = apply(s)  # nginx tests and loads the listener along with it
            else:
                why = public.reload_nginx() if new not in (None, old) else ""
        if why:
            back()
        return why


def forget(name):
    """The site is gone: a new site with this name starts clean. An entry for this site alone goes with it; it must not become one for all sites."""
    if not (DIR / "http.conf").exists():
        return
    with locked():
        s = load()
        s["sites"].pop(name, None)
        s["pages"].pop(name, None)
        s["public"].pop(name, None)
        s["body"]["sites"].pop(name, None)
        s["attack"]["sites"].pop(name, None)
        for k in ("ips", "blocks"):
            left = [(x, [n for n in x["sites"] if n != name]) for x in s[k]]
            s[k] = [x | {"sites": n} for x, n in left if n or not x["sites"]]
        for b in s["auto"]["bans"]:  # it only tells where the visitor was seen, and holds everywhere
            b["sites"] = [n for n in b["sites"] if n != name]
        apply(s)  # also takes away the page of a site that was paused


# ---------------------------------------------------------------- a test of the guard


def active(name):
    """A site that is on, or an end with the reason."""
    if not (NG / f"sites/{known(name)}.conf").exists():
        die("situs ini sedang dijeda; aktifkan dulu, lalu coba lagi")
    return name


def host_of(name):
    """The name under which a site is asked for."""
    for _, kind, body in statements((NG / f"sites/{name}.conf").read_text(errors="replace")):
        if kind == "server" and body is not None and serves(body):
            for h in names_in(list(statements(body))):
                if "*" not in h:
                    return h
    return f"{name}.{tld()}"


def ask(host, path, agent=PROBE, **headers):
    """(status, type, the start of the answer) for a site, from nginx on this Mac: nothing leaves it, so the certificate does not matter. OSError without an answer."""
    context = ssl.create_default_context()
    context.check_hostname, context.verify_mode = False, ssl.CERT_NONE
    try:
        with socket.create_connection(("127.0.0.1", HTTPS), timeout=10) as raw, context.wrap_socket(raw, server_hostname=host) as s:
            c = http.client.HTTPConnection(host)
            c.sock = s
            c.request("GET", path, headers={"User-Agent": agent, "Connection": "close", **headers})
            r = c.getresponse()
            return r.status, r.getheader("Content-Type", ""), r.read(1 << 16)
    except http.client.HTTPException as e:
        raise OSError(type(e).__name__) from e


def sample(rule):
    """(address, browser name). The address is one of the pages that nginx shows itself: even a guard that does not know about tests answers it without the app."""
    value, agent = SAMPLES.get(rule, ("1", ""))
    return f"{pages.PEEK}404?x={value}", f"{agent} {PROBE}".strip()


def seen(host, rule=""):
    """(mode, verdict, rule) from nginx for a sample of this rule; None when the guard did not answer it."""
    path, agent = sample(rule)
    status, _, body = ask(host, path, agent, **{TEST: "1"})
    said = body.decode(errors="replace").split("|")
    return said[1:] if status == 200 and said[0] == ANSWER and len(said) == 4 else None


def covered(name):
    """Whether the guard of this version is in front of this site, by the files."""
    try:
        there = INCLUDE_HTTP in nginx.NGINX_CONF.read_text() and "$mp_test" in (DIR / "server.conf").read_text()
    except OSError:
        return False
    return there and NG / f"sites/{name}.conf" not in uncovered()


def ready(name):
    """The host name of a site whose guard can be tested, or an end with the reason. Nothing is sent before it is certain that nginx answers it itself."""
    if not covered(active(name)):
        die("situs ini belum dijaga WAF; pasang dulu penjagaannya")
    host = host_of(name)
    try:
        answered = seen(host) is not None
    except ssl.SSLError:  # nginx runs, and does not know this site yet
        answered = False
    except OSError:
        die("nginx tidak menjawab di Mac ini; nyalakan dulu, lalu coba lagi")
    if not answered:
        die("nginx belum memakai penjagaan versi ini; muat ulang nginx, lalu coba lagi")
    return host


SECRETS = {
    "env": ("/.env", re.compile(rb"\A(?!\s*<)(?:.*\n)*?[ \t]*(?:export[ \t]+)?[A-Za-z_][A-Za-z0-9_.]*[ \t]*=")),
    "git": ("/.git/HEAD", re.compile(rb"\A(?:ref: |[0-9a-f]{40}(?:[0-9a-f]{24})?\s*\Z)")),
}


def readable(host):
    """{env, git: passed when a visitor can read the file, stopped when not, error when the app does not answer}. Ordinary requests, as anybody could send them."""
    out = {}
    for k, (path, looks) in SECRETS.items():
        try:
            status, kind, body = ask(host, path)
            if status != 200:
                out[k] = "error" if status in (502, 503, 504) else "stopped"
            elif looks.search(body):
                out[k] = "passed"
            # Many apps answer every address, with their front page or a few words. A file is something else than what they say about one that cannot exist.
            elif re.match(r"text/html|application/json", kind) or ask(host, f"{path}-{PROBE}")[2] == body:
                out[k] = "stopped"
            else:
                out[k] = "passed"
        except OSError:
            out[k] = "error"
    return out


def try_rules(a):
    host, checks, mode = ready(a.name), [], ""
    for rule, _, _ in RULES:
        try:
            said = seen(host, rule)
        except OSError:
            said = None
        if said is None:
            checks.append((rule, "error"))
            continue
        mode = said[0]
        checks.append((rule, "logged" if said[1] == "log" else "stopped" if said[1] else "off" if mode == "off" else "passed"))
    checks += readable(host).items()
    s = load()
    d = {
        "ok": all(r != "error" for _, r in checks),
        "mode": mode or site(s, a.name)["mode"],
        "auto": s["auto"]["on"],
        "checks": [{"id": k, "result": r} for k, r in checks],
    }
    if a.json:
        print(json.dumps(d))
        return
    print(f"{a.name}: {d['mode']}")
    for k, r in checks:
        print(f"  {k:10} {r}")


def status(as_json):
    s = load()
    with contextlib.suppress(OSError):  # a full disk; the file itself is still there then
        keep_damaged()
    have = sorted({p.name.split(".conf")[0] for p in site_files()})
    late = {p.name.split(".conf")[0] for p in uncovered()}
    on = (DIR / "server.conf").exists() and nginx.NGINX_CONF.exists() and INCLUDE_HTTP in nginx.NGINX_CONF.read_text()
    d = {"on": on, "log": LOG, "rates": list(RATES), "sites": [{"name": n, **site(s, n), "covered": n not in late} for n in have], "ips": s["ips"], "blocks": s["blocks"]}
    home = home_now(s, time.time())
    d["auto"], d["urgent"] = s["auto"] | {"home": home}, s.get("urgent", {"level": "", "at": 0})
    d["damaged"] = s["damaged"] and str(DIR / s["damaged"])
    if as_json:
        print(json.dumps(d))
        return
    print("WAF: " + ("on" if on else "off (macpanel waf install)"))
    if d["damaged"]:
        print(f"Pengaturan lama rusak, sebagian atau semuanya tidak terbaca. Periksa daftar blokir dan pengaturan per situs; salinan yang lama: {d['damaged']}")
    for x in d["sites"]:
        print(
            f"{x['name']:40} {x['mode']:6} {str(x['rate']) + '/dtk' if x['rate'] else '-':8} {'login' if x['login'] else '-':6}{'' if x['covered'] else ' belum dijaga: macpanel waf install'}".rstrip()
        )
    for x in d["ips"]:
        print(f"{x['act']:6} {x['ip']}  {','.join(x['sites'])}  {x['note']}".rstrip())
    for x in d["blocks"]:
        print(f"{x['act']:6} {x['kind']}={x['value']}  {','.join(x['sites'])}  {x['note']}".rstrip())
    print(f"auto   {'on' if s['auto']['on'] else 'off'} {s['auto']['limit']}/5m")
    print(f"home   {'on' if home['on'] else 'off'} {home['ip'] or home['why']}".rstrip())
    for x in s["auto"]["bans"]:
        print(f"auto   {x['ip']}  {time.strftime('%d-%m %H:%M', time.localtime(x['until']))}  {x['why']}  {','.join(x['sites'])}".rstrip())


def waf_cmd(a):
    if a.act == "status":
        return status(a.json)
    if a.act == "install":
        why = install()
        if why:
            die(f"nginx menolak, pengaturan lama dikembalikan: {why}")
        print("OK: WAF terpasang")
        return None
    return {"site": set_site, "ip": set_ip, "rule": set_rule, "auto": auto, "test": try_rules}[a.act](a)


if os.environ.get("MACPANEL_NGINX_LOG"):  # tests with a real nginx in a sandbox
    LOG = os.environ["MACPANEL_NGINX_LOG"]
